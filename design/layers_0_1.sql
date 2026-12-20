-- CS2.AI experimental schema (not a migration of Bobby's working v0).
-- L0: immutable inputs, execution provenance, map versions and clocks.
-- L1: logical match identities and parser-specific identity assertions.
-- Later layers write source events against a source round/clock first.
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TABLE IF NOT EXISTS l0_artifact (
    artifact_id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    byte_size INTEGER NOT NULL CHECK (typeof(byte_size) = 'integer' AND byte_size >= 0),
    media_type TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS l0_artifact_location (
    artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    locator TEXT NOT NULL,
    PRIMARY KEY (artifact_id, locator)
);
CREATE TABLE IF NOT EXISTS l0_demo_file (
    demo_file_id INTEGER PRIMARY KEY,
    artifact_id INTEGER NOT NULL UNIQUE REFERENCES l0_artifact(artifact_id),
    encoding TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS l0_game (
    game_id INTEGER PRIMARY KEY,
    game_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS l0_game_build (
    game_build_id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES l0_game(game_id),
    build_key TEXT NOT NULL,
    UNIQUE (game_id, build_key)
);
CREATE TABLE IF NOT EXISTS l0_map (
    map_id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES l0_game(game_id),
    map_key TEXT NOT NULL,
    UNIQUE (game_id, map_key)
);
CREATE TABLE IF NOT EXISTS l0_map_version (
    map_version_id INTEGER PRIMARY KEY,
    map_id INTEGER NOT NULL REFERENCES l0_map(map_id),
    version_key TEXT NOT NULL,
    map_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    UNIQUE (map_id, version_key)
);
CREATE TABLE IF NOT EXISTS l0_map_geometry (
    geometry_id INTEGER PRIMARY KEY,
    map_version_id INTEGER NOT NULL REFERENCES l0_map_version(map_version_id),
    artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    geometry_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    coordinate_reference TEXT NOT NULL,
    UNIQUE (map_version_id, geometry_key)
);
CREATE TABLE IF NOT EXISTS l0_region (
    region_id INTEGER PRIMARY KEY,
    geometry_id INTEGER NOT NULL REFERENCES l0_map_geometry(geometry_id),
    region_key TEXT NOT NULL,
    label TEXT NOT NULL,
    -- Shape is retrieved from the original geometry artifact at this locator.
    shape_locator TEXT NOT NULL,
    UNIQUE (geometry_id, region_key)
);
CREATE TABLE IF NOT EXISTS l0_parser (
    parser_id INTEGER PRIMARY KEY,
    parser_key TEXT NOT NULL UNIQUE,
    repository_uri TEXT
);
CREATE TABLE IF NOT EXISTS l0_parser_version (
    parser_version_id INTEGER PRIMARY KEY,
    parser_id INTEGER NOT NULL REFERENCES l0_parser(parser_id),
    version_key TEXT NOT NULL,
    source_revision TEXT,
    package_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    UNIQUE (parser_id, version_key)
);
CREATE TABLE IF NOT EXISTS l0_parser_dependency (
    parser_version_id INTEGER NOT NULL REFERENCES l0_parser_version(parser_version_id),
    dependency_version_id INTEGER NOT NULL REFERENCES l0_parser_version(parser_version_id),
    dependency_role TEXT NOT NULL,
    PRIMARY KEY (parser_version_id, dependency_version_id, dependency_role),
    CHECK (parser_version_id <> dependency_version_id)
);
CREATE TABLE IF NOT EXISTS l0_parse_run (
    parse_run_id INTEGER PRIMARY KEY,
    run_key TEXT NOT NULL UNIQUE,
    parser_version_id INTEGER NOT NULL REFERENCES l0_parser_version(parser_version_id),
    input_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    config_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    environment_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    CHECK ((status = 'running') = (finished_at IS NULL))
);
CREATE TABLE IF NOT EXISTS l0_parse_output (
    parse_run_id INTEGER NOT NULL REFERENCES l0_parse_run(parse_run_id),
    output_key TEXT NOT NULL,
    artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    PRIMARY KEY (parse_run_id, output_key)
);
-- One claimed input context may be partial. NULL is not a guessed default.
-- Independent runs may disagree on the source demo, map revision, and build.
CREATE TABLE IF NOT EXISTS l0_context_claim (
    context_claim_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL,
    output_key TEXT NOT NULL,
    source_locator TEXT NOT NULL,
    demo_file_id INTEGER REFERENCES l0_demo_file(demo_file_id),
    game_build_id INTEGER REFERENCES l0_game_build(game_build_id),
    map_version_id INTEGER REFERENCES l0_map_version(map_version_id),
    FOREIGN KEY (parse_run_id, output_key) REFERENCES l0_parse_output(parse_run_id, output_key),
    UNIQUE (parse_run_id, output_key, source_locator)
);
CREATE TABLE IF NOT EXISTS l0_tick_clock (
    clock_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL REFERENCES l0_parse_run(parse_run_id),
    clock_key TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('server_tick', 'demo_tick', 'replay_frame', 'unknown')),
    rate_numerator INTEGER CHECK (typeof(rate_numerator) = 'integer' AND rate_numerator > 0
                                  OR rate_numerator IS NULL),
    rate_denominator INTEGER CHECK (typeof(rate_denominator) = 'integer' AND rate_denominator > 0
                                    OR rate_denominator IS NULL),
    CHECK ((rate_numerator IS NULL) = (rate_denominator IS NULL)),
    UNIQUE (parse_run_id, clock_key),
    UNIQUE (parse_run_id, clock_id)
);

-- Canonical match identity is recording-independent. A BO3 has one match and
-- several match maps; round 1 can occur once in each. Ticks belong to sources.
CREATE TABLE IF NOT EXISTS l1_match (
    match_id INTEGER PRIMARY KEY,
    played_at TEXT,
    label TEXT
);
CREATE TABLE IF NOT EXISTS l1_team (
    team_id INTEGER PRIMARY KEY,
    display_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS l1_player (
    player_id INTEGER PRIMARY KEY,
    display_name TEXT
);
CREATE TABLE IF NOT EXISTS l1_player_external_id (
    namespace TEXT NOT NULL,
    external_key TEXT NOT NULL,
    player_id INTEGER NOT NULL REFERENCES l1_player(player_id),
    PRIMARY KEY (namespace, external_key)
);
CREATE TABLE IF NOT EXISTS l1_team_external_id (
    namespace TEXT NOT NULL,
    external_key TEXT NOT NULL,
    team_id INTEGER NOT NULL REFERENCES l1_team(team_id),
    PRIMARY KEY (namespace, external_key)
);
CREATE TABLE IF NOT EXISTS l1_match_external_id (
    namespace TEXT NOT NULL,
    external_key TEXT NOT NULL,
    match_id INTEGER NOT NULL REFERENCES l1_match(match_id),
    PRIMARY KEY (namespace, external_key)
);
CREATE TABLE IF NOT EXISTS l1_match_team (
    match_id INTEGER NOT NULL REFERENCES l1_match(match_id),
    team_slot INTEGER NOT NULL CHECK (team_slot IN (1, 2)),
    team_id INTEGER NOT NULL REFERENCES l1_team(team_id),
    PRIMARY KEY (match_id, team_slot),
    UNIQUE (match_id, team_id)
);
CREATE TABLE IF NOT EXISTS l1_match_map (
    match_map_id INTEGER PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES l1_match(match_id),
    map_id INTEGER NOT NULL REFERENCES l0_map(map_id),
    map_number INTEGER NOT NULL CHECK (typeof(map_number) = 'integer' AND map_number >= 1),
    UNIQUE (match_id, map_number)
);
CREATE TABLE IF NOT EXISTS l1_round (
    round_id INTEGER PRIMARY KEY,
    match_map_id INTEGER NOT NULL REFERENCES l1_match_map(match_map_id),
    round_number INTEGER NOT NULL CHECK (typeof(round_number) = 'integer' AND round_number >= 1),
    UNIQUE (match_map_id, round_number),
    UNIQUE (match_map_id, round_id)
);
CREATE TABLE IF NOT EXISTS l1_round_team (
    round_id INTEGER NOT NULL REFERENCES l1_round(round_id),
    side TEXT NOT NULL CHECK (side IN ('T', 'CT')),
    team_slot INTEGER NOT NULL CHECK (team_slot IN (1, 2)),
    PRIMARY KEY (round_id, side),
    UNIQUE (round_id, team_slot)
);
CREATE TRIGGER IF NOT EXISTS l1_round_team_valid_slot_insert
BEFORE INSERT ON l1_round_team
WHEN NOT EXISTS (
    SELECT 1 FROM l1_round r JOIN l1_match_map mm USING (match_map_id)
    JOIN l1_match_team mt ON mt.match_id = mm.match_id AND mt.team_slot = NEW.team_slot
    WHERE r.round_id = NEW.round_id
)
BEGIN
    SELECT RAISE(ABORT, 'round side requires a team slot in that match');
END;
CREATE TRIGGER IF NOT EXISTS l1_round_team_valid_slot_update
BEFORE UPDATE OF round_id, team_slot ON l1_round_team
WHEN NOT EXISTS (
    SELECT 1 FROM l1_round r JOIN l1_match_map mm USING (match_map_id)
    JOIN l1_match_team mt ON mt.match_id = mm.match_id AND mt.team_slot = NEW.team_slot
    WHERE r.round_id = NEW.round_id
)
BEGIN
    SELECT RAISE(ABORT, 'round side requires a team slot in that match');
END;
CREATE TRIGGER IF NOT EXISTS l1_match_team_slot_referenced_update
BEFORE UPDATE OF match_id, team_slot, team_id ON l1_match_team
WHEN (OLD.match_id, OLD.team_slot, OLD.team_id) <> (NEW.match_id, NEW.team_slot, NEW.team_id)
AND EXISTS (
    SELECT 1 FROM l1_match_map mm JOIN l1_round r USING (match_map_id)
    JOIN l1_round_team rt USING (round_id)
    WHERE mm.match_id = OLD.match_id AND rt.team_slot = OLD.team_slot
)
BEGIN
    SELECT RAISE(ABORT, 'match team slot has recorded round assignments');
END;
CREATE TRIGGER IF NOT EXISTS l1_match_team_slot_referenced_delete
BEFORE DELETE ON l1_match_team
WHEN EXISTS (
    SELECT 1 FROM l1_match_map mm JOIN l1_round r USING (match_map_id)
    JOIN l1_round_team rt USING (round_id)
    WHERE mm.match_id = OLD.match_id AND rt.team_slot = OLD.team_slot
)
BEGIN
    SELECT RAISE(ABORT, 'match team slot has recorded round assignments');
END;
CREATE TRIGGER IF NOT EXISTS l1_round_protect_assigned_team_scope
BEFORE UPDATE OF match_map_id ON l1_round
WHEN NEW.match_map_id <> OLD.match_map_id
AND EXISTS (SELECT 1 FROM l1_round_team WHERE round_id = OLD.round_id)
BEGIN
    SELECT RAISE(ABORT, 'cannot move a round with team assignments');
END;
CREATE TRIGGER IF NOT EXISTS l1_map_protect_assigned_team_scope
BEFORE UPDATE OF match_id ON l1_match_map
WHEN NEW.match_id <> OLD.match_id
AND EXISTS (
    SELECT 1 FROM l1_round r JOIN l1_round_team USING (round_id)
    WHERE r.match_map_id = OLD.match_map_id
)
BEGIN
    SELECT RAISE(ABORT, 'cannot move a match map with team assignments');
END;
CREATE TABLE IF NOT EXISTS l1_appearance (
    appearance_id INTEGER PRIMARY KEY,
    round_id INTEGER NOT NULL,
    player_id INTEGER NOT NULL REFERENCES l1_player(player_id),
    side TEXT NOT NULL,
    FOREIGN KEY (round_id, side) REFERENCES l1_round_team(round_id, side),
    UNIQUE (round_id, player_id),
    UNIQUE (round_id, appearance_id)
);

-- Parser-local keys and names cannot create a merged identity on their own.
-- Scope columns are repeated only for composite containment FKs, so one
-- parser's actor or clock cannot be attributed to another parser's round.
CREATE TABLE IF NOT EXISTS l1_source_match (
    source_match_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL REFERENCES l0_parse_run(parse_run_id),
    source_match_key TEXT NOT NULL,
    source_locator TEXT,
    UNIQUE (parse_run_id, source_match_key),
    UNIQUE (parse_run_id, source_match_id)
);
CREATE TABLE IF NOT EXISTS l1_source_map (
    source_map_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL,
    source_match_id INTEGER NOT NULL,
    source_map_key TEXT NOT NULL,
    reported_map_name TEXT,
    source_locator TEXT,
    FOREIGN KEY (parse_run_id, source_match_id) REFERENCES l1_source_match(parse_run_id, source_match_id),
    UNIQUE (source_match_id, source_map_key),
    UNIQUE (parse_run_id, source_map_id)
);
CREATE TABLE IF NOT EXISTS l1_source_team (
    source_team_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL REFERENCES l0_parse_run(parse_run_id),
    source_team_key TEXT NOT NULL,
    reported_name TEXT,
    source_locator TEXT,
    UNIQUE (parse_run_id, source_team_key),
    UNIQUE (parse_run_id, source_team_id)
);
CREATE TABLE IF NOT EXISTS l1_source_actor (
    source_actor_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL REFERENCES l0_parse_run(parse_run_id),
    source_actor_key TEXT NOT NULL,
    reported_name TEXT,
    source_locator TEXT,
    UNIQUE (parse_run_id, source_actor_key),
    UNIQUE (parse_run_id, source_actor_id)
);
CREATE TABLE IF NOT EXISTS l1_source_actor_id_claim (
    source_actor_id INTEGER NOT NULL REFERENCES l1_source_actor(source_actor_id),
    namespace TEXT NOT NULL,
    external_key TEXT NOT NULL,
    source_locator TEXT NOT NULL,
    PRIMARY KEY (source_actor_id, namespace, external_key, source_locator)
);
CREATE INDEX IF NOT EXISTS l1_source_actor_lookup
    ON l1_source_actor_id_claim(namespace, external_key, source_actor_id);
CREATE TABLE IF NOT EXISTS l1_source_round (
    source_round_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL,
    source_map_id INTEGER NOT NULL,
    clock_id INTEGER,
    source_round_key TEXT NOT NULL,
    reported_number INTEGER,
    start_tick INTEGER,
    end_tick INTEGER,
    source_locator TEXT,
    FOREIGN KEY (parse_run_id, source_map_id) REFERENCES l1_source_map(parse_run_id, source_map_id),
    FOREIGN KEY (parse_run_id, clock_id) REFERENCES l0_tick_clock(parse_run_id, clock_id),
    CHECK ((start_tick IS NULL AND end_tick IS NULL)
        OR (clock_id IS NOT NULL AND typeof(start_tick) = 'integer' AND typeof(end_tick) = 'integer'
            AND start_tick >= 0 AND end_tick >= start_tick)),
    UNIQUE (source_map_id, source_round_key),
    UNIQUE (parse_run_id, source_round_id)
);
CREATE TABLE IF NOT EXISTS l1_source_appearance (
    source_appearance_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL,
    source_round_id INTEGER NOT NULL,
    source_actor_id INTEGER NOT NULL,
    source_team_id INTEGER,
    side TEXT CHECK (side IN ('T', 'CT')),
    source_locator TEXT,
    FOREIGN KEY (parse_run_id, source_round_id) REFERENCES l1_source_round(parse_run_id, source_round_id),
    FOREIGN KEY (parse_run_id, source_actor_id) REFERENCES l1_source_actor(parse_run_id, source_actor_id),
    FOREIGN KEY (parse_run_id, source_team_id) REFERENCES l1_source_team(parse_run_id, source_team_id),
    UNIQUE (source_round_id, source_actor_id),
    UNIQUE (source_round_id, source_appearance_id)
);

-- Append decisions, never rewrite history. Latest recorded decision per source
-- wins; an unresolved/rejected revision withdraws any previous accepted link.
-- Different sources need not agree until a resolution has been recorded.
CREATE TABLE IF NOT EXISTS l1_resolution_decision (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    decided_at TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    method TEXT NOT NULL,
    rationale TEXT NOT NULL,
    evidence_artifact_id INTEGER REFERENCES l0_artifact(artifact_id),
    supersedes_decision_id INTEGER REFERENCES l1_resolution_decision(decision_id),
    CHECK (supersedes_decision_id < decision_id)
);
-- Historical roster membership is not inferred from a player's in-game side.
-- Unix seconds are UTC; end is exclusive, NULL means still open. Different
-- team intervals may overlap (stand-ins, mixes). Each row has a source-backed
-- decision; end-date corrections should be approved separately.
CREATE TABLE IF NOT EXISTS l1_team_membership (
    membership_id INTEGER PRIMARY KEY,
    player_id INTEGER NOT NULL REFERENCES l1_player(player_id),
    team_id INTEGER NOT NULL REFERENCES l1_team(team_id),
    roster_role TEXT NOT NULL DEFAULT 'player',
    valid_from_unix INTEGER NOT NULL CHECK (typeof(valid_from_unix) = 'integer'),
    valid_until_unix INTEGER CHECK (
        valid_until_unix IS NULL
        OR (typeof(valid_until_unix) = 'integer' AND valid_until_unix > valid_from_unix)),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    UNIQUE (player_id, team_id, roster_role, valid_from_unix)
);
-- Several different GOTV/POV recordings may resolve to one match map. The
-- independent source_match/source_map/source_round assertions remain intact.
CREATE TABLE IF NOT EXISTS l1_recording_resolution (
    demo_file_id INTEGER NOT NULL REFERENCES l0_demo_file(demo_file_id),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    match_map_id INTEGER REFERENCES l1_match_map(match_map_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'unresolved')),
    CHECK (outcome <> 'accepted' OR match_map_id IS NOT NULL),
    PRIMARY KEY (demo_file_id, decision_id)
);
CREATE TABLE IF NOT EXISTS l1_match_resolution (
    source_match_id INTEGER NOT NULL REFERENCES l1_source_match(source_match_id),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    match_id INTEGER REFERENCES l1_match(match_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'unresolved')),
    CHECK (outcome <> 'accepted' OR match_id IS NOT NULL),
    PRIMARY KEY (source_match_id, decision_id)
);
CREATE TABLE IF NOT EXISTS l1_map_resolution (
    source_map_id INTEGER NOT NULL REFERENCES l1_source_map(source_map_id),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    match_map_id INTEGER REFERENCES l1_match_map(match_map_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'unresolved')),
    CHECK (outcome <> 'accepted' OR match_map_id IS NOT NULL),
    PRIMARY KEY (source_map_id, decision_id)
);
CREATE TABLE IF NOT EXISTS l1_team_resolution (
    source_team_id INTEGER NOT NULL REFERENCES l1_source_team(source_team_id),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    team_id INTEGER REFERENCES l1_team(team_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'unresolved')),
    CHECK (outcome <> 'accepted' OR team_id IS NOT NULL),
    PRIMARY KEY (source_team_id, decision_id)
);
CREATE TABLE IF NOT EXISTS l1_round_resolution (
    source_round_id INTEGER NOT NULL REFERENCES l1_source_round(source_round_id),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    round_id INTEGER REFERENCES l1_round(round_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'unresolved')),
    CHECK (outcome <> 'accepted' OR round_id IS NOT NULL),
    PRIMARY KEY (source_round_id, decision_id)
);
CREATE TABLE IF NOT EXISTS l1_player_resolution (
    source_actor_id INTEGER NOT NULL REFERENCES l1_source_actor(source_actor_id),
    decision_id INTEGER NOT NULL REFERENCES l1_resolution_decision(decision_id),
    player_id INTEGER REFERENCES l1_player(player_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'unresolved')),
    CHECK (outcome <> 'accepted' OR player_id IS NOT NULL),
    PRIMARY KEY (source_actor_id, decision_id)
);

