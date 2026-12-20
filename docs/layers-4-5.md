# From native samples to reviewed examples

This is the **six-layer design database**, not the CLI database. Run `python design/validate.py` to exercise the DDL and synthetic fixtures in memory. No telemetry files are created, no real reviewer is registered and no model is trained. Enable both `PRAGMA foreign_keys=ON;` and `PRAGMA recursive_triggers=ON;` on every database connection.

## L4 · What the parser actually measured

Each movement, input or spatial stream inherits its **source round’s clock**, not the clock of a different export of that match. Movement and input channels require a source appearance in that exact round. A spatial channel may refer to the whole scene. The schema artifact specifies units, coordinate system, column types and null semantics. Link geometry only when the map version is known. A transform artifact identifies derived rather than native data.

Store high-frequency rows in immutable Parquet or Arrow files. Register content hashes and locations in L0; native payloads must belong to the same parse run. An L4 segment points at a row group or equivalent range. Its inclusive bounds cannot overlap another segment in the stream. For fixed cadence, last tick = first tick + (sample count − 1) × step. Use a separate gap segment with a reason for known missing data. No segment means *unassessed*. Neither means the player stood still. The `l4_coverage` view shows observed sample counts and known gaps separately.

## L5 · Review a finding directly

A review belongs to a reviewer and an **entire finding**, even if it spans 15 rounds from eight matches. Each correction adds a revision. Other reviewers’ judgments remain separate. The original proposition and reviewed cohort stay intact. The following example works after the three synthetic fixtures; the rollback leaves the fixture unchanged.

```sql
BEGIN IMMEDIATE;
INSERT INTO l5_annotation (review_id, revision, verdict, rationale, replacement_text)
SELECT review_id, revision + 1, 'modify',
       'Route evidence cannot establish a team call.',
       'The observed players entered the area.'
FROM l5_current_review
WHERE finding_id = 1 AND reviewer_key = 'synthetic-reviewer';
SELECT changes() AS inserted;  -- expect exactly 1
SELECT revision, verdict, rationale, replacement_text
FROM l5_annotation WHERE review_id = 1 ORDER BY revision;
ROLLBACK;
```

Use `confirm`, `reject` or `abstain` with a NULL replacement. A modification requires replacement text. For a new reviewer, first create an `l5_reviewer`, then one `l5_review` for the finding and add revision 1. Use a new finding for changes to the underlying calculation or evidence. Reviewer keys identify authors; they are not access controls.

## Leakage and reproducibility

1. Pin a current, non-abstaining human revision and the exact input, target and build specification artifacts. A rejection is a negative label, not an approved proposition. Model suggestions alone cannot become training examples.
2. Every example inherits **all** matches from the finding’s cohort, including counterexamples and unknowns. Assign each match once per release. Every contributing match must belong to the same split; an eight-match aggregate cannot straddle train and test. In team-holdout mode, both teams must be known and neither can recur across splits. Group connected opponents before assigning splits. If the graph cannot be separated, collect more data or report that the holdout is infeasible.
3. Publish a manifest pinning assignments, revisions, exact file hashes, source decisions and feature cutoffs. Publication seals membership. Revisions made afterward do not rewrite old examples. Score only nonempty validation or test splits against a published release. Pin the model, predictions and run specification, including metric code, environment and seeds. Each metric accounts for every example, including abstentions.
4. These are relational safeguards. The writer still has to verify external bytes, inspect input windows for future information, resolve team aliases and prevent duplicated recordings from receiving different canonical match IDs. The toy evaluation tests bookkeeping, not predictive performance.

See [DDL](../design/layers_4_5.sql), [worked inserts](../design/fixture_layers_4_5.sql) and [rejection checks](../design/check_layers_4_5.py).
