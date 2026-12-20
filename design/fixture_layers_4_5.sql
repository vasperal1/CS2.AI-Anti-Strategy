-- Load after fixture_layers_0_1.sql and fixture_layers_2_3.sql.
-- All content is synthetic. The hashes stand in for external files; the
-- evaluation score tests bookkeeping only. No model has been trained here.
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
BEGIN;
CREATE TEMP TABLE _l45_check (case_name TEXT, passed INTEGER NOT NULL CHECK (passed=1));
WITH RECURSIVE ids(i) AS (SELECT 4000 UNION ALL SELECT i+1 FROM ids WHERE i<4012)
INSERT INTO l0_artifact (artifact_id,sha256,byte_size,media_type,recorded_at)
SELECT i, printf('%064x',i), 128,
       CASE i WHEN 4001 THEN 'application/vnd.apache.parquet' ELSE 'application/json' END,
       '2026-12-10T12:00:00Z' FROM ids;

INSERT INTO l0_parse_output VALUES (1,'movement',4001);
INSERT INTO l4_stream VALUES
    (1,1,1,'movement:actor-1:v1','movement',8,4000,NULL,NULL),
    (2,1,1,'inputs:actor-1:v1','inputs',NULL,4000,NULL,NULL),
    (3,1,NULL,'spatial:all:v1','spatial',8,4000,4002,NULL);
INSERT INTO l4_segment VALUES
    (1,1000,1016,3,4001,'row_group=0;rows=0:3',NULL),
    (1,1024,1031,0,NULL,NULL,'sample unavailable'),
    (1,1032,1040,2,4001,'row_group=0;rows=3:5',NULL),
    (2,1000,4900,0,NULL,NULL,'source did not expose input state');
INSERT INTO _l45_check SELECT 'Five samples and one known gap, native clock',
    samples=5 AND documented_gaps=1 AND documented_gap_ticks=8 AND clock_id=1
FROM l4_coverage WHERE stream_id=1;
INSERT INTO _l45_check SELECT 'Unassessed and missing are distinct',
    (SELECT documented_gaps FROM l4_coverage WHERE stream_id=3)=0 AND
    (SELECT documented_gaps FROM l4_coverage WHERE stream_id=2)=1;

INSERT INTO l5_reviewer VALUES (1,'synthetic-reviewer','human',NULL),
                               (2,'synthetic-model','model',4009);
INSERT INTO l5_review VALUES (1,1,1),(2,2,1),(3,1,2);
INSERT INTO l5_annotation
    (review_id,revision,verdict,rationale,replacement_text,rubric_artifact_id,created_at)
VALUES
    (1,1,'confirm','Initial impression',NULL,4002,'2026-12-10T12:01:00Z'),
    (1,2,'reject','Presence alone does not establish intent',NULL,4002,'2026-12-10T12:02:00Z'),
    (1,3,'modify','State the observed event only','Qualifying samples show presence, not commitment.',4002,'2026-12-10T12:03:00Z'),
    (2,1,'confirm','Reviewed the synthetic sample window',NULL,4002,'2026-12-10T12:04:00Z'),
    (3,1,'confirm','Synthetic model suggestion',NULL,4002,'2026-12-10T12:05:00Z');
INSERT INTO _l45_check SELECT 'Three retained revisions, one current human modification',
    (SELECT count(*) FROM l5_annotation WHERE review_id=1)=3 AND
    (SELECT count(*) FROM l5_current_review WHERE finding_id=1 AND reviewer_kind='human'
        AND verdict='modify' AND revision=3 AND replacement_text IS NOT NULL)=1;

INSERT INTO l5_training_example VALUES (1,1,3,4003,4004,4005),(2,2,1,4006,4007,4005);
INSERT INTO _l45_check SELECT 'The aggregate inherits all matching matches',
    (SELECT count(*) FROM l5_example_match WHERE example_id=1)=8 AND
    (SELECT count(*) FROM l5_example_match WHERE example_id=2)=1;

-- First release: all eight matches held out together for one evaluation-only
-- fixture. This is not a claim that there is a train/test benchmark.
INSERT INTO l5_release VALUES
    (1,'synthetic-evaluation-v1','match',4008),
    (2,'synthetic-split-guard','match',4008),
    (3,'synthetic-team-guard','team',4008);
INSERT INTO l5_release_match SELECT 1,match_id,'test' FROM l5_example_match WHERE example_id=1;
INSERT INTO l5_release_example VALUES (1,1),(1,2);
INSERT INTO l5_publication (release_id,manifest_artifact_id) VALUES (1,4010);
INSERT INTO l5_evaluation (evaluation_id,release_id,split,model_artifact_id,
                          run_spec_artifact_id,predictions_artifact_id)
VALUES (1,1,'test',4009,4011,4012);
INSERT INTO l5_score VALUES (1,'toy-accuracy',1.0,1,1);
INSERT INTO _l45_check SELECT 'A multi-match example counts once, not eight times',
    (SELECT count(*) FROM l5_example_split WHERE release_id=1 AND split='test')=2 AND
    (SELECT scored+abstained FROM l5_score WHERE evaluation_id=1)=2;

-- Second release: match 1 is isolated from matches 2–8. Only example 2 fits.
INSERT INTO l5_release_match
SELECT 2,match_id,CASE match_id WHEN 1 THEN 'train' ELSE 'test' END
FROM l5_example_match WHERE example_id=1;
INSERT INTO l5_release_example VALUES (2,2);
-- Match 2 shares a team with match 1; check_layers_4_5.py tests the rejection.
INSERT INTO l5_release_match VALUES (3,1,'train');
DROP TABLE _l45_check;
COMMIT;
