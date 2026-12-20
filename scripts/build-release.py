"""Package the CS2.AI local Windows preview, never local replays, overlays or run artifacts."""
import argparse
import hashlib
from pathlib import Path
import re
import struct
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_ROOT = "CS2.AI"
ARCHIVE_LAUNCHER = "Start CS2.AI.exe"
ROOT_DOCS = [
    "README.md", "START-HERE.md", "WINDOWS-QUICKSTART.md", "THIRD_PARTY_NOTICES.md",
    "pyproject.toml", "requirements-beta.txt", "Start-CS2.AI.cmd", "CS2.AI-Preview.html",
]
# Required served and standalone Tools Hub assets, even if the worktree is partial.
TOOL_ASSETS = ["web/studio.js", "web/studio.css", "web/icons.js", "web/assets/icons/tactical.svg"]
ICON_SPRITE_SHA = "d33815f627d151ebd193d868b979e927bf6ee98ff4bb5854c89bab64144438be"
# This names and pins the original passive pack and manifest independent of the
# runtime sprite. Unreviewed files dropped into assets/icons never ship.
ICON_PACK = ["icons-manifest.json"] + [
    f"web/assets/icons/{name}.svg" for name in (
        "nav-home nav-tools nav-settings toggle-hud toggle-layers armor armor-helmet defuse-kit "
        "c4 smoke flashbang hegrenade molotov incendiary decoy blind scope spotted walk crouch skull "
        "glock usp p2000 p250 fiveseven deagle cz75 tec9 dualies mac10 mp9 mp7 ump45 p90 "
        "ak47 m4a4 m4a1s galil famas aug sg553 awp ssg08 nova xm1014 mag7 knife"
    ).split()
]
ICON_PACK_SHA = "2d49ba880558a7c0baaef39b018fe4aef01f8723df0d3c1db23cca76c7e87d4b"
TREE = {
    "src/bobby": {".py", ".sql"},
    "web": {".html", ".js", ".css", ".py", ".md"},
    "docs": {".md", ".dot", ".svg"},
    "launcher": {".go", ".md", ".txt", ".mod", ".sum"},
    "design": {".py", ".sql"},
    "tests": {".py", ".js"},
    "scripts": {".py"},
}
FIXTURES = [
    "fixtures/README.md", "fixtures/synthetic.csdm.json",
    "fixtures/synthetic_mirage.json", "fixtures/synthetic_cs2df.zip",
]
# Package the five reviewed zone configs as code assets, not arbitrary local JSON.
ZONE_CONFIGS = [
    "src/bobby/zones/de_ancient.json", "src/bobby/zones/de_anubis.json",
    "src/bobby/zones/de_cache.json", "src/bobby/zones/de_dust2.json",
    "src/bobby/zones/de_mirage.json",
]
# Package only the reviewed canonical rubric, its checker, and its runtime mirror.
RUBRIC_ASSETS = [
    "rubrics/training_pack_v2_codebook.json",
    "rubrics/check_training_pack.py",
    "src/bobby/rubrics/training_pack_v2_codebook.json",
]
# Allow only these exact artwork and license bytes; never glob image files.
RADAR_PINS = {
    'web/radar/cache-1024.png': "ead1f3a6b707c06d921d48f1bccac73ffc94bb35692902e47b8668176003175c",
    'web/radar/mirage-1024.png': '29ee84f3f5c75ee375d5a368f65556388e9203cdac95416f0ca730ee2480a513',
    'web/radar/ancient-1024.png': 'c411b136581bce466010def09e7518634bbb30ca98e812af9123f597097db16d',
    'web/radar/SETPos-CC-BY-4.0.txt': '9ba9550ad48438d0836ddab3da480b3b69ffa0aac7b7878b5a0039e7ab429411',
    'web/radar/anubis-1024.png': '43acca235021f7997d17381752363909d1eab02fc3512a19cbb3e3620aa32570',
    'web/radar/dust2-1024.png': '63c630150c2d85d3701f5c168164d802ab53e6af8d8a3d71eaf224166f2e5b96',
}
BRAND_PINS = {
    "web/assets/brand/favicon.ico": "090a35404fa5a615502906e35326811bdadfac8cdac2b9884cb526e32cb6de32",
    "web/assets/brand/favicon-16x16.png": "ac6a2c2903a38be86a1bc2a22f6c56533bb328cd44df4075f9bcc260c64fd0c9",
    "web/assets/brand/favicon-32x32.png": "2c676d209891ee4966a8001267fc19943b29b45856795776c6a788021721aadc",
    "web/assets/brand/apple-touch-icon.png": "b48b4c9ae95be67dcf6230ec39aa0121a10ea92f6687f20de3ed215584e23f17",
    "web/assets/brand/cs2ai-logo-32.png": "2c676d209891ee4966a8001267fc19943b29b45856795776c6a788021721aadc",
    "web/assets/brand/cs2ai-logo-64.png": "7534a022158b6b10d44a79fcf1237ae07dfd724768301b4aed4d7cde3d281a27",
}
WIN_BRAND_INPUTS = (
    "launcher/cs2ai-dark-badge.ico",
    "launcher/icon-resource.json",
    "launcher/icon_windows_amd64.syso",
)
WIN_PRIMARY_ICON_SHA = "763c1caf45273b3b3a055a3dc2c58fbbcc05e62434408d717f460364a9e8a58a"
NATIVE_LOADER = "launcher/WebView2Loader.dll"
NATIVE_LOADER_SHA = "3426dcc55fdfb8b5e7ac623cf33b4ccf283fbf68a0c5a65bddfdb4d749a8abee"
NATIVE_EDITION = b"bobby-desktop-w1"
UNRELEASED_PROFILES = {"scout_map_profiles.py", "test_scout_map_profiles.py"}
PRIVATE_PROTOTYPES = {"scout_reconciliation.py", "test_scout_reconciliation.py",
                      "scout_overtime_ledger.py", "test_scout_overtime_ledger.py"}
