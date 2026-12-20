"""PRIVATE shadow Scout bridge: positive-only trades with exact paired moments."""

from dataclasses import dataclass

from .scout_extract import SUPPORTED_MAPS, _moment_id, _parse_failed
from .trade_detector import RULE, analyze_round_trades


MAX_POSITION_TICKS = 17_000  # Existing Scout regulation limit, never widened.
MAX_TRADE_ROWS_PER_ROUND = 10   # A verified regulation 5v5 has only ten players.
_FIELDS = ("is_warmup_period", "total_rounds_played")
_SIDES = {2: "T", 3: "CT"}


@dataclass(frozen=True)
class CapturedDeaths:
    digest: str
    rows: list


def capture_deaths(parser, digest):
    """Read exactly once from the same native decoder as the round ledger."""
    try:
        frames = [frame for name, frame in parser.parse_events(
            ["player_death"], player=["team_num", "is_alive"], other=list(_FIELDS)
        ) if name == "player_death"]
        if len(frames) != 1:
            return None
        rows = frames[0].to_dict("records")
        if type(rows) is not list or len(rows) > 10_000:
            return None
    except BaseException as exc:
        if not _parse_failed(exc):
            raise
        return None
    return CapturedDeaths(digest, rows)


def round_for_trade(window, roster, digest, map_name):
    number = window["roundNumber"]
    return {
        "id": f"{digest}:r{number}", "round": number, "map": SUPPORTED_MAPS[map_name],
        "roster": roster, "source": {
            **window, "demoSha256": digest, "mapName": map_name, "tickClock": "demo",
        },
    }


def plan_trade_round(round_report, captured):
    """Keep only rule-positive native pairs. Never use the detector's aggregate."""
    if captured is None or captured.digest != round_report["source"]["demoSha256"]:
        return ()
    try:
        detection = analyze_round_trades(round_report, captured.rows)
    except ValueError:
        return ()  # Optional analysis does not change the eligible round prefix.
    positive = tuple(row for row in detection["results"] if row["status"] == "trade_observed")
    return positive if len(positive) <= MAX_TRADE_ROWS_PER_ROUND else ()


def reserve_pair_ticks(all_base_ticks, pairs_by_round, limit=MAX_POSITION_TICKS):
    """Admit both ticks of every pair or none, preserving original base cap behavior."""
    # Do not use requiredReplayTicks, which also includes ambiguous/unpaired initials.
    optional = {row[key]["tick"] for pairs in pairs_by_round for row in pairs
                for key in ("initialDeath", "responseDeath")}
    if len(all_base_ticks | optional) > limit:
        return None
    return optional


def append_pair_pins(pins, pairs):
    """Do not replace an established label shared by another incident."""
    for row in pairs:
        pins.setdefault(row["initialDeath"]["tick"], "Trade evidence")
        pins.setdefault(row["responseDeath"]["tick"], "Trade evidence")


def bind_trade_pins(round_report, captured, pairs, indexed):
    """Bind valid pairs only to uniquely keyed exact moments from this recording.

    An emitted pair requires actual exact position rows, not just a planned
    empty moment. Those rows support an exact cursor, not that an actor's
    after-tick position is visible or that any player's line of sight is known.
    """
    if not pairs or captured is None:
        return None
    source = round_report["source"]
    if captured.digest != source["demoSha256"]:
        return None
    moments = round_report["moments"]
    id_index = {}
    tick_index = {}
    for moment in moments:
        id_index.setdefault(moment["id"], []).append(moment)
        tick_index.setdefault(moment["tick"], []).append(moment)

    def link(event):
        tick, actor = event["tick"], event["attackerId"]
        key = _moment_id(tick)
        matches = id_index.get(key, ())
        if len(matches) != 1 or len(tick_index.get(tick, ())) != 1 or matches[0]["tick"] != tick:
            return None
        raw = indexed.get(tick, {}).get(actor)
        if (type(raw) is not dict or type(raw.get("tick")) is not int or raw["tick"] != tick
                or str(raw.get("steamid")) != actor
                or _SIDES.get(raw.get("team_num")) != event["attackerSide"]):
            return None
        return {"momentId": key, "tick": tick, "receipt": event}

    items = []
    missed = False
    for pair in pairs:
        initial, response = (link(pair[key]) for key in ("initialDeath", "responseDeath"))
        if initial is None or response is None:
            missed = True
            continue  # No half-link or nearest snapshot.
        items.append({
            "id": f"{initial['receipt']['id']}->{response['receipt']['id']}",
            "initial": initial, "response": response, "elapsedTicks": pair["elapsedTicks"],
        })
    if not items:
        return None  # Absence means unavailable, not that there was no trade.
    return {
        "rule": RULE, "nativeRoundId": round_report["id"], "roundNumber": round_report["round"],
        "demoSha256": captured.digest, "mapKey": source["mapName"], "tickClock": "demo",
        "freezeEndTick": source["freezeEndTick"], "scoreEndTick": source["scoreEndTick"],
        "tickRate": source["tickRate"], "evidence": items,
        "scope": "observed_pairs_only", "linksLimited": missed,
    }


def prune_unbound_trade_pins(round_report, base_ticks, packet):
    """Do not leave an unpaired trade-only label in the replay timeline."""
    linked = {row[key]["tick"] for row in packet["evidence"]
              for key in ("initial", "response")} if packet is not None else set()
    round_report["moments"] = [moment for moment in round_report["moments"]
                               if moment["tick"] in base_ticks or moment["tick"] in linked]
