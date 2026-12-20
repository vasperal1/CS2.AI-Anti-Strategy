"""Versioned, map-specific native callout lookups. No geometry is inferred."""
from importlib.resources import files
import json
from types import MappingProxyType


SUPPORTED_MAPS = ("de_ancient", "de_anubis", "de_cache", "de_dust2", "de_mirage")
_CONTEXTS = ("t_approach", "ct_settled")
_SITE_LABELS = {"BombsiteA": "A", "BombsiteB": "B"}
_FORMATION = ("A", "B", "MID")
_MACRO = (*_FORMATION, "CT_SPAWN", "T_SPAWN")
_EMPTY = MappingProxyType({})


def _unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"Duplicate zone configuration field: {key}")
        out[key] = value
    return out


def _load(name):
    path = files("bobby").joinpath("zones", name + ".json")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    version = data.get("zone_version")
    if data.get("map") != name or not isinstance(version, str) or not version:
        raise ValueError(f"Missing zone configuration identity: {name}")
    result = {}
    for context in _CONTEXTS:
        current = data[context]
        if not isinstance(current, dict):
            raise ValueError(f"Incomplete zone table: {name}/{context}")
        for label, fields in current.items():
            site = _SITE_LABELS.get(label)
            approach = fields.get("approach_site")
            if (not label or label.strip() != label or fields.get("macro_lane") not in _MACRO
                    or not isinstance(fields.get("sub_zone"), str) or not fields["sub_zone"]
                    or type(fields.get("is_site")) is not bool
                    or fields["is_site"] != (site is not None)
                    or (site is not None and fields["macro_lane"] != site)
                    or (context == "ct_settled" and "approach_site" in fields)
                    or (context == "t_approach" and (approach not in (None, "A", "B")
                        or (site is not None and approach != site)
                        or (approach is not None and approach != fields["macro_lane"])))):
                raise ValueError(f"Unsupported audited zone entry: {name}/{context}/{label}")
        result[context] = MappingProxyType({label: MappingProxyType(fields) for label, fields in current.items()})
    return version, MappingProxyType(result)


_TABLES = MappingProxyType({map_name: _load(map_name) for map_name in SUPPORTED_MAPS})
# Compatibility projections for existing Batch tactics. These preserve earlier
# sub-lane labels (not broad macro labels), e.g. Dust II TUNS / Mirage B_APPS.
_T_LANES = MappingProxyType({
    m: MappingProxyType({label: fields["sub_zone"] for label, fields in ctx["t_approach"].items()})
    for m, (_, ctx) in _TABLES.items() if ctx["t_approach"]
})
_CT_LANES = MappingProxyType({
    m: MappingProxyType({**{label: fields["macro_lane"] for label, fields in ctx["ct_settled"].items()},
                         **_T_LANES.get(m, _EMPTY)})
    for m, (_, ctx) in _TABLES.items() if ctx["ct_settled"]
})



def has_zone_timings(map_name):
    """Whether this map has audited callout tables for both sides.

    A starter map may have a versioned file but no verified mappings. This
    reports catalog capability; callers with round evidence must additionally
    check whether any verified samples were actually observed.
    """
    table = _TABLES.get(map_name) if isinstance(map_name, str) else None
    return table is not None and all(table[1][context] for context in _CONTEXTS)


def _lookup(map_name, native_callout, context):
    table = _TABLES.get(map_name) if isinstance(map_name, str) else None
    if table is None:
        return None, None
    version, scopes = table
    if (context not in _CONTEXTS or not isinstance(native_callout, str)
            or len(native_callout) > 120):
        return version, None
    return version, scopes[context].get(native_callout.strip())


def get_zone(map_name, native_callout, xyz=None, *, context="t_approach"):
    """Resolve one audited native label in the requested historical context.

    xyz is reserved for a future audited geometry profile and cannot affect
    this lookup. Site occupancy, a site approach, and a settled side allocation
    are intentionally different claims.
    """
    version, hit = _lookup(map_name, native_callout, context)
    if hit is None:
        return {"macro_lane": None, "sub_zone": None, "is_site": False,
                "source": "unknown", "zone_version": version}
    return {"macro_lane": hit["macro_lane"], "sub_zone": hit["sub_zone"],
            "is_site": hit["is_site"], "source": "native_callout", "zone_version": version}


def approach_site(map_name, native_callout):
    """Audited site/approach eligibility for the new shared commitment read."""
    _, hit = _lookup(map_name, native_callout, "t_approach")
    return hit.get("approach_site") if hit is not None else None


def lane_table(map_name, *, context="t_approach"):
    """Read-only legacy sub-lane labels (tactical route/push observation parity)."""
    if not isinstance(map_name, str):
        return _EMPTY
    if context == "t_approach":
        return _T_LANES.get(map_name, _EMPTY)
    if context == "ct_settled":
        return _CT_LANES.get(map_name, _EMPTY)
    return _EMPTY


def settled_bucket(map_name, native_callout):
    """CT formation does not assign either spawn to A/B/MID without route proof."""
    macro = get_zone(map_name, native_callout, context="ct_settled")["macro_lane"]
    return macro if macro in _FORMATION else None
