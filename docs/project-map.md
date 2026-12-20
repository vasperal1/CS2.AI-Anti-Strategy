# CS2.AI: upstream project map

These are candidate components, not nine dependencies to install. This design is based on upstream documentation; runtime verification is recorded separately. Keep parser observations, tactical interpretations, and AI wording distinct.

| Project | Primary purpose | What CS2.AI should take from it |
|---|---|---|
| [CS Demo Manager](https://github.com/akiver/cs-demo-manager) | Desktop demo library, match review, and replay workflow | Preserve the existing workflow; make the source optional, not the owner of CS2.AI’s data. |
| [CS Demo Analyzer](https://github.com/akiver/cs-demo-analyzer) | Go library/CLI that converts demos into match analysis | Candidate adapter for the existing export. Its [parser import](https://github.com/akiver/cs-demo-analyzer/blob/main/pkg/api/analyzer.go) uses demoinfocs; do not count them as independent evidence. |
| [demoinfocs-golang](https://github.com/markus-wa/demoinfocs-golang) | Event-oriented Go decoder for `.dem` | Compare stream events and clocks, and use it directly if Analyzer does not expose a needed field. |
| [demoparser2](https://github.com/LaihoE/demoparser) | Query-oriented Rust decoder with Python/JS APIs | Start with this for targeted events and tick properties; measure fidelity on current demos before choosing it as default. |
| [Awpy](https://github.com/pnxenopoulos/awpy) | Python-friendly parsing, analysis tables, and map context | Compare ready-made blinds, smoke timing, round economy, and sampled player states. Check the installed version’s decoder before treating it as independent. |
| [CS2 Demo Format](https://github.com/Starfie1d1272/cs2-demo-format) | Versioned ZIP interchange contract and `cs2df` reference exporter/validator | Use as an interoperability boundary. A structurally valid export is not proof the tactical interpretation is correct. Match the importer to the **schema version**, not the exporter package version. |
| [CS2 Demo Analysis Kit](https://github.com/Starfie1d1272/cs2-demo-analysis-kit) | Reusable analysis, tactics, and replay components plus a desktop Studio | Compare its opening-control and clustering output on known rounds. The project distinguishes MIT ecosystem packages from AGPL Studio code; check the exact files and notices before reusing them. |
| [CS2OpenDev / CS2DemoKit](https://github.com/CS2OpenDev/CS2DemoKit) | .NET parsing, rules-based analysis and tick seeking; [DemoViewer.NET](https://github.com/CS2OpenDev/DemoViewer.NET) uses the kit | Evaluate reproducible clip rules and replay navigation. Preserve frame vs server clocks. The kit documents adapted decoding code; it is not wholly independent of every other parser. |
| [CS-NET](https://github.com/Gary2005/cs-net) | Experimental local model and 3D replay for spatial/aim analysis | Later prediction comparison, not an evidence source or an LLM replacement. Verify the weight terms separately from the source-code license. |

## Intended vertical slice

1. Ingest supported demo inputs through an adapter into one typed fact model. Preserve raw inputs and parser provenance in any real deployment.
2. Normalize match, round, player, side appearance, route observation, and plant. Represent missing evidence explicitly rather than filling it with zero. Keep human-confirmed labels separate from parser output when extending the schema.
3. Group opponent pistol rounds by map and side. Report the number of rounds, how many had enough evidence, how many followed a route, and how many planted, with round/tick references.
4. Before adding a model or UI, run the same manually reviewed rounds through two parser families. Reconcile warm-up/restarts, side swaps, round numbering, tick clocks, handling of missing positions, and exact plant attribution. Measure wall time and memory on the same machine; do not choose a parser from marketing benchmarks.
5. Add tactical pattern comparison only after the first fixture holds up. Generate human-readable scouting notes from these facts; never infer comms or the IGL’s intended call from a route alone.

The two STTK Mirage pistol rounds discussed in ChatGPT are acceptance targets, not test data in this workspace. Their `.dem` file and manually reviewed tick references were not supplied to this standalone build.

## Compatibility notes to carry into integration

- The reviewed CSDM dependency list pins a release of CS Demo Analyzer; the reviewed Analyzer source imports the v4 demoinfocs module. A direct comparison against another demoinfocs release is a version comparison, not completely independent evidence.
- The current Awpy 3.x documentation describes its own Rust core, while older CS2 Awpy releases used demoparser2. Check the actual release installed rather than assuming all Awpy outputs share the same decoder.
- CS2DF packages can have versioned schemas independent of the exporter. The tested public Mirage file declares schema 3.0 and contains a manifest, match metadata, official rounds, players, events and a replay stream. In particular, a pickup or drop event can have a site value and still must not count as a plant.
- Consider adding a source and review history before comparing parser outputs in one database. The first implementation deliberately uses separate databases for conflicting imports of the same demo.
- If matching round clocks, agree on a common basis and audit the conversion against the playhead. A numeric tick without its clock is ambiguous.
