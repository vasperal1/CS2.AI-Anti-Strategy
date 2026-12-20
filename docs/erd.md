# CS2.AI · replay evidence model

**A route is not a plant.** Two players can approach B in one round. The
report should count that round once, whether a teammate plants there, plants
elsewhere, or no plant is recorded. The database keeps these facts separate.

[Open the full diagram (SVG)](erd.svg) · [Graphviz source](erd.dot) · [SQLite DDL](../src/bobby/schema.sql)

## Logical relationships

```text
Demo  1 ─── 0..* Round  1 ─── 0..* Appearance 0..* ─── 1 Player
                                        │
                                        ├── 0..2 Route observations (one per site)
                                        └── 0..1 Recorded plant (also unique per round)
```

An appearance is a player **in a specific round**. It resolves the many-to-many
relationship between rounds and players. A player can switch sides between
rounds without overwriting history.

## Physical ERD · SQLite

Each group of PK columns forms **one composite key**, not separate unique
columns. The matching FK groups are listed below the diagram.

```mermaid
erDiagram
    demo ||--o{ round : contains
    round ||--o{ appearance : includes
    player ||--o{ appearance : makes
    appearance ||--o{ route_observation : assessed
    appearance ||..o| plant : records
    demo {
        TEXT id PK
        TEXT map_name
    }
    round {
        TEXT demo_id PK, FK
        INTEGER number PK
        INTEGER start_tick
        INTEGER end_tick
        TEXT tick_clock
    }
    player {
        TEXT id PK
    }
    appearance {
        TEXT demo_id PK, FK
        INTEGER round_number PK, FK
        TEXT player_id PK, FK
        TEXT side
    }
    route_observation {
        TEXT demo_id PK, FK
        INTEGER round_number PK, FK
        TEXT player_id PK, FK
        TEXT site PK
        TEXT status
        INTEGER start_tick "nullable"
        INTEGER end_tick "nullable"
    }
    plant {
        TEXT demo_id PK, FK
        INTEGER round_number PK, FK
        TEXT player_id FK
        TEXT site
        INTEGER tick
    }
```

| Relation | One row represents | Foreign key(s) |
|---|---|---|
| `demo` | One recording. Its ID must be consistent across imports. | None |
| `round` | One numbered round in one demo, with its own tick range and clock. | `demo_id → demo.id` |
| `player` | One player ID, kept as text. | None |
| `appearance` | One participant's side (T or CT) that round. | `(demo_id, round_number) → round(demo_id, number)`; `player_id → player.id` |
| `route_observation` | One assessment of a player's route toward site A or B. | `(demo_id, round_number, player_id) → appearance` |
| `plant` | The round's one recorded successful plant, by a T participant. | `(demo_id, round_number, player_id) → appearance` |

This is a third-normal-form model for these facts. Map belongs to the demo,
clock to the round, side to the appearance, route status to the appearance
**and** site, and plant details to the round. There are no stored team totals
or percentages to go stale. A plant references the participant, **not** a
route: the planter need not be the player whose route was observed.

## Evidence rules

- `observed` requires a replay window. `not_observed` is an explicit negative
  assessment. `unknown` means insufficient evidence. A missing assessment
  is not a negative either. For either non-positive status, supply both
  window endpoints or neither.
- Windows are inclusive. Ticks must be integers inside the parent round.
  The clock defaults to `demo`. Convert different time bases before loading
  related events; renaming a clock is not conversion.
- No plant row means **no recorded plant**, not proof that an attempt failed.
  A site label alone does not identify a specific path, callout or intention.
- Multiple observations of the same player/site in one round must resolve
  to one assessment before insert. The schema is for canonical evidence,
  not raw samples. It cannot identify duplicate recordings with different
  IDs or track source disagreements. Keep raw parser exports separate;
  per-source versions, conflicts and reviewer history need a provenance layer.

## Check the round count

Run against [the synthetic fixture](../fixtures/synthetic_mirage.json)
after import. This query answers only “Of rounds with an observed T-side B
route, how many had a **later** recorded B plant?” Same-tick events do not
establish order. This does not estimate B route frequency across all rounds.

```sql
WITH b_rounds AS (
    SELECT r.demo_id, r.round_number, MIN(r.start_tick) AS first_seen
    FROM route_observation AS r
    JOIN appearance AS a USING (demo_id, round_number, player_id)
    WHERE r.demo_id = 'synthetic-mirage'
      AND a.side = 'T' AND r.site = 'B' AND r.status = 'observed'
    GROUP BY r.demo_id, r.round_number
)
SELECT COUNT(*) AS observed_rounds, COUNT(p.tick) AS observed_then_plant
FROM b_rounds AS b
LEFT JOIN plant AS p ON p.demo_id = b.demo_id
    AND p.round_number = b.round_number AND p.site = 'B' AND p.tick > b.first_seen;
```

Expected: **2 observed rounds, 1 later B plant**. Round 1 contains two
positive observations but contributes only once. Round 2 stays in the
denominator even without a plant. Rounds 3 and 4 have no positive B evidence.

## Operating notes

[schema.sql](../src/bobby/schema.sql) creates the tables, index and guards.
Enable `PRAGMA foreign_keys = ON;` on **each** SQLite connection before opening
a transaction. Deleting a demo cascades through rounds and appearances to
their observations and plants, but retains player IDs. Avoid `INSERT OR REPLACE`
on parent rows: SQLite can delete existing children. After an import,
`PRAGMA foreign_key_check;` should return no rows and `PRAGMA integrity_check;`
should return `ok`.
