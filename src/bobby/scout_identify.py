"""Read team names from one uniquely verified opening freeze, without scouting."""
import unicodedata

_EVENTS = ("begin_new_match", "round_start", "round_freeze_end")
_FIELDS = ("is_warmup_period", "total_rounds_played")


def _tick(row):
    value = row.get("tick")
    return value if type(value) is int and value >= 0 else None


def _opening(events):
    markers = [_tick(r) for r in events.get("begin_new_match", ())
               if r.get("is_warmup_period") is False and r.get("total_rounds_played") == 0]
    if not markers or None in markers or len(set(markers)) != 1:
        return None
    boundary = markers[0]
    def candidates(kind):
        return [_tick(r) for r in events.get(kind, ()) if r.get("is_warmup_period") is False
                and r.get("total_rounds_played") == 0 and _tick(r) is not None]
    starts = candidates("round_start")
    freezes = [tick for tick in candidates("round_freeze_end") if tick >= boundary]
    if len(freezes) != 1 or len([tick for tick in starts if boundary - 2 <= tick < freezes[0]]) != 1:
        return None
    return freezes[0]


def _name(raw):
    if not isinstance(raw, str) or any(unicodedata.category(c).startswith("C") for c in raw):
        return None
    name = raw.strip()
    simple = "".join(c for c in name.casefold() if c.isalnum())
    if (len(name) > 120 or not simple or simple in {"ct", "t", "terrorist", "terrorists", "counterterrorist",
            "counterterrorists", "team", "team1", "team2", "teamct", "teamt", "unknown", "unknownteam",
            "none", "na", "default", "unassigned", "spectator", "bot"}):
        return None
    return name


def _matchup(rows, at):
    players, teams = set(), {3: [], 2: []}
    for row in rows:
        side = row.get("team_num")
        if _tick(row) != at or side not in teams:
            continue
        player = str(row.get("steamid"))
        name = _name(row.get("team_clan_name"))
        if not player.isascii() or not player.isdecimal() or len(player) > 20 or not 0 < int(player) < 2**64:
            return None
        if player in players or name is None:
            return None
        players.add(player)
        teams[side].append(name)
    if any(len(names) != 5 or len(set(names)) != 1 for names in teams.values()):
        return None
    ct, t = teams[3][0], teams[2][0]
    if ct.casefold() == t.casefold():
        return None
    return {"teamMatchup": [ct, t], "atTick": at, "source": "verified_opening_freeze"}


def identify_teams(path):
    """Use only native clan names at an exact, unambiguous opening-freeze tick."""
    from demoparser2 import DemoParser
    try:
        parser = DemoParser(str(path))
        events = {name: frame.to_dict("records") for name, frame in
                  parser.parse_events(list(_EVENTS), other=list(_FIELDS))}
        at = _opening(events)
        if at is None:
            return None
        return _matchup(parser.parse_ticks(["team_num", "team_clan_name"], ticks=[at]).to_dict("records"), at)
    except BaseException as error:
        if isinstance(error, Exception) or type(error).__name__ == "PanicException":
            return None
        raise
