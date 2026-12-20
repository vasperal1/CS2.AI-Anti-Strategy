"""Read-only review projections of one saved evidence/findings pair (no decoder or file access)."""
from collections import Counter, defaultdict
from math import isfinite

from .scout_saved_rules import join_report

# Tactical map audit policy, not file/import support. Cache and Anubis are
# valid recordings even though their tactical zone tables are unaudited.
_REVIEW_MAPS = (
    ("de_mirage", "Mirage", True),
    ("de_ancient", "Ancient", True),
    ("de_dust2", "Dust II", True),
    ("de_anubis", "Anubis", False),
    ("de_cache", "Cache", False),
)
_REVIEW_MAP_KEYS = frozenset(key for key, _, _ in _REVIEW_MAPS)
_REVIEW_AUDITED = frozenset(key for key, _, audited in _REVIEW_MAPS if audited)


def review_map_options():
    """Available display filters. Auditing never suppresses underlying data."""
    return [{"map_name": key, "label": label, "audited": audited}
            for key, label, audited in _REVIEW_MAPS]


def review_map_filters(args):
    """Validate optional listing-only filters; omission keeps the old scope."""
    map_name = args.get("map_name")
    hide = args.get("hide_unaudited", False)
    if ("map_name" in args and (type(map_name) is not str or map_name not in _REVIEW_MAP_KEYS)
            or type(hide) is not bool):
        raise ValueError("Invalid review map filters.")
    return map_name, hide


def review_map_matches(key, map_name=None, hide_unaudited=False):
    """Exact known map, or all; an absent/unsupported map is not audited."""
    return (map_name is None or key == map_name) and (
        not hide_unaudited or isinstance(key, str) and key in _REVIEW_AUDITED)



