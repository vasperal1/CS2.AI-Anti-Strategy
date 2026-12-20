"""Remember one local demo folder; only a native picker/launcher gives its path.

Inventory has no demo-content reads. Browser code gets names/size/mtime and an
ephemeral ID, never the saved path or authority to submit another one. Call
snapshot() only after an authorized Scout action; its destination is a new
path inside a server-owned temporary directory. No content parsing here.
"""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
import stat
from threading import RLock


MAX_SCAN = 2_000
MAX_ENTRIES = 160
MAX_SUBFOLDER_DEPTH = 8
_CONFIG_CAP = 16 * 1024
_CHUNK = 1024 * 1024
_ID = re.compile(r"[0-9a-f]{32}\Z")
_DEMO = re.compile(r".+\.dem(?:\.zst)?\Z", re.I)
_STALE = "The recording changed or is unavailable. Refresh the folder before scouting."


class LibraryError(ValueError):
    """A safe-to-display local-library error (never contains a path)."""


@dataclass(frozen=True)
class _Metadata:
    identity: tuple
    size: int
    mtime_ns: int
    change_ns: int
    links: int
    directory: bool
    owner: int = -1
    mode: int = 0


@dataclass(frozen=True)
class _Ticket:
    name: str
    meta: _Metadata
    parents: tuple = ()


def _leaf(name):
    return (
        isinstance(name, str) and name not in ("", ".", "..")
        and not any(c in name for c in ("/", "\\", "\0", ":"))
        and not name.endswith((" ", "."))
    )


def _local_path(value):
    raw = os.fspath(value)
    if not isinstance(raw, str) or "\0" in raw or len(raw) > 4096:
        raise LibraryError("Choose an ordinary local folder.")
    p = Path(raw)
    if (not p.is_absolute() or not 2 <= len(p.parts) <= 65 or
            any(not _leaf(part) for part in p.parts[1:])):
        raise LibraryError("Choose one local folder below a drive root.")
    if os.name == "nt":
        if re.fullmatch(r"[A-Za-z]:", p.drive) is None:
            raise LibraryError("Network, device, and shared-drive paths are not supported.")
        # Do not interpret Windows device names as file/folder names.
        if any(re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                            part.split(".", 1)[0]) for part in p.parts[1:]):
            raise LibraryError("Choose an ordinary local folder.")
    elif p.anchor != "/":
        raise LibraryError("Choose an ordinary local folder.")
    return p


def _posix_meta(value):
    isdir = stat.S_ISDIR(value.st_mode)
    if not value.st_ino or not (isdir or stat.S_ISREG(value.st_mode)):
        raise LibraryError("Links and nonstandard files are not supported.")
    return _Metadata((value.st_dev, value.st_ino), value.st_size, value.st_mtime_ns,
                     value.st_ctime_ns, value.st_nlink, isdir,
                     value.st_uid, stat.S_IMODE(value.st_mode))


