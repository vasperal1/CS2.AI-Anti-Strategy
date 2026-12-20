-- CS2.AI design database only. Run after layers_0_1.sql and layers_2_3.sql.
-- Require both PRAGMAs on every connection (including for REPLACE).
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
BEGIN;

-- L4. One native-clock stream per source round and channel. The stream key
-- identifies its actor, channel and transform version within that source round.
-- Content and locations are registered once in L0, not duplicated as BLOBs.
CREATE TABLE IF NOT EXISTS l4_stream (
    stream_id INTEGER PRIMARY KEY,
    source_round_id INTEGER NOT NULL REFERENCES l1_source_round(source_round_id),
    source_appearance_id INTEGER,
    stream_key TEXT NOT NULL CHECK (length(trim(stream_key)) > 0),
    kind TEXT NOT NULL CHECK (kind IN ('movement','inputs','spatial')),
    sample_step INTEGER CHECK (sample_step IS NULL OR
        (typeof(sample_step) = 'integer' AND sample_step > 0)), -- NULL: irregular
    schema_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    transform_artifact_id INTEGER REFERENCES l0_artifact(artifact_id), -- NULL: native
    geometry_id INTEGER REFERENCES l0_map_geometry(geometry_id),
    FOREIGN KEY (source_round_id, source_appearance_id)
        REFERENCES l1_source_appearance(source_round_id, source_appearance_id),
    CHECK (kind = 'spatial' OR source_appearance_id IS NOT NULL),
    UNIQUE (source_round_id, stream_key)
);
CREATE TRIGGER IF NOT EXISTS l4_clock_required BEFORE INSERT ON l4_stream
WHEN NOT EXISTS (
    SELECT 1 FROM l1_source_round r WHERE r.source_round_id = NEW.source_round_id
    AND r.clock_id IS NOT NULL AND r.start_tick IS NOT NULL AND r.end_tick IS NOT NULL
)
BEGIN SELECT RAISE(ABORT,'L4 needs a clock and bounded source round'); END;

-- Inclusive intervals. A known missing interval carries a reason, not fake
-- zero-valued samples. Unmentioned ticks are unassessed, not observed.
CREATE TABLE IF NOT EXISTS l4_segment (
    stream_id INTEGER NOT NULL REFERENCES l4_stream(stream_id),
    first_tick INTEGER NOT NULL CHECK (typeof(first_tick) = 'integer' AND first_tick >= 0),
    last_tick INTEGER NOT NULL CHECK (typeof(last_tick) = 'integer' AND last_tick >= first_tick),
    sample_count INTEGER NOT NULL CHECK (typeof(sample_count) = 'integer' AND sample_count >= 0),
    payload_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    payload_locator TEXT, -- row group + row range, or equivalent
    gap_reason TEXT,
    PRIMARY KEY (stream_id, first_tick),
    CHECK ((sample_count = 0 AND payload_artifact_id IS NULL AND payload_locator IS NULL
            AND gap_reason IS NOT NULL AND length(trim(gap_reason)) > 0)
        OR (sample_count > 0 AND payload_artifact_id IS NOT NULL AND gap_reason IS NULL
            AND payload_locator IS NOT NULL AND length(trim(payload_locator)) > 0))
);
CREATE TRIGGER IF NOT EXISTS l4_segment_guard BEFORE INSERT ON l4_segment
WHEN NOT EXISTS (
    SELECT 1 FROM l4_stream s JOIN l1_source_round r USING (source_round_id)
    WHERE s.stream_id = NEW.stream_id AND NEW.first_tick >= r.start_tick
      AND NEW.last_tick <= r.end_tick
      AND (NEW.sample_count=0 OR s.transform_artifact_id IS NOT NULL OR EXISTS (
          SELECT 1 FROM l0_parse_output o
          WHERE o.parse_run_id=r.parse_run_id AND o.artifact_id=NEW.payload_artifact_id
      ))
      AND (NEW.sample_count = 0 OR s.sample_step IS NULL OR
           NEW.last_tick - NEW.first_tick = (NEW.sample_count - 1) * s.sample_step)
) OR EXISTS (
    SELECT 1 FROM l4_segment x WHERE x.stream_id = NEW.stream_id
    AND x.first_tick <= NEW.last_tick AND x.last_tick >= NEW.first_tick
)
BEGIN SELECT RAISE(ABORT,'Overlapping, out-of-bounds or inconsistent L4 interval'); END;