DENIED_DIRS = {"__pycache__", "node_modules", ".git", ".venv", "downloads", "outputs"}
SECRET_PATTERN = re.compile(rb"https://drive\.google\.com/(?:file|drive)/|76561198[0-9]{9}")
MAX_SOURCE = 512 * 1024
# The generated standalone HTML inlines all JS and CSS, including Workbench
# history, Tactical Studio, and the reviewed HUD icon sprite. Only this generated artifact gets a larger cap.
MAX_OFFLINE_HTML = 864 * 1024
MAX_EXE = 16 * 1024 * 1024


def is_pe_x64(data):
    if len(data) < 64 or len(data) > MAX_EXE or data[:2] != b"MZ":
        return False
    offset, = struct.unpack_from("<I", data, 0x3C)
    return offset + 6 <= len(data) and data[offset:offset + 6] == b"PE\0\0\x64\x86"


def collect(include_candidate_maps=False):
    if (not include_candidate_maps and
            "from .scout_map_profiles import" in (ROOT / "src/bobby/scout_extract.py").read_text()):
        raise ValueError("This extractor requires the candidate map profiles; test and opt in explicitly")
    if (ROOT / "src/bobby/zones").is_symlink():
        raise ValueError("Zone configs must be in the release source directory")
    rubric = ROOT / "rubrics/training_pack_v2_codebook.json"
    bundled = ROOT / "src/bobby/rubrics/training_pack_v2_codebook.json"
    if rubric.is_symlink() or bundled.is_symlink() or rubric.read_bytes() != bundled.read_bytes():
        raise ValueError("Canonical and bundled Training Pack rubrics must be byte-identical")
    expected = {ROOT / p for p in ROOT_DOCS + FIXTURES + ZONE_CONFIGS + RUBRIC_ASSETS + TOOL_ASSETS + ICON_PACK}
    for folder, types in TREE.items():
        for entry in (ROOT / folder).rglob("*"):
            rel = entry.relative_to(ROOT)
            if any(part in DENIED_DIRS or part.startswith(".") for part in rel.parts):
                continue
            if (entry.name in PRIVATE_PROTOTYPES or
                    (entry.name in UNRELEASED_PROFILES and not include_candidate_maps)):
                continue
            if entry.suffix.lower() in types and entry.is_file():
                expected.add(entry)
    expected.update(ROOT / rel for rel in RADAR_PINS | BRAND_PINS)
    expected.update(ROOT / rel for rel in (*WIN_BRAND_INPUTS, NATIVE_LOADER))
    for p in expected:
        if not p.is_file() or p.is_symlink() or ROOT not in p.resolve().parents:
            raise ValueError(f"Missing or unsupported source: {p.relative_to(ROOT)}")
        limit = MAX_OFFLINE_HTML if p == ROOT / "CS2.AI-Preview.html" else MAX_SOURCE
        if p.stat().st_size > limit:
            raise ValueError(f"Source should be small: {p.relative_to(ROOT)}")
        if p.suffix != ".zip" and SECRET_PATTERN.search(p.read_bytes()):
            raise ValueError(f"Review possible private reference before packaging: {p.relative_to(ROOT)}")
    for rel, digest in RADAR_PINS.items():
        if hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Radar artwork or license did not match the pinned release bytes: {rel}")
    for rel, digest in BRAND_PINS.items():
        if hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Brand asset did not match the supplied release bytes: {rel}")
    sprite = (ROOT / "web/assets/icons/tactical.svg").read_bytes()
    if hashlib.sha256(sprite).hexdigest() != ICON_SPRITE_SHA:
        raise ValueError("Studio icon sprite did not match the reviewed release bytes")
    for document in ("web/index.html", "CS2.AI-Preview.html"):
        if (ROOT / document).read_bytes().count(sprite.strip()) != 1:
            raise ValueError(f"Expected exactly one reviewed inline icon sprite in {document}")
    pack_digest = hashlib.sha256()
    for path in sorted(ICON_PACK):
        pack_digest.update(path.encode("utf-8") + b"\0" + hashlib.sha256((ROOT / path).read_bytes()).digest())
    if pack_digest.hexdigest() != ICON_PACK_SHA:
        raise ValueError("Line icon pack or manifest did not match reviewed release bytes")
    if hashlib.sha256((ROOT / WIN_BRAND_INPUTS[0]).read_bytes()).hexdigest() != WIN_PRIMARY_ICON_SHA:
        raise ValueError("Windows badge icon differs from the supplied logo pack")
    loader = (ROOT / NATIVE_LOADER).read_bytes()
    if not is_pe_x64(loader) or hashlib.sha256(loader).hexdigest() != NATIVE_LOADER_SHA:
        raise ValueError("Microsoft WebView2 loader did not match this x64 preview")
    return expected


