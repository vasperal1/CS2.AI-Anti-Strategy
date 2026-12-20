-- Experimental data model. Install after layers_0_1.sql, never into v0.
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
BEGIN;

-- L2. A source row is NOT a canonical event. Native keys may be row ordinals
-- within a parser output. Neither time nor event type is an event identifier.
CREATE TABLE IF NOT EXISTS l2_source_event (
    source_event_id INTEGER PRIMARY KEY,
    parse_run_id INTEGER NOT NULL,
    output_key TEXT NOT NULL,
    source_round_id INTEGER NOT NULL,
    source_locator TEXT NOT NULL CHECK (length(trim(source_locator)) > 0),
    raw_kind TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('recorded','parser_derived','unknown')),
    clock_id INTEGER,
    native_tick INTEGER,
    reported_place TEXT,
    FOREIGN KEY (parse_run_id, output_key) REFERENCES l0_parse_output(parse_run_id, output_key),
    FOREIGN KEY (parse_run_id, source_round_id) REFERENCES l1_source_round(parse_run_id, source_round_id),
    FOREIGN KEY (parse_run_id, clock_id) REFERENCES l0_tick_clock(parse_run_id, clock_id),
    CHECK (native_tick IS NULL OR (clock_id IS NOT NULL AND typeof(native_tick) = 'integer')),
    UNIQUE (parse_run_id, output_key, source_locator),
    UNIQUE (source_round_id, source_event_id)
);
CREATE INDEX IF NOT EXISTS l2_source_time ON l2_source_event(source_round_id, clock_id, native_tick);
CREATE TABLE IF NOT EXISTS l2_source_participant (
    source_round_id INTEGER NOT NULL,
    source_event_id INTEGER NOT NULL,
    source_appearance_id INTEGER NOT NULL,
    role_key TEXT NOT NULL,
    PRIMARY KEY (source_event_id, source_appearance_id, role_key),
    FOREIGN KEY (source_round_id, source_event_id)
        REFERENCES l2_source_event(source_round_id, source_event_id),
    FOREIGN KEY (source_round_id, source_appearance_id)
        REFERENCES l1_source_appearance(source_round_id, source_appearance_id)
);

