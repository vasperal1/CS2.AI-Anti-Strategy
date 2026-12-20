-- Separate design consumer; install after layers_0_1.sql and layers_2_3.sql.
-- Nothing here detects pistols or team tactics in raw recordings.
--
-- The first live round of a regulation half is the reviewer's pistol-round
-- designation, not "everyone held pistols" or a hard-coded round number.
-- For the distinction between ESL's CS2 MR12 regulation and overtime settings,
-- and its predecessor's start-of-half pistol terminology, see:
-- https://pro.eslgaming.com/tour/2023/10/esl-pro-tour-fall-2023-rule-book-update/
-- https://blog.counter-strike.net/2018/10/21333/
-- Each designation cites the actual match rules/round evidence. Neither link
-- proves that a particular recording had those settings, was live, or is complete.
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TABLE IF NOT EXISTS l1_pistol_designation (
    round_id INTEGER PRIMARY KEY REFERENCES l1_round(round_id),
    regulation_half INTEGER NOT NULL CHECK (
        typeof(regulation_half) = 'integer' AND regulation_half IN (1,2)),
    ruleset_key TEXT NOT NULL CHECK (length(trim(ruleset_key)) > 0),
    source_locator TEXT NOT NULL CHECK (length(trim(source_locator)) > 0)
);

-- Choose the actual canonical team, not the text "Team A", a current player
-- roster, or one team's slot number from a different match.
CREATE TABLE IF NOT EXISTS l3_ct_pistol_study (
    study_id INTEGER PRIMARY KEY,
    team_id INTEGER NOT NULL REFERENCES l1_team(team_id),
    label TEXT NOT NULL CHECK (length(trim(label)) > 0)
);
CREATE TABLE IF NOT EXISTS l3_ct_pistol_input (
    study_id INTEGER NOT NULL REFERENCES l3_ct_pistol_study(study_id),
    demo_file_id INTEGER NOT NULL REFERENCES l0_demo_file(demo_file_id),
    PRIMARY KEY (study_id, demo_file_id)
);

-- One optional human-reviewed opening class under a common label rubric,
-- not individual player movements or inferred intent. Use one taxonomy for
-- comparable rounds; incomplete or disputed classifications stay unlabelled.
-- A supported pin is validated again in the view, so changing upstream
-- context cannot leave a stale label silently attached to the new scope.
CREATE TABLE IF NOT EXISTS l3_ct_pistol_opening (
    round_id INTEGER NOT NULL REFERENCES l1_pistol_designation(round_id),
    team_id INTEGER NOT NULL REFERENCES l1_team(team_id),
    pattern_key TEXT NOT NULL CHECK (length(pattern_key) > 0 AND trim(pattern_key) = pattern_key),
    evidence_id INTEGER NOT NULL,
    PRIMARY KEY (round_id, team_id),
    FOREIGN KEY (round_id, evidence_id) REFERENCES l3_evidence(round_id, evidence_id)
);

-- Upload count and logical-map count are separate. Exact copies already
-- share an artifact ID; distinct POV/GOTV encodings may both resolve to the
-- same map. Neither path creates an extra row in this map population.
CREATE VIEW IF NOT EXISTS l3_ct_pistol_maps AS
SELECT DISTINCT s.study_id, s.team_id, mm.match_id, mm.match_map_id
FROM l3_ct_pistol_study s
JOIN l3_ct_pistol_input i USING (study_id)
JOIN l1_current_recording_link rc USING (demo_file_id)
JOIN l1_match_map mm USING (match_map_id)
JOIN l0_map m USING (map_id)
JOIN l0_game g USING (game_id)
WHERE g.game_key = 'cs2' AND m.map_key = 'de_dust2';

-- A designated pistol still requires the target to be the round's historical
-- CT team. Omit ambiguous maps rather than quietly selecting one candidate.
-- This handles missing/duplicate half labels without presuming round 1 or 13.
CREATE VIEW IF NOT EXISTS l3_ct_pistol_eligible AS
WITH candidates AS (
    SELECT m.study_id, m.team_id, m.match_id, m.match_map_id,
           r.round_id, r.round_number, p.regulation_half,
           COUNT(*) OVER (PARTITION BY m.study_id, m.match_map_id) AS candidates
    FROM l3_ct_pistol_maps m
    JOIN l1_round r USING (match_map_id)
    JOIN l1_pistol_designation p USING (round_id)
    JOIN l1_round_team side ON side.round_id = r.round_id AND side.side = 'CT'
    JOIN l1_match_team mt
      ON mt.match_id = m.match_id AND mt.team_slot = side.team_slot AND mt.team_id = m.team_id
)
SELECT c.study_id, c.team_id, c.match_id, c.match_map_id,
       c.round_id, c.round_number, c.regulation_half
FROM candidates c
WHERE c.candidates = 1 AND NOT EXISTS (
    SELECT 1
    FROM l1_round r JOIN l1_pistol_designation p USING (round_id)
    WHERE r.match_map_id = c.match_map_id
    GROUP BY p.regulation_half
    HAVING COUNT(*) > 1
);