def verify_windows_brand(pe, ico):
    """Verify resource ID 1 actually contains every supplied icon frame."""
    u16 = lambda b, p: struct.unpack_from("<H", b, p)[0]
    u32 = lambda b, p: struct.unpack_from("<I", b, p)[0]
    coff = u32(pe, 0x3C) + 4
    optional = coff + 20
    table = optional + u16(pe, coff + 16)
    count = u16(pe, coff + 2)
    if u16(pe, optional) != 0x20B or count > 96:
        raise ValueError("Expected x64 PE32+ branding resources")
    sections = [struct.unpack_from("<IIII", pe, table + 40 * i + 8) for i in range(count)]

    def physical(rva, size):
        for _, section_rva, extent, offset in sections:
            delta = rva - section_rva
            if 0 <= delta <= extent - size and offset + delta + size <= len(pe):
                return offset + delta
        raise ValueError("Resource lies outside the Windows image")

    rva, size = struct.unpack_from("<II", pe, optional + 112 + 8 * 2)
    root = physical(rva, size)
    directory = memoryview(pe)[root:root + size]

    def children(offset):
        count = u16(directory, offset + 12) + u16(directory, offset + 14)
        return dict(struct.unpack_from("<II", directory, offset + 16 + 8 * i) for i in range(count))

    def resource(kind, name):
        names = children(children(0)[kind] & 0x7FFFFFFF)
        languages = children(names[name] & 0x7FFFFFFF)
        # Package resources use exactly one neutral-language record.
        entry, = languages.values()
        address, length = struct.unpack_from("<II", directory, entry)
        start = physical(address, length)
        return pe[start:start + length]

    try:
        group = resource(14, 1)
        frames = u16(ico, 4)
        if ico[:6] != group[:6] or len(group) != 6 + 14 * frames:
            raise ValueError("Windows icon group differs from the supplied logo")
        supplied, embedded = [], []
        for j in range(frames):
            ic, gp = 6 + 16 * j, 6 + 14 * j
            start, length = u32(ico, ic + 12), u32(ico, ic + 8)
            supplied.append((ico[ic:ic + 12], ico[start:start + length]))
            embedded.append((group[gp:gp + 12], resource(3, u16(group, gp + 12))))
        if sorted(embedded) != sorted(supplied):
            raise ValueError("Windows executable does not contain the original icon frames")
        if "5.5.8".encode("utf-16le") not in resource(16, 1):
            raise ValueError("Windows executable version resource does not match 5.5.8")
    except (KeyError, struct.error) as exc:
        raise ValueError("Windows executable is missing the 5.5.8 branding resources") from exc