-- A canonical event has no universal tick. Replay through an assertion's
-- source event, retaining both native clocks even if their numbers coincide.
CREATE TABLE IF NOT EXISTS l2_event (
    event_id INTEGER PRIMARY KEY,
    round_id INTEGER NOT NULL REFERENCES l1_round(round_id),
    event_key TEXT NOT NULL CHECK (length(trim(event_key)) > 0),
    kind TEXT NOT NULL CHECK (length(trim(kind)) > 0),
    site TEXT CHECK (site IN ('A','B')),
    UNIQUE (round_id, event_key),
    UNIQUE (round_id, event_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS l2_one_completed_plant
    ON l2_event(round_id) WHERE kind = 'bomb_planted';
CREATE TABLE IF NOT EXISTS l2_participant (
    event_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    appearance_id INTEGER NOT NULL,
    role_key TEXT NOT NULL,
    PRIMARY KEY (event_id, appearance_id, role_key),
    FOREIGN KEY (round_id, event_id) REFERENCES l2_event(round_id, event_id),
    FOREIGN KEY (round_id, appearance_id) REFERENCES l1_appearance(round_id, appearance_id)
);
CREATE TABLE IF NOT EXISTS l2_event_position (
    event_id INTEGER NOT NULL REFERENCES l2_event(event_id),
    position_role TEXT NOT NULL,
    geometry_id INTEGER NOT NULL REFERENCES l0_map_geometry(geometry_id),
    x REAL NOT NULL, y REAL NOT NULL, z REAL NOT NULL,
    PRIMARY KEY (event_id, position_role)
);

-- One reusable decision pin. A new L1 decision never rewrites old evidence.
CREATE TABLE IF NOT EXISTS l2_round_binding (
    round_id INTEGER NOT NULL REFERENCES l1_round(round_id),
    source_round_id INTEGER NOT NULL,
    decision_id INTEGER NOT NULL,
    PRIMARY KEY (round_id, source_round_id, decision_id),
    FOREIGN KEY (source_round_id, decision_id)
        REFERENCES l1_round_resolution(source_round_id, decision_id)
);
CREATE TRIGGER IF NOT EXISTS l2_require_accepted_round
BEFORE INSERT ON l2_round_binding
WHEN NOT EXISTS (
    SELECT 1 FROM l1_round_resolution r
    WHERE r.source_round_id = NEW.source_round_id AND r.decision_id = NEW.decision_id
      AND r.round_id = NEW.round_id AND r.outcome = 'accepted'
)
BEGIN
    SELECT RAISE(ABORT, 'event alignment requires an accepted same-round decision');
END;
CREATE TRIGGER IF NOT EXISTS l2_binding_no_update BEFORE UPDATE ON l2_round_binding
BEGIN
    SELECT RAISE(ABORT, 'pin another decision instead of rewriting history');
END;
CREATE TABLE IF NOT EXISTS l2_event_assertion (
    event_id INTEGER NOT NULL,
    source_event_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    source_round_id INTEGER NOT NULL,
    decision_id INTEGER NOT NULL,
    relation TEXT NOT NULL CHECK (relation IN ('supports','refutes','ambiguous')),
    resolution_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    PRIMARY KEY (event_id, source_event_id, decision_id),
    FOREIGN KEY (round_id, event_id) REFERENCES l2_event(round_id, event_id),
    FOREIGN KEY (source_round_id, source_event_id)
        REFERENCES l2_source_event(source_round_id, source_event_id),
    FOREIGN KEY (round_id, source_round_id, decision_id)
        REFERENCES l2_round_binding(round_id, source_round_id, decision_id)
);
CREATE INDEX IF NOT EXISTS l2_assertion_by_source ON l2_event_assertion(source_event_id);

-- L3. A release is versioned code; one execution pins config and one or
-- more successful source runs. Evidence cannot cite a run outside that set.
CREATE TABLE IF NOT EXISTS l3_method (
    method_id INTEGER PRIMARY KEY,
    method_key TEXT NOT NULL,
    version_key TEXT NOT NULL,
    code_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    UNIQUE (method_key, version_key)
);
CREATE TABLE IF NOT EXISTS l3_calculation (
    calculation_id INTEGER PRIMARY KEY,
    calculation_key TEXT NOT NULL UNIQUE,
    method_id INTEGER NOT NULL REFERENCES l3_method(method_id),
    config_artifact_id INTEGER NOT NULL REFERENCES l0_artifact(artifact_id),
    calculated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS l3_calculation_input (
    calculation_id INTEGER NOT NULL REFERENCES l3_calculation(calculation_id),
    parse_run_id INTEGER NOT NULL REFERENCES l0_parse_run(parse_run_id),
    PRIMARY KEY (calculation_id, parse_run_id)
);
CREATE TRIGGER IF NOT EXISTS l3_successful_input BEFORE INSERT ON l3_calculation_input
WHEN NOT EXISTS (
    SELECT 1 FROM l0_parse_run WHERE parse_run_id = NEW.parse_run_id AND status = 'succeeded'
)
BEGIN SELECT RAISE(ABORT, 'calculation input must have succeeded'); END;
CREATE TABLE IF NOT EXISTS l3_finding (
    finding_id INTEGER PRIMARY KEY,
    calculation_id INTEGER NOT NULL REFERENCES l3_calculation(calculation_id),
    finding_key TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('observation','inferred_pattern','encounter')),
    proposition TEXT NOT NULL CHECK (length(trim(proposition)) > 0),
    UNIQUE (calculation_id, finding_key),
    UNIQUE (finding_id, calculation_id)
);
-- A finding has a population, not a single match or round foreign key.
-- Include unknowns and counterexamples in the declared round cohort.
CREATE TABLE IF NOT EXISTS l3_finding_round (
    round_id INTEGER NOT NULL REFERENCES l1_round(round_id),
    finding_id INTEGER NOT NULL REFERENCES l3_finding(finding_id),
    result TEXT NOT NULL CHECK (result IN ('observed','not_observed','unknown')),
    coverage TEXT NOT NULL CHECK (coverage IN ('complete','partial','missing','disputed')),
    reason TEXT,
    PRIMARY KEY (round_id, finding_id),
    CHECK (result <> 'not_observed' OR coverage = 'complete'),
    CHECK (coverage NOT IN ('missing','disputed') OR result = 'unknown'),
    CHECK (result <> 'unknown' OR (reason IS NOT NULL AND length(trim(reason)) > 0))
);
CREATE INDEX IF NOT EXISTS l3_rounds_by_finding ON l3_finding_round(finding_id, round_id);

-- Native replay pins also work for telemetry windows without a discrete
-- event. Clock and source may never be borrowed from a different parse run.
CREATE TABLE IF NOT EXISTS l3_evidence (
    evidence_id INTEGER PRIMARY KEY,
    finding_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    calculation_id INTEGER NOT NULL,
    parse_run_id INTEGER NOT NULL,
    output_key TEXT NOT NULL,
    source_round_id INTEGER NOT NULL,
    decision_id INTEGER NOT NULL,
    clock_id INTEGER NOT NULL,
    start_tick INTEGER NOT NULL CHECK (typeof(start_tick) = 'integer' AND start_tick >= 0),
    end_tick INTEGER NOT NULL CHECK (typeof(end_tick) = 'integer' AND end_tick >= start_tick),
    relation TEXT NOT NULL CHECK (relation IN ('supports','refutes','context')),
    pin_kind TEXT NOT NULL CHECK (pin_kind IN ('event','samples','coverage')),
    source_locator TEXT NOT NULL CHECK (length(trim(source_locator)) > 0),
    source_event_id INTEGER,
    event_id INTEGER,
    CHECK ((pin_kind = 'event') = (source_event_id IS NOT NULL)),
    CHECK (event_id IS NULL OR source_event_id IS NOT NULL),
    FOREIGN KEY (round_id, finding_id) REFERENCES l3_finding_round(round_id, finding_id),
    FOREIGN KEY (finding_id, calculation_id) REFERENCES l3_finding(finding_id, calculation_id),
    FOREIGN KEY (calculation_id, parse_run_id) REFERENCES l3_calculation_input(calculation_id, parse_run_id),
    FOREIGN KEY (parse_run_id, output_key) REFERENCES l0_parse_output(parse_run_id, output_key),
    FOREIGN KEY (parse_run_id, clock_id) REFERENCES l0_tick_clock(parse_run_id, clock_id),
    FOREIGN KEY (parse_run_id, source_round_id) REFERENCES l1_source_round(parse_run_id, source_round_id),
    FOREIGN KEY (round_id, source_round_id, decision_id)
        REFERENCES l2_round_binding(round_id, source_round_id, decision_id),
    FOREIGN KEY (source_round_id, source_event_id)
        REFERENCES l2_source_event(source_round_id, source_event_id),
    FOREIGN KEY (round_id, event_id) REFERENCES l2_event(round_id, event_id),
    FOREIGN KEY (event_id, source_event_id, decision_id)
        REFERENCES l2_event_assertion(event_id, source_event_id, decision_id),
    UNIQUE (round_id, evidence_id),
    UNIQUE (round_id, finding_id, evidence_id)
);
CREATE TRIGGER IF NOT EXISTS l3_check_pin BEFORE INSERT ON l3_evidence
WHEN NOT EXISTS (
    SELECT 1 FROM l1_source_round r JOIN l0_tick_clock c ON c.clock_id = r.clock_id
    WHERE r.source_round_id = NEW.source_round_id AND r.clock_id = NEW.clock_id
      AND c.kind <> 'unknown' AND NEW.start_tick >= r.start_tick AND NEW.end_tick <= r.end_tick
) OR (NEW.source_event_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM l2_source_event e WHERE e.source_event_id = NEW.source_event_id
      AND e.clock_id = NEW.clock_id AND e.output_key = NEW.output_key
      AND e.native_tick BETWEEN NEW.start_tick AND NEW.end_tick
))
BEGIN SELECT RAISE(ABORT, 'replay pin must contain its event on the bounded source round clock'); END;
CREATE TRIGGER IF NOT EXISTS l3_pin_no_update BEFORE UPDATE ON l3_evidence
BEGIN SELECT RAISE(ABORT, 'recompute instead of updating evidence'); END;

CREATE TABLE IF NOT EXISTS l3_encounter (
    encounter_id INTEGER PRIMARY KEY,
    finding_id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    evidence_id INTEGER NOT NULL,
    encounter_kind TEXT NOT NULL,
    UNIQUE (round_id, encounter_id),
    FOREIGN KEY (round_id, finding_id, evidence_id)
        REFERENCES l3_evidence(round_id, finding_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS l3_encounter_participant (
    round_id INTEGER NOT NULL,
    encounter_id INTEGER NOT NULL,
    appearance_id INTEGER NOT NULL,
    role_key TEXT NOT NULL,
    PRIMARY KEY (encounter_id, appearance_id),
    FOREIGN KEY (round_id, encounter_id) REFERENCES l3_encounter(round_id, encounter_id),
    FOREIGN KEY (round_id, appearance_id) REFERENCES l1_appearance(round_id, appearance_id)
);

-- Explicit round-grain binary statistics. Do not materialize stale counts.
CREATE TABLE IF NOT EXISTS l3_statistic (
    statistic_id INTEGER PRIMARY KEY,
    finding_id INTEGER NOT NULL UNIQUE REFERENCES l3_finding(finding_id),
    metric_key TEXT NOT NULL,
    cohort_definition TEXT NOT NULL CHECK (length(trim(cohort_definition)) > 0)
);
-- Rejected/superseded mappings, missing pins, and conflicting pins cannot
-- produce a scored claim. Absence of an observation never creates a negative.
CREATE VIEW IF NOT EXISTS l3_scored_round AS
WITH pins AS (
    SELECT e.finding_id, e.round_id,
           max(a.decision_id IS NULL) AS stale,
           max(e.relation = 'supports' AND e.pin_kind <> 'coverage') AS positive,
           max(e.relation = 'refutes') AS contrary,
           max(e.relation = 'refutes' AND e.pin_kind = 'coverage') AS negative
    FROM l3_evidence e
    LEFT JOIN l1_current_round_link a USING (source_round_id, round_id, decision_id)
    GROUP BY e.finding_id, e.round_id
)
SELECT r.finding_id, r.round_id, r.result AS proposed_result, r.coverage,
       CASE WHEN p.stale = 0 AND p.positive = 1 AND p.contrary = 0 AND r.result = 'observed'
                 THEN 'observed'
            WHEN p.stale = 0 AND p.positive = 0 AND p.negative = 1 AND r.result = 'not_observed'
                 AND r.coverage = 'complete' THEN 'not_observed'
            ELSE 'unknown' END AS result
FROM l3_finding_round r LEFT JOIN pins p USING (finding_id, round_id);

CREATE VIEW IF NOT EXISTS l3_statistic_summary AS
SELECT s.statistic_id, s.finding_id, s.metric_key,
       count(r.round_id) AS eligible_rounds,
       count(CASE WHEN r.result = 'observed' THEN 1 END) AS numerator,
       count(CASE WHEN r.result <> 'unknown' THEN 1 END) AS denominator,
       count(CASE WHEN r.result = 'unknown' THEN 1 END) AS unknown_rounds,
       count(DISTINCT mm.match_id) AS matches,
       1.0 * count(CASE WHEN r.result = 'observed' THEN 1 END)
           / nullif(count(CASE WHEN r.result <> 'unknown' THEN 1 END), 0) AS rate
FROM l3_statistic s
LEFT JOIN l3_scored_round r ON r.finding_id = s.finding_id
LEFT JOIN l1_round cr ON cr.round_id = r.round_id
LEFT JOIN l1_match_map mm ON mm.match_map_id = cr.match_map_id
GROUP BY s.statistic_id, s.finding_id, s.metric_key;

-- Treat observations, versions and calculation outputs as append-only.
-- Set recursive_triggers=ON on each writer so REPLACE cannot skip deletes.
CREATE TRIGGER IF NOT EXISTS l3_input_list_closed BEFORE INSERT ON l3_calculation_input
WHEN EXISTS (SELECT 1 FROM l3_finding WHERE calculation_id = NEW.calculation_id)
BEGIN SELECT RAISE(ABORT, 'pin all parse runs before writing findings'); END;
CREATE TRIGGER IF NOT EXISTS l3_requires_input BEFORE INSERT ON l3_finding
WHEN NOT EXISTS (SELECT 1 FROM l3_calculation_input WHERE calculation_id = NEW.calculation_id)
BEGIN SELECT RAISE(ABORT, 'finding requires at least one upstream parse run'); END;
CREATE TRIGGER IF NOT EXISTS l2_source_event_no_update BEFORE UPDATE ON l2_source_event
BEGIN SELECT RAISE(ABORT, 'l2_source_event is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_source_event_no_delete BEFORE DELETE ON l2_source_event
BEGIN SELECT RAISE(ABORT, 'l2_source_event is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_source_participant_no_update BEFORE UPDATE ON l2_source_participant
BEGIN SELECT RAISE(ABORT, 'l2_source_participant is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_source_participant_no_delete BEFORE DELETE ON l2_source_participant
BEGIN SELECT RAISE(ABORT, 'l2_source_participant is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_event_no_update BEFORE UPDATE ON l2_event
BEGIN SELECT RAISE(ABORT, 'l2_event is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_event_no_delete BEFORE DELETE ON l2_event
BEGIN SELECT RAISE(ABORT, 'l2_event is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_participant_no_update BEFORE UPDATE ON l2_participant
BEGIN SELECT RAISE(ABORT, 'l2_participant is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_participant_no_delete BEFORE DELETE ON l2_participant
BEGIN SELECT RAISE(ABORT, 'l2_participant is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_event_position_no_update BEFORE UPDATE ON l2_event_position
BEGIN SELECT RAISE(ABORT, 'l2_event_position is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_event_position_no_delete BEFORE DELETE ON l2_event_position
BEGIN SELECT RAISE(ABORT, 'l2_event_position is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_event_assertion_no_update BEFORE UPDATE ON l2_event_assertion
BEGIN SELECT RAISE(ABORT, 'l2_event_assertion is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l2_event_assertion_no_delete BEFORE DELETE ON l2_event_assertion
BEGIN SELECT RAISE(ABORT, 'l2_event_assertion is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_method_no_update BEFORE UPDATE ON l3_method
BEGIN SELECT RAISE(ABORT, 'l3_method is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_method_no_delete BEFORE DELETE ON l3_method
BEGIN SELECT RAISE(ABORT, 'l3_method is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_calculation_no_update BEFORE UPDATE ON l3_calculation
BEGIN SELECT RAISE(ABORT, 'l3_calculation is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_calculation_no_delete BEFORE DELETE ON l3_calculation
BEGIN SELECT RAISE(ABORT, 'l3_calculation is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_calculation_input_no_update BEFORE UPDATE ON l3_calculation_input
BEGIN SELECT RAISE(ABORT, 'l3_calculation_input is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_calculation_input_no_delete BEFORE DELETE ON l3_calculation_input
BEGIN SELECT RAISE(ABORT, 'l3_calculation_input is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_finding_no_update BEFORE UPDATE ON l3_finding
BEGIN SELECT RAISE(ABORT, 'l3_finding is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_finding_no_delete BEFORE DELETE ON l3_finding
BEGIN SELECT RAISE(ABORT, 'l3_finding is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_finding_round_no_update BEFORE UPDATE ON l3_finding_round
BEGIN SELECT RAISE(ABORT, 'l3_finding_round is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_finding_round_no_delete BEFORE DELETE ON l3_finding_round
BEGIN SELECT RAISE(ABORT, 'l3_finding_round is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_evidence_no_delete BEFORE DELETE ON l3_evidence
BEGIN SELECT RAISE(ABORT, 'l3_evidence is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_encounter_no_update BEFORE UPDATE ON l3_encounter
BEGIN SELECT RAISE(ABORT, 'l3_encounter is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_encounter_no_delete BEFORE DELETE ON l3_encounter
BEGIN SELECT RAISE(ABORT, 'l3_encounter is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_encounter_participant_no_update BEFORE UPDATE ON l3_encounter_participant
BEGIN SELECT RAISE(ABORT, 'l3_encounter_participant is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_encounter_participant_no_delete BEFORE DELETE ON l3_encounter_participant
BEGIN SELECT RAISE(ABORT, 'l3_encounter_participant is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_statistic_no_update BEFORE UPDATE ON l3_statistic
BEGIN SELECT RAISE(ABORT, 'l3_statistic is append-only'); END;
CREATE TRIGGER IF NOT EXISTS l3_statistic_no_delete BEFORE DELETE ON l3_statistic
BEGIN SELECT RAISE(ABORT, 'l3_statistic is append-only'); END;
COMMIT;