def _obj(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return value if isinstance(value, (tuple, list)) else ()


def _tick(value):
    return value if type(value) is int and value >= 0 else None


def _text(value):
    return value.strip() if isinstance(value, str) and "\0" not in value else ""


def _pins(row):
    """A tick is only seekable if its *unique* exact id belongs to this saved round."""
    source = _obj(row.get("source"))
    lo, hi = _tick(source.get("roundStartTick")), _tick(source.get("roundEndTick"))
    counts = Counter()
    for raw in _rows(row.get("moments")):
        m = _obj(raw)
        tick = _tick(m.get("tick"))
        if tick is not None and (lo is None or lo <= tick) and (hi is None or tick <= hi):
            counts[tick] += 1 if m.get("id") == f"tick-{tick}" else 2
    return {t: f"tick-{t}" for t, n in counts.items() if n == 1}


def _tied_tick(row, key):
    """Only a simultaneous recorded event group has a common review tick."""
    evs = _rows(_obj(row.get("contacts")).get(key))
    ticks = {_tick(_obj(e).get("tick")) for e in evs}
    if len(evs) > 1 and len(ticks) == 1 and all(_obj(e).get("tickClock") == "demo" for e in evs):
        return ticks.pop()
    return None


def _views(row):
    """A copy at the top is the selected side, not a third side."""
    views = [v for v in _rows(row.get("teamOptions")) if isinstance(v, dict)]
    for side in ("CT", "T"):
        found = [v for v in views if v.get("side") == side and isinstance(v.get("tactics"), dict)]
        if len(found) == 1:
            yield side, found[0]
        elif not found and row.get("side") == side and isinstance(row.get("tactics"), dict):
            yield side, row


def _round_items(meta, row):
    pins = _pins(row)
    opening = next((t for t, m in pins.items() if m == row.get("openingMoment")), None)
    for side, view in _views(row):
        tac = view["tactics"]
        if tac.get("side", side) != side:
            continue

        def make(key, label, reason, tick, flags, *, moment=None, context=False, players=()):
            t = _tick(tick)
            context = t is None and context and opening is not None
            if context:
                t = opening
                reason += " Saved round opening is a review point, not the event time."
            pin = pins.get(t)
            if moment is not None and moment != pin:
                pin = None
            # Native labels fit the storage contract (at most two opposing-lane
            # candidates, <=120 code points per display name). For non-native
            # oversized labels do not silently save a truncated or wrong identity.
            label_fits = len(label) <= 512
            if not label_fits:
                reason += " This saved label is too long to record a verdict without truncating it."
                pin = None
            return dict(meta, round_number=row["round"], rule_key=key+":"+side, side=side,
                        team=_text(view.get("team")) or None, target_tick=t, moment_id=pin,
                        can_jump=pin is not None, reviewable=pin is not None,
                        anchor_kind=("review_point" if context else "event") if pin else None,
                        flags=list(flags), flagged_players=list(players), bobby_label=label,
                        reason=reason, existing_verdict=None, note="")

        conf = _text(tac.get("confidence"))
        if conf and conf != "observed":
            yield make("primary_tactic", _text(tac.get("primaryLabel")) or "No primary tactic",
                       f"Primary tactic confidence: {conf}.", tac.get("anchorTick"), ["unsure"],
                       moment=tac.get("anchorMoment"), context=True)

        duels = _obj(tac.get("openingDuel"))
        for stream, events, display in (("contact","firstDamage","Opening contact"),
                                        ("kill","firstKill","Opening kill")):
            quality = duels.get(stream+"Coverage")
            if quality not in ("unknown","tied"):
                continue
            # Unknown contact isn't evidence that some particular kill/person was first.
            t = _tied_tick(row, events) if quality == "tied" else None
            yield make("opening_"+stream, f"{display}: {quality}",
                       ("Multiple recorded candidates share the opening tick." if quality == "tied"
                        else "The opening event could not be attributed."), t, ["unsure"], context=True)

        if side != "T":
            continue
        quality = tac.get("lurkCoverage")
        uncertain = quality in ("partial", "unknown")
        called = _obj(tac.get("lurk"))
        groups = defaultdict(dict)
        for p in [called, *_rows(tac.get("lurkCandidates"))]:
            p = _obj(p)
            if not p:
                continue
            pid, name = _text(p.get("playerId")), _text(p.get("player"))
            if not name or name == "Unidentified player":
                name = f"Player {pid}" if pid else "Unidentified player"
            t = _tick(p.get("tick")) if p.get("tick") is not None else _tick(tac.get("commitTick"))
            groups[t].setdefault(pid or name, (name, p))
        for t, candidates in groups.items():
            people = sorted(candidates.values(), key=lambda pair: (pair[0].casefold(), _text(pair[1].get("playerId"))))
            names = [name for name, _ in people]
            distances = all(p.get("distanceVerified") is True for _, p in people)
            partial = quality != "observed" or not distances or len(names) != 1 or not called
            title = ("Lurk candidate" if len(names) == 1 else "Lurk candidates") if partial else "Lurk"
            reason = f"Saved T-side lurk call; coverage: {_text(quality) or 'not supplied'}. "
            reason += "Distance verified." if distances else "Distance not verified for all candidates."
            # Multiple candidates may share the same exact pin; never choose just one of them.
            specified = [p.get("moment") for _, p in people if p.get("moment") is not None]
            pin = next((m for m in specified if m != pins.get(t)), specified[0] if specified else None)
            yield make("lurk", title+": "+", ".join(names), reason, t,
                       ["unsure","lurk"] if partial else ["lurk"], moment=pin, players=names)
        # An observed absence of a commit does not have a lurk-at-commit to audit.
        if not groups and uncertain and tac.get("tempoBucket") != "uncommitted":
            yield make("lurk_coverage", f"Lurk coverage: {quality}",
                       "T-side isolation at commit could not be established.",
                       tac.get("commitTick"), ["unsure"], moment=tac.get("commitMoment"), context=True)


def iter_items(*, demo_sha256, map_name, filename, coverage_key, evidence, findings):
    """Project stored rule outputs only. Caller must supply matching versioned payloads."""
    report = join_report(evidence, findings)
    rec = _obj(report.get("recording"))
    if any(value is not None and value != demo_sha256
           for value in (report.get("demoSha256"), rec.get("sha256"))):
        raise ValueError("Saved review payload does not match the selected recording.")
    meta = dict(demo_sha256=demo_sha256, map_name=map_name or rec.get("mapKey") or report.get("mapKey"),
                filename=filename or rec.get("sourceName") or report.get("sourceName"), coverage_key=coverage_key)
    numbers = set()
    for row in _rows(report.get("rounds")):
        row = _obj(row)
        n = row.get("round")
        if type(n) is not int or not 1 <= n <= 24:
            continue
        if n in numbers or _obj(row.get("source")).get("demoSha256", demo_sha256) != demo_sha256:
            raise ValueError("Saved review round identity is inconsistent.")
        numbers.add(n)
        yield from _round_items(meta,row)
    coverage = _obj(rec.get("roundCoverage"))
    if coverage.get("complete") is not False or coverage.get("state") not in ("partial","unverified"):
        return
    missing = {n for n in _rows(coverage.get("unverifiedRoundNumbers"))
               if type(n) is int and 1 <= n <= 24 and n not in numbers}
    for n in sorted(missing):
        yield dict(meta, round_number=n, rule_key="round_coverage:recording", target_tick=None,
                   bobby_label="Not recorded", reason="Recording coverage gap; this round is not verified as played.",
                   side=None, team=None, moment_id=None, anchor_kind=None, reviewable=False,
                   can_jump=False, flags=["unsure"], flagged_players=[], existing_verdict=None, note="")


def review_key(item):
    return tuple(item[k] for k in ("demo_sha256","round_number","rule_key","target_tick"))


def merge_items(items, labels=()):
    """Collapse overlapping coverage. Keep annotations bound to their original key and wording."""
    by_key = {}
    def score(item):
        return (bool(item["can_jump"]), str(item.get("coverage_key") or "").partition(":")[0] == "regulation")
    for item in items:
        key = review_key(item)
        if key not in by_key or score(item) > score(by_key[key]):
            by_key[key] = dict(item)
    for label in labels:
        key = review_key(label)
        if key in by_key:
            item = by_key[key]
        else:
            suffix = label["rule_key"].rpartition(":")[2]
            item = by_key[key] = dict(demo_sha256=key[0], round_number=key[1], rule_key=key[2],
                        target_tick=key[3], bobby_label=label["bobby_label"], flagged_players=[],
                        filename=label.get("filename"), map_name=label.get("map_name"), coverage_key=None,
                        side=suffix if suffix in ("T","CT") else None, team=None, moment_id=None,
                        anchor_kind=None, can_jump=False, reviewable=False, flags=[],
                        reason="Historical verdict. The original finding or exact saved replay is unavailable.")
        item.update(existing_verdict=label["verdict"], note=label.get("note") or "",
                    reviewed_label=label["bobby_label"], updated_at=label.get("updated_at"),
                    flags=list(dict.fromkeys([*item["flags"], "reviewed"])))
    return list(by_key.values())


def coverage_summary(evidence):
    """Count native fields on saved identity-matched actors at their exact ticks, not radar pixels.

    Unique native ticks include retained event pins. A missing native recipe means
    'not captured', not zero ticks; per-field booleans describe the inspected subset.
    """
    rounds = _rows(_obj(evidence.get("report")).get("rounds"))
    recipes = _obj(_obj(evidence.get("inputs")).get("rounds"))
    native = count = xyz = place = 0
    seen = set()
    axes = [False,False,False]
    for row in rounds:
        recipe = _obj(recipes.get(_obj(row).get("id")))
        if recipe.get("unsupported") or not isinstance(recipe.get("frames"),list):
            continue
        native += 1
        for frame in recipe["frames"]:
            if not isinstance(frame,(tuple,list)) or len(frame) != 2 or _tick(frame[0]) is None:
                continue
            t, actors = frame
            for a in _rows(actors):
                if not isinstance(a,(tuple,list)) or len(a) != 9 or a[1] is not True or a[2] is not True:
                    continue
                seen.add(t)
                count += 1
                valid = [type(v) in (int,float) and -1e100 <= v <= 1e100 and isfinite(v) for v in a[6:9]]
                axes = [known or now for known,now in zip(axes,valid)]
                xyz += all(valid)
                place += bool(_text(a[5]))
    return dict(round_count=len(rounds), native_round_count=native,
                native_coverage=("not_captured" if not native else "complete" if native == len(rounds) else "partial"),
                sampled_tick_count=len(seen) if native else None, sample_row_count=count if native else None,
                has_x=axes[0] if native else None, has_y=axes[1] if native else None,
                has_z=axes[2] if native else None, has_xyz=bool(xyz) if native else None,
                has_last_place_name=bool(place) if native else None, xyz_row_count=xyz if native else None,
                last_place_name_row_count=place if native else None)
