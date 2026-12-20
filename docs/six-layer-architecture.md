# CS2.AI's split-and-merge architecture

Jack's design treats each upstream project as a candidate component, not as a competing copy of the application. **Split at the raw input; merge only at a documented contract.** Run selected parsers separately against the same recording. Preserve their assertions side by side, then let explicit reconciliation produce the facts CS2.AI uses. A disagreement is a record to investigate, not a majority vote or a last-write-wins update.

| Layer | Primary responsibility | Inputs and outputs |
|---|---|---|
| **0 · Sources and provenance** | Demo files, parser name/version/config, game builds, map geometry, run and input lineage | Immutable content hashes and origins; one record per execution; record failure, unsupported capabilities and unknown game or geometry versions. |
| **1 · Match and identity** | Matches, teams, players, maps, rounds and identity reconciliation | Canonical IDs plus source-specific match/round/player keys and reviewed mappings. Side is scoped to a round, not a player or permanent team identity. |
| **2 · Gameplay events** | Common representations of recorded game events | Source assertions and reconciled normalized events, including event type, participants, locations and clock references. Distinguish a completed plant from a plant attempt, drop or pickup. |
| **3 · Scouting evidence** | Tactical findings, encounters, statistics and supporting evidence | Versioned deterministic detectors and metrics, sample counts, counterexamples, confidence or coverage, and replay windows. Separate observed approach, inferred tendency and advice. |
| **4 · High-frequency telemetry** | Movement, inputs, and spatial telemetry | Partitioned files plus metadata for stream type, sampling, native clock, coordinates and coverage. Join on stable source and canonical identities only after mapping has been reviewed. Raw data is immutable. |
| **5 · Review, training and evaluation** | Reviews, annotations, training examples, dataset releases and evaluation | Immutable review revisions, named release manifests and reproducible scoring. Keep all rounds from a match in a single split; hold out teams when testing generalization to opponents CS2.AI has not seen. |

Layers are responsibility boundaries, **not** a forced ingestion sequence. Layers 2 and 4 can both come from the same parser run. Layer 3 can consume Layer 4 when genuinely needed, while most reports should query compact Layers 1–3. Layer 5 can inform a new detector version but cannot silently overwrite Layer 0–2 observations. SQLite is appropriate for the local metadata and evidence model; high-frequency streams can be stored separately in columnar files rather than one SQLite row for every sample.

## Put the projects where they help most

- **L0–L2 candidates:** Awpy, demoparser2, demoinfocs, CS Demo Analyzer, CS2OpenDev/CS2DemoKit. Keep tool versions and output capabilities explicit. CSDM and Analyzer belong to one upstream parsing chain with demoinfocs.
- **Between L1/L2/L4 producers and consumers:** CS2 Demo Format is a candidate interchange format. It does not reconcile identities by itself.
- **L3 candidates:** DAK for opening control, engagements and tactical grouping; CS2DemoKit for repeatable event rules. Use your existing CSDM viewer or a replay component to inspect evidence.
- **L4/L5 experiments:** CS-NET is a comparison for future predictions, not a source of recorded events and not a substitute for human-reviewed labels.

## Definition of done for a trustworthy first finding

Given a recording, parser versions, and two reviewed rounds, independently find each round in both outputs. Verify each source's clock and route tags, preserve missing or disputed entries, then open the replay to confirm the evidence. The scouting record states the scope, numerator and denominator and separates a recorded plant from an observed B Apartments approach. The explanation can suggest what to practice or review but cannot infer comms or a team call from movement alone.

The delivered command-line prototype and the six-layer design use separate schemas. The first proves the import-to-report slice. The design SQL is an executable starting point for multiple-source reconciliation, telemetry metadata, and reviewed dataset releases; it is not an automatic migration or a deployed production database.

## Structural acceptance cases from Jack

1. **Recording ≠ match.** Ingest two differently encoded recordings and keep two file hashes, two parse histories, and one resolved canonical match. Stable external identity or a deliberate reconciliation decision can establish the match. Similar scoreboard fields alone should not auto-merge two recordings. Check that match-level analytics count the match once.
2. **A player ID does not have a permanent team or side.** Persist external identity links and historical team membership, then record the actual appearance and T/CT assignment at round scope. Exercise a half switch and a roster transfer as separate facts; neither should erase the earlier state.
3. **Tick ≠ event ID.** Keep parser run, source event key or ordinal, and native clock; multiple events at one tick must survive. Reconciliation links source events to a canonical event when supported. It must not collapse two simultaneous distinct events or create evidence by averaging incompatible clocks.
4. **The result must answer “how was this calculated?”** Fix the calculation version, exact configuration, input parse runs, scope and output. Upstream reachability should terminate at immutable demo bytes and the recorded game/map/geometry context. A later parser or configuration makes a new calculation, not an edit to old output.
5. **One finding can cite 15 rounds across eight matches.** A finding has independent identity and many evidence links. Each link can point to a round, event, telemetry window or other typed evidence in its own scope. Supporting and contradicting examples are separate from how broad the finding is. Avoid a mandatory match or round FK on the finding itself.
6. **A human can confirm, reject, or modify a finding.** Record the reviewer, action, timestamp, rationale, source finding version and the revision or replacement if modified. A report can prefer the latest reviewed result, but the original, rejection reasons and changed evidence remain inspectable. Dataset releases pin versions so later corrections do not silently change earlier evaluation data.

## Logical relationship sketch

This is the cross-layer ERD view, not every physical table or index.

```text
Artifact ← Demo file ──< Parse run >── Parser version
                             │             └── exact config artifact on run
                             └──< Source tick clock

Canonical match ──< Match map ──< Canonical round ──< Appearance >── Player
                       ^                                  │             │
                       │                                  │             └──< Team membership >── Team
          Recording resolution >── Demo file             │
          (many recordings to one canonical match map)    └── side in this round

Parse run ──< Source round ──< Source event ──< Reconciliation >── Canonical event
                    │                                                  │
                    └── source clock, not a global key                 │
                                                                       │
Versioned method/config ──< Calculation run ──< Finding ──< Finding scope
                                  │                │          (any number of rounds)
                      exact parse runs/evidence    ├──< Evidence links >── Round/Event/Window
                                                   │
                                                   └──< Human review actions
                                                             └── review/exact revision → frozen release
```

For each merge, favor an external match/Steam identifier, a reliable source
cross-reference or a recorded review decision. Weaker hints can create a
candidate but cannot silently collapse records. Preserve event order and store
native clocks even after alignment; score the alignment's quality separately.
