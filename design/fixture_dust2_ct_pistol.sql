-- SYNTHETIC acceptance fixture, not actual demo data or a prediction.
-- Load after layers_0_1.sql, layers_2_3.sql, and dust2_ct_pistol.sql.
-- 5 recordings, 4 logical Dust II match maps, 4 unique Team A CT pistols.
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TEMP TABLE _dust2_file (
    file_id INTEGER PRIMARY KEY, match_map_id INTEGER NOT NULL, clock_kind TEXT NOT NULL
);
INSERT INTO _dust2_file VALUES
    (101, 101, 'demo_tick'), (102, 102, 'demo_tick'), (103, 103, 'demo_tick'),
    (104, 104, 'demo_tick'), (105, 101, 'server_tick');

INSERT INTO l0_artifact (artifact_id, sha256, byte_size, media_type, recorded_at)
SELECT 10000 + file_id, printf('%064x', 10000 + file_id), 1000 + file_id,
       'application/x-cs2-demo', '2026-11-01T00:00:00Z' FROM _dust2_file
UNION ALL
SELECT 20000 + file_id, printf('%064x', 20000 + file_id), 200 + file_id,
       'application/json', '2026-11-01T00:00:01Z' FROM _dust2_file
UNION ALL
SELECT 901, printf('%064x', 901), 32, 'text/plain', '2026-11-01T00:00:01Z'
UNION ALL
SELECT 902, printf('%064x', 902), 33, 'application/json', '2026-11-01T00:00:01Z';
INSERT INTO l0_demo_file (demo_file_id, artifact_id, encoding)
SELECT file_id, 10000 + file_id, 'PBDEMS2' FROM _dust2_file;
INSERT INTO l0_artifact_location (artifact_id, locator)
SELECT 10000 + file_id, printf('fixture:dust2/recording-%d.dem', file_id) FROM _dust2_file;

-- Safe alongside the independent Mirage fixture.
INSERT OR IGNORE INTO l0_game (game_id, game_key) VALUES (101, 'cs2');
INSERT INTO l0_map (map_id, game_id, map_key)
SELECT 101, game_id, 'de_dust2' FROM l0_game WHERE game_key = 'cs2';
INSERT INTO l0_map_version VALUES (101, 101, 'synthetic-dust2-map', NULL);
INSERT INTO l0_game_build (game_build_id, game_id, build_key)
SELECT 101, game_id, 'synthetic-dust2-build' FROM l0_game WHERE game_key = 'cs2';
INSERT INTO l0_parser VALUES (101, 'synthetic-dust2-source', NULL);
INSERT INTO l0_parser_version VALUES (101, 101, 'synthetic-1', NULL, NULL);
INSERT INTO l0_parse_run
    (parse_run_id, run_key, parser_version_id, input_artifact_id, started_at, finished_at, status)
SELECT file_id, printf('dust2-fixture-run-%d', file_id), 101, 10000 + file_id,
       '2026-11-01T00:00:02Z', '2026-11-01T00:00:03Z', 'succeeded'
FROM _dust2_file;
INSERT INTO l0_parse_output SELECT file_id, 'snapshot', 20000 + file_id FROM _dust2_file;
INSERT INTO l0_tick_clock
SELECT file_id, file_id, 'synthetic-native', clock_kind, 64, 1 FROM _dust2_file;
INSERT INTO l0_context_claim
SELECT file_id, file_id, 'snapshot', '/header', file_id, 101, 101 FROM _dust2_file;

CREATE TEMP TABLE _dust2_match
    (match_id INTEGER PRIMARY KEY, target_slot INTEGER NOT NULL, starts_ct INTEGER NOT NULL, date TEXT NOT NULL);
INSERT INTO _dust2_match VALUES
    (101, 1, 1, '2026-11-02T20:00:00Z'), (102, 2, 0, '2026-11-05T20:00:00Z'),
    (103, 2, 1, '2026-11-12T20:00:00Z'), (104, 1, 0, '2026-11-15T20:00:00Z');
