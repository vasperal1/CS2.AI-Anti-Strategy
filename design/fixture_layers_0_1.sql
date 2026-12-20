-- Synthetic acceptance seed, not a real recording or identity. Load after
-- layers_0_1.sql into a clean database. Artificial hashes stand in for blobs.
PRAGMA foreign_keys = ON;
BEGIN;

INSERT INTO l0_artifact (artifact_id, sha256, byte_size, media_type, recorded_at) VALUES
    (1, printf('%064x', 1), 128, 'application/x-cs2-demo', '2026-12-01T01:00:00Z'),
    (2, printf('%064x', 2), 164, 'application/x-cs2-demo', '2026-12-01T01:00:00Z'),
    (3, printf('%064x', 3),  32, 'application/json', '2026-12-01T01:00:00Z'),
    (4, printf('%064x', 4),  48, 'application/json', '2026-12-01T01:00:00Z');
INSERT INTO l0_demo_file VALUES (1, 1, 'PBDEMS2'), (2, 2, 'PBDEMS2');
INSERT INTO l0_game VALUES (1, 'cs2');
INSERT INTO l0_game_build VALUES (1, 1, 'synthetic-build-1');
INSERT INTO l0_map VALUES (1, 1, 'de_mirage');
INSERT INTO l0_map_version VALUES (1, 1, 'synthetic-map-version-1', NULL);
INSERT INTO l0_parser VALUES (1, 'synthetic-decoder-a', NULL), (2, 'synthetic-decoder-b', NULL);
INSERT INTO l0_parser_version VALUES (1, 1, '1.0', NULL, NULL), (2, 2, '2.0', NULL, NULL);
INSERT INTO l0_parse_run
    (parse_run_id, run_key, parser_version_id, input_artifact_id, started_at, finished_at, status)
VALUES
    (1, 'synthetic-run-a', 1, 1, '2026-12-01T01:00:00Z', '2026-12-01T01:00:05Z', 'succeeded'),
    (2, 'synthetic-run-b', 2, 2, '2026-12-01T01:00:00Z', '2026-12-01T01:00:03Z', 'succeeded');
INSERT INTO l0_parse_output VALUES (1, 'events', 3), (2, 'events', 4);
INSERT INTO l0_context_claim VALUES
    (1, 1, 'events', '/header', 1, 1, 1),
    (2, 2, 'events', '/header', 2, 1, 1);
INSERT INTO l0_tick_clock VALUES
    (1, 1, 'absolute-demo', 'demo_tick', 64, 1),
    (2, 2, 'server', 'server_tick', 64, 1);

INSERT INTO l1_match VALUES
    (1, '2026-12-01T00:00:00Z', 'Synthetic fixture A'),
    (2, '2026-12-08T00:00:00Z', 'Synthetic fixture B');
INSERT INTO l1_team VALUES (1, 'Team Blue'), (2, 'Team Orange'), (3, 'Team Teal');
INSERT INTO l1_player VALUES (1, 'Rook');
INSERT INTO l1_player_external_id VALUES ('fixture-account', 'rook-stable', 1);
INSERT INTO l1_match_team VALUES (1, 1, 1), (1, 2, 2), (2, 1, 1), (2, 2, 3);
INSERT INTO l1_match_map VALUES (1, 1, 1, 1), (2, 2, 1, 1);
INSERT INTO l1_round VALUES (1, 1, 1), (2, 1, 13), (3, 2, 1);
INSERT INTO l1_round_team VALUES
    (1, 'T', 1), (1, 'CT', 2), (2, 'CT', 1), (2, 'T', 2), (3, 'CT', 1), (3, 'T', 2);
INSERT INTO l1_appearance VALUES (1, 1, 1, 'T'), (2, 2, 1, 'CT'), (3, 3, 1, 'T');

INSERT INTO l1_source_match VALUES (1, 1, 'a:match', '/match'), (2, 2, 'b:match', '/match');
INSERT INTO l1_source_map VALUES
    (1, 1, 1, 'a:map', 'de_mirage', '/map'), (2, 2, 2, 'b:map', 'de_mirage', '/map');
INSERT INTO l1_source_team VALUES (1, 1, 'a:blue', 'Team Blue', '/teams/0'),
                                 (2, 2, 'b:blue', 'BLUE', '/teams/0');
INSERT INTO l1_source_actor VALUES (1, 1, 'a:slot1', 'Rook', '/players/0'),
                                  (2, 2, 'b:user31', 'RookAlt', '/players/7');
INSERT INTO l1_source_actor_id_claim VALUES
    (1, 'fixture-account', 'rook-stable', '/players/0/id'),
    (2, 'fixture-account', 'rook-stable', '/players/7/account');
INSERT INTO l1_source_round VALUES
    (1, 1, 1, 1, 'a:r1', 1, 1000, 4900, '/rounds/0'),
    (2, 2, 2, 2, 'b:r1', 1, 9930, 13830, '/rounds/0');
