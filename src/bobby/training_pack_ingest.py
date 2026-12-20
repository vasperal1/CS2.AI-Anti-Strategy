"""Strict validation of revisioned Training Pack submissions and promotion gates."""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

VERDICT_STATUSES = ("verified", "inferred", "unverified")
CONFIDENCE_THRESHOLD = 0.85
PRODUCTION_SPLITS = ("train_fewshot", "golden_eval")
# Deliberately empty for this release: the native-callout tables are not polygon artifacts.
REVIEWED_POLYGONS: dict[str, str] = {}
UNMAPPED = frozenset(("de_anubis", "de_cache"))
REVIEW_CONFIRMATION = "VERIFY_ROUND"
ALIAS = re.compile(r"Player-(10|[1-9])\Z")


class ReviewClaim(BaseModel):
    """Wire claim only. Neither a status nor a score authenticates a reviewer."""
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    verdict_status: Literal["verified", "inferred", "unverified"] = "unverified"
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence_ticks: list[StrictInt] = Field(default_factory=list, max_length=128)

    @field_validator("confidence", mode="before")
    @classmethod
    def score_is_number(cls, value):
        if value is not None and (type(value) not in (float, int) or not math.isfinite(value)):
            raise ValueError("Confidence must be a finite JSON number, not text or a boolean.")
        return value

    @field_validator("evidence_ticks")
    @classmethod
    def ticks_are_valid(cls, values):
        if any(not 0 <= value < 2**53 for value in values):
            raise ValueError("Evidence ticks must be nonnegative exact integer ticks.")
        return sorted(set(values))


def alias_side(alias):
    if not isinstance(alias, str) or not (match := ALIAS.fullmatch(alias)):
        return None
    return "CT" if int(match.group(1)) <= 5 else "T"


def geometry_for(map_name):
    if map_name in UNMAPPED:
        return None
    return REVIEWED_POLYGONS.get(map_name)


def review_reasons(*, status, confidence, human_signed_off, identity_ok,
                   rubric_ok, map_name, polygon_revision, checks=()):
    """Only host-derived values belong here, never agent-supplied status or coverage."""
    reasons = []
    if not identity_ok:
        reasons.append("identity_unverified")
    if not rubric_ok:
        reasons.append("rubric_unverified")
    if map_name in UNMAPPED:
        reasons.append("map_unmapped")
    elif not polygon_revision or polygon_revision != geometry_for(map_name):
        reasons.append("polygon_revision_unverified")
    if confidence is None:
        reasons.append("confidence_missing")
    elif confidence < CONFIDENCE_THRESHOLD:
        reasons.append("confidence_below_threshold")
    if status != "verified" or not human_signed_off:
        reasons.append("human_signoff_required")
    return list(dict.fromkeys([*reasons, *checks]))