INSERT INTO l1_team VALUES (101, 'Team A (synthetic)'), (102, 'Opponent (synthetic)');
INSERT INTO l1_match
SELECT match_id, date, printf('Synthetic Dust II match %d', match_id) FROM _dust2_match;
INSERT INTO l1_match_team
SELECT match_id, target_slot, 101 FROM _dust2_match
UNION ALL SELECT match_id, 3 - target_slot, 102 FROM _dust2_match;
INSERT INTO l1_match_map SELECT match_id, match_id, 101, 1 FROM _dust2_match;
WITH numbers(n) AS (VALUES (1), (2), (13))
INSERT INTO l1_round SELECT match_id * 100 + n, match_id, n FROM _dust2_match CROSS JOIN numbers;
WITH ct AS (
    SELECT round_id, CASE WHEN starts_ct = (round_number < 13)
                         THEN target_slot ELSE 3 - target_slot END AS ct_slot
    FROM l1_round JOIN _dust2_match ON match_id = match_map_id
)
INSERT INTO l1_round_team SELECT round_id, 'CT', ct_slot FROM ct
UNION ALL SELECT round_id, 'T', 3 - ct_slot FROM ct;
INSERT INTO l1_pistol_designation (round_id, regulation_half, ruleset_key, source_locator)
SELECT round_id, CASE round_number WHEN 1 THEN 1 ELSE 2 END,
       'fixture-mr12', printf('fixture:rounds/%d', round_id)
FROM l1_round JOIN _dust2_match ON match_id = match_map_id
WHERE round_number IN (1, 13);

INSERT INTO l1_resolution_decision
    (decision_id, decided_at, decided_by, method, rationale, evidence_artifact_id)
SELECT 1000 + file_id, '2026-11-16T00:02:00Z', 'fixture-reviewer', 'manual',
       CASE file_id WHEN 105 THEN 'Alternate capture reviewed as the same logical match map as recording 101'
            ELSE 'Synthetic match identity and round links reviewed' END, 20000 + file_id
FROM _dust2_file;
INSERT INTO l1_recording_resolution
SELECT file_id, 1000 + file_id, match_map_id, 'accepted' FROM _dust2_file;
INSERT INTO l1_source_match
SELECT file_id, file_id, printf('captured-match-%d', file_id), '/match' FROM _dust2_file;
INSERT INTO l1_match_resolution
SELECT file_id, 1000 + file_id, match_map_id, 'accepted' FROM _dust2_file;
INSERT INTO l1_source_map
SELECT file_id, file_id, file_id, printf('captured-map-%d', file_id), 'de_dust2', '/map'
FROM _dust2_file;
INSERT INTO l1_map_resolution
SELECT file_id, 1000 + file_id, match_map_id, 'accepted' FROM _dust2_file;

CREATE TEMP VIEW _dust2_run_round AS
SELECT file_id, round_id, round_number, file_id * 100 + round_number AS source_round_id,
       1000 * file_id + 10000 * round_number AS native_start
FROM _dust2_file JOIN l1_round USING (match_map_id);
INSERT INTO l1_source_round
SELECT source_round_id, file_id, file_id, file_id, printf('r%d', round_number), round_number,
       native_start, native_start + 3000, printf('/rounds/%d', round_number)
FROM _dust2_run_round;
INSERT INTO l1_round_resolution
SELECT source_round_id, 1000 + file_id, round_id, 'accepted' FROM _dust2_run_round;
INSERT INTO l2_round_binding
SELECT round_id, source_round_id, 1000 + file_id FROM _dust2_run_round;

-- Team A changes roster; identity in the earlier maps is not rewritten.
INSERT INTO l1_player VALUES
    (101, 'Rook (synthetic)'), (102, 'Nova (synthetic)'),
    (103, 'Kite (synthetic)'), (104, 'Cinder (synthetic)'), (105, 'Fable (synthetic)');
INSERT INTO l1_team_membership
    (membership_id, player_id, team_id, roster_role, valid_from_unix, valid_until_unix, decision_id)
VALUES
    (101, 101, 101, 'player', unixepoch('2026-11-01'), NULL, 1101),
    (102, 102, 101, 'player', unixepoch('2026-11-01'), unixepoch('2026-11-10'), 1101),
    (103, 103, 101, 'player', unixepoch('2026-11-10'), NULL, 1103),
    (104, 104, 102, 'player', unixepoch('2026-11-01'), NULL, 1101),
    (105, 105, 102, 'player', unixepoch('2026-11-01'), NULL, 1101);
INSERT INTO l1_appearance (appearance_id, round_id, player_id, side)
SELECT r.round_id * 1000 + tm.player_id, r.round_id, tm.player_id, sides.side
FROM l1_round AS r JOIN _dust2_match m ON m.match_id = r.match_map_id
JOIN l1_round_team sides USING (round_id)
JOIN l1_match_team mt ON mt.match_id = m.match_id AND mt.team_slot = sides.team_slot
JOIN l1_team_membership tm ON tm.team_id = mt.team_id
     AND tm.valid_from_unix <= unixepoch(m.date)
     AND (tm.valid_until_unix IS NULL OR tm.valid_until_unix > unixepoch(m.date));