INSERT INTO l1_source_appearance VALUES
    (1, 1, 1, 1, 1, 'T', '/rounds/0/players/0'),
    (2, 2, 2, 2, 2, 'T', '/rounds/0/players/7');
INSERT INTO l1_resolution_decision
    (decision_id, decided_at, decided_by, method, rationale, evidence_artifact_id, supersedes_decision_id)
VALUES
    (1, '2026-12-01T02:00:00Z', 'fixture-reviewer', 'manual', 'Reviewed recording A', 3, NULL),
    (2, '2026-12-01T02:00:10Z', 'fixture-reviewer', 'manual', 'Reviewed recording B', 4, NULL),
    (3, '2026-12-08T02:00:00Z', 'fixture-reviewer', 'manual', 'Reviewed historical roster change', NULL, NULL),
    (4, '2026-12-08T02:00:30Z', 'fixture-reviewer', 'manual', 'Second pass withdrew tentative identity', 4, 2),
    (5, '2026-12-08T02:00:40Z', 'fixture-reviewer', 'external-account-match', 'Stable account verified', 4, 4);
INSERT INTO l1_recording_resolution VALUES (1, 1, 1, 'accepted'), (2, 2, 1, 'accepted');
INSERT INTO l1_match_resolution VALUES (1, 1, 1, 'accepted'), (2, 2, 1, 'accepted');
INSERT INTO l1_map_resolution VALUES (1, 1, 1, 'accepted'), (2, 2, 1, 'accepted');
INSERT INTO l1_team_resolution VALUES (1, 1, 1, 'accepted'), (2, 2, 1, 'accepted');
INSERT INTO l1_round_resolution VALUES (1, 1, 1, 'accepted'), (2, 2, 1, 'accepted');
INSERT INTO l1_player_resolution VALUES
    (1, 1, 1, 'accepted'), (2, 2, 1, 'accepted'), (2, 4, NULL, 'unresolved'), (2, 5, 1, 'accepted');
INSERT INTO l1_team_membership VALUES
    (1, 1, 1, 'player', CAST(strftime('%s', '2026-11-01') AS INTEGER),
                          CAST(strftime('%s', '2026-12-04') AS INTEGER), 3),
    (2, 1, 3, 'player', CAST(strftime('%s', '2026-12-04') AS INTEGER), NULL, 3);

CREATE TEMP TABLE _l01_acceptance (assertion TEXT, ok INTEGER NOT NULL CHECK (ok = 1));
INSERT INTO _l01_acceptance
SELECT 'Two recordings resolve once, not two logical matches',
       COUNT(*) = 2 AND COUNT(DISTINCT mm.match_id) = 1
FROM l1_current_recording_link JOIN l1_match_map AS mm USING (match_map_id);
INSERT INTO _l01_acceptance
SELECT 'Same logical round, independent parser clocks and start observations',
       COUNT(*) = 2 AND COUNT(DISTINCT round_id) = 1
           AND COUNT(DISTINCT c.kind) = 2 AND COUNT(DISTINCT start_tick) = 2
FROM l1_current_round_link JOIN l1_source_round AS r USING (source_round_id)
JOIN l0_tick_clock AS c ON c.clock_id = r.clock_id AND c.parse_run_id = r.parse_run_id;
INSERT INTO _l01_acceptance
SELECT 'Distinct aliases are one reviewed player, with old decisions retained',
       COUNT(*) = 2 AND COUNT(DISTINCT player_id) = 1
        AND (SELECT COUNT(*) FROM l1_player_resolution WHERE source_actor_id = 2) = 3
FROM l1_current_player_link;
INSERT INTO _l01_acceptance
SELECT 'Same roster team can switch T/CT; later match preserves different roster team',
       COUNT(*) = 3 AND COUNT(DISTINCT a.side) = 2 AND COUNT(DISTINCT mt.team_id) = 2
FROM l1_appearance AS a JOIN l1_round AS r USING (round_id)
JOIN l1_round_team AS rt ON rt.round_id = a.round_id AND rt.side = a.side
JOIN l1_match_map AS mm USING (match_map_id)
JOIN l1_match AS m USING (match_id)
JOIN l1_match_team AS mt ON mt.match_id = mm.match_id AND mt.team_slot = rt.team_slot
JOIN l1_team_membership AS tm ON tm.player_id = a.player_id AND tm.team_id = mt.team_id
    AND tm.valid_from_unix <= CAST(strftime('%s', m.played_at) AS INTEGER)
    AND (tm.valid_until_unix IS NULL OR tm.valid_until_unix > CAST(strftime('%s', m.played_at) AS INTEGER))
WHERE a.player_id = 1;
DROP TABLE _l01_acceptance;

COMMIT;
