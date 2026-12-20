"""Loopback-only beta for the local Scout Room. Run: python -m bobby.scout_server.

The browser supplies one binary recording, not a path on the machine. This
server never publishes, stores accounts, invokes the network, or serves demos.
The native decoder executes in a timed child process, not an OS sandbox.
"""

import argparse
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import sqlite3
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import parse_qs, unquote_to_bytes

from .scout_extract import MAP_CAPABILITIES, SUPPORTED_MAPS
from .scout_map_profiles import alignment_reviewed, candidate_profile, overview_profile
from .scout_studio import (STUDIO_MAX_BODY, STUDIO_ROUTES, label_replay_recording,
                           number_replay_players, validate_studio_request)


DEMO_MAGIC = b"PBDEMS2\x00"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
MAX_DEMO_BYTES = 512 * 1024 * 1024
MAX_COMPRESSED_BYTES = 256 * 1024 * 1024
MAX_ZSTD_WINDOW = 128 * 1024 * 1024
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_REGULATION_RESPONSE_BYTES = 24 * 1024 * 1024
MAX_AUDIT_RESPONSE_BYTES = 96 * 1024 * 1024
MAX_DATASET_ACTION_BYTES = 4096
_DATASET_SET_ID = r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}"
_STUDIO_REFRESH = "studio-refresh-player-states"
MAX_DATASET_IMPORT_BYTES = 32 * 1024 * 1024
MAX_SAVED_RULE_INPUT_BYTES = 64 * 1024 * 1024
TOOLS_ROUTES = frozenset({"review-queue", "review-save", "export-audit", "diagnostics"})
SCOUT_MODES = ("pistols", "regulation")
COPY_CHUNK = 1024 * 1024
UPLOAD_SECONDS = 180
PARSE_SECONDS = 180
REGULATION_PARSE_SECONDS = 240
PICKER_SECONDS = 120
IDENTIFY_SECONDS = 20
LIBRARY_ROUTES = frozenset({"inventory", "pick", "disconnect", "scout", "start", "job", "open", "state", "storage",
                            "cleanup-preview", "cleanup", "optimize", "identify-teams",_STUDIO_REFRESH}) | TOOLS_ROUTES | STUDIO_ROUTES
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/paired-evidence.js": ("paired-evidence.js", "text/javascript; charset=utf-8"),
    "/trade-replay.js": ("trade-replay.js", "text/javascript; charset=utf-8"),
    "/trade-story.js": ("trade-story.js", "text/javascript; charset=utf-8"),
    "/viewer.js": ("viewer.js", "text/javascript; charset=utf-8"),
    "/setpos-radar.js": ("setpos-radar.js", "text/javascript; charset=utf-8"),
    "/radar-diagnostics.js": ("radar-diagnostics.js", "text/javascript; charset=utf-8"),
    "/sample.js": ("sample.js", "text/javascript; charset=utf-8"),
    "/library.js": ("library.js", "text/javascript; charset=utf-8"),
    "/tools.js": ("tools.js", "text/javascript; charset=utf-8"),
    "/icons.js": ("icons.js", "text/javascript; charset=utf-8"),
    "/assets/icons/tactical.svg": ("assets/icons/tactical.svg", "image/svg+xml"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
    "/prep-brief.js": ("prep-brief.js", "text/javascript; charset=utf-8"),
    "/scout-brief.js": ("scout-brief.js", "text/javascript; charset=utf-8"),
    "/first-kill.js": ("first-kill.js", "text/javascript; charset=utf-8"),
    "/opening-conversion.js": ("opening-conversion.js", "text/javascript; charset=utf-8"),
    "/flash-impact.js": ("flash-impact.js", "text/javascript; charset=utf-8"),
    "/opening-loadout.js": ("opening-loadout.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
# Original setpos.gg drawings: expose only these immutable package assets.
# This is not a route for loading arbitrary paths or extracting game assets.
BRAND_ASSETS = {
    "/assets/brand/favicon.ico": ("assets/brand/favicon.ico", 3492,
        "090a35404fa5a615502906e35326811bdadfac8cdac2b9884cb526e32cb6de32", "image/x-icon"),
    "/assets/brand/favicon-16x16.png": ("assets/brand/favicon-16x16.png", 552,
        "ac6a2c2903a38be86a1bc2a22f6c56533bb328cd44df4075f9bcc260c64fd0c9", "image/png"),
    "/assets/brand/favicon-32x32.png": ("assets/brand/favicon-32x32.png", 1114,
        "2c676d209891ee4966a8001267fc19943b29b45856795776c6a788021721aadc", "image/png"),
    "/assets/brand/apple-touch-icon.png": ("assets/brand/apple-touch-icon.png", 10753,
        "b48b4c9ae95be67dcf6230ec39aa0121a10ea92f6687f20de3ed215584e23f17", "image/png"),
    "/assets/brand/cs2ai-logo-32.png": ("assets/brand/cs2ai-logo-32.png", 1114,
        "2c676d209891ee4966a8001267fc19943b29b45856795776c6a788021721aadc", "image/png"),
    "/assets/brand/cs2ai-logo-64.png": ("assets/brand/cs2ai-logo-64.png", 2288,
        "7534a022158b6b10d44a79fcf1237ae07dfd724768301b4aed4d7cde3d281a27", "image/png"),
}

RADAR_ASSETS = {
    "/radar/cache-1024.png": ("radar/cache-1024.png", 26712,
        "ead1f3a6b707c06d921d48f1bccac73ffc94bb35692902e47b8668176003175c"),
    "/radar/mirage-1024.png": ("radar/mirage-1024.png", 61736,
        "29ee84f3f5c75ee375d5a368f65556388e9203cdac95416f0ca730ee2480a513"),
    "/radar/ancient-1024.png": ("radar/ancient-1024.png", 36176,
        "c411b136581bce466010def09e7518634bbb30ca98e812af9123f597097db16d"),
    "/radar/dust2-1024.png": ("radar/dust2-1024.png", 52374,
        "63c630150c2d85d3701f5c168164d802ab53e6af8d8a3d71eaf224166f2e5b96"),
    "/radar/anubis-1024.png": ("radar/anubis-1024.png", 56148,
        "43acca235021f7997d17381752363909d1eab02fc3512a19cbb3e3620aa32570"),
}


# Short, path-free desktop edition discriminator. The EXE can be identical
# between packages; this comes from the actual server/root the EXE opened.
# Keep this in lockstep with the independent expected edition in web/radar-diagnostics.js.
DESKTOP_PACKAGE_EDITION = "bobby-desktop-w1"
RADAR_DIAGNOSTIC_KEYS = {
    "/radar/dust2-1024.png": "de_dust2", "/radar/anubis-1024.png": "de_anubis",
    "/radar/mirage-1024.png": "de_mirage", "/radar/ancient-1024.png": "de_ancient",
    "/radar/cache-1024.png": "de_cache",
}


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _copy_body(source, output, size):
    """Hash only the inspected stream. Never buffer a complete request."""
    deadline = monotonic() + UPLOAD_SECONDS
    digest = hashlib.sha256()
    with output.open("xb") as target:
        while size:
            if monotonic() > deadline:
                raise RequestError(HTTPStatus.REQUEST_TIMEOUT, "Demo transfer took too long.")
            chunk = source.read1(min(size, COPY_CHUNK))
            if not chunk:
                raise RequestError(HTTPStatus.BAD_REQUEST, "The demo transfer was incomplete.")
            size -= len(chunk)
            digest.update(chunk)
            target.write(chunk)
    return digest.hexdigest()


def _expand_zst(compressed, demo):
    """Accept one complete, bounded Zstandard frame; reject trailing bytes.

    decompressobj supplies EOF/trailing-byte detection. Limit compressed
    input per call as well as total output so a small RLE block cannot trigger
    a single allocation proportional to the entire decoded file.
    """
    with compressed.open("rb") as source:
        head = source.read(18)
    if not head.startswith(ZSTD_MAGIC):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Expected a Zstandard demo frame.")
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise RequestError(HTTPStatus.SERVICE_UNAVAILABLE,
                           "Install CS2.AI's beta dependencies for .dem.zst input.") from exc
    try:
        with compressed.open("rb") as source, demo.open("xb") as target:
            params = zstd.get_frame_parameters(head)
            if params.dict_id:
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,
                                   "Dictionary-compressed demos are not supported.")
            if params.window_size > MAX_ZSTD_WINDOW:
                raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                   "The Zstandard frame needs a larger decompression window than allowed.")
            if (params.content_size != zstd.CONTENTSIZE_UNKNOWN
                    and params.content_size > MAX_DEMO_BYTES):
                raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                   "The unpacked demo exceeds 512 MiB.")
            decoder = zstd.ZstdDecompressor().decompressobj()
            digest = hashlib.sha256()
            written = 0
            while chunk := source.read(1024):
                decoded = decoder.decompress(chunk)
                written += len(decoded)
                if written > MAX_DEMO_BYTES:
                    raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                       "The unpacked demo exceeds 512 MiB.")
                if decoded:
                    digest.update(decoded)
                    target.write(decoded)
                if decoder.eof:
                    if decoder.unused_data or source.read(1):
                        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,
                                           "Only a single Zstandard frame without trailing data is supported.")
                    return digest.hexdigest()
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The Zstandard frame is incomplete.")
    except zstd.ZstdError as exc:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The Zstandard frame could not be decoded.") from exc


def _response_limit(mode):
    return MAX_REGULATION_RESPONSE_BYTES if mode == "regulation" else MAX_RESPONSE_BYTES


def _without_player_states(payload):
    """Under pressure discard only optional telemetry, never a replay moment."""
    rounds=payload.get("rounds")
    if not isinstance(rounds,list) or not any(isinstance(r,dict) and "player_states" in r for r in rounds):
        return None
    return {**payload,"rounds":[{k:v for k,v in row.items() if k!="player_states"}
                                if isinstance(row,dict) else row for row in rounds]}