-- Example reviewed snapshot classifications. Labels describe measured
-- occupancy, not a called strategy or the players' intent.
CREATE TEMP TABLE _dust2_opening (
    round_id INTEGER PRIMARY KEY, team_id INTEGER NOT NULL, pattern_key TEXT
);
INSERT INTO _dust2_opening VALUES
    (10101, 101, 'two_cts_b_site'),
    (10213, 101, 'two_cts_b_site'),
    (10301, 101, 'one_ct_b_site'),
    (10413, 101, NULL),                   -- Only partial coverage; no claimed pattern.
    (10113, 102, 'two_cts_b_site'),       -- Opponent on CT after the side swap.
    (10102, 101, 'two_cts_b_site');       -- Target team but not a designated pistol.

INSERT INTO l3_method VALUES (101, 'synthetic-reviewed-ct-snapshot', 'fixture-1', 901);
INSERT INTO l3_calculation VALUES
    (101, 'synthetic-dust2-calculation', 101, 902, '2026-11-16T00:03:00Z');
INSERT INTO l3_calculation_input SELECT 101, file_id FROM _dust2_file;
INSERT INTO l3_finding VALUES
    (101, 101, 'ct-opening-snapshot', 'observation', 'Reviewed CT occupancy at opening snapshot');
INSERT INTO l3_finding_round
SELECT round_id, 101, CASE WHEN pattern_key IS NULL THEN 'unknown' ELSE 'observed' END,
       CASE WHEN pattern_key IS NULL THEN 'partial' ELSE 'complete' END,
       CASE WHEN pattern_key IS NULL THEN 'Insufficient player tracks at the opening snapshot' END
FROM _dust2_opening;

-- A second reviewed replay pin on recording 105 still describes round 10101.
-- A partial-coverage record is deliberately not a supporting observation.
INSERT INTO l3_evidence (evidence_id, finding_id, round_id, calculation_id, parse_run_id,
                         output_key, source_round_id, decision_id, clock_id, start_tick, end_tick,
                         relation, pin_kind, source_locator)
SELECT r.source_round_id, 101, r.round_id, 101, r.file_id, 'snapshot',
       r.source_round_id, 1000 + r.file_id, r.file_id, r.native_start + 512, r.native_start + 512,
       CASE WHEN o.pattern_key IS NULL THEN 'context' ELSE 'supports' END,
       CASE WHEN o.pattern_key IS NULL THEN 'coverage' ELSE 'samples' END,
       printf('/rounds/%d/opening-snapshot', r.round_number)
FROM _dust2_run_round r JOIN _dust2_opening o USING (round_id);

INSERT INTO l3_ct_pistol_study (study_id, team_id, label)
VALUES (101, 101, 'Synthetic five-recording Dust II acceptance');
INSERT INTO l3_ct_pistol_input SELECT 101, file_id FROM _dust2_file;
INSERT INTO l3_ct_pistol_opening (round_id, team_id, pattern_key, evidence_id)
SELECT o.round_id, o.team_id, o.pattern_key, e.evidence_id
FROM _dust2_opening o JOIN l3_evidence e ON e.round_id = o.round_id
   AND e.finding_id = 101 AND e.parse_run_id <> 105
WHERE o.pattern_key IS NOT NULL AND o.round_id <> 10102;

CREATE TEMP TABLE _dust2_acceptance (assertion TEXT, ok INTEGER NOT NULL CHECK (ok = 1));
INSERT INTO _dust2_acceptance
SELECT '5 recordings, 4 canonical maps and unique CT pistols; one unknown',
       COUNT(*) = 1 AND MIN(submitted_recordings = 5 AND unresolved_recordings = 0
       AND canonical_dust2_maps = 4 AND eligible_rounds = 4 AND known_rounds = 3
       AND unknown_rounds = 1 AND excluded_dust2_maps = 0)
FROM l3_ct_pistol_summary WHERE study_id = 101;
INSERT INTO _dust2_acceptance
SELECT 'Only historical Team A CT pistols, including second-half starts',
       COUNT(*) = 4 AND COUNT(DISTINCT match_map_id) = 4
       AND MIN(round_id IN (10101, 10213, 10301, 10413)) = 1
       AND SUM(regulation_half = 1) = 2
