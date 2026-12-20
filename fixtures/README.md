# Synthetic test inputs

No fixture is a real demo or a claim about a team. They represent **different** matches. Use a separate empty database for each if you want the exact counts below.

- **synthetic_mirage.json** is a hand-labeled CS2.AI input. Two T players head toward B in round 1, but that is **one** observed round, followed by a recorded B plant. Round 2 has another B approach but no recorded plant. Round 3 is unknown: only one of the two T appearances is a confirmed negative. In round 4 both are negative for B, and an A approach and A plant are recorded. Expected T/B result: 4 eligible, 3 classified, 2 observed, 1 confirmed B plant after an observation. There is no pistol-round, team or specific path inference in this fixture.
- **synthetic_cs2df.zip** exercises [CS2 Demo Format](https://github.com/Starfie1d1272/cs2-demo-format/tree/main/spec) 3.0. Its 12 JSON members were checked against the published per-file schemas. It is a tiny fabricated export with two players, no replay stream, and no source demo. Round 1 has a B plant by actor index **0** at tick 2560. Round 2 has only an aborted A attempt. Expected T/B result: 2 eligible, 0 classified, 2 unknown, 1 B plant. The 17-digit identifiers are artificial strings, not profiles. The schema check does not certify any game simulation, statistics or parser benchmark.

To inspect the ZIP without extracting it, run `python -m zipfile -l fixtures/synthetic_cs2df.zip` from the project root.

**synthetic.csdm.json** is a minimal projection of CS Demo Manager desktop's match export, not a complete app backup or another view of either match above. One completed B plant at tick 83, no route labels. The adapter test also translates this synthetic example into the standalone analyzer's field names and numeric identifiers.
