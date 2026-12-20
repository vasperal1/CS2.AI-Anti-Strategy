-- Bobby: one canonical set of round facts, not a copy per parser.
-- SQLite requires foreign_keys to be set on every connection, before BEGIN.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS demo (
    id       TEXT NOT NULL PRIMARY KEY CHECK (length(trim(id)) > 0),
    map_name TEXT NOT NULL CHECK (length(trim(map_name)) > 0)
);

CREATE TABLE IF NOT EXISTS round (
    demo_id    TEXT NOT NULL REFERENCES demo(id) ON DELETE CASCADE,
    number     INTEGER NOT NULL CHECK (typeof(number) = 'integer' AND number >= 1),
    start_tick INTEGER NOT NULL CHECK (typeof(start_tick) = 'integer' AND start_tick >= 0),
    end_tick   INTEGER NOT NULL CHECK (typeof(end_tick) = 'integer' AND end_tick >= start_tick),
    tick_clock TEXT NOT NULL DEFAULT 'demo' CHECK (length(trim(tick_clock)) > 0),
    PRIMARY KEY (demo_id, number)
);

-- Preserve full Steam IDs and fixture aliases without floating-point conversion.
CREATE TABLE IF NOT EXISTS player (
    id TEXT NOT NULL PRIMARY KEY CHECK (length(trim(id)) > 0)
);

CREATE TABLE IF NOT EXISTS appearance (
    demo_id      TEXT NOT NULL,
    round_number INTEGER NOT NULL,
    player_id    TEXT NOT NULL REFERENCES player(id),
    side         TEXT NOT NULL CHECK (side IN ('T', 'CT')),
    PRIMARY KEY (demo_id, round_number, player_id),
    FOREIGN KEY (demo_id, round_number) REFERENCES round(demo_id, number) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS appearance_by_player
    ON appearance(player_id, demo_id, round_number);

-- A single assessment per site and appearance, not a stream of position samples.
CREATE TABLE IF NOT EXISTS route_observation (
    demo_id      TEXT NOT NULL,
    round_number INTEGER NOT NULL,
    player_id    TEXT NOT NULL,
    site         TEXT NOT NULL CHECK (site IN ('A', 'B')),
    status       TEXT NOT NULL CHECK (status IN ('observed', 'not_observed', 'unknown')),
    start_tick   INTEGER,
    end_tick     INTEGER,
    PRIMARY KEY (demo_id, round_number, player_id, site),
    FOREIGN KEY (demo_id, round_number, player_id)
        REFERENCES appearance(demo_id, round_number, player_id) ON DELETE CASCADE,
    CHECK (
        (status <> 'observed' AND start_tick IS NULL AND end_tick IS NULL)
        OR
        (typeof(start_tick) = 'integer' AND typeof(end_tick) = 'integer'
         AND start_tick >= 0 AND end_tick >= start_tick)
    )
);

-- At most one recorded successful plant per round, independent of route labels.
CREATE TABLE IF NOT EXISTS plant (
    demo_id      TEXT NOT NULL,
    round_number INTEGER NOT NULL,
    player_id    TEXT NOT NULL,
    site         TEXT NOT NULL CHECK (site IN ('A', 'B')),
    tick         INTEGER NOT NULL CHECK (typeof(tick) = 'integer' AND tick >= 0),
    PRIMARY KEY (demo_id, round_number),
    FOREIGN KEY (demo_id, round_number, player_id)
        REFERENCES appearance(demo_id, round_number, player_id) ON DELETE CASCADE
);

-- Cross-table checks cannot be expressed as SQLite CHECK constraints.
CREATE TRIGGER IF NOT EXISTS route_bounds_insert
BEFORE INSERT ON route_observation
WHEN NEW.start_tick IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM round WHERE demo_id = NEW.demo_id AND number = NEW.round_number
    AND NEW.start_tick >= start_tick AND NEW.end_tick <= end_tick
)
BEGIN
    SELECT RAISE(ABORT, 'route window outside round');
END;

CREATE TRIGGER IF NOT EXISTS route_bounds_update
BEFORE UPDATE ON route_observation
WHEN NEW.start_tick IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM round WHERE demo_id = NEW.demo_id AND number = NEW.round_number
    AND NEW.start_tick >= start_tick AND NEW.end_tick <= end_tick
)
BEGIN
    SELECT RAISE(ABORT, 'route window outside round');
END;

CREATE TRIGGER IF NOT EXISTS plant_valid_insert
BEFORE INSERT ON plant
WHEN NOT EXISTS (
    SELECT 1 FROM round r
    JOIN appearance a ON a.demo_id = r.demo_id AND a.round_number = r.number
    WHERE r.demo_id = NEW.demo_id AND r.number = NEW.round_number
    AND a.player_id = NEW.player_id AND a.side = 'T'
    AND NEW.tick BETWEEN r.start_tick AND r.end_tick
)
BEGIN
    SELECT RAISE(ABORT, 'plant requires a T appearance and a tick inside the round');
END;

CREATE TRIGGER IF NOT EXISTS plant_valid_update
BEFORE UPDATE ON plant
WHEN NOT EXISTS (
    SELECT 1 FROM round r
    JOIN appearance a ON a.demo_id = r.demo_id AND a.round_number = r.number
    WHERE r.demo_id = NEW.demo_id AND r.number = NEW.round_number
    AND a.player_id = NEW.player_id AND a.side = 'T'
    AND NEW.tick BETWEEN r.start_tick AND r.end_tick
)
BEGIN
    SELECT RAISE(ABORT, 'plant requires a T appearance and a tick inside the round');
END;

-- Protect existing child facts when an earlier record is corrected.
CREATE TRIGGER IF NOT EXISTS protect_round_evidence
BEFORE UPDATE OF start_tick, end_tick, tick_clock ON round
WHEN EXISTS (
    SELECT 1 FROM route_observation WHERE demo_id = OLD.demo_id AND round_number = OLD.number
    AND start_tick IS NOT NULL
    AND (start_tick < NEW.start_tick OR end_tick > NEW.end_tick OR NEW.tick_clock <> OLD.tick_clock)
) OR EXISTS (
    SELECT 1 FROM plant WHERE demo_id = OLD.demo_id AND round_number = OLD.number
    AND (tick NOT BETWEEN NEW.start_tick AND NEW.end_tick OR NEW.tick_clock <> OLD.tick_clock)
)
BEGIN
    SELECT RAISE(ABORT, 'round change would invalidate evidence ticks');
END;

CREATE TRIGGER IF NOT EXISTS protect_planter_side
BEFORE UPDATE OF side ON appearance
WHEN NEW.side <> 'T' AND EXISTS (
    SELECT 1 FROM plant WHERE demo_id = OLD.demo_id AND round_number = OLD.round_number
    AND player_id = OLD.player_id
)
BEGIN
    SELECT RAISE(ABORT, 'planter must be on T side');
END;