def _without_flash_followup(payload, mode):
    """Make a prior-version equivalent response without mutating the original."""
    rounds = payload.get("rounds")
    if mode != "regulation" or not isinstance(rounds, list):
        return None
    result = []
    removed = False
    for row in rounds:
        packet = row.get("flashFollowupEvidence") if isinstance(row, dict) else None
        if not isinstance(packet, dict) or packet.get("rule") != "bobby.flash.enemy_window.same_victim.firearm_hp.v1":
            result.append(row)
            continue
        owned = packet.get("addedMomentIds")
        if (type(owned) is not list or len(owned) > 320
                or any(not isinstance(mid, str) or not re.fullmatch(r"tick-[0-9]{1,16}", mid) for mid in owned)):
            # Not a packet issued by this worker; never use it to prune moments.
            result.append(row)
            continue
        stripped = {key: value for key, value in row.items() if key != "flashFollowupEvidence"}
        if owned and isinstance(row.get("moments"), list):
            removable = set(owned)
            stripped["moments"] = [m for m in row["moments"]
                                   if (not isinstance(m, dict) or not isinstance(m.get("id"), str)
                                       or m["id"] not in removable)]
        result.append(stripped)
        removed = True
    return {**payload, "rounds": result} if removed else None


def _without_nested_tactics(payload, feature):
    """Restore the exact prior wire shape without touching another evidence lane."""
    rounds = payload.get("rounds")
    if not isinstance(rounds, list):
        return None

    def without(view):
        tactics = view.get("tactics") if isinstance(view, dict) else None
        if not isinstance(tactics, dict) or feature not in tactics:
            return view
        return {**view, "tactics": {k: v for k, v in tactics.items() if k != feature}}

    result, changed = [], False
    for row in rounds:
        clean = without(row)
        views = row.get("teamOptions") if isinstance(row, dict) else None
        if isinstance(views, list):
            trimmed = [without(view) for view in views]
            if any(old is not new for old, new in zip(views, trimmed, strict=True)):
                clean = {**clean, "teamOptions": trimmed}
        result.append(clean)
        changed |= clean is not row
    return {**payload, "rounds": result} if changed else None


def _without_replay_overlays(payload):
    rounds = payload.get("rounds")
    if not isinstance(rounds,list):
        return None
    trimmed, changed = [], False
    for row in rounds:
        moments = row.get("moments") if isinstance(row,dict) else None
        if isinstance(moments,list) and any(isinstance(m,dict) and "replayOverlay" in m for m in moments):
            row = {**row, "moments":[{k:v for k,v in m.items() if k!="replayOverlay"}
                                    if isinstance(m,dict) and "replayOverlay" in m else m for m in moments]}
            changed = True
        trimmed.append(row)
    return {**payload,"rounds":trimmed} if changed else None


def _without_batch3(payload):
    return _without_nested_tactics(payload, "batch3")


def _without_batch2(payload):
    return _without_nested_tactics(payload, "batch2")


def _without_batch1(payload):
    """Drop only new scout-brief signals and their optional standalone pins."""
    from .scout_batch1 import BATCH1_FIELDS

    rounds = payload.get("rounds")
    if not isinstance(rounds, list):
        return None

    def without(view):
        tactics = view.get("tactics") if isinstance(view, dict) else None
        if not isinstance(tactics, dict) or not tactics.keys() & BATCH1_FIELDS:
            return view
        return {**view, "tactics": {k: v for k, v in tactics.items() if k not in BATCH1_FIELDS}}

    result, changed = [], False
    for row in rounds:
        if not isinstance(row, dict):
            result.append(row)
            continue
        clean = without(row)
        if isinstance(views := row.get("teamOptions"), list):
            trimmed = [without(view) for view in views]
            if any(old is not new for old, new in zip(views, trimmed, strict=True)):
                clean = {**clean, "teamOptions": trimmed}
        if "batch1AddedMomentIds" in row:
            clean = {k: v for k, v in clean.items() if k != "batch1AddedMomentIds"}
            owned = row["batch1AddedMomentIds"]
            if (isinstance(owned, list) and len(owned) <= 4
                    and all(isinstance(mid, str) and re.fullmatch(r"tick-[0-9]{1,16}", mid) for mid in owned)
                    and isinstance(clean.get("moments"), list)):
                removed = set(owned)
                clean["moments"] = [m for m in clean["moments"]
                                    if not isinstance(m, dict) or not isinstance(m.get("id"), str)
                                    or m["id"] not in removed]
        result.append(clean)
        changed |= clean is not row
    return {**payload, "rounds": result} if changed else None


def _without_tactical_summary(payload):
    """Restore legacy report size without dropping old evidence or leaving links."""
    rounds = payload.get("rounds")
    if not isinstance(rounds, list):
        return None
    added = {"tactics", "plant", "plantEvidenceCoverage", "tacticalAddedMomentIds"}
    result, stripped = [], False
    for row in rounds:
        if not isinstance(row, dict) or not row.keys() & added:
            result.append(row)
            continue
        clean = {k: v for k, v in row.items() if k not in added}
        views = clean.get("teamOptions")
        if isinstance(views, list):
            clean["teamOptions"] = [{k: v for k, v in view.items() if k != "tactics"}
                                    if isinstance(view, dict) else view for view in views]
        owned = row.get("tacticalAddedMomentIds")
        if (isinstance(owned, list) and len(owned) <= 7
                and all(isinstance(mid, str) and re.fullmatch(r"tick-[0-9]{1,16}", mid) for mid in owned)
                and isinstance(clean.get("moments"), list)):
            removed = set(owned)
            clean["moments"] = [m for m in clean["moments"]
                                if not isinstance(m, dict) or not isinstance(m.get("id"), str) or m["id"] not in removed]
        result.append(clean)
        stripped = True
    return {**payload, "rounds": result} if stripped else None


def _write_worker_response(path, result, mode):
    # Bound the serialized worker data as it is written rather than allocate
    # another whole report string in the parser process.
    encoder = json.JSONEncoder(ensure_ascii=True, allow_nan=False, separators=(",", ":"))

    def write(payload):
        with path.open("wb") as output:
            size = 0
            for piece in encoder.iterencode(payload):
                data = piece.encode("ascii")
                size += len(data)
                if size > _response_limit(mode):
                    raise OverflowError
                output.write(data)

    try:
        # Strip optional evidence in feature order without dropping legacy
        # replay/flash data unless the existing limit still requires it.
        candidate = result
        try:
            write(candidate)
            return
        except OverflowError:
            pass
        for strip in (_without_player_states, _without_replay_overlays, _without_batch3, _without_batch2, _without_batch1, _without_tactical_summary,
                      lambda p: _without_flash_followup(p, mode)):
            smaller = strip(candidate)
            if smaller is None:
                continue
            candidate = smaller
            try:
                write(candidate)
                return
            except OverflowError:
                pass
        raise OverflowError
    except OverflowError:
        path.write_bytes(b'{"error":"The replay evidence exceeds the beta response limit. Try pistol mode."}')
    except (TypeError, ValueError, RecursionError):
        path.write_bytes(b'{"error":"The decoder returned invalid data."}')


def _write_saved_rule_inputs(side, captured):
    """Write a complete private sidecar or fail, never mark a partial record current."""
    created = False
    try:
        with side.open("xb") as f:
            created = True
            nbytes = 0
            for piece in json.JSONEncoder(allow_nan=False,separators=(",",":")).iterencode(captured):
                data = piece.encode("utf-8")
                nbytes += len(data)
                if nbytes > MAX_SAVED_RULE_INPUT_BYTES:
                    raise ValueError("The full native evidence exceeds the local storage limit. No new analysis was saved.")
                f.write(data)
    except (ValueError, OSError, RecursionError, TypeError):
        if created:
            side.unlink(missing_ok=True)
        raise


def _worker(path, result_path, team, overlay_path=None, overlay_sha=None, *, mode="pistols", save_inputs=False):
    """Private command-line entry point; HTTP cannot select disk paths."""
    try:
        from .scout_extract import extract_scout_rounds
        # Preserve default pistol behavior while regulation is wired explicitly.
        options = {"mode": mode} if mode != "pistols" else {}
        from contextlib import nullcontext
        if save_inputs:
            from .scout_saved_rules import capture_rules
        with (capture_rules() if save_inputs else nullcontext(None)) as captured:
            if overlay_path is None:
                rows = extract_scout_rounds(path, team=team, **options)
            else:
                from .scout_callouts import load_overlay
                overlay = load_overlay(overlay_path, expected_map=None)
                if overlay.sha256 != overlay_sha:
                    raise ValueError("The local callout overlay changed. Restart CS2.AI to use the new version.")
                rows = extract_scout_rounds(path, team=team, overlay=overlay, **options)
        if save_inputs:
            # Private worker sidecar is NOT included in the HTTP response or its budget.
            # Never store an oversized or partial rule input as though it were complete.
            side = result_path.with_name("saved-rule-inputs.json")
            _write_saved_rule_inputs(side,captured)
        result = {"rounds": rows}
    except (ValueError, ImportError) as exc:
        message = str(exc).replace(str(path), "selected demo")
        if overlay_path is not None:
            message = message.replace(str(overlay_path), "local callout overlay")
        result = {"error": message[:400]}
    except Exception:
        result = {"error": "The decoder could not read this demo with the beta's supported format."}
    _write_worker_response(result_path, result, mode)
    return 0


def _worker_environment():
    # The worker needs no API credentials or arbitrary parent environment.
    # Preserve OS/Python defaults needed by Windows DLL and temp-file handling.
    env = {key: os.environ[key] for key in (
        "SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR", "LANG", "LC_CTYPE"
    ) if key in os.environ}
    src = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = src
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _identify_worker(demo,result):
    from .scout_identify import identify_teams
    try:
        names=identify_teams(demo)
    except Exception:
        # Decoder details may contain a native path; never send them to Home.
        names=None
    with result.open("x",encoding="utf-8") as target:
        json.dump(names,target,ensure_ascii=True,allow_nan=False,separators=(",",":"))
    return 0


def _run_identify_worker(demo, *, on_start):
    result=demo.with_name("identify-result.json")
    command=[sys.executable,"-m","bobby.scout_server","--identify-worker",str(demo),str(result)]
    with subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL,env=_worker_environment(),cwd=demo.parent) as process:
        on_start()
        try:
            process.wait(timeout=IDENTIFY_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise RequestError(HTTPStatus.GATEWAY_TIMEOUT,
                               "Identifying team names took too long. No analysis was saved.") from None
        if process.returncode or not result.is_file() or result.stat().st_size>4096:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,"Team names could not be read from this recording.")
    try:
        return json.loads(result.read_bytes())
    except (ValueError,OSError,RecursionError):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,"The team-name read did not return usable data.") from None


