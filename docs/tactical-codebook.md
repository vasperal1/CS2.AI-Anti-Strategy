# Tactical Codebook

**Vocabulary version:** `tactical-codebook-v1` · **CS2.AI 5.3.2** · **Evidence format:** `evidence_version = 2`

This is the vocabulary for future post-match rule review, not a list of new
findings enabled in 5.3.2. Existing Findings and Tools keep their current labels
and behavior. A label describes recorded actions at a replay moment; it does not
prove a call, intended role, or motive.

## Reading the evidence

- Anchor each claim to the historical team and side, the round, the map, and
  exact ticks when recorded. If a replay moment was not retained, identify the
  recorded tick without inventing a jump. An unknown round does not count as
  a negative example or as a verified denominator.
- Use the reviewed zone data for the actual map. A T approach and a CT settled
  lane may differ even at the same callout. An unreviewed callout, spawn-only
  sample, or missing player frame is not site coverage.
- An exact buy describes freeze-end equipment, not intended spend. A bomb
  plant verifies its own site, not the route or timing of an earlier hit.
  A proximity reading supports a trade but is not proof of a call.
- For a trade, the opposing response must be after the initial death and
  within 5.0 seconds, with the correct living teammate and opposing killer.
  Only exact initial-tick positions may support the 600-game-unit distance
  flag. If those positions are unavailable, the distance stays unknown.
- Missing, incomplete, conflicting, or out-of-window evidence stays **unknown**.
  Where data supports a narrower observation, state that first instead of
  forcing a more specific tactic.

## T side

| Key | Definition | Minimum evidence and when to abstain |
| --- | --- | --- |
| `fast_execute` | The main group commits to the same site early in the round. | A verified early commitment and coordinated site participation. An early kill or a late plant without earlier frames cannot establish it. |
| `dry_contact` | The initial site or lane contest begins without an observed supporting grenade. | A verified first opposing contact and sufficiently complete utility evidence for the relevant team, place and time. Missing utility is not a dry call. |
| `split` | Two distinct groups enter the same site from different approaches as part of one hit. | Exact evidence of distinct approach groups and both groups joining the hit. Different lanes plus a plant, without convergence, are insufficient. |
| `default` | The team establishes distributed opening map control before a verified commitment. | Repeated, usable pre-commit samples across separate lanes. A single early spread, a spawn sample or an unverified finish does not establish a default. |
| `fake_conditioning` | The team shows verifiable pressure at one site before committing on the opposite side. | Opposite-site pressure and the eventual commitment must each be supported and ordered. One grenade or one kill alone is insufficient. Repetition is needed for a team tendency; never infer that anyone was fooled or that the pressure was deliberate. |
| `lurk` | An alive teammate remains apart from a verified main-pack site hit in a relevant non-spawn lane. | Establish the main group's commitment, the separate player's live position, and later movement sufficient to distinguish them from a late joiner. Absence of frames, an unreviewed lane or a disconnected player cannot establish a lurk. |
| `late_rotate` | A player away from the main group is observed moving to join after the site's commitment. | Initial separate position plus later recorded movement or participation at the same hit. Without later coverage, do not call either late rotate or lurk solely from an early frame. |
| `eco_rush` | A fast coordinated site commitment on a verified eco loadout. | Both `eco` from freeze-end buy evidence and fast site-entry evidence; neither an inferred low buy nor early contact alone is enough. A pistol or force buy is not an eco. |
| `post_plant_onsite` | The alive T majority is observed inside the planted bombsite at the posture sample. | The first usable recorded frame from +8 to +9 seconds after the verified plant, strictly before a verified defuse, explosion, or round end. Missing alive/zone coverage or a tie is not an onsite majority. |
| `post_plant_offsite` | The alive T majority is observed outside the planted bombsite at the posture sample. | Same window, exact sample time and coverage as onsite. Approach lanes can be offsite even when associated with the site; an unmapped or missing player is not proof of offsite positioning. |

## CT side

| Key | Definition | Minimum evidence and when to abstain |
| --- | --- | --- |
| `settled_formation` | The distribution of the CT players between reviewed A, Mid and B lanes at the settled reference frame. | Use an exact settled snapshot with a complete, side-verified live lineup and reviewed lanes. An opening/spawn snapshot or missing map coverage cannot replace it. |
| `early_aggression` | A CT repeatedly advances into an early contested lane or opposing territory, rather than simply taking a normal hold. | Recorded forward movement and a reviewed contested lane in the opening window. One close spawn, stock position or opponent contact alone is insufficient. |
| `info_push` | A CT makes a limited push in an otherwise held lane and is observed stopping, returning, or holding the gained space. | Time-ordered positions proving the push and what followed. Do not infer what a player learned or intended, and don't label an uninterrupted advance from the initial movement alone. |
| `over_rotation` | Multiple CTs leave their assigned area after a trigger and are observed leaving meaningful coverage vacant. | Establish the trigger, departures and resulting verified staffing gap. A fast departure or one briefly unattended angle is not on its own an over-rotation. |
| `standard_rotation` | CT movement in response to verified pressure that keeps established coverage, where the recorded frame supports that distinction. | A trigger plus movement and coverage on both sides of the move. Do not use this label as a default for unknown or ambiguous movement. |
| `retake` | After a verified opposing plant, CTs are observed contesting the planted site or engaging with the bomb. | A verified plant/site and recorded site-directed action inside the live post-plant interval. Walking near site without evidence of contest does not establish a retake. |
| `save` | After a verified opposing plant, living CTs are observed preserving equipment through sustained disengagement. | Surviving CTs, recorded retreat or maintained separation, and adequate position/combat coverage through the relevant interval. Silence, missing combat data or a lost round is not a save signal. |

The codebook defines terms, not thresholds for every future rule. Verify each
rule against reviewable cases before it becomes active, and keep any unverified
observations separate from the shorthand above.