-- A clock, output, round window or actor-side change must be represented by a new run.
-- The run itself can transition once from running to its terminal status.
CREATE TRIGGER IF NOT EXISTS l0_artifact_freeze_update BEFORE UPDATE ON l0_artifact
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_artifact_freeze_delete BEFORE DELETE ON l0_artifact
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_artifact_freeze_insert BEFORE INSERT ON l0_artifact
WHEN EXISTS (SELECT 1 FROM l0_artifact WHERE artifact_id = NEW.artifact_id OR sha256 = NEW.sha256)
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l0_parser_version_freeze_update BEFORE UPDATE ON l0_parser_version
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_parser_version_freeze_delete BEFORE DELETE ON l0_parser_version
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_parser_version_freeze_insert BEFORE INSERT ON l0_parser_version
WHEN EXISTS (SELECT 1 FROM l0_parser_version WHERE parser_version_id = NEW.parser_version_id OR (parser_id, version_key) = (NEW.parser_id, NEW.version_key))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l0_parse_run_freeze_update BEFORE UPDATE ON l0_parse_run
WHEN OLD.status <> 'running' OR NEW.status = 'running'
OR (OLD.parse_run_id, OLD.run_key, OLD.parser_version_id, OLD.input_artifact_id,
    OLD.config_artifact_id, OLD.environment_artifact_id, OLD.started_at)
