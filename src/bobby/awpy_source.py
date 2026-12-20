"""Local, optional Awpy 3.7.0 importer for a single uncompressed CS2 demo.

Dataset contract: https://awpy.readthedocs.io/en/latest/datasets.html
Use Awpy's reconstructed round boundaries and freeze-end player snapshots.
When freeze start is unavailable, start the evidence window at freeze end;
do not invent an earlier tick. This is not a way to backfill appearances
for mid-round substitutes or to classify routes from a bomb event.
"""

from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

from .adapters import _hash, _plant, _round


_SIDE = {"terrorist": "T", "counter-terrorist": "CT"}


def _actors_by_tick(demo, freezes):
    appearances = defaultdict(list)
    rows = demo.snapshots(ticks=freezes).select("tick", "steamid", "side")
    for tick, steamid, side in rows.iter_rows():
        if side in _SIDE:
            if type(steamid) is not int or not 0 < steamid < 2**64:
                raise ValueError(f"Awpy: unidentified player at tick {tick}; use a reviewed export")
            appearances[tick].append({"player_id": str(steamid), "side": _SIDE[side]})
    return appearances


def _read(path, demo):
    rows = demo.rounds.select("round_num", "start_tick", "freeze_end_tick", "end_tick")
    windows = []
    numbers = set()
    for number, start, freeze, end in rows.sort("round_num").iter_rows():
        if start is None:
            start = freeze  # First retained live tick if not preceded by observed freeze.
        if (any(type(v) is not int for v in (number, start, freeze, end))
                or number < 1 or not 0 <= start <= freeze <= end
                or number in numbers or (windows and start <= windows[-1][3])):
            raise ValueError(f"Awpy: missing or ambiguous bounds for round {number}")
        numbers.add(number)
        windows.append((number, start, freeze, end))
    if not windows:
        raise ValueError("Awpy: no complete rounds found")

    freezes = [window[2] for window in windows]
    appearances = _actors_by_tick(demo, freezes)
    rounds = [
        _round(number, start, end, sorted(appearances[freeze], key=lambda a: a["player_id"]))
        for number, start, freeze, end in windows
    ]

    # Retain completed plants only. A warmup or unfinished final round
    # can have events but no corresponding match round.
    bombs = demo.bomb.select("tick", "steamid", "event", "bombsite")
    for tick, steamid, event, site in bombs.iter_rows():
        if event != "finish_plant":
            continue
        if type(tick) is not int or tick < 0:
            raise ValueError("Awpy: completed plant without a valid tick")
        index = bisect_right(freezes, tick) - 1
        if index >= 0 and tick <= rounds[index]["end_tick"]:
            if type(steamid) is not int or not 0 < steamid < 2**64:
                raise ValueError(f"Awpy: unidentified planter at tick {tick}; use a reviewed export")
            _plant(rounds[index], str(steamid), site, tick)

    map_name = demo.header["map_name"]
    if not isinstance(map_name, str) or not map_name.strip():
        raise ValueError("Awpy: demo header does not identify a map")
    return {"demo": {"id": _hash(path), "map_name": map_name}, "rounds": rounds}


def read_awpy_demo(path):
    """Project Awpy's observations to Bobby's canonical input; do not write a DB."""
    path = Path(path)
    with path.open("rb") as source:
        if source.read(8) != b"PBDEMS2\x00":
            raise ValueError("Expected an uncompressed CS2 PBDEMS2 demo")
    try:
        from awpy import Demo
    except ImportError as exc:
        raise ValueError("Awpy input requires Python 3.11+ and awpy==3.7.0; "
                         "install the bobby-scout[awpy] extra") from exc
    try:
        return _read(path, Demo(str(path)))
    except (OSError, ValueError):
        raise
    except BaseException as exc:
        if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
            raise
        raise ValueError(f"Could not parse raw CS2 demo with Awpy: {exc}") from exc