def pack(dest, exe, baseline_launcher=None, include_candidate_maps=False):
    sources = collect(include_candidate_maps)
    if baseline_launcher is not None:
        raise ValueError("The desktop preview needs the current GUI launcher, not the previous browser-opening launcher")
    launcher = exe.read_bytes()
    if not is_pe_x64(launcher):
        raise ValueError("Expected a Windows x64 launcher")
    offset, = struct.unpack_from("<I", launcher, 0x3C)
    if (len(launcher) <= offset+94 or struct.unpack_from("<H",launcher,offset+24+68)[0] != 2
        or NATIVE_EDITION not in launcher or NATIVE_LOADER_SHA.encode() not in launcher
        or hashlib.sha256((ROOT/"requirements-beta.txt").read_bytes()).hexdigest().encode() not in launcher):
        raise ValueError("Expected the matching pin-checked desktop GUI launcher")
    verify_windows_brand(launcher, (ROOT / WIN_BRAND_INPUTS[0]).read_bytes())
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or dest.exists():
        raise ValueError("Choose a new release file; no release is overwritten")
    try:
        with ZipFile(dest, "x", ZIP_DEFLATED) as archive:
            def add(rel, data, executable=False):
                zi = ZipInfo(ARCHIVE_ROOT + "/" + rel, (2026, 12, 16, 0, 0, 0))
                zi.compress_type = ZIP_DEFLATED
                zi.external_attr = (0o755 if executable else 0o644) << 16
                archive.writestr(zi, data)
            for p in sorted(sources):
                rel = p.relative_to(ROOT).as_posix()
                add(rel, p.read_bytes())
            add(ARCHIVE_LAUNCHER, launcher, True)
        with ZipFile(dest) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"ZIP CRC failed: {bad}")
            assert archive.read(f"{ARCHIVE_ROOT}/{ARCHIVE_LAUNCHER}") == launcher
            print(f"{dest.name}: {len(archive.namelist())} entries")
            print("launcher sha256", hashlib.sha256(launcher).hexdigest())
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("zip", type=Path)
    cli.add_argument("--launcher", type=Path, required=True,
                     help="Package this exact Windows x64 native desktop candidate")
    cli.add_argument("--include-candidate-maps", action="store_true",
                     help="Include tested candidate-map profiles and focused tests")
    args = cli.parse_args()
    pack(args.zip, args.launcher, include_candidate_maps=args.include_candidate_maps)