class _Win:
    """Guard paths using Win32 handles; load these APIs only on Windows.

    Reference:
    https://learn.microsoft.com/windows/win32/api/fileapi/nf-fileapi-createfilew
    https://learn.microsoft.com/windows/win32/api/winbase/ns-winbase-file_id_info
    """

    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w
        self.c = c
        self.kernel = k = c.WinDLL("kernel32", use_last_error=True)

        class Basic(c.Structure):
            _fields_ = [(name, c.c_longlong) for name in ("create", "access", "write", "change")] + [("attrs", w.DWORD)]

        class Info(c.Structure):
            _fields_ = [("attrs", w.DWORD), ("create", w.FILETIME), ("access", w.FILETIME),
                        ("write", w.FILETIME), ("serial", w.DWORD), ("size_high", w.DWORD),
                        ("size_low", w.DWORD), ("links", w.DWORD), ("id_hi", w.DWORD),
                        ("id_lo", w.DWORD)]

        class FileID(c.Structure):
            _fields_ = [("serial", c.c_ulonglong), ("id", c.c_ubyte * 16)]

        self.Basic, self.Info, self.FileID = Basic, Info, FileID
        k.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
        k.CreateFileW.restype = w.HANDLE
        k.CloseHandle.argtypes = (w.HANDLE,)
        k.CloseHandle.restype = w.BOOL
        k.GetFileInformationByHandle.argtypes = (w.HANDLE, c.POINTER(Info))
        k.GetFileInformationByHandle.restype = w.BOOL
        k.GetFileInformationByHandleEx.argtypes = (w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
        k.GetFileInformationByHandleEx.restype = w.BOOL
        k.GetFinalPathNameByHandleW.argtypes = (w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
        k.GetFinalPathNameByHandleW.restype = w.DWORD
        k.GetDriveTypeW.argtypes = (w.LPCWSTR,)
        k.GetDriveTypeW.restype = w.UINT
        k.GetFileType.argtypes = (w.HANDLE,)
        k.GetFileType.restype = w.DWORD

    def meta(self, handle):
        c, k = self.c, self.kernel
        info, basic, fid = self.Info(), self.Basic(), self.FileID()
        if not (k.GetFileInformationByHandle(handle, c.byref(info))
                and k.GetFileInformationByHandleEx(handle, 0, c.byref(basic), c.sizeof(basic))
                and k.GetFileInformationByHandleEx(handle, 18, c.byref(fid), c.sizeof(fid))):
            raise LibraryError("Could not verify this file or folder on its local volume.")
        # Reparse, offline, recall-on-open, and recall-on-data-access.
        if (info.attrs | basic.attrs) & (0x400 | 0x1000 | 0x40000 | 0x400000) or not any(fid.id):
            raise LibraryError("Shortcut, junction, and placeholder paths are not supported.")
        # FILE_BASIC_INFO has 100-nanosecond ticks since 1601 UTC.
        to_epoch_ns = lambda ticks: (ticks - 116444736000000000) * 100
        return _Metadata((fid.serial, bytes(fid.id).hex(), basic.create),
                         (info.size_high << 32) | info.size_low, to_epoch_ns(basic.write),
                         to_epoch_ns(basic.change), info.links, bool(info.attrs & 0x10))

    def open(self, path, *, directory=False, read=False):
        c, k = self.c, self.kernel
        access = 0x80000000 if read else 0x80  # GENERIC_READ / FILE_READ_ATTRIBUTES
        # Hold directories without FILE_SHARE_DELETE, so they cannot be
        # renamed while resolving a descendant. Deny writes/deletes during a
        # content snapshot. Metadata-only file handles may share freely.
        share = 3 if directory else 1 if read else 7
        h = k.CreateFileW(str(path), access, share, None, 3, 0x02300000, None)
        if h is None or h == c.c_void_p(-1).value:
            if c.get_last_error() in (2, 3):
                raise FileNotFoundError
            raise LibraryError("Could not open the selected local folder or file.")
        try:
            if k.GetFileType(h) != 1:  # FILE_TYPE_DISK
                raise LibraryError("Only local disk folders and files are supported.")
            info = self.meta(h)
            if info.directory != directory or (not directory and info.links != 1):
                raise LibraryError("Only ordinary files and folders without aliases are supported.")
            # By-handle path check rejects substitutions, network targets, and
            # traversals introduced in a parent while the path was resolved.
            final = c.create_unicode_buffer(32768)
            n = k.GetFinalPathNameByHandleW(h, final, len(final), 0)
            if not n or n >= len(final) or not final.value.startswith("\\\\?\\"):
                raise LibraryError("Could not verify the canonical local path.")
            if os.path.normcase(os.path.normpath(final.value[4:])) != os.path.normcase(
                    os.path.normpath(str(path))):
                raise LibraryError("Choose the original local folder, not an alias.")
            return h, info
        except BaseException:
            k.CloseHandle(h)
            raise

    def close(self, h):
        self.kernel.CloseHandle(h)


_WIN = _Win() if os.name == "nt" else None


class _Directory:
    def __init__(self, path, handle, meta):
        self.path, self.handle, self.meta = path, handle, meta

    def names(self):
        # scandir on a directory descriptor never follows a moving path.
        return os.scandir(str(self.path) if _WIN else self.handle)

    @contextmanager
    def child(self, name):
        if not _leaf(name):
            raise LibraryError("Not an ordinary local folder.")
        path = _local_path(self.path / name)
        with ExitStack() as stack:
            if _WIN:
                handle, meta = _WIN.open(path, directory=True)
                stack.callback(_WIN.close, handle)
            else:
                handle = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.handle)
                stack.callback(os.close, handle)
                meta = _posix_meta(os.fstat(handle))
            if meta.identity[0] != self.meta.identity[0]:
                raise LibraryError("Mounted volumes are not scanned as subfolders.")
            yield _Directory(path, handle, meta)

    def info(self, name):
        if not _leaf(name):
            raise LibraryError("Not an ordinary local filename.")
        if _WIN:
            h, info = _WIN.open(self.path / name)
            _WIN.close(h)
            return info
        return _posix_meta(os.stat(name, dir_fd=self.handle, follow_symlinks=False))

    @contextmanager
    def source(self, name):
        if not _leaf(name):
            raise LibraryError("Not an ordinary local filename.")
        if _WIN:
            import msvcrt
            h, _ = _WIN.open(self.path / name, read=True)
            try:
                fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
            except BaseException:
                _WIN.close(h)
                raise
            metadata = lambda: _WIN.meta(h)
        else:
            # No-follow and nonblocking before fstat; never read a pipe.
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.handle)
            metadata = lambda: _posix_meta(os.fstat(fd))
        try:
            src = os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
        with src:
            m = metadata()
            if m.links != 1 or m.directory:
                raise LibraryError("The selected file is an alias or not a regular file.")
            yield src, metadata

    def save_settings(self, name, data):
        tmp = ".bobby-" + secrets.token_hex(12)
        fd = self.new_leaf(tmp)
        try:
            try:
                target = os.fdopen(fd, "wb")
            except BaseException:
                os.close(fd)
                raise
            with target:
                target.write(data)
                target.flush()
                os.fsync(target.fileno())
            if _WIN:
                os.replace(self.path / tmp, self.path / name)
            else:
                os.replace(tmp, name, src_dir_fd=self.handle, dst_dir_fd=self.handle)
        finally:
            try:
                self.unlink(tmp)
            except FileNotFoundError:
                pass

    def new_leaf(self, name):
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        if _WIN:
            return os.open(self.path / name, flags, 0o600)
        return os.open(name, flags, 0o600, dir_fd=self.handle)

    def unlink(self, name):
        if _WIN:
            os.unlink(self.path / name)
        else:
            os.unlink(name, dir_fd=self.handle)

    def mkdir(self, name):
        if _WIN:
            os.mkdir(self.path / name, 0o700)
        else:
            os.mkdir(name, 0o700, dir_fd=self.handle)


