"""Source-backed canonical CS2 XY overview transforms for Anubis and Cache.

Valve overview metadata is pinned through SteamTracking snapshots for all four
public 1.41.9.1 client builds (2000931–2000934). The demo's 14191 header narrows
the patch family, not the source server's exact map archive. Cache's geometry
changed in later depots despite byte-identical overview metadata. The numeric
transform establishes neither playable boundaries, official image rights,
nor native callout/floor accuracy. The reviewed patch family records provenance,
not a rendering gate: later or unknown builds use the same overview affine.
"""

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from math import isfinite
from typing import Literal, NamedTuple


_REFERENCE_PIXELS = 1024
_PATCH = "14191"
_PATCH_LABEL = "1.41.9.1"
_SHARED_COMMIT = "dad153781103f47acc83d93f7097dc438b36f2fc"
_LAST_MATCHING_COMMIT = "609b2aca32e129e094990e163771d6b86880f65f"
_TRACKER = "https://github.com/SteamTracking/GameTracking-CS2/blob/"
PatchVersion = str | int
Coordinate = int | float
# Recorded QA landmark coverage, never a map archive or geometry verification.
_REVIEWED_ALIGNMENT = {
    "de_anubis": {14191}, "de_cache": {14191}, "de_dust2": {14199},
    "de_mirage": {14191, 14201}, "de_ancient": {14189},
}
ProjectionStatus = Literal["candidate_projected", "no_profile", "patch_not_verified",
                           "invalid_world", "outside_overview"]


class WorldXYZ(NamedTuple):
    x: Coordinate
    y: Coordinate
    z: Coordinate | None


@dataclass(frozen=True)
class MapProfile:
    map_name: str
    label: str
    profile_id: str
    patch_version: str
    origin_x: int
    origin_y: int
    world_units_per_pixel: str
    overview_sha256: str
    reference_map_sha1: str
    reference_pixels: int = _REFERENCE_PIXELS

    @property
    def overview_url(self) -> str:
        return f"{_TRACKER}{_SHARED_COMMIT}/game/csgo/pak01_dir/resource/overviews/{self.map_name}.txt"

    @property
    def patch_url(self) -> str:
        return f"{_TRACKER}{_SHARED_COMMIT}/game/csgo/steam.inf"

    @property
    def reference_depot_url(self) -> str:
        # Same map archive entries checked at both ends of patch 1.41.9.1.
        # This is a comparison reference, *not* a fingerprint from the demo.
        return f"{_TRACKER}{_LAST_MATCHING_COMMIT}/manifests/manifest_2347770.txt"

    @property
    def reference_pixels_source(self) -> str:
        return "https://github.com/Starfie1d1272/Mizar/issues/30"

    @property
    def scope(self) -> str:
        return "XY affine overview only; demo map archive and geometry not verified"

    @property
    def candidate_only(self) -> bool:
        return True


_PROFILES = {
    "de_anubis": MapProfile(
        "de_anubis", "Anubis", "anubis-world-northup-14191-candidate-v1",
        _PATCH, -2796, 3328, "5.22",
        "efc7d90f751c69ed0f7c2bca97dda1ae0ce645bec4a2449108a31e60876d7ace",
        "64100874d251bf367a368419ea6fc06f4e271fc5",
    ),
    "de_cache": MapProfile(
        "de_cache", "Cache", "cs2-cache-world-northup-14191-candidate-v1",
        _PATCH, -2000, 3250, "5.5",
        "ae6244833d3db66173b22b5f479ab4e21f593e673275514ad1fce601765feb50",
        "76d08cd0428053bb9f87b389ac16e69f3b40924f",
    ),
}


@dataclass(frozen=True)
class CandidateProjection:
    status: ProjectionStatus
    world: WorldXYZ | None
    normalized_xy: tuple[float, float] | None
    profile: MapProfile | None


def overview_profile(map_name: str) -> MapProfile | None:
    """Match only the exact native map ID; build is not a transform input."""
    return _PROFILES.get(map_name) if isinstance(map_name, str) else None


def alignment_reviewed(map_name: str, patch_version: PatchVersion | None) -> bool:
    """Return recorded alignment QA, not confidence in this demo's exact geometry."""
    if not isinstance(map_name, str):
        return False
    builds = _REVIEWED_ALIGNMENT.get(map_name, ())
    if type(patch_version) is int:
        return patch_version in builds
    if type(patch_version) is not str:
        return False
    if patch_version == _PATCH_LABEL and map_name in _PROFILES:
        return 14191 in builds
    return any(patch_version == str(build) for build in builds)


def candidate_profile(map_name: str, patch_version: PatchVersion | None) -> MapProfile | None:
    """Look up only exact CS2 map IDs and the verified 1.41.9.1 header family."""
    if not isinstance(map_name, str):
        return None
    if not ((type(patch_version) is str and patch_version in (_PATCH, _PATCH_LABEL))
            or (type(patch_version) is int and patch_version == 14191)):
        return None
    return _PROFILES.get(map_name)


def _finite_coordinate(value: object) -> bool:
    # Bool is an int subclass but has no meaning as a native position. A huge
    # integer raised by a bad caller should fail closed rather than overflow.
    if type(value) not in (int, float):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def project_candidate(map_name: str, patch_version: PatchVersion | None,
                      x: Coordinate, y: Coordinate, z: Coordinate | None) -> CandidateProjection:
    """Retain finite native XY and optional Z; return [0, 1] XY only inside the overview.

    X increases rightward and world Y increases upward. Z is carried through
    unmodified and is not interpreted as a floor. Off-overview or uncalibrated
    points get no normalized pin; a missing pin is not missing world evidence.
    """
    # The public signature keeps the header for compatibility; XY depends
    # only on the native map ID. A missing/invalid Z is not a floor inference.
    if not all(_finite_coordinate(value) for value in (x, y)):
        return CandidateProjection("invalid_world", None, None, None)
    world = WorldXYZ(x, y, z if _finite_coordinate(z) else None)
    profile = overview_profile(map_name)
    if profile is None:
        return CandidateProjection("no_profile", world, None, None)

    # Work in the published decimal units before returning native Python
    # floats. This keeps the precise 5.22 overview border distinguishable
    # from a coordinate one float step outside it, without clamping.
    with localcontext(Context(prec=34)):
        span = Decimal(profile.world_units_per_pixel) * profile.reference_pixels
        origin_x, origin_y = Decimal(profile.origin_x), Decimal(profile.origin_y)
        px, py = Decimal(str(x)), Decimal(str(y))
        if not (origin_x <= px <= origin_x + span and origin_y - span <= py <= origin_y):
            return CandidateProjection("outside_overview", world, None, profile)
        u, v = (px - origin_x) / span, (origin_y - py) / span
        return CandidateProjection("candidate_projected", world, (float(u), float(v)), profile)
