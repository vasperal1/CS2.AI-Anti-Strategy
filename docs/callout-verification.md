# How CS2.AI verifies Dust II callouts

CS2.AI's real-demo callout rule starts **from the replay**, not from estimating
which drawn polygon contains a dot. CS2 Demo Format's replay holds a per-player `place` index
into `placeDict` at each sampled tick. The underlying parser exposes CS2's
`m_szLastPlaceName` as `last_place_name`. Show a readable alias such as
`MidDoors → Mid Doors`, but retain the original name, player, round, tick, and
position. Keep `Catwalk` and `ShortStairs` separate unless Jack explicitly defines
a broader grouping. Missing/blank places remain unknown.

**What was checked.** Against the [May 17, 2026 Spirit vs. Falcons Dust II
package](https://github.com/Starfie1d1272/cs2-demo-analysis-kit/blob/4cd9899e09ade26dfe514f533c4ac61a76c2b012/fixtures/input/sample-2026-05-17_de_dust2_Team_Spirit_16-12_Team_Falcons.zip)
(ZIP SHA-256 `e83ddd2255fd1559190afd3808323d8ddc8f0f7866cbbeefc25c0b0c27d9a201`),
I joined the alive player tracks to their actual side that round, decoded XYZ
with the [CS2DF field contract](https://github.com/Starfie1d1272/cs2-demo-format/blob/main/docs/field-contract.md),
and tested XYZ against every named convex hull from [Awpy-data
2000952](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000952). A hull
match here means all of its world-space planes contain the point; multiple
hulls with the same label count as one name. Checks use only live samples from
freeze end through scoring end, not post-round tails.

| Native replay label | Newer geometry agrees | Example |
| --- | ---: | --- |
| CT pistol snapshot at +5.0s (five Falcons R1, five Spirit R13) | 9 / 10 samples | Both m0NESY and TeSeS show Mid Doors at R1 tick 2624; only m0NESY's XYZ lies in that hull. TeSeS's sample lies in no named hull. |
| Mid Doors, all alive CT samples in those two pistol rounds | 557 / 603 samples | All 46 disagreements were no named hull. |
| Catwalk, alive samples on either side across all 28 rounds | 6,467 / 7,020 samples | R2 sh1ro at tick 12948 agrees; tick 13100 has no named hull. The two CT pistol rounds had no alive CT sample with native Catwalk. |
| Short Stairs, alive samples on either side across all 28 rounds | 5,605 / 5,620 samples | Near the Catwalk boundary in R5, magixx's native labels and the newer hull even disagree in opposite directions at ticks 34749 and 34781. |

**What's not verified.** The ZIP doesn't carry the actual server ClientVersion
or a map-archive hash. The [public CS2 depot before the match](https://github.com/SteamTracking/GameTracking-CS2/blob/11d696ea9cb247379a6c4410aa991125b62b5c7a/game/csgo/steam.inf)
was ClientVersion 2000825, but that doesn't prove the tournament server build.
No matching Awpy-data callout release was found; the volumes used here are from
December. These counts are cross-version agreement checks, **not accuracy
scores**. Rounded replay positions, overlapping or missing hulls, and the
engine retaining its last known place can all matter near boundaries. The
position plot alone isn't a measurement of map wall geometry.

**How to use this.** Click a finding to open the specific demo, round and tick.
Show the recorded sample tick separately from the event tick if they differ.
For a grenade, report *where the thrower was last sampled* just before release,
not where the grenade landed. Preserve throw and effect markers separately.
Native labels are useful evidence; exact volume verification requires the demo's
matching local map build or a confirmed equivalent asset hash. Keep an explicit
unknown or disagreement instead of replacing a recorded label with a guess.

Sources: [demoparser's property mapping](https://github.com/LaihoE/demoparser/blob/main/README.md),
[Awpy in-game callout lookup](https://awpy.readthedocs.io/en/latest/nav.html),
[Awpy-data hull extraction and asset notice](https://github.com/pnxenopoulos/awpy-data).
No Valve radar art, map archives, callout hulls, or public demo files are bundled.