@contextmanager
def _directory(path):
    with ExitStack() as stack:
        if _WIN:
            if _WIN.kernel.GetDriveTypeW(path.anchor) not in (2, 3):
                raise LibraryError("Only an original folder on a local drive is supported.")
            p = Path(path.anchor)
            for part in (None, *path.parts[1:]):
                if part is not None:
                    p = p / part
                fd, meta = _WIN.open(p, directory=True)
                stack.callback(_WIN.close, fd)
        else:
            # Capabilities intentionally fail closed if O_NOFOLLOW/dir_fd are
            # not available on a non-Windows platform.
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(path.anchor, flags)
            stack.callback(os.close, fd)
            for part in path.parts[1:]:
                fd = os.open(part, flags, dir_fd=fd)
                stack.callback(os.close, fd)
            meta = _posix_meta(os.fstat(fd))
        yield _Directory(path, fd, meta)


def _none(status):
    return {"status": status, "folderName": None, "entries": [], "limited": False,
            "scanned": 0, "skipped": 0}


class ScoutLibrary:
    """Local per-user remembered library, configured by a trusted process only."""

    def __init__(self, config_path, *, cap_bytes, compressed_cap_bytes=None):
        self.config_path = _local_path(config_path)
        if type(cap_bytes) is not int or cap_bytes < 1:
            raise ValueError("A positive local recording byte limit is required.")
        if compressed_cap_bytes is not None and (
            type(compressed_cap_bytes) is not int or not 0 < compressed_cap_bytes <= cap_bytes
        ):
            raise ValueError("A positive compressed byte limit no greater than the raw limit is required.")
        self._cap = cap_bytes
        self._compressed_cap = cap_bytes if compressed_cap_bytes is None else compressed_cap_bytes
        self._lock = RLock()
        self._tickets = {}
        self._scope = None

    @contextmanager
    def _settings_dir(self, *, create=False):
        parent = self.config_path.parent
        if create:
            # Create only the app's settings directory, not arbitrary trees.
            with _directory(parent.parent) as grandparent:
                try:
                    grandparent.mkdir(parent.name)
                except FileExistsError:
                    pass
        with _directory(parent) as ready:
            if not _WIN and (ready.meta.owner != os.getuid() or ready.meta.mode & 0o022):
                raise LibraryError("Use a private per-user settings directory.")
            yield ready

    def _settings(self):
        with self._settings_dir() as settings:
            with settings.source(self.config_path.name) as (file, meta):
                m = meta()
                if (not _WIN and (m.owner != os.getuid() or m.mode & 0o077)):
                    raise LibraryError("Remembered folder settings are not private.")
                data = file.read(_CONFIG_CAP + 1)
        if len(data) > _CONFIG_CAP:
            raise LibraryError("Remembered folder settings are invalid.")
        try:
            row = json.loads(data)
            if (not isinstance(row, dict) or set(row) != {"version", "folder", "identity"}
                    or type(row["version"]) is not int or row["version"] != 1
                    or not isinstance(row["folder"], str) or not isinstance(row["identity"], list)):
                raise ValueError
            path = _local_path(row["folder"])
            if str(path) != row["folder"]:
                raise ValueError
            return path, tuple(row["identity"])
        except (ValueError, RecursionError):
            raise LibraryError("Remembered folder settings are invalid.") from None

    def configure(self, folder):
        """Trust boundary: accept ONLY the native picker/explicit launcher path."""
        try:
            path = _local_path(folder)
            with self._lock:
                with _directory(path) as expected:
                    record = {"version": 1, "folder": str(path), "identity": expected.meta.identity}
                    data = json.dumps(record, separators=(",", ":")).encode()
                    if len(data) > _CONFIG_CAP:
                        raise LibraryError("The selected folder path is too long to remember.")
                    with self._settings_dir(create=True) as settings:
                        settings.save_settings(self.config_path.name, data)
                self._clear()
                return self.inventory()
        except (TypeError, OSError):
            raise LibraryError("Choose an accessible ordinary local demo folder.") from None

    def _size_allowed(self, name, size):
        cap = self._compressed_cap if name.lower().endswith(".dem.zst") else self._cap
        return 0 < size <= cap

    def _clear(self):
        self._tickets.clear()
        self._scope = None

    def forget(self):
        """Remove only the settings record; never touch the demo directory."""
        with self._lock:
            self._clear()
            try:
                with self._settings_dir() as settings:
                    info = settings.info(self.config_path.name)
                    if info.directory or info.links != 1:
                        raise LibraryError("Remembered folder settings are not an ordinary file.")
                    settings.unlink(self.config_path.name)
            except FileNotFoundError:
                pass
            except OSError:
                raise LibraryError("Could not remove remembered folder settings.") from None
            return _none("not-configured")

    def inventory(self, *, include_subfolders=False, max_scan=MAX_SCAN, max_entries=MAX_ENTRIES):
        """Bounded metadata-only scan, with optional safe subfolders."""
        max_scan = min(max_scan, MAX_SCAN)
        max_entries = min(max_entries, MAX_ENTRIES)
        with self._lock:
            try:
                path, identity = self._settings()
            except FileNotFoundError:
                self._clear()
                return _none("not-configured")
            except (OSError, LibraryError):
                self._clear()
                return _none("stale")
            try:
                with _directory(path) as directory:
                    if directory.meta.identity != identity:
                        raise LibraryError(_STALE)
                    scope = path, identity
                    previous = ({t: key for key, t in self._tickets.items()}
                                if self._scope == scope else {})
                    current = {}
                    entries = []
                    scanned, skipped, limited = 0, 0, False
                    def scan(directory, parents=()):
                        nonlocal scanned, skipped, limited
                        with directory.names() as names:
                            for candidate in names:
                                if scanned >= max_scan or len(entries) >= max_entries:
                                    limited = True
                                    return True
                                scanned += 1
                                name = candidate.name
                                if not _leaf(name):
                                    continue
                                try:
                                    if include_subfolders and candidate.is_dir(follow_symlinks=False):
                                        if len(parents) >= MAX_SUBFOLDER_DEPTH:
                                            limited = True
                                            continue
                                        with directory.child(name) as child:
                                            if scan(child, (*parents, (name, child.meta.identity))):
                                                return True
                                        continue
                                    if _DEMO.fullmatch(name) is None:
                                        continue
                                    info = directory.info(name)
                                except (OSError, LibraryError):
                                    skipped += 1
                                    continue
                                if info.directory or info.links != 1 or not self._size_allowed(name, info.size):
                                    skipped += 1
                                    continue
                                ticket = _Ticket(name, info, parents)
                                key = previous.get(ticket) or secrets.token_hex(16)
                                current[key] = ticket
                                entries.append({"id": key, "name": name, "size": info.size,
                                                "lastModified": info.mtime_ns // 1_000_000})
                        return False
                    scan(directory)
                    self._scope, self._tickets = scope, current
                    entries.sort(key=lambda row: (row["name"].casefold(), row["name"]))
                    return {"status": "ready", "folderName": path.name, "entries": entries,
                            "limited": limited, "scanned": scanned, "skipped": skipped}
            except (OSError, LibraryError):
                self._clear()
                return _none("stale")

    @contextmanager
    def _target_directory(self, path, identity, ticket):
        with _directory(path) as directory, ExitStack() as stack:
            if directory.meta.identity != identity:
                raise LibraryError(_STALE)
            for name, expected in ticket.parents:
                directory = stack.enter_context(directory.child(name))
                if directory.meta.identity != expected:
                    raise LibraryError(_STALE)
            if directory.info(ticket.name) != ticket.meta:
                raise LibraryError(_STALE)
            yield directory

    def snapshot(self, entry_id, dst):
        """Copy from one validated handle to an exclusive private destination."""
        with self._lock:
            if not isinstance(entry_id, str) or not _ID.fullmatch(entry_id):
                raise LibraryError(_STALE)
            ticket = self._tickets.get(entry_id)
            if ticket is None:
                raise LibraryError(_STALE)
            created = False
            try:
                path, identity = self._settings()
                if (path, identity) != self._scope:
                    raise LibraryError(_STALE)
                with self._target_directory(path, identity, ticket) as directory:
                    if not self._size_allowed(ticket.name, ticket.meta.size):
                        raise LibraryError(_STALE)
                    with directory.source(ticket.name) as (source, meta):
                        if meta() != ticket.meta:
                            raise LibraryError(_STALE)
                        # The caller owns the new path in its private temp dir.
                        with open(dst, "xb") as target:
                            created = True
                            remaining = ticket.meta.size
                            while remaining:
                                block = source.read(min(_CHUNK, remaining))
                                if not block:
                                    raise LibraryError(_STALE)
                                target.write(block)
                                remaining -= len(block)
                            if meta() != ticket.meta:
                                raise LibraryError(_STALE)
                        if directory.info(ticket.name) != ticket.meta:
                            raise LibraryError(_STALE)
                if ticket.parents:
                    with self._target_directory(path, identity, ticket):
                        pass
                return {"name": ticket.name, "size": ticket.meta.size}
            except (OSError, LibraryError):
                self._tickets.pop(entry_id, None)
                if created:
                    try:
                        os.unlink(dst)
                    except OSError:
                        pass
                raise LibraryError(_STALE) from None

    def entry_info(self, entry_id):
        """Server-only index key. Never return the local path to a browser."""
        with self._lock:
            ticket = self._tickets.get(entry_id)
            if not ticket or not self._scope:
                raise LibraryError(_STALE)
            path, identity = self._scope
            info = ticket.meta
            return (path.joinpath(*(p[0] for p in ticket.parents), ticket.name), info.size, info.mtime_ns,
                    json.dumps([list(info.identity), info.change_ns], separators=(",", ":")))

    def active_path(self):
        with self._lock:
            return self._scope[0] if self._scope else None

    @contextmanager
    def verified_reader(self, entry_id):
        """Validate an inventoried ticket before and after reading one ordinary file."""
        with self._lock:
            ticket = self._tickets.get(entry_id)
            if ticket is None:
                raise LibraryError(_STALE)
            path, identity = self._settings()
            if self._scope != (path, identity):
                raise LibraryError(_STALE)
            with self._target_directory(path, identity, ticket) as directory:
                if not self._size_allowed(ticket.name,ticket.meta.size):
                    raise LibraryError(_STALE)
                with directory.source(ticket.name) as (stream, meta):
                    if meta() != ticket.meta:
                        raise LibraryError(_STALE)
                    yield stream
                    if meta() != ticket.meta or directory.info(ticket.name) != ticket.meta:
                        raise LibraryError(_STALE)
            if ticket.parents:
                with self._target_directory(path, identity, ticket):
                    pass

    def check_ticket(self,entry_id):
        """Validate indexed metadata without opening a demo for reading."""
        with self._lock:
            ticket=self._tickets.get(entry_id)
            if not ticket or not self._scope:
                raise LibraryError(_STALE)
            path,identity=self._settings()
            if self._scope!=(path,identity):
                raise LibraryError(_STALE)
            with self._target_directory(path, identity, ticket):
                pass