def _read_saved_rule_inputs(side, report_rounds):
    """Require one v2 native capture, including both combat streams, per returned round."""
    from .scout_native_evidence import COMBAT
    from .scout_saved_rules import EVIDENCE_VERSION
    try:
        if not side.is_file() or side.stat().st_size > MAX_SAVED_RULE_INPUT_BYTES:
            raise ValueError
        captured = json.loads(side.read_bytes())
        if (not isinstance(captured,dict) or type(captured.get("evidenceVersion")) is not int
                or captured["evidenceVersion"] != EVIDENCE_VERSION
                or not isinstance(captured.get("rounds"),dict)
                or not isinstance(report_rounds,list)):
            raise ValueError
        checked = set()
        for report in report_rounds:
            if not isinstance(report,dict) or not isinstance(report.get("id"),str) or report["id"] in checked:
                raise ValueError
            checked.add(report["id"])
            entry = captured["rounds"].get(report["id"])
            native = entry.get("native") if isinstance(entry,dict) else None
            if (not isinstance(native,dict) or type(native.get("schemaVersion")) is not int
                    or native["schemaVersion"] != EVIDENCE_VERSION
                    or not all(isinstance(native.get(k),dict)
                               for k in ("spatial","economy","bomb","combat","utility"))):
                raise ValueError
            combat = native["combat"]
            for name in COMBAT:
                stream = combat.get(name)
                # Absence/malformed native observations stay explicit. Capacity
                # truncation is not the complete capture this upgrade promises.
                if (not isinstance(stream,dict)
                        or stream.get("status") not in ("observed","none_observed","partial","unavailable")
                        or not isinstance(stream.get("rows"),list)):
                    raise ValueError
        return captured
    except (ValueError,OSError,RecursionError):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The saved analysis input is incomplete. No new analysis was saved.") from None


def _run_worker(path, team, *, overlay=None, mode="pistols", save_inputs=False, on_start=None):
    result_path = path.with_name("result.json")
    env=_worker_environment()
    command = [sys.executable, "-m", "bobby.scout_server", "--library-worker" if save_inputs else "--worker",
               str(path), str(result_path), team or "", mode]
    if overlay is not None:
        overlay_path, overlay_sha = overlay
        command.extend([str(overlay_path), overlay_sha])
    try:
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env, cwd=path.parent) as process:
            if on_start is not None:
                on_start()
            try:
                process.wait(timeout=REGULATION_PARSE_SECONDS if mode == "regulation" else PARSE_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
    except subprocess.TimeoutExpired as exc:
        raise RequestError(HTTPStatus.GATEWAY_TIMEOUT, "Demo parsing exceeded the beta time limit.") from exc
    if process.returncode != 0 or not result_path.is_file():
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The native decoder could not complete this demo.")
    if result_path.stat().st_size > _response_limit(mode):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The replay evidence exceeds the beta response limit.")
    result = json.loads(result_path.read_bytes())
    if not isinstance(result, dict):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The decoder returned invalid data.")
    if isinstance(result.get("error"), str) and result["error"]:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, result["error"])
    if save_inputs:
        side = path.with_name("saved-rule-inputs.json")
        rounds = result.get("rounds")
        return rounds,_read_saved_rule_inputs(side,rounds)
    return result.get("rounds")


def _regulation_coverage(ledger, numbers):
    """Validate the extractor's recorded coverage; 13–6 can fully end at R19."""
    if not isinstance(ledger, dict) or numbers != list(range(1, len(numbers) + 1)):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Verified regulation rounds must form one chronological prefix.")
    state, count = ledger.get("state"), ledger.get("verifiedRounds")
    stop = ledger.get("stopReason")
    if (state not in ("complete", "partial", "unverified") or type(count) is not int
            or count != len(numbers) or not isinstance(stop, str) or not stop or len(stop) > 180):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid recorded regulation coverage.")
    complete = state == "complete"
    following = ledger.get("nextRoundNumber")
    if complete:
        if (following is not None or stop not in ("regulation_decided", "regulation_round_cap")
                or count < 13 or (stop == "regulation_round_cap" and count != 24)):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Regulation-end evidence is inconsistent.")
        reason = f"Recorded regulation ended in round {count}."
    else:
        if type(following) is not int or following != count + 1 or count >= 24:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Partial regulation coverage is inconsistent.")
        reason = (f"Only the first {count} regulation rounds could be verified. "
                  f"Round {following} and later are not assumed to have played.")
    return {"state": state, "complete": complete, "reason": reason, "stopReason": stop,
            "returnedRoundNumbers": numbers,
            "unverifiedRoundNumbers": [] if complete else list(range(count + 1, 25))}


_NATIVE_OVERTIME_PROPERTY = "CCSGameRulesProxy.CCSGameRules.m_nOvertimePlaying"
_UNKNOWN_OVERTIME_REASONS = frozenset({
    "tied_regulation_unverified", "contiguous_native_overtime_boundary_unverified",
    "native_overtime_signal_unverified",
})
_OVERTIME_EVIDENCE_KEYS = frozenset({
    "event", "tickClock", "regulationScoreEndTick", "roundStartTick",
    "freezeEndTick", "completedBeforeFreeze", "nativeProperty", "nativeValue",
    "nativeGamePhase",
})


def _not_established(reason="native_overtime_signal_unverified"):
    return {"state": "not_established", "reason": reason, "evidence": None}


def _overtime_observation(flag, tied_score_end):
    if (not isinstance(flag, dict) or set(flag) != {"state", "reason", "evidence"}
            or flag.get("state") != "observed"
            or flag.get("reason") != "native_overtime_freeze_observed"):
        return None
    evidence = flag["evidence"]
    if not isinstance(evidence, dict) or set(evidence) != _OVERTIME_EVIDENCE_KEYS:
        return None
    score, start, freeze = (evidence[key] for key in (
        "regulationScoreEndTick", "roundStartTick", "freezeEndTick"))
    value = evidence["nativeValue"]
    game_phase = evidence["nativeGamePhase"]
    if (evidence["event"] != "round_freeze_end" or evidence["tickClock"] != "demo"
            or evidence["nativeProperty"] != _NATIVE_OVERTIME_PROPERTY
            or type(evidence["completedBeforeFreeze"]) is not int
            or evidence["completedBeforeFreeze"] != 24
            or type(value) is not int or not 0 < value <= 2**31 - 1
            or (game_phase is not None and (type(game_phase) is not int or not 0 <= game_phase <= 2**31 - 1))
            or any(type(tick) is not int for tick in (score, start, freeze))
            or score != tied_score_end or not 0 <= score < start < freeze <= 2**53 - 1):
        return None
    return {"state": "observed", "reason": "native_overtime_freeze_observed",
            "evidence": {key: evidence[key] for key in sorted(_OVERTIME_EVIDENCE_KEYS)}}


def _recording_overtime(rows, ledger, coverage):
    """One optional recording status; never append an overtime round."""
    sources = [row["source"] for row in rows]
    flags = [source.get("overtimeCoverage") for source in sources]
    if not any(flag is not None for flag in flags):
        return None  # prior extractor and legacy pistol payloads have no marker
    if not all(isinstance(flag, dict) for flag in flags):
        return _not_established()
    first = flags[0]
    reason = first.get("reason")
    if (first.get("state") == "not_established" and first.get("evidence") is None
            and isinstance(reason, str) and reason in _UNKNOWN_OVERTIME_REASONS
            and all(flag == first for flag in flags)):
        return _not_established(reason)
    wins = ledger.get("initialSideWins")
    if (len(rows) != 24 or coverage["complete"] is not True
            or coverage["stopReason"] != "regulation_round_cap"
            or not isinstance(wins, dict) or set(wins) != {"CT", "T"}
            or any(type(value) is not int or value != 12 for value in wins.values())):
        return _not_established("tied_regulation_unverified")
    # Independently check both historical side totals and the last native
    # score tick. Mode validation already guaranteed canonical R1..R24.
    tally = {"CT": 0, "T": 0}
    for number, source in enumerate(sources, 1):
        side = source.get("winnerSide")
        if side not in ("CT", "T"):
            return _not_established("tied_regulation_unverified")
        initial = side if number <= 12 else ("CT" if side == "T" else "T")
        tally[initial] += 1
    score = sources[-1].get("scoreEndTick")
    if (tally != wins or type(score) is not int
            or score != sources[-1].get("roundEndTick")):
        return _not_established("tied_regulation_unverified")
    verified = [_overtime_observation(flag, score) for flag in flags]
    if verified[0] is None or not all(flag == verified[0] for flag in verified):
        return _not_established()
    return verified[0]


