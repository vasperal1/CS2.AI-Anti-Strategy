"""Save a server-built Tactical Studio pack after the trusted folder chooser.

No caller supplies an output path or basename. Reuse the native library's
verified local-directory handles and exclusive leaf creation; neither a
browser download nor a change to the remembered demo folder is involved.
"""
import json
import os
import secrets
from threading import Lock

from .scout_library import LibraryError, _directory, _local_path


MAX_TRAINING_PACK_BYTES = 16 * 1024 * 1024
PACK_NAME = "CS2.AI Training Pack"
_SAVE_LOCK = Lock()


class TrainingPackSaveError(ValueError):
    """A sanitized failure to save the verified export."""


def _json_bytes(payload):
    encoder = json.JSONEncoder(
        ensure_ascii=False, allow_nan=False, indent=2, sort_keys=False,
    )
    data = bytearray()
    try:
        for chunk in encoder.iterencode(payload):
            encoded = chunk.encode("utf-8")
            if len(data) + len(encoded) >= MAX_TRAINING_PACK_BYTES:
                raise TrainingPackSaveError("The pack is too large to save. Export one demo at a time.")
            data.extend(encoded)
    except (TypeError, UnicodeError) as exc:
        raise TrainingPackSaveError("This training pack could not be encoded as JSON.") from exc
    except ValueError as exc:
        if isinstance(exc, TrainingPackSaveError):
            raise
        raise TrainingPackSaveError("This training pack could not be encoded as JSON.") from exc
    data.extend(b"\n")
    return data


def _publish(dest, staged, name):
    if os.name == "nt":
        # Win32 rename without replace fails when the destination exists.
        os.rename(dest.path / staged, dest.path / name)
    else:
        # POSIX rename can overwrite. Linking a complete new file is exclusive
        # and stays anchored to the verified directory descriptor.
        os.link(staged, name, src_dir_fd=dest.handle, dst_dir_fd=dest.handle, follow_symlinks=False)


def _save(folder, data):
    with _directory(_local_path(folder)) as dest:
        staged = ".bobby-pack-" + secrets.token_hex(12)
        fd = dest.new_leaf(staged)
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
            for index in range(100):
                name = PACK_NAME + (f" ({index})" if index else "") + ".json"
                try:
                    _publish(dest, staged, name)
                except FileExistsError:
                    continue
                return name
            raise TrainingPackSaveError("This folder has too many copies. Choose a different export folder.")
        finally:
            try:
                dest.unlink(staged)
            except FileNotFoundError:
                pass


def save_training_pack(choose_folder, payload):
    """Invoke the trusted picker once and save only bounded, verified JSON."""
    if not _SAVE_LOCK.acquire(blocking=False):
        raise TrainingPackSaveError("Finish or cancel the current Training Pack save first.")
    try:
        data = _json_bytes(payload)
        folder = choose_folder()
        if folder is None:
            return {"status": "cancelled"}
        try:
            name = _save(folder, data)
        except (LibraryError, OSError) as exc:
            raise TrainingPackSaveError("Could not write the pack. Choose a writable ordinary folder on a local drive.") from exc
        return {"status": "saved", "filename": name, "bytes": len(data)}
    finally:
        _SAVE_LOCK.release()
