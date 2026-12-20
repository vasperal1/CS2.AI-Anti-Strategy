# Verification

Tests distinguish fabricated coaching fixtures from independently sourced game data. The two STTK rounds Jack discussed were not supplied to this standalone workspace. No private demo was uploaded, and no external model was used.

| Input | Verified result |
|---|---|
| Four-round synthetic JSON | 4 eligible rounds; 2 observed B approaches across 3 classified rounds; 1 unknown; 1 observed approach followed by a recorded B plant. Two players in one round count once. |
| [DAK public Mirage ZIP](https://github.com/Starfie1d1272/cs2-demo-analysis-kit/blob/main/fixtures/input/sample-2026-02-09_de_mirage_FURIA_13-11_Team_Vitality.zip) | 24 eligible T-side rounds across both teams, 7 with positive native Apartments samples, 17 unknown, 2 subsequent B plants among the 7. This is a positive-presence check, **not** a 100% route frequency or a team-specific finding. |
| [CS2DemoKit public raw Nuke sample](https://github.com/CS2OpenDev/CS2DemoKit/blob/main/tests/assets/sample-de_nuke.dem) | The demoparser2 import retained 2 complete rounds; one recorded A plant at demo tick 13085. No Nuke route classifier was run. |

Third-party samples are linked, not included. The Mirage ZIP SHA-256 is `7bd863b5e9ac855d47718552af910f2564534b6b6ade519214160fa8c341daa8`; the Nuke raw demo SHA-256 is `ab09a78268e24db2fe6c21672c9faadd631452cdc735b20aa193e86d2173801f`.

Run the bundled suite from the extracted folder on Windows PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

### Same demo, two decoders

Awpy 3.7.0 was also tested against the raw Nuke sample. Both adapters returned
two complete rounds and a recorded A plant at tick 13085. Awpy did not expose
the first round's start marker; its adapter retained the observed freeze-end
tick 9682 as the start of the **available evidence window**, not as the true
round-start tick. Demoparser2 exposed a start at tick 4505. Their round-end
ticks and recorded plant agreed. This is one cross-check, not a general
accuracy or speed ranking. Compare alternative imports in separate prototype
databases; the six-layer design is where both source versions can coexist.

### Akiver JSON adapters

Five real [upstream CS Demo Analyzer snapshots](https://github.com/akiver/cs-demo-analyzer/tree/7b57af01a6b3641a459e7f7004a54cc32c0ac979/tests/snapshots)
passed import, repeated import, reporting, and foreign-key integrity: **96 rounds,
876 appearances, and 51 in-round plants**. Five completed plant events after the
round result had already been decided were kept out of this scouting count.
These inputs do not supply CS2.AI route labels, so route status stayed unknown.
A CS:GO snapshot was refused. The alternate CS Demo Manager desktop JSON shape
was tested with a synthetic fixture, not an export produced by a live desktop
installation. The CSDM checksum and ingame tick clock are not assumed to equal
a raw file SHA-256 or its clock.

### Six-layer design and five-recording acceptance

Run `python design/validate.py`. The design fixtures are synthetic and use
temporary, separate databases. They exercise two source files resolving to a
single match, historical sides and roster movement, simultaneous recorded
events, a finding spanning 15 rounds across eight matches, and review and
dataset-release handling.

A separate Dust II fixture starts with **five recordings**. Two represent the
same map, leaving **four eligible Team A CT pistols**; three openings are
classified and one remains unknown. A labeled two-CT B setup appears in two
classified rounds, with replay pins. It could occur in two or three of the
four rounds depending on the unknown, an observed-share bound rather than a
prediction. The study reads explicit round designations and reviewed openings;
it does not automatically generate those labels from raw demo uploads.