def _projection_metadata(source, map_key, *, strict):
    """Check one exact map's renderer; a demo header is not a geometry fingerprint."""
    capability = MAP_CAPABILITIES.get(map_key, {})
    expected_id = capability.get("projectionId")
    family = capability.get("projectionPatchFamily")
    projection = source.get("projection")
    patch = source.get("patchVersion")
    if patch is not None and not (
            (type(patch) is str and 1 <= len(patch) <= 32 and all(c.isprintable() for c in patch))
            or (type(patch) is int and 0 <= patch <= 10**12)):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid native demo patch metadata.")
    if projection is not None and (
            not isinstance(projection, str) or expected_id is None or projection != expected_id):
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The replay projection belongs to a different map.")
    config = source.get("projectionConfig")
    profile = source.get("projectionProfile")
    candidate = overview_profile(map_key) if family is not None else None
    alignment = "reviewed" if projection is not None and alignment_reviewed(map_key, patch) else "unverified"
    if "projectionAlignment" in source and source["projectionAlignment"] != alignment:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The replay overstates its recorded alignment review.")
    if projection is not None and family is not None:
        if (candidate is None or candidate.profile_id != projection
                or source.get("projectionMode") != "coordinate_only"
                or source.get("projectionStatus") != "candidate_projected"):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The coordinate-only projection does not match this map.")
        fixed = {"originX": candidate.origin_x, "originY": candidate.origin_y,
                 "scale": float(candidate.world_units_per_pixel),
                 "referencePixels": candidate.reference_pixels}
        if (not isinstance(config, dict)
                or any(type(config.get(key)) not in (int, float) or config[key] != value
                       for key, value in fixed.items())
                or not isinstance(profile, dict) or profile.get("id") != projection
                or profile.get("patchFamily") != candidate.patch_version
                or profile.get("overviewSha256") != candidate.overview_sha256
                or profile.get("candidateOnly") is not True
                or profile.get("mapArchiveVerified") is not False
                or profile.get("geometryVerified") is not False):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid coordinate-only projection provenance.")
        selected_mode, status = "coordinate_only", "candidate_projected"
        reason = "Coordinate-only overview; the recording's exact map archive and geometry are not verified."
    elif projection is None:
        if (config is not None or profile is not None
                or (strict and family is not None and (
                    source.get("projectionMode") != "evidence_only"
                    or source.get("projectionStatus") not in {"patch_not_verified", "unavailable"}))):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Unavailable coordinate projection cannot include a transform.")
        selected_mode = "evidence_only"
        status = "unavailable"
        detail = source.get("projectionUnavailableReason")
        reason = (detail if isinstance(detail, str) and 0 < len(detail) <= 350 and detail.isprintable()
                  else "No coordinate projection was verified. Review native evidence where recorded.")
    else:
        selected_mode, status = "schematic", "schematic_projected"
        reason = "Schematic positions only; game geometry is not verified."
    return {"id": projection, "available": projection is not None,
            "mode": selected_mode, "status": status, "patchVersion": patch,
            "patchFamily": family, "patchMatchesFamily": bool(candidate_profile(map_key, patch)) if family else None,
            "alignment": alignment, "geometryVerified": False, "reason": reason}


def _recording_payload(result, digest, name, team, *, strict_map=False, mode="pistols"):
    """Wrap one recording, never batch files or conflate separate captures."""
    regulation = mode == "regulation"
    legacy = isinstance(result, dict) and not regulation
    rounds = [result] if legacy else result
    limit = 24 if regulation else 2
    if not isinstance(rounds, list) or not 1 <= len(rounds) <= limit:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,
                           "No supported regulation rounds were returned." if regulation
                           else "No supported pistol rounds were returned.")
    indexed, bounds = {}, {}
    round_ids = set()
    map_name = map_key = ledger = projection = None
    for row in rounds:
        if not isinstance(row, dict) or not isinstance(row.get("moments"), list):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "No supported replay snapshots were returned.")
        source = row.get("source") or {}
        if not isinstance(source, dict):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid replay provenance.")
        number = row.get("round")
        half = source.get("regulationHalf", 1 if legacy else None)
        if (type(number) is not int or not 1 <= number <= 24 or number in indexed
                or type(half) is not int or half != (1 if number <= 12 else 2)
                or (not regulation and number not in (1, 13))):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid or duplicate regulation round evidence.")
        if regulation:
            start = source.get("roundStartTick")
            freeze = source.get("freezeEndTick")
            end = source.get("roundEndTick")
            phase = "regulation_pistol" if number in (1, 13) else "regulation_buy"
            candidate = source.get("roundLedgerCoverage")
            if (source.get("reportMode") != "regulation" or source.get("roundPhase") != phase
                    or type(source.get("roundNumber")) is not int or source["roundNumber"] != number
                    or source.get("tickClock") != "demo"
                    or any(type(tick) is not int for tick in (start, freeze, end))
                    or not 0 <= start <= freeze < end or not isinstance(candidate, dict)):
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid regulation phase or native round clock.")
            if ledger is not None and ledger != candidate:
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Rounds disagree on recording coverage.")
            ledger = candidate
            bounds[number] = (start, end)
        round_id = row.get("id")
        if not legacy and (not isinstance(round_id, str) or not round_id.strip() or round_id in round_ids):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Invalid or duplicate replay round identifier.")
        if not legacy:
            round_ids.add(round_id)
        row_map = row.get("map")
        row_key = source.get("mapName")
        if not isinstance(row_map, str) or not row_map.strip():
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The recording map could not be verified.")
        if row_key is not None and (not isinstance(row_key, str) or SUPPORTED_MAPS.get(row_key) != row_map):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The extracted map name disagrees with its native identity.")
        if row_key is None:
            if strict_map or regulation:
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The recording has no verified native map identity.")
            # Compatibility with injected fixture analyzers, not native parsing.
            row_key = next((key for key, label in SUPPORTED_MAPS.items() if label == row_map), None)
        if map_name is not None and (row_map, row_key) != (map_name, map_key):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Rounds disagree on the map of this recording.")
        map_name, map_key = row_map, row_key
        transform = _projection_metadata(source, row_key, strict=strict_map)
        if projection is not None and projection != transform:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Rounds disagree on the recording patch or projection.")
        projection = transform
        if source.get("demoSha256", digest) != digest:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Replay evidence uses a different recording digest.")
        indexed[number] = row
    if 1 not in indexed:
        raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The first regulation round was not verified.")
    numbers = sorted(indexed)
    coverage = None
    if regulation:
        coverage = _regulation_coverage(ledger, numbers)
        if any(bounds[left][1] >= bounds[right][0] for left, right in zip(numbers, numbers[1:])):
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "Verified regulation windows overlap or run out of order.")
    first = indexed[1]
    source = first.get("source") or {}
    reason = coverage["reason"] if coverage is not None else source.get("phaseCoverage")
    if not isinstance(reason, str) or not reason.strip():
        reason = "No verified second-half regulation pistol was returned from this recording."
    halves = sorted({1 if number <= 12 else 2 for number in numbers})
    recording = {"sha256": digest, "sourceName": name, "map": map_name, "mapKey": map_key,
                 "patchVersion": projection["patchVersion"], "projection": projection,
                 "availableHalves": halves,
                 "missingHalves": [] if 2 in halves else [{"half": 2, "reason": reason}]}
    replay_rows = [indexed[number] for number in numbers]
    if coverage is not None:
        recording["roundCoverage"] = coverage
        overtime = _recording_overtime(replay_rows, ledger, coverage)
        if overtime is not None:
            recording["coverage"] = {"overtimeCoverage": overtime}
    # One vetted recording-level status prevents a per-round consumer from
    # mistaking an inconsistent or inherited native flag for verified OT.
    replay_rows = [
        {**row, "source": {key: value for key, value in row["source"].items()
                           if key != "overtimeCoverage"}}
        if isinstance(row.get("source"), dict) and "overtimeCoverage" in row["source"] else row
        for row in replay_rows
    ]
    return {"team": first.get("team") or team or "Recorded CT team",
            "mode": mode, "map": map_name, "mapKey": map_key,
            "rounds": replay_rows,
            "demoSha256": digest, "sourceName": name, "recording": recording}


def _select_overlay(path):
    if path is None:
        return None
    try:
        selected = path.resolve(strict=True)
        if not selected.is_file():
            raise ValueError("The optional callout overlay must be a local JSON file.")
        from .scout_callouts import load_overlay
        overlay = load_overlay(selected, expected_map=None)
        if overlay.map_name not in SUPPORTED_MAPS:
            raise ValueError("The optional callout overlay is for an unsupported map.")
    except OSError as exc:
        raise ValueError("The optional local callout overlay could not be opened.") from exc
    # Pin the validated contents without copying the user file. A new parser
    # worker rereads that same local file and rejects it if its hash changes.
    return selected, overlay.sha256


