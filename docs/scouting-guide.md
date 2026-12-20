# Scouting guide

[Back to CS2.AI](../README.md)

## Try the four-round example

Use Python 3.10+ from the extracted project root. The JSON and ZIP paths need
only the Python standard library. No install is required:

```powershell
# Windows PowerShell
$env:PYTHONPATH = "src"
python -m bobby ingest fixtures/synthetic_mirage.json --db example.sqlite3
python -m bobby scout --db example.sqlite3 --map de_mirage --side T --site B
```

```sh
# Linux / macOS
export PYTHONPATH=src
python3 -m bobby ingest fixtures/synthetic_mirage.json --db example.sqlite3
python3 -m bobby scout --db example.sqlite3 --map de_mirage --side T --site B
```

**Expected result: 2 of 4 rounds showed a B approach. Only 1 of those
2 had a subsequent B plant.** One round was unknown, so 2 of 3 *classified*
rounds had the approach. This is a
[synthetic regression fixture](../fixtures/synthetic_mirage.json), not match data.

| Round | Why it counts this way |
| --- | --- |
| 1 | Two T players have B route evidence. Count one round. First window starts at tick 1700; B plant at 3200. |
| 2 | B approach at 7900–8300. No recorded plant. |
| 3 | One negative and one unknown. Exclude it from the classified denominator. |
| 4 | Both T players have explicit B negatives. An A plant is not a B plant. |

## Run on your own files

Keep the example database separate. In an activated virtual environment,
`python -m pip install .` installs the `bobby` command. Use
`python -m pip install ".[dem]"` instead to include demoparser2. For the
optional Awpy path use Python 3.11+ and `python -m pip install ".[awpy]"`.
After installation, `bobby` and `python -m bobby` are interchangeable.

```sh
# Use one input per import. These are alternative sources, not extra votes.
python -m bobby ingest reviewed.json --db reviewed.sqlite3
python -m bobby ingest match.csdm.json --db manager.sqlite3
python -m bobby ingest export.zip --db export.sqlite3
python -m bobby ingest match.dem --mirage-apartments --db match.sqlite3
python -m bobby ingest match.dem --format awpy --db awpy.sqlite3

# See the report, or write the full per-player evidence as JSON.
python -m bobby scout --db match.sqlite3 --map de_mirage
python -m bobby scout --db match.sqlite3 --map de_mirage --json > report.json
python -m bobby scout --db example.sqlite3 --round 1 --round 2
```

| Input | What enters the database |
| --- | --- |
| CS2.AI JSON (`.json`) | Reviewed rounds in the fixture's shape, including site labels and evidence windows. Not arbitrary CS Demo Manager JSON. |
| CS Demo Manager / CS Demo Analyzer (`.csdm.json`) | One exported CS2 match with round economies and plant events. Use `--format csdm` for an export named simply `match.json`. |
| CS2 Demo Format (`.zip`) | Supported fields from schema 3.0 or 3.1: round boundaries, player appearances, and recorded plants. This is not a full CS2DF validator. |
| Raw CS2 (`.dem`) | Round, appearance, and plant facts via `demoparser2` by default. Select `--format awpy` for the alternative Awpy projection; no route inference on that path. |

For a CSDM cross-check, export one match as JSON with default settings.
No position dump is required. Keep these imports separate from raw demos:
the Manager / Analyzer adapter uses a `csdm:` checksum ID and the
`csdm:ingame` clock, not a raw file hash or an assumed equivalent tick index.

Use `--format` to override extension detection. For non-reviewed inputs,
route evidence is unknown by default. On Mirage only, `--mirage-apartments`
opts into an experimental positive-only rule for demoparser2 or a CS2DF
export with replay samples. It looks
for a living T player in the native `Apartments` callout in successive samples
after freeze time and before a plant or round decision. This is evidence of
presence, **not** proof of a team commitment. No hit does not mean no approach.

Review the source assumptions before comparing totals. A CS2DF import uses
the roster and team sides, not round-by-round substitutions. The demoparser2 adapter
uses freeze-end player snapshots and completed round boundaries; interrupted
rounds may be absent. It uses the demo SHA-256 as the ID. ZIPs can share
that ID if they include it; otherwise they use a hash of the archive.

## Read the evidence correctly

- Scout defaults to all maps, side T and site B. Use `--map` for an exact map,
  `--side T` or `--side CT` for the observed side, and `--site A` or `--site B`.
  A round needs a recorded appearance on that side to qualify. Each `--round N`
  selects that exact number in **every matching demo**. The report does **not**
  automatically isolate pistols, a named team, or one half. When sides swap,
  verify who was T in each selected round before attributing a tendency.
- One observed route suffices. A negative requires explicit negatives for every
  recorded appearance on the selected side. Missing labels stay unknown.
  Review the roster for completeness before treating a negative as meaningful.
- Plant counts always describe T outcomes, including in CT reports. The
  approach must **start strictly before** a same-site plant to count as
  “then plant.” The planter need not be the observed player.
- The database stores site observations, not full path names or video. Keep the
  original demo and review notes. Compare ticks only within the same clock.
  Do not combine exports of the same match under different IDs: they would
  count twice. With the same ID, an identical import is a no-op and a conflict
  fails without replacing the original. Use separate databases for comparisons.
- The default database is `bobby.sqlite3` in the current directory. Scout opens
  it read-only. Import one file at a time; failures return a nonzero exit code.
  JSON output includes player identifiers, so review it before sharing.

## Verify and extend

**Real file checks:** In the FURIA vs. Vitality Mirage ZIP, the experimental rule found
Apartments evidence in 7 of 24 rounds; 2 had a later B plant. The remaining
17 were unknown, not confirmed negatives. That does **not** establish how
often FURIA went B: the report follows the T side across side switches. A
separate raw Nuke sample yielded 2 complete rounds and 1 recorded A plant.
See [verification notes](verification.md) for sources and limitations.

Run `python -m unittest discover -s tests -v` after installation or with
`PYTHONPATH=src`. The target for the first manual validation is the two reviewed
STTK Mirage T pistols: verify the Apartments window in each demo, then verify
the B plant in only one. Those recordings were not supplied here. The example
above tests the counting logic, not detector accuracy on STTK.

### Project map

- **Running prototype:** [ERD](erd.svg), [relationships and normalization](erd.md),
  [SQLite schema](../src/bobby/schema.sql) and [synthetic inputs](../fixtures/README.md).
- **Multi-parser design:** [six-layer flow](six-layer-flow.svg),
  [architecture](six-layer-architecture.md) and
  [nine upstream projects and their roles](project-map.md).
- **Separate design database:** [layers 0–1](../design/layers_0_1.sql),
  [layers 2–3](../design/layers_2_3.sql), [layers 4–5](../design/layers_4_5.sql).
  Run `python design/validate.py` to check them together in memory.
  This is a design check, not a migration of the CLI database.
- **Five-demo study:** [Dust II CT-pistol design](dust2-ct-pistol.md),
  [read-only reporting views and study inputs](../design/dust2_ct_pistol.sql),
  and the [synthetic acceptance fixture](../design/fixture_dust2_ct_pistol.sql).
  The current study consumes explicit pistol designations and opening labels;
  raw uploads do not generate these labels automatically.
- **Physical cross-layer ERD:** [zoomable SVG](six-layer-physical.svg).
  For a smaller view, start with the six-layer flow or the prototype ERD.

Product direction: CS2.AI is a scouting assistant, not a shot-caller. Start with
what the opponent did, how often it appeared, exceptions, and replay evidence.
An optional suggestion is separate from those facts; the IGL makes the call.