CREATE VIEW IF NOT EXISTS l4_coverage AS
SELECT s.stream_id, s.source_round_id, s.kind, r.parse_run_id, r.clock_id, s.sample_step,
       coalesce(sum(x.sample_count),0) AS samples,
       min(CASE WHEN x.sample_count > 0 THEN x.first_tick END) AS first_sample,
       max(CASE WHEN x.sample_count > 0 THEN x.last_tick END) AS last_sample,
       count(x.gap_reason) AS documented_gaps,
       coalesce(sum(CASE WHEN x.sample_count=0 THEN x.last_tick-x.first_tick+1 END),0)
           AS documented_gap_ticks
FROM l4_stream s JOIN l1_source_round r USING (source_round_id)
LEFT JOIN l4_segment x USING (stream_id)
GROUP BY s.stream_id;

-- L5. A review concerns the whole versioned finding, not a single event.
-- Each reviewer can revise their own decision without overwriting anyone else.
CREATE TABLE IF NOT EXISTS l5_reviewer (
    reviewer_id INTEGER PRIMARY KEY,
    reviewer_key TEXT NOT NULL UNIQUE CHECK (length(trim(reviewer_key)) > 0),
    kind TEXT NOT NULL CHECK (kind IN ('human','model','rule')),
    agent_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    CHECK (kind = 'human' OR agent_artifact_id IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS l5_review (
    review_id INTEGER PRIMARY KEY,
    finding_id INTEGER NOT NULL REFERENCES l3_finding(finding_id),
    reviewer_id INTEGER NOT NULL REFERENCES l5_reviewer(reviewer_id),
    UNIQUE (finding_id, reviewer_id)
);
-- A corrected proposition or changed cohort is a successor finding, not an
-- in-place rewrite of what a reviewer saw.
CREATE TRIGGER IF NOT EXISTS l5_protect_proposition BEFORE UPDATE ON l3_finding
WHEN EXISTS (SELECT 1 FROM l5_review WHERE finding_id=OLD.finding_id)
BEGIN SELECT RAISE(ABORT,'Reviewed finding is frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_protect_cohort_insert BEFORE INSERT ON l3_finding_round
WHEN EXISTS (SELECT 1 FROM l5_review WHERE finding_id=NEW.finding_id)
BEGIN SELECT RAISE(ABORT,'Reviewed cohort is frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_protect_evidence_insert BEFORE INSERT ON l3_evidence
WHEN EXISTS (SELECT 1 FROM l5_review WHERE finding_id=NEW.finding_id)
BEGIN SELECT RAISE(ABORT,'Reviewed evidence is frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_protect_cohort_update BEFORE UPDATE ON l3_finding_round
WHEN EXISTS (SELECT 1 FROM l5_review WHERE finding_id IN (OLD.finding_id,NEW.finding_id))
BEGIN SELECT RAISE(ABORT,'Reviewed cohort is frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_protect_cohort_delete BEFORE DELETE ON l3_finding_round
WHEN EXISTS (SELECT 1 FROM l5_review WHERE finding_id=OLD.finding_id)
BEGIN SELECT RAISE(ABORT,'Reviewed cohort is frozen'); END;
CREATE TABLE IF NOT EXISTS l5_annotation (
    review_id INTEGER NOT NULL REFERENCES l5_review(review_id),
    revision INTEGER NOT NULL CHECK (typeof(revision) = 'integer' AND revision > 0),
    verdict TEXT NOT NULL CHECK (verdict IN ('confirm','reject','modify','abstain')),
    rationale TEXT NOT NULL CHECK (length(trim(rationale)) > 0),
    replacement_text TEXT,
    rubric_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (review_id, revision),
    CHECK ((verdict='modify' AND replacement_text IS NOT NULL AND length(trim(replacement_text))>0)
        OR (verdict<>'modify' AND replacement_text IS NULL))
);
CREATE TRIGGER IF NOT EXISTS l5_revision_guard BEFORE INSERT ON l5_annotation
WHEN NEW.revision <> (
    SELECT coalesce(max(revision),0)+1 FROM l5_annotation WHERE review_id=NEW.review_id
)
BEGIN SELECT RAISE(ABORT,'Append the next revision for this review'); END;
CREATE VIEW IF NOT EXISTS l5_current_review AS
SELECT r.finding_id, u.reviewer_key, u.kind AS reviewer_kind, a.*
FROM l5_review r JOIN l5_reviewer u USING (reviewer_id)
JOIN l5_annotation a USING (review_id)
WHERE NOT EXISTS (
    SELECT 1 FROM l5_annotation n WHERE n.review_id=a.review_id AND n.revision>a.revision
);

-- Pin the exact human revision and reproducible input, target and transform.
-- Later corrections do not alter previously released examples.
CREATE TABLE IF NOT EXISTS l5_training_example (
    example_id INTEGER PRIMARY KEY,
    review_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    input_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    target_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    build_spec_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    FOREIGN KEY (review_id,revision) REFERENCES l5_annotation(review_id,revision),
    UNIQUE (review_id,revision,input_artifact_id,build_spec_artifact_id)
);
CREATE TRIGGER IF NOT EXISTS l5_human_label BEFORE INSERT ON l5_training_example
WHEN NOT EXISTS (
    SELECT 1 FROM l5_current_review a WHERE a.review_id=NEW.review_id
      AND a.revision=NEW.revision AND a.reviewer_kind='human' AND a.verdict<>'abstain'
)
BEGIN SELECT RAISE(ABORT,'Require current, non-abstaining human review'); END;

-- Freeze the complete match footprint, not just the first supporting round.
CREATE TABLE IF NOT EXISTS l5_example_match (
    example_id INTEGER NOT NULL REFERENCES l5_training_example(example_id),
    match_id INTEGER NOT NULL REFERENCES l1_match(match_id),
    PRIMARY KEY (example_id,match_id)
);
CREATE TRIGGER IF NOT EXISTS l5_capture_matches AFTER INSERT ON l5_training_example
BEGIN
    INSERT INTO l5_example_match (example_id,match_id)
    SELECT DISTINCT NEW.example_id, m.match_id
    FROM l5_review v JOIN l3_finding_round f ON v.finding_id=f.finding_id
    JOIN l1_round r ON r.round_id=f.round_id
    JOIN l1_match_map m ON m.match_map_id=r.match_map_id
    WHERE v.review_id=NEW.review_id;
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM l5_example_match x WHERE x.example_id=NEW.example_id
    ) THEN RAISE(ABORT,'Example has no canonical match footprint') END;
END;

CREATE TABLE IF NOT EXISTS l5_release (
    release_id INTEGER PRIMARY KEY,
    release_key TEXT NOT NULL UNIQUE CHECK (length(trim(release_key)) > 0),
    holdout TEXT NOT NULL CHECK (holdout IN ('match','team')),
    split_spec_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id)
);
CREATE TABLE IF NOT EXISTS l5_release_match (
    release_id INTEGER NOT NULL REFERENCES l5_release(release_id),
    match_id INTEGER NOT NULL REFERENCES l1_match(match_id),
    split TEXT NOT NULL CHECK (split IN ('train','validation','test')),
    PRIMARY KEY (release_id,match_id)
);
CREATE TABLE IF NOT EXISTS l5_release_example (
    release_id INTEGER NOT NULL REFERENCES l5_release(release_id),
    example_id INTEGER NOT NULL REFERENCES l5_training_example(example_id),
    PRIMARY KEY (release_id,example_id)
);
CREATE TABLE IF NOT EXISTS l5_publication (
    release_id INTEGER PRIMARY KEY REFERENCES l5_release(release_id),
    manifest_artifact_id INTEGER NOT NULL UNIQUE REFERENCES l0_artifact(artifact_id),
    published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TRIGGER IF NOT EXISTS l5_no_late_footprint BEFORE INSERT ON l5_example_match
WHEN EXISTS (SELECT 1 FROM l5_release_example WHERE example_id=NEW.example_id)
BEGIN SELECT RAISE(ABORT,'Released example footprint is frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_split_guard BEFORE INSERT ON l5_release_match
BEGIN
    SELECT CASE WHEN EXISTS (SELECT 1 FROM l5_publication WHERE release_id=NEW.release_id)
        THEN RAISE(ABORT,'Published release') END;
    SELECT CASE WHEN (SELECT holdout FROM l5_release WHERE release_id=NEW.release_id)='team'
        AND ((SELECT count(DISTINCT team_id) FROM l1_match_team WHERE match_id=NEW.match_id)<>2
        OR EXISTS (
            SELECT 1 FROM l1_match_team a JOIN l1_match_team b USING (team_id)
            JOIN l5_release_match s ON s.match_id=b.match_id
            WHERE a.match_id=NEW.match_id AND s.release_id=NEW.release_id AND s.split<>NEW.split
        )) THEN RAISE(ABORT,'Team missing or already assigned to another split') END;
END;
CREATE TRIGGER IF NOT EXISTS l5_keep_teams_update BEFORE UPDATE ON l1_match_team
WHEN EXISTS (SELECT 1 FROM l5_release_match s JOIN l5_release USING (release_id)
    WHERE s.match_id=OLD.match_id AND holdout='team')
BEGIN SELECT RAISE(ABORT,'Team holdout assignments are frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_keep_teams_delete BEFORE DELETE ON l1_match_team
WHEN EXISTS (SELECT 1 FROM l5_release_match s JOIN l5_release USING (release_id)
    WHERE s.match_id=OLD.match_id AND holdout='team')
BEGIN SELECT RAISE(ABORT,'Team holdout assignments are frozen'); END;
CREATE TRIGGER IF NOT EXISTS l5_example_guard BEFORE INSERT ON l5_release_example
WHEN EXISTS (SELECT 1 FROM l5_publication WHERE release_id=NEW.release_id)
OR NOT EXISTS (
    SELECT count(*) FROM l5_example_match x LEFT JOIN l5_release_match s
      ON x.match_id=s.match_id AND s.release_id=NEW.release_id
    WHERE x.example_id=NEW.example_id
    HAVING count(*)=count(s.match_id) AND count(DISTINCT s.split)=1
)
BEGIN SELECT RAISE(ABORT,'Published release, unassigned match or example spanning splits'); END;

CREATE VIEW IF NOT EXISTS l5_example_split AS
SELECT DISTINCT e.release_id, e.example_id, s.split
FROM l5_release_example e JOIN l5_example_match x USING (example_id)
JOIN l5_release_match s USING (release_id,match_id);
CREATE TRIGGER IF NOT EXISTS l5_publish_guard BEFORE INSERT ON l5_publication
WHEN NOT EXISTS (SELECT 1 FROM l5_release_example WHERE release_id=NEW.release_id)
OR EXISTS (
    SELECT 1 FROM l5_release_match s WHERE s.release_id=NEW.release_id AND NOT EXISTS (
        SELECT 1 FROM l5_release_example e JOIN l5_example_match x USING (example_id)
        WHERE e.release_id=s.release_id AND x.match_id=s.match_id
    )
)
BEGIN SELECT RAISE(ABORT,'Release is empty or has matches without examples'); END;

-- One immutable run against one published split; the run spec pins code,
-- model settings, environment, random seeds and metric definitions.
CREATE TABLE IF NOT EXISTS l5_evaluation (
    evaluation_id INTEGER PRIMARY KEY,
    release_id INTEGER NOT NULL REFERENCES l5_publication(release_id),
    split TEXT NOT NULL CHECK (split IN ('validation','test')),
    model_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    run_spec_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    predictions_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TRIGGER IF NOT EXISTS l5_eval_guard BEFORE INSERT ON l5_evaluation
WHEN NOT EXISTS (
    SELECT 1 FROM l5_example_split WHERE release_id=NEW.release_id AND split=NEW.split
)
BEGIN SELECT RAISE(ABORT,'Cannot evaluate an empty split'); END;
CREATE TABLE IF NOT EXISTS l5_score (
    evaluation_id INTEGER NOT NULL REFERENCES l5_evaluation(evaluation_id),
    metric_key TEXT NOT NULL CHECK (length(trim(metric_key)) > 0),
    value REAL CHECK (value IS NULL OR typeof(value) IN ('real','integer')),
    scored INTEGER NOT NULL CHECK (typeof(scored)='integer' AND scored>=0),
    abstained INTEGER NOT NULL CHECK (typeof(abstained)='integer' AND abstained>=0),
    PRIMARY KEY (evaluation_id,metric_key),
    CHECK ((scored=0)=(value IS NULL))
);
CREATE TRIGGER IF NOT EXISTS l5_denominator_guard BEFORE INSERT ON l5_score
WHEN NEW.scored + NEW.abstained <> (
    SELECT count(*) FROM l5_evaluation e JOIN l5_example_split x USING (release_id,split)
    WHERE e.evaluation_id=NEW.evaluation_id
)
BEGIN SELECT RAISE(ABORT,'Metric must account for every example in this split'); END;

-- Append-only metadata. Corrections get new IDs or annotation revisions.
CREATE TRIGGER IF NOT EXISTS l4_stream_no_update BEFORE UPDATE ON l4_stream
BEGIN SELECT RAISE(ABORT,'l4_stream is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l4_stream_no_delete BEFORE DELETE ON l4_stream
BEGIN SELECT RAISE(ABORT,'l4_stream is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l4_segment_no_update BEFORE UPDATE ON l4_segment
BEGIN SELECT RAISE(ABORT,'l4_segment is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l4_segment_no_delete BEFORE DELETE ON l4_segment
BEGIN SELECT RAISE(ABORT,'l4_segment is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_reviewer_no_update BEFORE UPDATE ON l5_reviewer
BEGIN SELECT RAISE(ABORT,'l5_reviewer is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_reviewer_no_delete BEFORE DELETE ON l5_reviewer
BEGIN SELECT RAISE(ABORT,'l5_reviewer is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_review_no_update BEFORE UPDATE ON l5_review
BEGIN SELECT RAISE(ABORT,'l5_review is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_review_no_delete BEFORE DELETE ON l5_review
BEGIN SELECT RAISE(ABORT,'l5_review is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_annotation_no_update BEFORE UPDATE ON l5_annotation
BEGIN SELECT RAISE(ABORT,'l5_annotation is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_annotation_no_delete BEFORE DELETE ON l5_annotation
BEGIN SELECT RAISE(ABORT,'l5_annotation is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_training_example_no_update BEFORE UPDATE ON l5_training_example
BEGIN SELECT RAISE(ABORT,'l5_training_example is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_training_example_no_delete BEFORE DELETE ON l5_training_example
BEGIN SELECT RAISE(ABORT,'l5_training_example is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_example_match_no_update BEFORE UPDATE ON l5_example_match
BEGIN SELECT RAISE(ABORT,'l5_example_match is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_example_match_no_delete BEFORE DELETE ON l5_example_match
BEGIN SELECT RAISE(ABORT,'l5_example_match is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_release_no_update BEFORE UPDATE ON l5_release
BEGIN SELECT RAISE(ABORT,'l5_release is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_release_no_delete BEFORE DELETE ON l5_release
BEGIN SELECT RAISE(ABORT,'l5_release is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_release_match_no_update BEFORE UPDATE ON l5_release_match
BEGIN SELECT RAISE(ABORT,'l5_release_match is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_release_match_no_delete BEFORE DELETE ON l5_release_match
BEGIN SELECT RAISE(ABORT,'l5_release_match is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_release_example_no_update BEFORE UPDATE ON l5_release_example
BEGIN SELECT RAISE(ABORT,'l5_release_example is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_release_example_no_delete BEFORE DELETE ON l5_release_example
BEGIN SELECT RAISE(ABORT,'l5_release_example is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_publication_no_update BEFORE UPDATE ON l5_publication
BEGIN SELECT RAISE(ABORT,'l5_publication is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_publication_no_delete BEFORE DELETE ON l5_publication
BEGIN SELECT RAISE(ABORT,'l5_publication is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_evaluation_no_update BEFORE UPDATE ON l5_evaluation
BEGIN SELECT RAISE(ABORT,'l5_evaluation is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_evaluation_no_delete BEFORE DELETE ON l5_evaluation
BEGIN SELECT RAISE(ABORT,'l5_evaluation is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_score_no_update BEFORE UPDATE ON l5_score
BEGIN SELECT RAISE(ABORT,'l5_score is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l5_score_no_delete BEFORE DELETE ON l5_score
BEGIN SELECT RAISE(ABORT,'l5_score is append-only'); END;
COMMIT;