class ScoutRequestHandler(BaseHTTPRequestHandler):
    # Close every request. No cross-request body confusion or keep-alive.
    protocol_version = "HTTP/1.0"
    server_version = "BobbyScout"
    sys_version = ""

    def setup(self):
        self.request.settimeout(30)
        super().setup()

    def log_message(self, fmt, *args):
        # The server intentionally keeps no application request/file log.
        pass

    def _valid_host(self):
        return self.headers.get_all("Host") == [self.server.authority]

    def _valid_origin(self):
        return self._valid_host() and self.headers.get_all("Origin") == ["http://" + self.server.authority]

    def _finish(self, status, body, content_type, *, download=None):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="'+download+'"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        # The viewer decodes a hash-checked same-origin raster via a local Blob.
        image_policy = "img-src 'self' blob:; " if content_type.startswith("text/html") else ""
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; script-src 'self'; " + image_policy +
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _tools_json(self, payload, *, audit, download=None):
        # Exact exports must never be silently trimmed by the replay serializer.
        # Iterate rather than constructing an unlimited transient second copy.
        limit = MAX_AUDIT_RESPONSE_BYTES if audit else MAX_REGULATION_RESPONSE_BYTES + 65536
        encoded = bytearray()
        try:
            for segment in json.JSONEncoder(ensure_ascii=False,allow_nan=False,
                                            **({"indent":2} if download else {"separators":(",",":")})).iterencode(payload):
                wire = segment.encode("utf-8")
                if len(encoded)+len(wire)>limit:
                    raise ValueError
                encoded.extend(wire)
            if download:
                if len(encoded)>=limit:
                    raise ValueError
                encoded.extend(b"\n")
        except (TypeError,ValueError,UnicodeError):
            self._json(HTTPStatus.UNPROCESSABLE_ENTITY,
                       {"error":"This exact saved export is too large or unreadable. Nothing was changed."})
            return
        try:
            self._finish(HTTPStatus.OK, encoded, "application/json; charset=utf-8",download=download)
        except (BrokenPipeError,ConnectionResetError):
            # Closing Tools cancels an in-flight request; no operation to retry.
            pass

    def _json(self, status, payload):
        def encode(value):
            return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")

        mode = payload.get("mode")
        encoded = encode(payload)
        if len(encoded) > _response_limit(mode):
            smaller = _without_player_states(payload)
            if smaller is not None:
                payload, encoded = smaller, encode(smaller)
        if len(encoded) > _response_limit(mode):
            older = _without_replay_overlays(payload)
            if older is not None:
                payload, encoded = older, encode(older)
        if len(encoded) > _response_limit(mode):
            prior_batch = _without_batch3(payload)
            if prior_batch is not None:
                payload, encoded = prior_batch, encode(prior_batch)
        if len(encoded) > _response_limit(mode):
            prior_batch = _without_batch2(payload)
            if prior_batch is not None:
                payload, encoded = prior_batch, encode(prior_batch)
        if len(encoded) > _response_limit(mode):
            prior_batch = _without_batch1(payload)
            if prior_batch is not None:
                payload, encoded = prior_batch, encode(prior_batch)
        if len(encoded) > _response_limit(mode):
            core = _without_tactical_summary(payload)
            if core is not None:
                payload, encoded = core, encode(core)
            if len(encoded) > _response_limit(mode):
                prior = _without_flash_followup(payload, mode)
                if prior is not None:
                    encoded = encode(prior)
                if len(encoded) > _response_limit(mode):
                    status = HTTPStatus.UNPROCESSABLE_ENTITY
                    encoded = b'{"error":"The replay evidence exceeds the beta response limit. Try pistol mode."}'
        self._finish(status, encoded, "application/json; charset=utf-8")

    def do_GET(self):
        if not self._valid_host():
            self._json(HTTPStatus.FORBIDDEN, {"error": "Use the exact loopback address shown by CS2.AI."})
            return
        path = self.path.partition("?")[0]
        if path == "/api/health":
            self._json(HTTPStatus.OK, {"ok": True, "api": "bobby-scout",
                                      "maxDemoBytes": MAX_DEMO_BYTES,
                                      "maxCompressedBytes": MAX_COMPRESSED_BYTES,
                                      "supportsSecondPistol": True,
                                      "scoutModes": list(SCOUT_MODES),
                                      "supportedMaps": [
                                          {"key": key, "label": label,
                                           **{prop: MAP_CAPABILITIES[key][prop] for prop in (
                                               "events", "projectionId", "projectionMode", "projectionPatchFamily")}}
                                          for key, label in SUPPORTED_MAPS.items()],
                                      "calloutOverlayConfigured": self.server.overlay is not None,
                                      "rememberedLibraryAvailable": self.server.library is not None,
                                      "localDemoLibraryAvailable": self.server.local is not None,
                                      "studioAvailable": self.server.local is not None,
                                      "datasetOverlaysAvailable": self.server.local is not None,
                                      "playerTelemetryRefreshAvailable": self.server.local is not None,
                                      "studioNativeSaveAvailable": self.server.local is not None and _native_studio_save_available(),
                                      "toolsReviewAvailable": self.server.local is not None,
                                      "desktopPackage": {
                                          "edition": DESKTOP_PACKAGE_EDITION,
                                          "radarAssets": self.server.radar_asset_state,
                                      }})
        elif path == "/api/datasets/sets":
            try:
                store=self._dataset_store(read_only=True)
                self._dataset_no_body()
                self._json(HTTPStatus.OK, {"sets": store.list_sets()})
            except RequestError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (ValueError, OSError, sqlite3.Error):
                self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": "Could not read the local datasets."})
        elif path == "/api/datasets/inspect-set":
            try:
                self._dataset_inspect_set()
            except RequestError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (ValueError,OSError,sqlite3.Error):
                self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": "Could not inspect the local dataset set."})
        elif path == "/api/datasets/export":
            try:
                self._dataset_export()
            except RequestError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (ValueError, OSError, sqlite3.Error):
                self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": "Could not export training data."})
        elif path in self.server.assets:
            body, content_type = self.server.assets[path]
            self._finish(HTTPStatus.OK, body, content_type)
        elif path == "/favicon.ico":
            self._finish(HTTPStatus.NO_CONTENT, b"", "image/x-icon")
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Unknown local page or API route."})

    do_HEAD = do_GET

    def _encoded_header(self, key, required=False):
        values = self.headers.get_all(key)
        if not values:
            if required:
                raise RequestError(HTTPStatus.BAD_REQUEST, "Choose a demo file in the local app.")
            return None
        if len(values) != 1 or len(values[0]) > 2048:
            raise RequestError(HTTPStatus.BAD_REQUEST, "Invalid file or team header.")
        try:
            decoded = unquote_to_bytes(values[0]).decode("utf-8")
        except UnicodeError as exc:
            raise RequestError(HTTPStatus.BAD_REQUEST, "Invalid file or team text encoding.") from exc
        if len(decoded) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in decoded):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Invalid file or team text.")
        return decoded

    @staticmethod
    def _demo_kind(name, size):
        if not isinstance(name, str) or not name or "/" in name or "\\" in name:
            raise RequestError(HTTPStatus.BAD_REQUEST, "Provide a filename, not a local path.")
        compressed = name.lower().endswith(".dem.zst")
        if not compressed and not name.lower().endswith(".dem"):
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Choose a CS2 .dem or .dem.zst file.")
        if not size:
            raise RequestError(HTTPStatus.BAD_REQUEST, "The selected file is empty.")
        if size > (MAX_COMPRESSED_BYTES if compressed else MAX_DEMO_BYTES):
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                               "The file exceeds the beta limit (512 MiB .dem, 256 MiB .dem.zst).")
        return compressed

    def _analyze_staged_demo(self, source, name, *, team=None, digest=None, mode="pistols"):
        compressed = self._demo_kind(name, source.stat().st_size)
        demo = source.with_name("selected.dem")
        if compressed:
            digest = _expand_zst(source, demo)
        elif source != demo:
            source.replace(demo)
        with demo.open("rb") as stream:
            if stream.read(8) != DEMO_MAGIC:
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The file is not a CS2 PBDEMS2 recording.")
            if digest is None:
                hasher = hashlib.sha256(DEMO_MAGIC)
                while block := stream.read(COPY_CHUNK):
                    hasher.update(block)
                digest = hasher.hexdigest()
        # Legacy injected analyzers still take two arguments for pistol mode.
        if self.server.local is not None and not self.server.strict_map:
            self.server.local.note_parser_start()
        result = (self.server.analyzer(demo, team, mode=mode) if mode != "pistols"
                  else self.server.analyzer(demo, team))
        return _recording_payload(result, digest, name, team, strict_map=self.server.strict_map, mode=mode)

    def _scout(self):
        if not self._valid_origin():
            raise RequestError(HTTPStatus.FORBIDDEN, "Open the local CS2.AI address directly to scout a file.")
        # Do not accept form submissions, compressed HTTP bodies, chunked
        # transfers, or ambiguous encodings. .zst is an explicit file input.
        if (self.headers.get_all("Content-Type") != ["application/octet-stream"]
                or self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding")):
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Send one demo as a raw binary file.")
        modes = self.headers.get_all("X-Bobby-Scout-Mode") or []
        if len(modes) > 1 or (modes and modes[0] not in SCOUT_MODES):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Choose a scout mode: pistols or regulation.")
        mode = modes[0] if modes else "pistols"
        name = self._encoded_header("X-Bobby-Demo-Name", required=True)
        team = (self._encoded_header("X-Bobby-Team") or "").strip() or None
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
            raise RequestError(HTTPStatus.LENGTH_REQUIRED, "A single known upload size is required.")
        size = int(lengths[0])
        compressed = self._demo_kind(name, size)
        with TemporaryDirectory(prefix="bobby-scout-") as directory:
            filename = "selected.dem.zst" if compressed else "selected.dem"
            source = Path(directory, filename)
            digest = _copy_body(self.rfile, source, size)
            return self._analyze_staged_demo(source, name, team=team, digest=digest, mode=mode)

    def _library_request(self, action):
        connection = self.server.library
        if connection is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Remembered folders require the local CS2.AI launcher.")
        service, token, picker = connection[:3]
        values = self.headers.get_all("X-Bobby-Library-Token") or []
        if (not self._valid_origin() or len(values) != 1
                or not re.fullmatch(r"[a-f0-9]{64}", values[0])
                or not hmac.compare_digest(values[0], token)):
            raise RequestError(HTTPStatus.FORBIDDEN, "Open CS2.AI from the local launcher to use your folder.")
        if self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding"):
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Unexpected folder request encoding.")
        lengths = self.headers.get_all("Content-Length") or []
        if self.server.local is not None:
            return self._local_request(action,lengths,service,picker)
        if action not in {"inventory","pick","disconnect","scout"}:
            raise RequestError(HTTPStatus.NOT_FOUND,"Native local storage is not enabled.")
        if action != "scout" and lengths not in ([], ["0"]):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Folder control requests do not accept paths or request data.")
        try:
            if action == "inventory":
                return service.inventory()
            if action == "pick":
                path = _pick_library_folder(picker)
                if path is None:
                    return {**service.inventory(), "cancelled": True}
                return service.configure(path)
            if action == "disconnect":
                return service.forget()
        except RequestError:
            raise
        except (OSError, ValueError):
            raise RequestError(HTTPStatus.CONFLICT, "Could not access or update the remembered folder.") from None

        entry_id, mode = self._read_library_selection(lengths)
        with TemporaryDirectory(prefix="bobby-scout-") as directory:
            source = Path(directory, "library-source")
            try:
                entry = service.snapshot(entry_id, source)
            except (OSError, ValueError, KeyError):
                raise RequestError(HTTPStatus.CONFLICT,
                                   "This recording is no longer available. Refresh the folder list.") from None
            if not isinstance(entry, dict):
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY, "The selected file has no recording metadata.")
            return self._analyze_staged_demo(source, entry.get("name"), mode=mode)

    def _read_folder_view_change(self, action, lengths):
        if lengths in ([],["0"]):
            return {}
        if (self.headers.get_all("Content-Type")!=["application/json"] or len(lengths)!=1
                or not re.fullmatch(r"[0-9]{1,3}",lengths[0]) or not 1<=int(lengths[0])<=512):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Use a short folder view option, not a path.")
        def unique(pairs):
            out=dict(pairs)
            if len(out)!=len(pairs):
                raise ValueError
            return out
        raw=self.rfile.read(int(lengths[0]))
        try:
            data=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
            if len(raw)!=int(lengths[0]) or type(data) is not dict:
                raise ValueError
            if action=="inventory" and set(data)=={"includeSubfolders"} and type(data["includeSubfolders"]) is bool:
                return data
            if set(data)=={"rootId"} and type(data["rootId"]) is str and (
                    action=="inventory" and data["rootId"]=="all" or re.fullmatch(r"[a-f0-9]{32}",data["rootId"])):
                return data
            raise ValueError
        except (ValueError,TypeError,RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Select a saved folder by ID, not a path.") from None

    def _local_request(self,action,lengths,service,picker):
        local=self.server.local
        modes=self.headers.get_all("X-Bobby-Scout-Mode") or []
        if modes and (len(modes)!=1 or modes[0] not in SCOUT_MODES):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Choose a valid scout mode.")
        mode=modes[0] if modes else "pistols"
        if action==_STUDIO_REFRESH:
            data=self._small_json(lengths)
            if (set(data)!={"demo_hash","coverage_key","round_number"} or
                    not isinstance(data["demo_hash"],str) or not re.fullmatch(r"[a-f0-9]{64}",data["demo_hash"]) or
                    data["coverage_key"] not in tuple(local.scope(m) for m in SCOUT_MODES) or
                    type(data["round_number"]) is not int or not 1<=data["round_number"]<=24):
                raise RequestError(HTTPStatus.BAD_REQUEST,"Select a verified saved replay before refreshing.")
            return local.studio_refresh_player_states(data)
        if action in TOOLS_ROUTES:
            return self._tools_request(action,lengths,local)
        if action in STUDIO_ROUTES:
            return self._studio_request(action,lengths,local,picker)
        if action in ("inventory","disconnect"):
            change=self._read_folder_view_change(action,lengths)
            if action=="inventory":
                return local.inventory(mode,change=change)
            return local.remove_folder(change.get("rootId"),mode)
        if action in ("pick","storage","optimize"):
            if lengths not in ([],["0"]):
                raise RequestError(HTTPStatus.BAD_REQUEST,"This action takes no request body.")
            if action=="pick":
                path=_pick_library_folder(picker)
                if path is None:
                    return {**local.inventory(mode),"cancelled":True}
                return local.add_folder(path,mode)
            return local.maintenance(action,{})
        if (self.headers.get_all("Content-Type")!=["application/json"] or len(lengths)!=1 or
                not re.fullmatch(r"[0-9]{1,4}",lengths[0]) or not 1<=int(lengths[0])<=4096):
            raise RequestError(HTTPStatus.BAD_REQUEST,"A short JSON action is required.")
        def unique(pairs):
            keys=dict(pairs)
            if len(keys)!=len(pairs):
                raise ValueError
            return keys
        body=self.rfile.read(int(lengths[0]))
        try:
            if len(body)!=int(lengths[0]):
                raise ValueError
            args=json.loads(body.decode("utf-8"),object_pairs_hook=unique)
            keys=set(args)
            allowed={"start":({"id"},{"id","mode"},{"id","refreshTelemetry"},{"id","mode","refreshTelemetry"}),
                     "open":({"id"},{"id","mode"}),"scout":({"id"},{"id","mode"}),
                     "state":({"id","mode","roundNumber","tick","selection"},{"id","mode","roundNumber","tick"}),
                     "job":({"jobId"},),"cleanup-preview":({"kind"},{"kind","days"},{"kind","sha256"}),
                     "cleanup":({"token"},),"identify-teams":({"id"},)}
            if type(args) is not dict or keys not in allowed[action] or (
                    "refreshTelemetry" in args and type(args["refreshTelemetry"]) is not bool):
                raise ValueError
            for tag in ("id","jobId","token","sha256"):
                if tag in args and (not isinstance(args[tag],str) or not re.fullmatch(
                        r"[a-f0-9]{64}" if tag=="sha256" else r"[a-f0-9]{32}",args[tag])):
                    raise ValueError
            if "id" in args:
                mode=args.get("mode",mode)
                if mode not in SCOUT_MODES:
                    raise ValueError
                args["mode"]=mode
            if "kind" in args:
                kind=args["kind"]
                if (kind in ("missing","reset") and keys!={"kind"} or kind=="old" and keys!={"kind","days"}
                   or kind=="individual" and keys!={"kind","sha256"} or kind not in ("old","missing","individual","reset")):
                    raise ValueError
        except (ValueError,TypeError,KeyError,IndexError,RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Invalid local library action or recording ID.") from None
        if action=="identify-teams":
            return local.identify(args["id"])
        if action=="start":
            return local.start(args["id"],mode,refresh_telemetry=args.get("refreshTelemetry",False))
        if action=="job":
            return local.job(args["jobId"])
        if action=="open":
            return local.open(args["id"],mode)
        if action=="state":
            return local.remember(args)
        if action=="scout":
            # Legacy sync endpoint for pre-5.1 clients. Native 5.1 uses start/job/open.
            return local.scout_sync(args["id"],mode)
        return local.maintenance(action,args)

    def _studio_request(self, action, lengths, local, picker):
        if action in ("studio-catalog","studio-codebook","studio-sprint") and lengths in ([],["0"]):
            if action=="studio-catalog":
                return local.studio.catalog()
            if action=="studio-codebook":
                return local.studio.codebook()
            return local.studio.sprint({})
        limit=STUDIO_MAX_BODY if action=="studio-save" else 4096
        if (self.headers.get_all("Content-Type")!=["application/json"] or len(lengths)!=1
                or not re.fullmatch(r"[0-9]{1,6}",lengths[0]) or not 1<=int(lengths[0])<=limit):
            raise RequestError(HTTPStatus.BAD_REQUEST,"A bounded Tactical Studio JSON request is required.")
        def unique(pairs):
            out=dict(pairs)
            if len(out)!=len(pairs):
                raise ValueError
            return out
        def reject(_):
            raise ValueError
        raw=self.rfile.read(int(lengths[0]))
        try:
            if len(raw)!=int(lengths[0]):
                raise ValueError
            args=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=reject)
            validate_studio_request(action,args)
        except (ValueError,TypeError,UnicodeError,RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Invalid Tactical Studio action or replay identity.") from None
        if action=="studio-catalog":
            return local.studio.catalog()
        if action=="studio-codebook":
            return local.studio.codebook()
        if action=="studio-sprint":
            return local.studio.sprint(args)
        if action=="studio-open":
            return local.studio_open(args)
        if action=="studio-list":
            return local.studio.listing(args)
        if action=="studio-save":
            return local.studio.save(args)
        if action=="studio-verdict-save":
            return local.studio.save_verdict(args)
        if action=="studio-delete":
            return local.studio.delete(args)
        if args.get("save_to_folder"):
            if not _native_studio_save_available():
                raise RequestError(HTTPStatus.BAD_REQUEST,"Save to folder requires the Windows desktop app.")
            from .scout_export_file import TrainingPackSaveError, save_training_pack
            payload=local.studio.export(args)
            try:
                return save_training_pack(lambda:_pick_library_folder(picker),payload)
            except TrainingPackSaveError as exc:
                raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None
        return local.studio.export(args)

    def _tools_request(self, action, lengths, local):
        if action=="diagnostics":
            if lengths not in ([],["0"]):
                raise RequestError(HTTPStatus.BAD_REQUEST,"This action takes no request body.")
            return local.diagnostics()
        if (self.headers.get_all("Content-Type")!=["application/json"] or len(lengths)!=1
                or not re.fullmatch(r"[0-9]{1,4}",lengths[0]) or not 1<=int(lengths[0])<=4096):
            raise RequestError(HTTPStatus.BAD_REQUEST,"A short JSON action is required.")
        def unique(pairs):
            result=dict(pairs)
            if len(result)!=len(pairs):
                raise ValueError
            return result
        def reject(_):
            raise ValueError
        raw=self.rfile.read(int(lengths[0]))
        identity={"demo_sha256","coverage_key"}
        anchor=identity | {"round_number","rule_key","target_tick"}
        try:
            if len(raw)!=int(lengths[0]):
                raise ValueError
            args=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=reject)
            if type(args) is not dict:
                raise ValueError
            keys=set(args)
            if action=="review-queue":
                if args.get("action")=="open":
                    if keys!=anchor | {"action"}:
                        raise ValueError
                else:
                    if (keys-{"filter","offset","limit","map_name","hide_unaudited"} or
                            args.get("filter","unsure") not in ("unsure","lurk","reviewed") or
                            type(args.get("offset",0)) is not int or not 0<=args.get("offset",0)<=40000 or
                            type(args.get("limit",50)) is not int or not 1<=args.get("limit",50)<=100):
                        raise ValueError
                    from .scout_review import review_map_filters
                    review_map_filters(args)
            elif action=="review-save":
                required=anchor | {"verdict"}
                note=args.get("note","")
                if (keys not in (required,required | {"note"}) or
                        args.get("verdict") not in ("correct","false_positive","missed_call","ignore") or
                        not isinstance(note,str) or len(note)>500 or any(
                            (ord(c)<32 and c not in "\n\t") or 0xd800<=ord(c)<=0xdfff or ord(c)==127 for c in note)):
                    raise ValueError
            else:
                if args.get("mode")=="verdicts":
                    if keys!={"mode"}:
                        raise ValueError
                elif args.get("mode")=="demo_payload":
                    if (keys not in (identity | {"mode"}, identity | {"mode","metadata_only"}) or
                            type(args.get("metadata_only",False)) is not bool):
                        raise ValueError
                else:
                    raise ValueError
            for key,pattern in (("demo_sha256",r"[a-f0-9]{64}"),("coverage_key",r"[A-Za-z0-9_.:-]{1,128}"),
                                ("rule_key",r"[A-Za-z0-9_.:-]{1,100}")):
                if key in args and (not isinstance(args[key],str) or not re.fullmatch(pattern,args[key])):
                    raise ValueError
            if "round_number" in args and (type(args["round_number"]) is not int or
                                           not 1<=args["round_number"]<=24):
                raise ValueError
            if "target_tick" in args and (type(args["target_tick"]) is not int or
                                         not 0<=args["target_tick"]<2**53):
                raise ValueError
        except (ValueError,TypeError,RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Invalid Tools action or saved replay identity.") from None
        if action=="review-queue":
            return local.review_open(args) if args.get("action")=="open" else local.review_queue(args)
        if action=="review-save":
            return local.review_save(args)
        return local.export_audit(args)

    def _read_library_selection(self, lengths):
        if (self.headers.get_all("Content-Type") != ["application/json"]
                or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,4}", lengths[0])
                or not 0 < int(lengths[0]) <= 1024):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Select one recording ID from the local folder list.")
        length = int(lengths[0])
        body = self.rfile.read(length)
        try:
            if len(body) != length or not body.lstrip().startswith(b"{"):
                raise ValueError
            pairs = json.loads(body.decode("utf-8"), object_pairs_hook=lambda members: members)
            arguments = dict(pairs)
            if len(arguments) != len(pairs) or set(arguments) not in ({"id"}, {"id", "mode"}):
                raise ValueError
            entry_id = arguments["id"]
            mode = arguments.get("mode", "pistols")
            if not isinstance(entry_id, str) or not re.fullmatch(r"[a-f0-9]{32}", entry_id):
                raise ValueError
        except (UnicodeError, ValueError, TypeError, IndexError, RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Select one recording ID; local paths are not accepted.") from None
        if mode not in SCOUT_MODES:
            raise RequestError(HTTPStatus.BAD_REQUEST, "Choose a scout mode: pistols or regulation.")
        return entry_id, mode

    def _small_json(self,lengths):
        if (self.headers.get_all("Content-Type")!=["application/json"] or len(lengths)!=1 or
                not re.fullmatch(r"[1-9][0-9]{0,3}",lengths[0]) or int(lengths[0])>MAX_DATASET_ACTION_BYTES):
            raise RequestError(HTTPStatus.BAD_REQUEST,"A short JSON action is required.")
        def unique(pairs):
            result=dict(pairs)
            if len(result)!=len(pairs):
                raise ValueError
            return result
        def reject(_):
            raise ValueError
        raw=self.rfile.read(int(lengths[0]))
        try:
            if len(raw)!=int(lengths[0]):
                raise ValueError
            args=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=reject)
            if type(args) is not dict:
                raise ValueError
            return args
        except (ValueError,TypeError,RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Invalid JSON action.") from None

    def _dataset_round(self):
        from .dataset_store import DatasetError
        store=self._dataset_store()
        args=self._small_json(self.headers.get_all("Content-Length") or [])
        keys={"demo_sha256","round_number","set_id"}
        if ((not keys<=args.keys() or args.keys()-keys-{"human_set_id","replay_mode"}) or
                not isinstance(args["demo_sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",args["demo_sha256"]) or
                type(args["round_number"]) is not int or not 1<=args["round_number"]<=24 or
                any(not isinstance(args[k],str) or not re.fullmatch(_DATASET_SET_ID,args[k])
                    for k in ("set_id","human_set_id") if k in args) or ("replay_mode" in args and args["replay_mode"] not in SCOUT_MODES)):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Choose an exact saved round and dataset set.")
        try:
            return store.round_overlay(args["demo_sha256"],args["round_number"],args["set_id"],args.get("human_set_id"),replay_mode=args.get("replay_mode"))
        except DatasetError as exc:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None

    def _dataset_review(self):
        from .dataset_store import DatasetError
        # Review is a distinct, explicit local Studio action. The import route
        # never calls this method, regardless of the set or source origin.
        store=self._dataset_store()
        args=self._small_json(self.headers.get_all("Content-Length") or [])
        required={"set_id","demo_sha256","round_number","replay_mode","confirm","review_revision"}
        confidence=args.get("confidence")
        if (not required<=args.keys() or args.keys()-required-{"confidence"} or
                args["confirm"]!="VERIFY_ROUND" or
                not isinstance(args["review_revision"],str) or not re.fullmatch(r"[a-f0-9]{64}",args["review_revision"]) or
                not isinstance(args["set_id"],str) or not re.fullmatch(_DATASET_SET_ID,args["set_id"]) or
                not isinstance(args["demo_sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",args["demo_sha256"]) or
                type(args["round_number"]) is not int or not 1<=args["round_number"]<=24 or
                not isinstance(args["replay_mode"],str) or args["replay_mode"] not in SCOUT_MODES or
                ("confidence" in args and
                 (type(confidence) not in (int,float) or not 0<=confidence<=1))):
            raise RequestError(HTTPStatus.BAD_REQUEST,"Explicit confirmation and an exact saved round are required.")
        try:
            return store.record_human_review(args["set_id"],args["demo_sha256"],args["round_number"],
                                             args["replay_mode"],confidence=confidence,
                                             review_revision=args["review_revision"])
        except DatasetError as exc:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None

    def _dataset_store(self, *, read_only=False):
        if self.server.local is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Datasets require the CS2.AI desktop launcher.")
        values=self.headers.get_all("X-Bobby-Library-Token") or []
        origins=self.headers.get_all("Origin") or []
        origin_ok=self._valid_host() if read_only and not origins else self._valid_origin()
        if (not origin_ok or len(values)!=1 or not re.fullmatch(r"[a-f0-9]{64}",values[0]) or
                not hmac.compare_digest(values[0],self.server.library[1])):
            raise RequestError(HTTPStatus.FORBIDDEN, "Open CS2.AI from the local launcher to use datasets.")
        if self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding"):
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Unexpected dataset request encoding.")
        from .dataset_store import DatasetStore
        path=self.server.library[3].path
        return DatasetStore(path.with_name("datasets.sqlite3"),library_path=path)

    def _dataset_inspect_set(self):
        from .dataset_store import DatasetError
        store=self._dataset_store(read_only=True)
        self._dataset_no_body()
        try:
            query=parse_qs(self.path.partition("?")[2],strict_parsing=True,
                           keep_blank_values=True,max_num_fields=1)
            if set(query)!={"set_id"} or len(query["set_id"])!=1 or not re.fullmatch(_DATASET_SET_ID,query["set_id"][0]):
                raise ValueError
        except ValueError:
            raise RequestError(HTTPStatus.BAD_REQUEST,"Choose a single valid dataset set.") from None
        try:
            self._tools_json(store.inspect_set(query["set_id"][0]),audit=True)
        except DatasetError as exc:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None

    def _dataset_export(self):
        from .dataset_store import DatasetError, SPLITS
        store=self._dataset_store(read_only=True)
        self._dataset_no_body()
        try:
            query=parse_qs(self.path.partition("?")[2],strict_parsing=True,
                           keep_blank_values=True,max_num_fields=4)
            if query.keys()-{"set_id","split","profile","source_origin"} or any(len(v)!=1 for v in query.values()):
                raise ValueError
            set_id=query.get("set_id",[None])[0] or None
            split=query.get("split",[None])[0] or None
            profile=query.get("profile",["prompt"])[0]
            source_origin=query.get("source_origin",[""])[0].strip() or None
            if (set_id is not None and not re.fullmatch(_DATASET_SET_ID,set_id) or
                    profile not in ("prompt","archive","production") or
                    source_origin is not None and (len(source_origin)>128 or any(ord(c)<32 or ord(c)==127 for c in source_origin)) or
                    split not in (None,*SPLITS) or
                    profile in ("prompt","production") and split=="quarantine"):
                raise ValueError
        except ValueError:
            raise RequestError(HTTPStatus.BAD_REQUEST,
                               "Choose a valid dataset set, split, and export profile.") from None
        try:
            pack=store.export_pack(None,set_id=set_id,split=split,profile=profile,source_origin=source_origin)
        except DatasetError as exc:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None
        name={"archive":"CS2AI-training-archive.json","production":"CS2AI-production-training-pack.json",
              "prompt":"CS2AI-clean-training-pack.json"}[profile]
        self._tools_json(pack,audit=True,download=name)

    def _dataset_maintenance(self, action):
        from .dataset_store import DatasetError
        store=self._dataset_store()
        args=self._small_json(self.headers.get_all("Content-Length") or [])
        try:
            if action=="reset":
                if args!={"confirm":"RESET_TRAINING_DATA","backup":True} or args["backup"] is not True:
                    raise RequestError(HTTPStatus.BAD_REQUEST,"Explicit confirmation and backup are required.")
                return store.reset_training_data()
            set_id=args.get("set_id")
            if (set(args) not in ({"confirm"},{"confirm","set_id"}) or args.get("confirm")!="CLEAR_QUARANTINE"
                    or ("set_id" in args and (not isinstance(set_id,str) or not re.fullmatch(_DATASET_SET_ID,set_id)))):
                raise RequestError(HTTPStatus.BAD_REQUEST,"Explicit quarantine clearance confirmation is required.")
            return store.clear_quarantine(set_id,conflict_reason="duplicate_set_round")
        except DatasetError as exc:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None

    def _dataset_no_body(self):
        if (self.headers.get_all("Content-Length") or []) not in ([],["0"]):
            raise RequestError(HTTPStatus.BAD_REQUEST, "This dataset action does not accept a body.")

    def _dataset_import(self):
        from .dataset_store import CONFLICT_MODES, DatasetError
        store=self._dataset_store()
        media=self.headers.get_all("Content-Type")
        archive=media==["application/zip"]
        lengths=self.headers.get_all("Content-Length") or []
        if ((not archive and media!=["application/json"]) or len(lengths)!=1 or
                not re.fullmatch(r"[1-9][0-9]{0,8}",lengths[0])):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Provide a JSON or ZIP dataset import.")
        length=int(lengths[0])
        if length>MAX_DATASET_IMPORT_BYTES:
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The import exceeds the 32 MiB desktop limit.")
        def unique(pairs):
            data=dict(pairs)
            if len(data)!=len(pairs):
                raise ValueError
            return data
        def reject_constant(_):
            raise ValueError
        def decode(text):
            return json.loads(text,object_pairs_hook=unique,parse_constant=reject_constant)
        try:
            metadata=self.headers.get_all("X-Bobby-Dataset-Options") or []
            if archive and (len(metadata)!=1 or len(metadata[0])>2048) or not archive and metadata:
                raise ValueError
            raw=self.rfile.read(length)
            if len(raw)!=length:
                raise ValueError
            args=decode(metadata[0] if archive else raw.decode("utf-8"))
            required={"set_id","origin","dry_run"} | (set() if archive else {"payload"})
            if (type(args) is not dict or not required<=args.keys() or args.keys()-required-{"model_or_version","conflict_mode"} or
                    (not archive and type(args["payload"]) not in (dict,list)) or type(args["dry_run"]) is not bool or
                    not isinstance(args["set_id"],str) or not re.fullmatch(_DATASET_SET_ID,args["set_id"]) or
                    args["origin"] not in ("human","agent","corrected") or
                    (args.get("model_or_version") is not None and not isinstance(args["model_or_version"],str))):
                raise ValueError
            conflict=args.get("conflict_mode","quarantine_dupes")
            if not isinstance(conflict,str) or conflict not in CONFLICT_MODES:
                raise ValueError
        except (ValueError,TypeError,RecursionError):
            raise RequestError(HTTPStatus.BAD_REQUEST, "Invalid dataset import options or JSON payload.") from None
        try:
            return store.import_json(raw if archive else args["payload"],args["set_id"],args["origin"],
                                     model_or_version=args.get("model_or_version"),dry_run=args["dry_run"],conflict_mode=conflict)
        except DatasetError as exc:
            raise RequestError(HTTPStatus.UNPROCESSABLE_ENTITY,str(exc)) from None

    def do_DELETE(self):
        from .dataset_store import DatasetError
        try:
            match=re.fullmatch(r"/api/datasets/sets/("+_DATASET_SET_ID+r")",self.path)
            if not match:
                raise RequestError(HTTPStatus.NOT_FOUND, "Unknown local API route.")
            store=self._dataset_store()
            self._dataset_no_body()
            if not store.delete_set(match[1]):
                raise RequestError(HTTPStatus.NOT_FOUND, "Dataset set not found.")
            self._json(HTTPStatus.OK, {"deleted": True, "set_id": match[1]})
        except RequestError as exc:
            self._json(exc.status, {"error": str(exc)})
        except DatasetError as exc:
            self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
        except (ValueError,OSError,sqlite3.Error):
            self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": "Could not delete the local dataset set."})

    def do_POST(self):
        try:
            if self.path == "/api/scout":
                response = self._scout()
            elif self.path == "/api/datasets/round":
                response = self._dataset_round()
            elif self.path == "/api/datasets/review":
                response = self._dataset_review()
            elif self.path in ("/api/datasets/reset","/api/datasets/clear-quarantine"):
                response=self._dataset_maintenance(self.path.rsplit("/",1)[1])
            elif self.path == "/api/datasets/import":
                response = self._dataset_import()
            elif self.path.startswith("/api/library/") and self.path[13:] in LIBRARY_ROUTES:
                response = self._library_request(self.path[13:])
            else:
                raise RequestError(HTTPStatus.NOT_FOUND, "Unknown local API route.")
        except RequestError as exc:
            self._json(exc.status, {"error": str(exc)})
        except TimeoutError:
            self._json(HTTPStatus.REQUEST_TIMEOUT, {"error": "The local demo transfer timed out."})
        except (ValueError, OSError, sqlite3.Error) as exc:
            from .scout_library import LibraryError
            from .scout_storage import LibraryError as StorageError
            msg = str(exc) if isinstance(exc,(LibraryError,StorageError)) else "CS2.AI could not complete the local operation."
            self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": msg})
        else:
            if self.path in ("/api/scout","/api/library/scout","/api/library/open"):
                response=_with_zone_timing_status(label_replay_recording(number_replay_players(response)))
            elif (self.path in ("/api/library/review-queue","/api/library/job","/api/library/start")
                  and isinstance(response.get("report"),dict)):
                response={**response,"report":_with_zone_timing_status(label_replay_recording(number_replay_players(response["report"])))}
            if self.path.startswith("/api/library/") and self.path[13:] in TOOLS_ROUTES | STUDIO_ROUTES:
                self._tools_json(response,audit=self.path.endswith("/export-audit"))
            else:
                self._json(HTTPStatus.OK, response)


def _with_zone_timing_status(report):
    # Display-only capability flag. Do not add fields to stored library evidence.
    from .scout_zones import has_zone_timings
    flag=has_zone_timings(report.get("mapKey"))
    if not isinstance(report.get("rounds"),list):
        return report
    return {**report,"has_zone_timings":flag,
            "rounds":[{**r,"has_zone_timings":flag} for r in report["rounds"]]}


class ScoutServer(HTTPServer):
    allow_reuse_address = False

    def __init__(self, port, web_dir, analyzer, overlay, library=None):
        # Cache only the known web app files; never follow client paths.
        self.assets = {}
        for route, (file, media_type) in ASSETS.items():
            self.assets[route] = ((web_dir / file).read_bytes(), media_type)
        assets_root = web_dir.resolve()
        for route, (file, size, sha, mime) in BRAND_ASSETS.items():
            try:
                path = (web_dir / file).resolve(strict=True)
                if not path.is_relative_to(assets_root) or not path.is_file():
                    continue
                with path.open("rb") as asset:
                    content = asset.read(size + 1)
            except (OSError, RuntimeError):
                continue
            if len(content) == size and hashlib.sha256(content).hexdigest() == sha:
                self.assets[route] = (content, mime)
        if "/assets/brand/favicon.ico" in self.assets:
            self.assets["/favicon.ico"] = self.assets["/assets/brand/favicon.ico"]
        self.radar_asset_state = {}
        for route, (file, size, sha) in RADAR_ASSETS.items():
            key = RADAR_DIAGNOSTIC_KEYS[route]
            self.radar_asset_state[key] = "invalid"
            try:
                path = (web_dir / file).resolve(strict=True)
                if not path.is_relative_to(assets_root) or not path.is_file():
                    continue
                with path.open("rb") as asset:
                    content = asset.read(size + 1)
            except FileNotFoundError:
                self.radar_asset_state[key] = "missing"
                continue
            except (OSError, RuntimeError):
                continue
            if len(content) == size and hashlib.sha256(content).hexdigest() == sha:
                self.assets[route] = (content, "image/png")
                self.radar_asset_state[key] = "ready"
        self.overlay = overlay
        self.library = library
        self.strict_map = analyzer is None
        self.analyzer = analyzer or self._analyze
        self.local=None
        if library is not None and len(library)==4:
            from .scout_local import LocalLibrary
            self.local=LocalLibrary(library[0],library[3],library[2],self)
        super().__init__(("127.0.0.1", port), ScoutRequestHandler)
        self.authority = f"127.0.0.1:{self.server_port}"

    def server_close(self):
        if self.local is not None:
            self.local.close()
        super().server_close()

    def _analyze(self, demo, team, *, mode="pistols"):
        return _run_worker(demo, team, overlay=self.overlay, mode=mode,
                           on_start=self.local.note_parser_start if self.local is not None else None)


def _launcher_library():
    """Only the native launcher enables this; the browser cannot specify paths."""
    token = os.environ.get("BOBBY_LIBRARY_TOKEN") or ""
    config = os.environ.get("BOBBY_LIBRARY_CONFIG")
    picker = os.environ.get("BOBBY_PICKER_EXE")
    if not config or not picker or not re.fullmatch(r"[a-f0-9]{64}", token):
        return None
    config, picker = Path(config), Path(picker)
    if not (config.is_absolute() and picker.is_absolute() and picker.is_file()):
        return None
    try:
        from .scout_library import ScoutLibrary
    except ModuleNotFoundError as exc:
        if exc.name != "bobby.scout_library":
            raise
        return None  # staged release may omit the optional remembered-library service
    service = ScoutLibrary(config, cap_bytes=MAX_DEMO_BYTES, compressed_cap_bytes=MAX_COMPRESSED_BYTES)
    from .scout_storage import ScoutStorage
    db = os.environ.get("BOBBY_LIBRARY_DB")
    if not db:
        return service, token, picker
    dbpath=Path(db)
    if not dbpath.is_absolute() or dbpath.name!="library.sqlite3":
        raise ValueError("CS2.AI requires a per-user local library database.")
    return service, token, picker, ScoutStorage(dbpath)


def _native_studio_save_available():
    return sys.platform=="win32"


def _pick_library_folder(picker):
    # Run the same local launcher helper, never a shell or browser input.
    env = {key: os.environ[key] for key in (
        "SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "BOBBY_LIBRARY_OWNER_PID"
    ) if key in os.environ}
    try:
        process = subprocess.run([str(picker), "--bobby-choose-folder"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=PICKER_SECONDS,
                                 cwd=picker.parent, env=env, check=False)
        if process.returncode or len(process.stdout) > 32768:
            raise ValueError
        result = json.loads(process.stdout.decode("utf-8"))
        if not isinstance(result, dict):
            raise ValueError
        if result == {"status": "cancelled"}:
            return None
        path = result.get("path")
        if set(result) != {"status", "path"} or result["status"] != "selected" or not isinstance(path, str):
            raise ValueError
        selected = Path(path)
        if not selected.is_absolute():
            raise ValueError
        return selected
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise RequestError(HTTPStatus.CONFLICT, "The native folder chooser did not complete.") from None


def create_server(port=0, web_dir=None, analyzer=None, *, callouts=None, library=None):
    if web_dir is None:
        repo_web = Path(__file__).resolve().parents[2] / "web"
        web_dir = repo_web if (repo_web / "index.html").is_file() else Path.cwd() / "web"
    overlay = _select_overlay(Path(callouts)) if callouts is not None else None
    return ScoutServer(port, Path(web_dir), analyzer, overlay, library)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1]==["--identify-worker"] and len(args)==3:
        return _identify_worker(Path(args[1]),Path(args[2]))
    if args[:1] == ["--worker"] and len(args) in (3, 4, 6):
        return _worker(Path(args[1]), Path(args[2]), (args[3] or None) if len(args) >= 4 else None,
                       Path(args[4]) if len(args) == 6 else None,
                       args[5] if len(args) == 6 else None)

    if args[:1] in (["--worker"],["--library-worker"]) and len(args) in (5, 7) and args[4] in SCOUT_MODES:
        return _worker(Path(args[1]), Path(args[2]), args[3] or None,
                       Path(args[5]) if len(args) == 7 else None,
                       args[6] if len(args) == 7 else None, mode=args[4], save_inputs=args[0]=="--library-worker")

    cli = argparse.ArgumentParser(description="Serve CS2.AI privately on 127.0.0.1.")
    cli.add_argument("--port", type=int, choices=range(65536), metavar="PORT", default=8765)
    cli.add_argument("--web-dir", type=Path, help="Local folder containing the CS2.AI web app")
    cli.add_argument("--callouts", type=Path, help="Optional local callout overlay JSON; not served or uploaded")
    opts = cli.parse_args(args)
    try:
        with create_server(opts.port, opts.web_dir, callouts=opts.callouts, library=_launcher_library()) as server:
            # Private line consumed by existing Windows launchers, not product copy.
            print(f"Bobby Scout · http://{server.authority}/", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError) as exc:
        print(f"CS2.AI could not start: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
