-- Synthetic acceptance scenario. Run once AFTER fixture_layers_0_1.sql.
-- Source events, method/config artifacts and all results are invented test data.
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TEMP TABLE _l23_check (label TEXT, ok INTEGER NOT NULL CHECK (ok = 1));

-- Different native rows, even of the SAME type at the SAME tick, survive.
-- A second recording of the first event is a third assertion, not a third event.
INSERT INTO l2_source_event VALUES
    (1,1,'events',1,'/hits/0','player_hurt','recorded',1,1600,NULL),
    (2,1,'events',1,'/hits/1','player_hurt','recorded',1,1600,NULL),
    (3,2,'events',2,'/damage/5','damage','recorded',2,10530,NULL);
INSERT INTO l2_source_participant VALUES (1,1,1,'affected'), (2,3,2,'affected');
INSERT INTO l2_round_binding VALUES (1,1,1), (1,2,2);
INSERT INTO l2_event VALUES (1,1,'evt-001','damage',NULL), (2,1,'evt-002','damage',NULL);
INSERT INTO l2_participant VALUES (1,1,1,'affected');
INSERT INTO l0_artifact VALUES
    (50,printf('%064x',50),10,'text/plain','2026-12-10T00:00:00Z'),
    (51,printf('%064x',51),11,'application/json','2026-12-10T00:00:00Z'),
    (52,printf('%064x',52),12,'application/json','2026-12-10T00:00:00Z'),
    (53,printf('%064x',53),13,'application/json','2026-12-10T00:00:00Z');
INSERT INTO l0_map_geometry VALUES (1,1,53,'test-frame','fixture','synthetic xyz');
INSERT INTO l2_event_position VALUES (1,'affected',1,10.0,20.0,30.0);
INSERT INTO l2_event_assertion VALUES
    (1,1,1,1,1,'supports',52), (2,2,1,1,1,'supports',52), (1,3,1,2,2,'supports',52);
INSERT INTO _l23_check
SELECT 'same tick, same kind, two native events', count(*) = 2
FROM l2_source_event WHERE parse_run_id = 1 AND native_tick = 1600 AND raw_kind = 'player_hurt';
INSERT INTO _l23_check
SELECT 'three source assertions, two canonical events', count(*) = 3 AND count(DISTINCT event_id) = 2
FROM l2_event_assertion;

-- Add seven source runs for matches 2..8; match 1 already has two runs.
CREATE TEMP TABLE _l23_runs (run INTEGER PRIMARY KEY, m INTEGER);
INSERT INTO _l23_runs VALUES (3,2),(4,3),(5,4),(6,5),(7,6),(8,7),(9,8);
INSERT INTO l0_artifact SELECT 100+run,printf('%064x',100+run),128,'application/x-cs2-demo',
    '2026-12-10T00:00:00Z' FROM _l23_runs;
INSERT INTO l0_artifact SELECT 200+run,printf('%064x',200+run),32,'application/json',
    '2026-12-10T00:00:00Z' FROM _l23_runs;
INSERT INTO l0_demo_file SELECT run,100+run,'PBDEMS2' FROM _l23_runs;
INSERT INTO l0_parse_run(parse_run_id,run_key,parser_version_id,input_artifact_id,started_at,finished_at,status)
SELECT run,'test-run-'||run,1,100+run,'2026-12-10T00:01:00Z','2026-12-10T00:01:05Z','succeeded'
FROM _l23_runs;
INSERT INTO l0_parse_output SELECT run,'events',200+run FROM _l23_runs;
INSERT INTO l0_context_claim SELECT run,run,'events','/header',run,1,1 FROM _l23_runs;
INSERT INTO l0_tick_clock SELECT run,run,'demo','demo_tick',64,1 FROM _l23_runs;
INSERT INTO l1_match SELECT m,'2026-12-10T00:00:00Z','Synthetic '||m FROM _l23_runs WHERE m > 2;
INSERT INTO l1_match_map SELECT m,m,1,1 FROM _l23_runs WHERE m > 2;
INSERT INTO l1_source_match SELECT run,run,'match:'||m,'/match' FROM _l23_runs;
INSERT INTO l1_source_map SELECT run,run,run,'map:'||m,'de_mirage','/map' FROM _l23_runs;
INSERT INTO l1_resolution_decision(decision_id,decided_at,decided_by,method,rationale)
SELECT 70+run,'2026-12-10T00:02:00Z','test','synthetic','Map mapping' FROM _l23_runs;
INSERT INTO l1_recording_resolution SELECT run,70+run,m,'accepted' FROM _l23_runs;
INSERT INTO l1_match_resolution SELECT run,70+run,m,'accepted' FROM _l23_runs;
INSERT INTO l1_map_resolution SELECT run,70+run,m,'accepted' FROM _l23_runs;
WITH RECURSIVE ids(i) AS (VALUES (4) UNION ALL SELECT i+1 FROM ids WHERE i<15)
INSERT INTO l1_round SELECT i,1+i/2,1+i%2 FROM ids;
CREATE TEMP TABLE _l23_cohort AS
SELECT r.round_id AS rid, r.round_number AS num,
       CASE WHEN r.match_map_id = 1 THEN 1 ELSE r.match_map_id+1 END AS run,
       CASE WHEN r.round_id = 1 THEN 1 ELSE r.round_id+1 END AS sr,
       CASE WHEN r.round_id = 1 THEN 1 ELSE 100+r.round_id END AS decision,
       1000+5000*(r.round_number-1) AS t