-- Discard stale evidence and evidence from outside the submitted files.
-- Replay pins keep the native clock; never combine tick values across demos.
CREATE VIEW IF NOT EXISTS l3_ct_pistol_rounds AS
WITH supported AS (
    SELECT q.study_id, q.round_id, o.pattern_key, o.evidence_id,
           e.parse_run_id, e.source_round_id, e.clock_id,
           e.start_tick, e.end_tick, e.source_locator
    FROM l3_ct_pistol_eligible q
    JOIN l3_ct_pistol_opening o ON o.round_id = q.round_id AND o.team_id = q.team_id
    JOIN l3_evidence e ON e.evidence_id = o.evidence_id AND e.round_id = q.round_id
    JOIN l3_finding_round fr ON fr.finding_id = e.finding_id AND fr.round_id = e.round_id
    JOIN l1_current_round_link rl
      ON rl.source_round_id = e.source_round_id AND rl.decision_id = e.decision_id
     AND rl.round_id = e.round_id
    JOIN l0_parse_run run ON run.parse_run_id = e.parse_run_id
    JOIN l0_demo_file df ON df.artifact_id = run.input_artifact_id
    JOIN l3_ct_pistol_input i ON i.study_id = q.study_id AND i.demo_file_id = df.demo_file_id
    JOIN l1_current_recording_link rc
      ON rc.demo_file_id = df.demo_file_id AND rc.match_map_id = q.match_map_id
    WHERE e.relation = 'supports' AND fr.result = 'observed' AND fr.coverage = 'complete'
)
SELECT q.study_id, q.team_id, q.match_id, q.match_map_id,
       q.round_id, q.round_number, q.regulation_half,
       p.ruleset_key, p.source_locator AS designation_locator,
       supported.pattern_key, supported.evidence_id,
       supported.parse_run_id, supported.source_round_id, supported.clock_id,
       supported.start_tick, supported.end_tick, supported.source_locator,
       CASE WHEN supported.evidence_id IS NOT NULL THEN 'known'
            WHEN o.evidence_id IS NULL THEN 'no_reviewed_pattern'
            ELSE 'missing_complete_current_evidence' END AS coverage
FROM l3_ct_pistol_eligible q
JOIN l1_pistol_designation p USING (round_id)
LEFT JOIN l3_ct_pistol_opening o ON o.round_id = q.round_id AND o.team_id = q.team_id
LEFT JOIN supported ON supported.study_id = q.study_id AND supported.round_id = q.round_id;

CREATE VIEW IF NOT EXISTS l3_ct_pistol_summary AS
WITH recordings AS (
    SELECT i.study_id, COUNT(*) AS submitted_recordings,
           COUNT(*) - COUNT(rc.match_map_id) AS unresolved_recordings,
           SUM(CASE WHEN rc.match_map_id IS NOT NULL
                     AND NOT (g.game_key = 'cs2' AND m.map_key = 'de_dust2')
                    THEN 1 ELSE 0 END) AS non_dust2_recordings
    FROM l3_ct_pistol_input i
    LEFT JOIN l1_current_recording_link rc USING (demo_file_id)
    LEFT JOIN l1_match_map mm USING (match_map_id)
    LEFT JOIN l0_map m USING (map_id)
    LEFT JOIN l0_game g USING (game_id)
    GROUP BY i.study_id
), maps AS (
    SELECT study_id, COUNT(*) AS canonical_dust2_maps
    FROM l3_ct_pistol_maps GROUP BY study_id
), rounds AS (
    SELECT study_id, COUNT(*) AS eligible_rounds,
           COUNT(pattern_key) AS known_rounds
    FROM l3_ct_pistol_rounds GROUP BY study_id
)
SELECT s.study_id, s.team_id,
       COALESCE(rec.submitted_recordings, 0) AS submitted_recordings,
       COALESCE(rec.unresolved_recordings, 0) AS unresolved_recordings,
       COALESCE(rec.non_dust2_recordings, 0) AS non_dust2_recordings,
       COALESCE(m.canonical_dust2_maps, 0) AS canonical_dust2_maps,
       COALESCE(r.eligible_rounds, 0) AS eligible_rounds,
       COALESCE(r.known_rounds, 0) AS known_rounds,
       COALESCE(r.eligible_rounds - r.known_rounds, 0) AS unknown_rounds,
       COALESCE(m.canonical_dust2_maps, 0) - COALESCE(r.eligible_rounds, 0) AS excluded_dust2_maps
FROM l3_ct_pistol_study s
LEFT JOIN recordings rec USING (study_id)
LEFT JOIN maps m USING (study_id)
LEFT JOIN rounds r USING (study_id);

-- Conservative coverage bounds, not a confidence interval for future play.
-- The low endpoint assigns every unknown to some other pattern; the high
-- endpoint assigns every unknown to this pattern. They cover only eligible
-- sample rounds: do not generalize when maps were excluded or unresolved.
CREATE VIEW IF NOT EXISTS l3_ct_pistol_patterns AS
SELECT q.study_id, q.team_id, q.pattern_key, COUNT(*) AS observed_rounds,
       s.eligible_rounds, s.known_rounds, s.unknown_rounds,
       1.0 * COUNT(*) / s.eligible_rounds AS min_share,
       1.0 * (COUNT(*) + s.unknown_rounds) / s.eligible_rounds AS max_share
FROM l3_ct_pistol_rounds q
JOIN l3_ct_pistol_summary s USING (study_id, team_id)
WHERE q.pattern_key IS NOT NULL
GROUP BY q.study_id, q.team_id, q.pattern_key;

-- Always sort at query time. Bind :study_id when running these examples:
-- SELECT * FROM l3_ct_pistol_summary WHERE study_id = :study_id;
-- SELECT * FROM l3_ct_pistol_patterns WHERE study_id = :study_id
-- ORDER BY observed_rounds DESC, pattern_key;
-- SELECT * FROM l3_ct_pistol_rounds WHERE study_id = :study_id
-- ORDER BY match_map_id, round_number;
COMMIT;
