# Layers 2 and 3 | From parser claims to a scouting statistic

This is a separate, executable SQLite design, not a migration of the CS2.AI CLI. Run `python design/validate.py` from the project root. For interactive checks, load the three layer scripts in numeric order in a **new** SQLite database, then the three fixture scripts in order. Each writer must enable `PRAGMA foreign_keys = ON;` and `PRAGMA recursive_triggers = ON;` before a transaction, including to block replacement of protected rows.

## Layer 2: which events are the same?

Two records of the same kind can occur on one tick. Two recordings of the same event can have different ticks. Neither a tick nor a parser count establishes identity.

- **Original claim.** `l2_source_event` pins a row in a particular parse run and output, with its native clock, native tick when available, original type, reported place and origin. A locator must disambiguate rows, e.g. `/hits/0` vs `/hits/1`. Parser-derived output is not a directly recorded fact.
- **Canonical event.** `l2_event` is identified by ID and a stable event key within its canonical round. Keep `bomb_plant_begin`, `bomb_plant_abort`, `bomb_dropped`, `bomb_picked_up` and `bomb_planted` distinct. At most one canonical completed plant per round is allowed. Site can be unknown; do not infer it from an approach.
- **Reconciliation.** `l2_round_binding` pins an accepted Layer 1 mapping decision. `l2_event_assertion` links a source row to a canonical event with a resolution artifact and a relation: supports, refutes or ambiguous. Resolve participants to appearances in the same round; keep native actors separately. Positions use the coordinate frame from a specific geometry artifact.
- **No vote by row count.** Retain disagreements. Check parser dependencies and recording identities. An event with no supporting assertions is not a verified fact. Upstream tools may share a decoder.

## Layer 3: what can CS2.AI actually say?

A finding describes a testable proposition. Its scope is the set of `l3_finding_round` rows, which may cross games. Include both counterexamples and every eligible round without adequate data. A finding, encounter or statistic is a calculation output, **not** a reviewed label. Human review and training eligibility remain in Layer 5.

1. Pin the method version and code artifact, its configuration artifact, and all successful upstream parse runs. The input list closes when the first finding is inserted.
2. For each eligible round, retain the proposed result, coverage and reason for unknowns. Attach supporting, refuting or contextual evidence. Every pin references one accepted mapping, parser output, source clock and inclusive native tick window. A pin for an event must contain its tick. A pin for telemetry can cite sample rows without inventing a discrete event.
3. Read `l3_scored_round`, not just the proposed result. A positive needs support from event or sample evidence. A negative needs complete coverage **and** an explicit refuting coverage pin. A stale mapping, conflict, missing evidence or unresolved coverage produces unknown. A route detection is not evidence of intent or a team call.
4. `l3_statistic_summary` counts rounds once, even with multiple players, recordings and pins. The binary rate is observed / classified, not observed / eligible. A zero denominator returns NULL. Positive-only detectors can have a misleading 100% among classified rounds; always show unknown and eligible counts. A statistic must declare its cohort. For a conditional metric, define the qualifying cohort and test the subsequent outcome as its own proposition.

### Reproducible synthetic checks

`design/fixture_layers_2_3.sql` runs after the Layer 0/1 seed. Two events share tick 1600; the first has another source assertion at tick 10530 on a different clock. One test finding spans 15 rounds in eight matches with 16 evidence pins: eight observed, five explicit negatives, two unknown. Withdrawing a mapping in a savepoint removes its contribution to the live score without erasing the old citation. All figures are synthetic, not team scouting results.

~~~sql
SELECT metric_key, matches, eligible_rounds, numerator, denominator, unknown_rounds, rate
FROM l3_statistic_summary WHERE statistic_id = 1;

-- Trace the aggregate to the detector, config, parser versions and replay pins.
SELECT mm.match_id, r.round_number, sr.result, e.relation, e.pin_kind,
       m.method_key, m.version_key, m.code_artifact_id, c.config_artifact_id,
       e.parse_run_id, pr.parser_version_id, o.artifact_id AS output_artifact_id,
       e.source_locator, e.decision_id, tc.kind AS clock, e.start_tick, e.end_tick
FROM l3_statistic s
JOIN l3_finding f USING (finding_id)
JOIN l3_calculation c USING (calculation_id)
JOIN l3_method m USING (method_id)
JOIN l3_scored_round sr USING (finding_id)
JOIN l1_round r USING (round_id)
JOIN l1_match_map mm USING (match_map_id)
LEFT JOIN l3_evidence e USING (finding_id, round_id, calculation_id)
LEFT JOIN l0_parse_run pr ON pr.parse_run_id = e.parse_run_id
LEFT JOIN l0_parse_output o ON o.parse_run_id = e.parse_run_id AND o.output_key = e.output_key
LEFT JOIN l0_tick_clock tc ON tc.clock_id = e.clock_id
WHERE s.statistic_id = 1
ORDER BY mm.match_id, r.round_number, e.evidence_id;
~~~

**Limits.** SQL enforces relationships and bounds, not the truth of a detector, the completeness of a declared cohort or the accuracy of an upstream actor match. The design requires externally verified coverage and artifact contents. It intentionally does not guess clock conversions, adjudicate parser conflicts, generate strategy advice or train a model.