FROM l3_ct_pistol_rounds WHERE study_id = 101;
INSERT INTO _dust2_acceptance
SELECT 'Incomplete round has no pattern or positive evidence pin',
       COUNT(*) = 1 AND MIN(pattern_key IS NULL AND evidence_id IS NULL) = 1
FROM l3_ct_pistol_rounds WHERE study_id = 101 AND round_id = 10413;
INSERT INTO _dust2_acceptance
SELECT 'Observed repeated pattern appears twice; unknown kept in the bounds',
       COUNT(*) = 1 AND MIN(observed_rounds = 2 AND eligible_rounds = 4
       AND known_rounds = 3 AND unknown_rounds = 1
       AND ABS(min_share - 0.50) < 0.00001 AND ABS(max_share - 0.75) < 0.00001) = 1
FROM l3_ct_pistol_patterns WHERE study_id = 101 AND pattern_key = 'two_cts_b_site';
INSERT INTO _dust2_acceptance
SELECT 'Earlier and later historical Team A rosters remain separate',
       COUNT(*) = 4 AND SUM(a.player_id = 101) = 2
       AND SUM(a.player_id = 102 AND a.round_id = 10101) = 1
       AND SUM(a.player_id = 103 AND a.round_id = 10301) = 1
FROM l1_appearance a WHERE a.round_id IN (10101, 10301) AND a.side = 'CT';
INSERT INTO _dust2_acceptance
SELECT 'Alternate capture and both clocks are preserved as evidence, not doubled rounds',
       COUNT(*) = 2 AND COUNT(DISTINCT c.kind) = 2 AND COUNT(DISTINCT e.round_id) = 1
FROM l3_evidence e JOIN l0_tick_clock c ON c.clock_id = e.clock_id
WHERE e.finding_id = 101 AND e.round_id = 10101;

-- Counterfactual checks run in savepoints so the delivered baseline is stable.
SAVEPOINT fixture_invalid_claim;
INSERT INTO l3_ct_pistol_opening (round_id, team_id, pattern_key, evidence_id)
VALUES (10413, 101, 'unsupported_guess', 10413);
INSERT INTO _dust2_acceptance
SELECT 'Attaching a label to an incomplete coverage pin does not make it a fact',
       COUNT(*) = 1 AND MIN(pattern_key IS NULL AND evidence_id IS NULL
       AND coverage = 'missing_complete_current_evidence') = 1
FROM l3_ct_pistol_rounds WHERE study_id = 101 AND round_id = 10413;
ROLLBACK TO fixture_invalid_claim;
RELEASE fixture_invalid_claim;

SAVEPOINT fixture_retracted_link;
INSERT INTO l1_resolution_decision
    (decision_id, decided_at, decided_by, method, rationale, supersedes_decision_id)
VALUES (2001, '2026-11-17T00:00:00Z', 'fixture-reviewer', 'manual',
        'Temporary acceptance test: retract supporting replay link', 1102);
INSERT INTO l1_round_resolution VALUES (10213, 2001, NULL, 'unresolved');
INSERT INTO _dust2_acceptance
SELECT 'Withdrawn source-round pins make the existing label unknown',
       COUNT(*) = 1 AND MIN(pattern_key IS NULL AND evidence_id IS NULL
       AND coverage = 'missing_complete_current_evidence') = 1
FROM l3_ct_pistol_rounds WHERE study_id = 101 AND round_id = 10213;
ROLLBACK TO fixture_retracted_link;
RELEASE fixture_retracted_link;

SAVEPOINT fixture_other_recording;
INSERT INTO l3_ct_pistol_study (study_id, team_id, label)
VALUES (102, 101, 'Synthetic alternate capture only');
INSERT INTO l3_ct_pistol_input VALUES (102, 105);
INSERT INTO _dust2_acceptance
SELECT 'An unsubmitted supporting capture does not pass on the alternate capture',
       COUNT(*) = 1 AND MIN(eligible_rounds = 1 AND known_rounds = 0
                           AND unknown_rounds = 1) = 1
FROM l3_ct_pistol_summary WHERE study_id = 102;
ROLLBACK TO fixture_other_recording;
RELEASE fixture_other_recording;

DROP TABLE _dust2_acceptance;
DROP TABLE _dust2_opening;
DROP VIEW _dust2_run_round;
DROP TABLE _dust2_match;
DROP TABLE _dust2_file;
COMMIT;