FROM l1_round r WHERE r.round_id BETWEEN 1 AND 15;
INSERT INTO l1_source_round
SELECT sr,run,run,run,'r:'||rid,num,t,t+3900,'/rounds/'||num FROM _l23_cohort WHERE rid > 1;
INSERT INTO l1_resolution_decision(decision_id,decided_at,decided_by,method,rationale)
SELECT decision,'2026-12-10T00:03:00Z','test','synthetic','Round mapping'
FROM _l23_cohort WHERE rid > 1;
INSERT INTO l1_round_resolution
SELECT sr,decision,rid,'accepted' FROM _l23_cohort WHERE rid > 1;
INSERT INTO l2_round_binding
SELECT rid,sr,decision FROM _l23_cohort WHERE rid > 1;

INSERT INTO l3_method VALUES (1,'toy-presence','1.0.0',50);
INSERT INTO l3_calculation VALUES (1,'synthetic-calculation',1,51,'2026-12-10T00:04:00Z');
INSERT INTO l3_calculation_input SELECT 1,parse_run_id FROM l0_parse_run WHERE parse_run_id BETWEEN 1 AND 9;
INSERT INTO l3_finding VALUES
    (1,1,'example-pattern','inferred_pattern','At least one qualifying sample in the defined window'),
    (2,1,'example-encounter','encounter','Recorded contact during the reviewed window');
INSERT INTO l3_finding_round
SELECT rid,1,
    CASE WHEN rid <= 8 THEN 'observed' WHEN rid <= 13 THEN 'not_observed' ELSE 'unknown' END,
    CASE WHEN rid <= 8 THEN 'partial' WHEN rid <= 13 THEN 'complete'
         WHEN rid = 14 THEN 'disputed' ELSE 'missing' END,
    CASE WHEN rid = 14 THEN 'Source conflict' WHEN rid = 15 THEN 'Missing samples' END
FROM _l23_cohort;
INSERT INTO l3_finding_round VALUES (1,2,'observed','partial',NULL);
INSERT INTO l3_evidence
SELECT rid,1,rid,1,run,'events',sr,decision,run,t,t+100,
       CASE WHEN rid BETWEEN 9 AND 13 THEN 'refutes' ELSE 'supports' END,
       CASE WHEN rid BETWEEN 9 AND 13 THEN 'coverage' ELSE 'samples' END,
       '/rounds/'||num||'/samples',NULL,NULL
FROM _l23_cohort WHERE rid < 15;
INSERT INTO l3_evidence VALUES
    (15,1,14,1,9,'events',15,114,9,1000,1100,'refutes','samples','/alternate/1',NULL,NULL),
    (16,1,1,1,2,'events',2,2,2,9930,10030,'supports','samples','/rounds/0/samples',NULL,NULL),
    (20,2,1,1,1,'events',1,1,1,1500,1700,'supports','event','/hits/0',1,1);
INSERT INTO l3_encounter VALUES (1,2,1,20,'contact');
INSERT INTO l3_encounter_participant VALUES (1,1,1,'affected');
INSERT INTO l3_statistic VALUES (1,1,'presence-rate','15 synthetic rounds across 8 matches');
INSERT INTO _l23_check
SELECT '15 rounds across 8 matches; duplicate evidence adds no votes',
       count(*)=1 AND max(eligible_rounds)=15 AND max(matches)=8 AND max(numerator)=8
       AND max(denominator)=13 AND max(unknown_rounds)=2
FROM l3_statistic_summary WHERE statistic_id = 1;
INSERT INTO _l23_check
SELECT 'statistic to code, config, input runs, native clocks and proof',
       count(DISTINCT e.parse_run_id)=9 AND count(DISTINCT e.evidence_id)=16
       AND min(m.code_artifact_id)=50 AND min(c.config_artifact_id)=51
FROM l3_statistic s JOIN l3_finding f USING (finding_id)
JOIN l3_calculation c USING (calculation_id) JOIN l3_method m USING (method_id)
JOIN l3_evidence e USING (finding_id,calculation_id)
JOIN l3_calculation_input ci USING (calculation_id,parse_run_id)
JOIN l0_tick_clock tc USING (parse_run_id,clock_id) WHERE s.statistic_id = 1;
INSERT INTO _l23_check
SELECT 'nine parse runs trace to nine source hashes with build and map context',
       count(DISTINCT a.sha256)=9 AND count(DISTINCT cx.game_build_id)=1
       AND count(DISTINCT cx.map_version_id)=1
FROM l3_calculation_input i JOIN l0_context_claim cx USING (parse_run_id)
JOIN l0_demo_file df USING (demo_file_id) JOIN l0_artifact a USING (artifact_id)
WHERE i.calculation_id=1;
INSERT INTO _l23_check
SELECT 'encounter pin reaches event geometry version', count(*) = 1
FROM l3_encounter c JOIN l3_evidence e USING (evidence_id)
JOIN l2_event_position p USING (event_id) JOIN l0_map_geometry g USING (geometry_id)
JOIN l0_context_claim cx USING (parse_run_id,output_key,map_version_id)
WHERE c.encounter_id=1 AND g.artifact_id=53;
-- A later decision invalidates the live score, not the original citation.
SAVEPOINT withdraw;
INSERT INTO l1_resolution_decision(decision_id,decided_at,decided_by,method,rationale)
VALUES (116,'2026-12-10T00:05:00Z','test','manual','Withdraw one mapping');
INSERT INTO l1_round_resolution VALUES (1,116,NULL,'unresolved');
INSERT INTO _l23_check
SELECT 'stale decision now unknown, old pin retained',
       (SELECT result FROM l3_scored_round WHERE finding_id=2 AND round_id=1)='unknown'
       AND EXISTS(SELECT 1 FROM l3_evidence WHERE evidence_id=20);
ROLLBACK TO withdraw;
RELEASE withdraw;
DROP TABLE _l23_runs;
DROP TABLE _l23_cohort;
DROP TABLE _l23_check;
COMMIT;