IS NOT (NEW.parse_run_id, NEW.run_key, NEW.parser_version_id, NEW.input_artifact_id,
    NEW.config_artifact_id, NEW.environment_artifact_id, NEW.started_at)
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_parse_run_freeze_delete BEFORE DELETE ON l0_parse_run
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_parse_run_freeze_insert BEFORE INSERT ON l0_parse_run
WHEN EXISTS (SELECT 1 FROM l0_parse_run WHERE parse_run_id = NEW.parse_run_id OR run_key = NEW.run_key)
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l0_parse_output_freeze_update BEFORE UPDATE ON l0_parse_output
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_parse_output_freeze_delete BEFORE DELETE ON l0_parse_output
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_parse_output_freeze_insert BEFORE INSERT ON l0_parse_output
WHEN EXISTS (SELECT 1 FROM l0_parse_output WHERE (parse_run_id, output_key) = (NEW.parse_run_id, NEW.output_key))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l0_tick_clock_freeze_update BEFORE UPDATE ON l0_tick_clock
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_tick_clock_freeze_delete BEFORE DELETE ON l0_tick_clock
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_tick_clock_freeze_insert BEFORE INSERT ON l0_tick_clock
WHEN EXISTS (SELECT 1 FROM l0_tick_clock WHERE clock_id = NEW.clock_id OR (parse_run_id, clock_key) = (NEW.parse_run_id, NEW.clock_key))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l0_map_version_freeze_update BEFORE UPDATE ON l0_map_version
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_map_version_freeze_delete BEFORE DELETE ON l0_map_version
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_map_version_freeze_insert BEFORE INSERT ON l0_map_version
WHEN EXISTS (SELECT 1 FROM l0_map_version WHERE map_version_id = NEW.map_version_id OR (map_id, version_key) = (NEW.map_id, NEW.version_key))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l0_map_geometry_freeze_update BEFORE UPDATE ON l0_map_geometry
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l0_map_geometry_freeze_delete BEFORE DELETE ON l0_map_geometry
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l0_map_geometry_freeze_insert BEFORE INSERT ON l0_map_geometry
WHEN EXISTS (SELECT 1 FROM l0_map_geometry WHERE geometry_id = NEW.geometry_id OR (map_version_id, geometry_key) = (NEW.map_version_id, NEW.geometry_key))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_source_round_freeze_update BEFORE UPDATE ON l1_source_round
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l1_source_round_freeze_delete BEFORE DELETE ON l1_source_round
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_source_round_freeze_insert BEFORE INSERT ON l1_source_round
WHEN EXISTS (SELECT 1 FROM l1_source_round WHERE source_round_id = NEW.source_round_id OR (source_map_id, source_round_key) = (NEW.source_map_id, NEW.source_round_key))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_source_appearance_freeze_update BEFORE UPDATE ON l1_source_appearance
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be rewritten'); END;
CREATE TRIGGER IF NOT EXISTS l1_source_appearance_freeze_delete BEFORE DELETE ON l1_source_appearance
BEGIN SELECT RAISE(ABORT, 'source provenance cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_source_appearance_freeze_insert BEFORE INSERT ON l1_source_appearance
WHEN EXISTS (SELECT 1 FROM l1_source_appearance WHERE source_appearance_id = NEW.source_appearance_id OR (source_round_id, source_actor_id) = (NEW.source_round_id, NEW.source_actor_id))
BEGIN SELECT RAISE(ABORT, 'source provenance key already exists'); END;

-- Preserve reviewed identity history, including against INSERT OR REPLACE.
CREATE TRIGGER IF NOT EXISTS l1_resolution_decision_keep_update BEFORE UPDATE ON l1_resolution_decision
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_resolution_decision_keep_delete BEFORE DELETE ON l1_resolution_decision
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_resolution_decision_keep_insert BEFORE INSERT ON l1_resolution_decision
WHEN EXISTS (SELECT 1 FROM l1_resolution_decision WHERE decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_recording_resolution_keep_update BEFORE UPDATE ON l1_recording_resolution
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_recording_resolution_keep_delete BEFORE DELETE ON l1_recording_resolution
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_recording_resolution_keep_insert BEFORE INSERT ON l1_recording_resolution
WHEN EXISTS (SELECT 1 FROM l1_recording_resolution WHERE demo_file_id = NEW.demo_file_id AND decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_match_resolution_keep_update BEFORE UPDATE ON l1_match_resolution
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_match_resolution_keep_delete BEFORE DELETE ON l1_match_resolution
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_match_resolution_keep_insert BEFORE INSERT ON l1_match_resolution
WHEN EXISTS (SELECT 1 FROM l1_match_resolution WHERE source_match_id = NEW.source_match_id AND decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_map_resolution_keep_update BEFORE UPDATE ON l1_map_resolution
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_map_resolution_keep_delete BEFORE DELETE ON l1_map_resolution
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_map_resolution_keep_insert BEFORE INSERT ON l1_map_resolution
WHEN EXISTS (SELECT 1 FROM l1_map_resolution WHERE source_map_id = NEW.source_map_id AND decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_team_resolution_keep_update BEFORE UPDATE ON l1_team_resolution
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_team_resolution_keep_delete BEFORE DELETE ON l1_team_resolution
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_team_resolution_keep_insert BEFORE INSERT ON l1_team_resolution
WHEN EXISTS (SELECT 1 FROM l1_team_resolution WHERE source_team_id = NEW.source_team_id AND decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_round_resolution_keep_update BEFORE UPDATE ON l1_round_resolution
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_round_resolution_keep_delete BEFORE DELETE ON l1_round_resolution
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_round_resolution_keep_insert BEFORE INSERT ON l1_round_resolution
WHEN EXISTS (SELECT 1 FROM l1_round_resolution WHERE source_round_id = NEW.source_round_id AND decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;
CREATE TRIGGER IF NOT EXISTS l1_player_resolution_keep_update BEFORE UPDATE ON l1_player_resolution
BEGIN SELECT RAISE(ABORT, 'append a new identity decision instead'); END;
CREATE TRIGGER IF NOT EXISTS l1_player_resolution_keep_delete BEFORE DELETE ON l1_player_resolution
BEGIN SELECT RAISE(ABORT, 'identity decision history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS l1_player_resolution_keep_insert BEFORE INSERT ON l1_player_resolution
WHEN EXISTS (SELECT 1 FROM l1_player_resolution WHERE source_actor_id = NEW.source_actor_id AND decision_id = NEW.decision_id)
BEGIN SELECT RAISE(ABORT, 'identity decision record already exists'); END;

CREATE VIEW IF NOT EXISTS l1_current_round_link AS
SELECT a.source_round_id, a.round_id, a.decision_id
FROM l1_round_resolution AS a
WHERE a.outcome = 'accepted' AND NOT EXISTS (
    SELECT 1 FROM l1_round_resolution AS b
    WHERE b.source_round_id = a.source_round_id AND b.decision_id > a.decision_id
);
CREATE VIEW IF NOT EXISTS l1_current_recording_link AS
SELECT a.demo_file_id, a.match_map_id, a.decision_id
FROM l1_recording_resolution AS a
WHERE a.outcome = 'accepted' AND NOT EXISTS (
    SELECT 1 FROM l1_recording_resolution AS b
    WHERE b.demo_file_id = a.demo_file_id AND b.decision_id > a.decision_id
);
CREATE VIEW IF NOT EXISTS l1_current_match_link AS
SELECT a.source_match_id, a.match_id, a.decision_id
FROM l1_match_resolution AS a
WHERE a.outcome = 'accepted' AND NOT EXISTS (
    SELECT 1 FROM l1_match_resolution AS b
    WHERE b.source_match_id = a.source_match_id AND b.decision_id > a.decision_id
);
CREATE VIEW IF NOT EXISTS l1_current_player_link AS
SELECT a.source_actor_id, a.player_id, a.decision_id
FROM l1_player_resolution AS a
WHERE a.outcome = 'accepted' AND NOT EXISTS (
    SELECT 1 FROM l1_player_resolution AS b
    WHERE b.source_actor_id = a.source_actor_id AND b.decision_id > a.decision_id
);
COMMIT;
