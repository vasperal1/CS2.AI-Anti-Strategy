# Dataset workflows (5.5.8)

Studio's **Import JSON** previews a Training Pack v2, a single round, an array of rounds, or a ZIP containing JSON members. Choose a unique set ID for each labeling source, including independent human, corrected, and agent sets. The same recording and round may exist independently in multiple sets, and pistol and regulation coverage remain separate. Every import checks the selected origin before any rows can be changed.

In Tactical Studio, the **Annotation set** selector keeps imported human, agent, and corrected sets read-only. Select **Studio (editable)** to return to your own labels. The agent round-call badge compares the same recording, round and side, using the explicit human baseline or the only matching human set when unambiguous.

The codebook treats `anchor` as a CT player role, not a team-wide verdict. Imports warn when an agent applies `not_lurk` to a four-player or larger group. The mop-up flag is true when verified plant liveness shows at most one alive against at least four and null if liveness cannot be verified; a flag does not automatically write an exclusion.

### Training Data Manager

In **Settings → Training Data**, preview an import or choose **Export JSON** on an existing set for a complete archive with quarantined rounds. **Export Clean Pack** uses the prompt profile; choose a set to avoid mixing overlapping labels, and use the split filter when you need a specific evaluation or few-shot selection. **Clear Quarantine** dismisses duplicate-conflict markers without deleting rounds, annotations, or verdicts. It leaves unlinked identities unchanged. Use **Inspect Set** to see stored and usable counts, and an archive export for quarantined versions. The `--source-origin` option filters the imported run provenance, not the set's human/agent/corrected origin.

Before a confirmed **Reset Training Data**, CS2.AI creates a timestamped `.bak` next to `datasets.sqlite3`. The backup includes committed changes that were still in the SQLite write-ahead log. **Reset Database** remains a separate operation. To recover training data from a backup, close CS2.AI and the dataset CLI, move the current dataset database and any SQLite sidecars out of that folder for safekeeping, then copy the desired backup to `datasets.sqlite3`. Do not overwrite `library.sqlite3`.

### Human review and production eligibility

**Needs review** is not a duplicate flag or an unresolved recording identity.
It remains attached to the exact round version in its set. Review a linked
candidate alongside its saved replay in Tactical Studio and explicitly confirm
sign-off. The server verifies that the round version is still the one displayed.
A candidate's confidence score cannot self-certify, and an explicit sign-off
does not override another gate. No missing historical score is backfilled.

Use `--profile production` only for production datasets. It defaults to
`train_fewshot`; request `--split golden_eval` to export the separate held-out set.
The exporter rechecks
matching, rubric provenance, human sign-off, confidence of at least 0.85, and
the pinned reviewed polygon revision. Prompt and archive exports are not
certificates of production eligibility. The bundled Dust II and Mirage
native-callout lookup tables are for the disposable baseline dry run;
they are not polygon attestations. Production remains blocked until reviewed
polygons are pinned. Anubis and Cache are unmapped. Inferno and Nuke are blocked
when no reviewed geometry is present.

Keep every round from a recording on the same train/eval side. Legacy JSON can
still be staged without re-scouting or changing saved labels, but ambiguous
identity and missing evidence remain visible. Never treat a staged legacy row
as verified simply because it has a human-authored label.

### Duplicate handling

- **Quarantine duplicates (safe)** / `quarantine_dupes`: the default. Keep existing or first-encountered versions. Store conflicting versions separately with their provenance and a duplicate reason; exact repeats are no-ops.
- **Replace in target set** / `replace_set_rounds`: for agent and corrected sets only. Later entries replace earlier entries for the same target set, recording, round, and replay mode. It never replaces human labels or changes another set.
- **Strict reject** / `reject`: an import with a conflicting round is rejected as a whole.

Import reports separate duplicate quarantine from unresolved recording identities. The latter remain ineligible for replay overlays and evaluation until verified. Open a ZIP only if you know what it contains; entries are read in memory with size and file-count limits, never extracted to local folders.

Use the app's Python environment, with the shipped `src/` directory on `PYTHONPATH` (or install the project into the environment). In PowerShell from the extracted folder, set `$env:PYTHONPATH = (Join-Path $PWD 'src')`:

```text
python -m bobby.dataset_store import human.json --set human_v2.0.1 --origin human --dry-run
python -m bobby.dataset_store import human.json --set human_v2.0.1 --origin human
python -m bobby.dataset_store import agent.zip --set dot_5.5.3_mirage --origin agent --conflict-mode quarantine_dupes
python -m bobby.dataset_store list-sets
python -m bobby.dataset_store inspect-set human_v2.0.1
python -m bobby.dataset_store set-split DEMO_SHA256 1 golden_eval --lock
python -m bobby.dataset_store eval --human human_v2.0.1 --agent dot_5.5.3_mirage
python -m bobby.dataset_store export prompt.json --set human_v2.0.1 --split train_fewshot --source-origin human_training_pack --profile prompt
python -m bobby.dataset_store export archive.json --set human_v2.0.1 --profile archive
python -m bobby.dataset_store delete-set dot_5.5.3_mirage
python -m bobby.dataset_store delete-demo DEMO_SHA256
```

Use `python -m bobby.dataset_store --help` for test database paths. Use `set-split` with the verified SHA-256 and round number to assign or explicitly unlock a split. A set deletion removes its imported labels, not original demos or Studio annotations. A recording deletion is scoped to that recording in the dataset store, across imported sets.

- A `Demo-1` alias from an anonymized pack by itself does not identify a recording across exports. Provide the full recording SHA-256 or verifiable matching metadata. Unknown or ambiguous identity is quarantined, not merged. Evaluation compares all identified, non-quarantined rounds shared by the two sets. Use dedicated sets for a held-out evaluation.
- Prompt exports omit raw strokes and exclude quarantine unless explicitly requested. Archive exports include the available evidence and player-state data, including quarantined rows unless filtered. Treat archive files and free-text notes as private and review them before sharing.
- SQLite uses a separate `datasets.sqlite3` file in the library's persistent data folder. Stop the app and CLI before copying the dataset database and any remaining WAL sidecar for a backup.
