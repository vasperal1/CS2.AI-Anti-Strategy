"""Read an explicitly selected local CS2 world-space outline overlay.

These polygons are user-authored evidence at an XY sample, not native map
navigation volumes. No radar, image, network, or actual BSP is opened here.
The source hash covers the exact JSON bytes. Nothing renames native labels.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from numbers import Real
from pathlib import Path


_MAX_BYTES = 2 * 1024 * 1024
_MAX_OUTLINES = 256
_MAX_VERTICES = 256
_MAX_TOTAL_VERTICES = 10000
# Much larger than any CS2 layout; keeps orientation/hypot arithmetic stable.
_MAX_WORLD_COORDINATE = 1e7
_EPSILON = 1e-6  # world units, not display pixels


def _finite(value):
    if isinstance(value, Real) and not isinstance(value, bool):
        try:
            f = float(value)
        except OverflowError:
            return None
        if math.isfinite(f):
            return f
    return None


def _reject_constant(_):
    raise ValueError("non-finite JSON number")


def _unique_members(members):
    result = {}
    for key, value in members:
        if key in result:
            raise ValueError("duplicate JSON object member")
        result[key] = value
    return result


def _cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _on_edge(a, b, p):
    return (
        min(a[0], b[0]) - _EPSILON <= p[0] <= max(a[0], b[0]) + _EPSILON
        and min(a[1], b[1]) - _EPSILON <= p[1] <= max(a[1], b[1]) + _EPSILON
        and abs(_cross(a, b, p)) <= _EPSILON * math.dist(a, b)
    )


def _edges(vertices):
    return zip(vertices, vertices[1:] + vertices[:1])


def _segments_intersect(a, b, c, d):
    """Non-adjacent edges cannot cross or touch in a simple polygon."""
    cross_c, cross_d = _cross(a, b, c), _cross(a, b, d)
    cross_a, cross_b = _cross(c, d, a), _cross(c, d, b)
    return (
        (cross_c < 0 < cross_d or cross_d < 0 < cross_c)
        and (cross_a < 0 < cross_b or cross_b < 0 < cross_a)
    ) or any((_on_edge(a, b, c), _on_edge(a, b, d), _on_edge(c, d, a), _on_edge(c, d, b)))


def _polygon(vertices, index):
    if not isinstance(vertices, list) or not 3 <= len(vertices) <= _MAX_VERTICES:
        raise ValueError(f"Outline {index} needs 3 to {_MAX_VERTICES} XY vertices")
    points = []
    for v in vertices:
        if not isinstance(v, dict):
            raise ValueError(f"Outline {index} has a non-object vertex")
        x, y = _finite(v.get("x")), _finite(v.get("y"))
        if x is None or y is None or max(abs(x), abs(y)) > _MAX_WORLD_COORDINATE:
            raise ValueError(f"Outline {index} needs finite CS2-world XY numbers")
        points.append((x, y))
    if points[0] == points[-1]:
        points.pop()  # Both implicit and explicitly closed rings are accepted.
    if len(points) < 3 or len(set(points)) != len(points):
        raise ValueError(f"Outline {index} has too few distinct vertices or repeats a vertex")
    points = tuple(points)
    edges = list(_edges(points))
    for i, (a, b) in enumerate(edges):
        c = edges[(i + 1) % len(edges)][1]
        if _on_edge(a, b, c) or _on_edge(b, c, a):
            raise ValueError(f"Outline {index} retraces an edge")
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue  # adjacent via ring closure
            if _segments_intersect(a, b, *edges[j]):
                raise ValueError(f"Outline {index} intersects itself")
    if abs(math.fsum(_cross(points[0], a, b) for a, b in edges)) <= _EPSILON**2:
        raise ValueError(f"Outline {index} has no enclosed area")
    return points


@dataclass(frozen=True)
class _Outline:
    index: int
    name: str
    points: tuple
    min_z: float | None
    max_z: float | None
    bounds: tuple

    def xy(self, x, y):
        min_x, min_y, max_x, max_y = self.bounds
        if not (min_x - _EPSILON <= x <= max_x + _EPSILON
                and min_y - _EPSILON <= y <= max_y + _EPSILON):
            return None
        inside = False
        for a, b in _edges(self.points):
            if _on_edge(a, b, (x, y)):
                return "boundary"
            if (a[1] > y) != (b[1] > y):
                intersection = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                if x < intersection:
                    inside = not inside
        return "inside" if inside else None

    def height(self, z):
        if self.min_z is None and self.max_z is None:
            return "unbounded"
        if z is None:
            return "unknown"
        if ((self.min_z is not None and z < self.min_z - _EPSILON)
                or (self.max_z is not None and z > self.max_z + _EPSILON)):
            return None
        if any(edge is not None and abs(z - edge) <= _EPSILON for edge in (self.min_z, self.max_z)):
            return "boundary"
        return "one_sided" if self.min_z is None or self.max_z is None else "matched"


@dataclass(frozen=True)
class CalloutOverlay:
    """An immutable projection of one local file. Do not serialize outlines."""

    map_name: str
    sha256: str
    _outlines: tuple = field(repr=False)

    @property
    def metadata(self):
        bounded = [int(o.min_z is not None) + int(o.max_z is not None) for o in self._outlines]
        return {
            "game": "cs2",
            "map": self.map_name,
            "schemaVersion": 2,
            "coordinateSpace": "cs2-world",
            "sha256": self.sha256,
            "region_count": len(self._outlines),
            "height_coverage": "complete" if all(x == 2 for x in bounded) else
                               "partial" if any(bounded) else "none",
        }

    def classify(self, x, y, z=None, *, native=None):
        """Return all candidate labels at one sample, preserving the native label.

        A lone unbounded polygon can be an XY interior, but
        vertical_verified stays false. Candidates are kept in file order,
        including exact duplicate names and overlaps at different heights.
        """
        px, py, pz = _finite(x), _finite(y), _finite(z)
        if px is None or py is None or (z is not None and pz is None):
            return {"native": native, "local_status": "invalid",
                    "local_candidates": [], "vertical_verified": False}
        candidates = []
        for outline in self._outlines:
            xy = outline.xy(px, py)
            if xy is None:
                continue
            height = outline.height(pz)
            if height is not None:
                candidates.append({"name": outline.name, "outline_index": outline.index,
                                   "xy": xy, "height": height})
        if len(candidates) > 1:
            status = "overlap"
        elif not candidates:
            status = "outside"
        elif candidates[0]["height"] == "unknown":
            status = "height_unknown"
        elif candidates[0]["xy"] == "boundary" or candidates[0]["height"] == "boundary":
            status = "boundary"
        else:
            status = "interior"
        return {"native": native, "local_status": status, "local_candidates": candidates,
                "vertical_verified": status == "interior" and candidates[0]["height"] == "matched"}


def load_overlay(path, *, expected_map="de_dust2"):
    """Load one explicit schemaVersion 2 file; the map can be pinned by caller."""
    with Path(path).open("rb") as f:
        data = f.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("Callout overlay exceeds the 2 MiB local input limit")
    try:
        payload = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_members,
                             parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise ValueError("Callout overlay must be finite, valid UTF-8 JSON with unique keys") from None
    if (not isinstance(payload, dict) or type(payload.get("schemaVersion")) is not int
            or payload["schemaVersion"] != 2 or payload.get("game") != "cs2"
            or payload.get("coordinateSpace") != "cs2-world"):
        raise ValueError("Expected CS2 schemaVersion 2 with coordinateSpace 'cs2-world'")
    map_name = payload.get("map")
    if not isinstance(map_name, str) or not map_name.strip():
        raise ValueError("Callout overlay must declare its map")
    if expected_map is not None and map_name != expected_map:
        raise ValueError("Callout overlay map does not match selected demo map")
    rows = payload.get("outlines")
    if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_OUTLINES:
        raise ValueError(f"Expected 1 to {_MAX_OUTLINES} local outlines")

    outlines = []
    total_vertices = 0
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("kind") != "location":
            raise ValueError(f"Outline {index} must be a location object")
        name = row.get("name")
        if (not isinstance(name, str) or not 1 <= len(name) <= 160 or not name.strip()
                or any(ord(c) < 32 for c in name)):
            raise ValueError(f"Outline {index} requires a readable location name")
        min_z, max_z = _finite(row.get("minZ")), _finite(row.get("maxZ"))
        if ((min_z is None and row.get("minZ") is not None)
                or (max_z is None and row.get("maxZ") is not None)
                or (min_z is not None and max_z is not None and min_z > max_z)):
            raise ValueError(f"Outline {index} needs ordered finite or null height bounds")
        # Size before geometric checks; no unexpectedly expensive deep polygons.
        vertices = row.get("vertices")
        if isinstance(vertices, list):
            total_vertices += len(vertices)
            if total_vertices > _MAX_TOTAL_VERTICES:
                raise ValueError("Callout overlay has too many outline vertices")
        points = _polygon(vertices, index)
        xs, ys = zip(*points)
        outlines.append(_Outline(index, name, points, min_z, max_z,
                                 (min(xs), min(ys), max(xs), max(ys))))
    return CalloutOverlay(map_name, sha256(data).hexdigest(), tuple(outlines))
