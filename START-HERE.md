# Start here: CS2.AI for Windows

CS2.AI is an independent, local CS2 demo viewer and scouting tool. This is a **private Windows x64 preview**, not a paid or hosted service.

## 5.5.8: Training Pack v2 review gates

Studio's Saved demo picker shows the map beside the matchup and can filter by
map. Training Pack exports reference a pinned rubric rather than embedding it.
In Settings, **Needs review** is separate from **Dupes** and **Unlinked**.
Explicitly sign off a linked candidate in Tactical Studio. A sign-off does not
bypass confidence, matching, rubric, or verified geometry checks.

Dust II and Mirage use native-callout lookup tables for dry runs only.
Production export remains blocked without pinned, reviewed polygon revisions.
No replay library migration or re-scout is required to install the update.

## 5.5.7: Duplicate and unlinked training rounds

Training Data shows duplicate conflicts separately from rounds that cannot yet be linked to a recording. **Clear Quarantine** dismisses duplicate warnings without deleting imported labels, verdicts, or unlinked rounds. Use **Inspect Set** to see the stored counts and identifiers. Clean exports can filter on set, split, and source origin together.

An exported alias such as `Demo-1` is not a recording ID. Add a verified `demo_sha256` or unambiguous `filename_prefix` with the map, then re-import to link the round for replay and evaluation.

## 5.5.6: Training Data Manager

Open **Settings → Training Data** to preview and import JSON/ZIP, inspect sets, and export or delete a selected set. Quarantined rounds are counted separately, and **Clear Quarantine** manages their conflict warnings; see the 5.5.7 behavior above.

**Reset Training Data** creates a timestamped SQLite `.bak` beside `datasets.sqlite3` before clearing training sets and splits. It does not reset the replay library, Studio annotations, or Review Queue labels, and does not change the existing **Reset Database** action.

## 5.5.5 import patch: JSON and ZIP

In Tactical Studio, **Import JSON** accepts a JSON file or a ZIP containing JSON files. Leave **Duplicate Handling** set to **Quarantine duplicates (safe)** to keep the first conflicting round in a set and retain later versions separately. Exact repeats do not write new rows. **Replace in target set** is only available for agent and corrected sets. **Strict reject** cancels an import with conflicting rounds.

A duplicate warning is different from a recording identity warning. If a pack uses export-local aliases such as `Demo-1`, it can be stored without any duplicate quarantines but still needs verified recording IDs before those rounds can be reviewed against a saved replay or scored.

## 5.5.5: Review dataset sets in Tactical Studio

Choose a dataset annotation set to review its labels separately from the editable local Studio annotations. Compare agent round calls with a human reference for the same recording and round. Unverified recording identities remain quarantined.

The dataset database updates independently. Your original replay cache and saved Studio annotations do not need a migration. Zones shown as unavailable are position-only; no zone is inferred. Use **Refresh player stats** for a recording with missing or partial player states.

## 5.5.4: Dataset imports and evaluation

In **Tools → Tactical Studio → Import JSON**, select a Training Pack v2 or agent round JSON, choose a set ID and origin, and preview the import before committing. The preview flags unfamiliar tags and matches that cannot be tied to a recording. Anonymized exports can contain aliases such as `Demo-1`, which are not persistent IDs; unresolved rounds stay in quarantine and do not count toward evaluation. For reliable matching, pass the full recording SHA-256 or an unambiguous filename prefix with the map.

This creates `datasets.sqlite3` beside the existing library and does not change saved analyses, Studio labels, or the library schema. No re-scout is required. See [Dataset CLI](docs/DATASET-STORE.md) for splits, exports, and evaluation.

## 5.5.3: Matchup labels and branding

The Saved demo picker shows the recorded matchup, map, and the first eight filename characters. The tooltip keeps the full filename. The Windows launcher and web preview use the official CS2.AI logo.

## 5.5.2: Player numbers

Use the numbers next to player names in Replay and Tactical Studio when writing notes. For each round, the same numbers identify players in the anonymized Training Pack: CT 1–5 and T 6–10. These numbers belong to the round, so a player’s number can change after the sides swap. Existing demos and notes stay in place; no re-scout is needed.

## 5.5.1: Tactical Studio labeling sprint

Hover or focus a built-in label to read its definition. The exported Training Pack includes the same codebook. Use **Next Unlabeled Pistol** to jump to the next saved pistol round with neither an annotation nor a round call. Existing labels and verdicts stay in place; no re-scout or database migration is needed for 5.5.1.

## 5.5.0: Tactical Studio Pro

Open **Tools → Tactical Studio** and select a saved demo and round. Use **Play / Pause**, sample step, the timeline's event markers, and the round selector to review recorded moments. Save a beat, tags, exclusions, players and notes on an annotation; use **Overall Round Call** for your final verdict by side. Draw freehand, use arrows for movement, or draw a circle around a group of players.

5.5.0 keeps Evidence v2 and upgrades your local library in place. It does not require re-scouting, and the four-column player HUD and scouting rules are unchanged. If you might return to 5.4.x, close the app and back up `%LOCALAPPDATA%\BobbyScout\library.sqlite3` before opening 5.5.0; a pre-upgrade backup will not include later changes.

## 5.4.7: Four-column Player Status

Round Replay and Tactical Studio show CT and T cards with an HP and armor ring, name and cash, muted holstered equipment, and the recorded held item in white. The held item does not repeat in the holstered column. C4 carriers get a red badge; eliminated players show a skull and no loadout. Older recordings with unknown player stats still open without forcing a re-scout. This uses existing saved evidence and does not require a re-scout.

At desktop widths with enough empty margin, Player Status gets more room beside the unzoomed map. The map stays the same size and position. On narrow layouts or when zooming, the HUD keeps its earlier width so it cannot cover the map.

## 5.4.6: Clearer Player Status HUD

Larger equipment icons and more space between loadout items make the desktop HUD easier to scan. Both teams remain in the same column without a second scrollbar. Replay zoom, pan, and Tactical Studio drawing work as before.

Existing demos and saved analyses do not need to be re-imported for this layout update.

## 5.4.5: Larger replay map and roomier HUD

Round Replay and Tactical Studio give the map more vertical room. The player HUD keeps both teams in view without its own scrollbar. In Round Replay, scroll past the map and timeline to expand **Player routes and callouts**.

This is a layout-only update. Existing demos and saved analyses do not need to be re-imported.

## 5.4.4: Compact replay workspace

Open a demo and use **Map**, **Team**, **Side**, or **Recording** in the compact toolbar. Click a round pill to review it. The HUD and Findings share one scrolling workspace. Open the small info control next to the minimap credit to see the build and coordinate notes.

The replay header shows the current round, recorded time when available, and exact tick. If you open a single eligible older recording, **Refresh player stats** is in that header. The layout update does not migrate the database or reparse saved demos.

## 5.4.3: Slim navigation, player HUD, and minimap layers

Home, Tools, and Settings are always on the left icon rail in the desktop app. Hover or focus an icon to see its name. Recording and match filters stay in the workspace above the replay.

**HUD** shows both teams next to the map. Other player details, such as HP, gear, money, and active statuses, appear only when recorded in the saved evidence. **Layers** lets you choose which recorded indicators are shown. In Tactical Studio, clicking a HUD row in **Select players** mode toggles that player for the annotation.

Older analyses still open as before. Without recorded player stats, the HUD shows the roster and dashes rather than guessed values. To add stats to a supported older analysis, open a single original recording from Home and choose **Refresh player stats** in Round Replay. This intentionally runs a new local Scout for the current scope. Tactical Studio never starts a parser. Evidence v2 and the local database schema have not changed.

## 5.4.2: Select multiple players in Tactical Studio

An annotation can apply to no players, one player, or several. Toggle players in the Annotation Inspector, or switch the minimap to **Select players** and click their dots. Selected dots show a highlight. Clear the selection to make an annotation that applies to the whole round or a location. The saved timeline shows the selected names; Training Packs include their aliases.

5.4.2 upgrades your local database to schema 4 without changing your original demos or removing saved analyses, annotations, or review verdicts. An older annotation with one player still opens with that player selected. You do not need to re-scout. Older releases cannot open the upgraded database. If you might go back, close CS2.AI and back up `%LOCALAPPDATA%\BobbyScout\library.sqlite3` before first launch; the backup will not contain later changes.

## 5.4.1: Zoom and pan the replay map

The Windows app stays at 100% page zoom. Use the wheel over the replay map or its **+** and **−** buttons to zoom the map from 1× to 4×. Drag with the middle mouse button or hold Space and drag with the left mouse button to pan. Use **Reset (100%)** to recenter. Ordinary scrolling outside the map still works.

Round Replay and Tactical Studio share the controls. Left-drag with a marker in Studio to draw as before. Strokes and player pins stay tied to the same map location at every zoom level. Your local database and saved annotations do not need an upgrade or re-import for this patch.

## 5.4.0: Tools Hub and Tactical Studio

Open **Tools** and choose **Review Queue**, **Tactical Studio**, **Evidence & Findings Inspector**, or **Session Diagnostics**. Use the breadcrumb or the header arrows to return to the Tools Hub. All four tools use saved local evidence. They never start the demo parser.

In **Tactical Studio**, select an analyzed demo and round, then scrub to the recorded moment you want to annotate. Use the gold or blue marker on the overview, select one or more tags, and optionally add a player and note. **Save Annotation** adds it to the round's timeline. Select a saved annotation to jump back to its exact tick, or use its Edit or Delete action.

Use **Export Training Pack (JSON)** for the selected demo or the annotated rounds in the library. On Windows, the save action opens a local folder chooser. The Windows chooser may be titled **Choose demo folder**. For this action, choose where you want to save the pack; it does not change your demo library. CS2.AI creates **CS2.AI Training Pack.json** or a numbered copy without replacing another file. If the chooser is unavailable, use the on-screen JSON copy option. Exported packs contain saved round evidence and your annotations, not the original demo files. You can exclude notes. Exports stay local, and free-text notes can still identify people, so review a pack before sharing.

Existing evidence v2 analyses can open normally. This release adds local annotation storage without changing your original recordings. No audio recording, Whisper, remote inference, or new automatic tactical labels are enabled.

## 5.3.2.1: Workbench Back and Forward

Use the header arrows to return to Home, Tools, or the previous replay without scouting again. Scrubbing only updates the replay's saved position in this session's navigation, so Forward returns to the exact tick you last looked at. This is navigation inside CS2.AI, not a browser tab.

## 5.3.2: Shared scouting definitions

This preview adds shared checks for freeze-end buys, site commitment, map zones, and trades. Previously saved 5.3.1 analyses already use the current evidence format: open them normally without re-scouting. Your local folder settings, original recordings, and review verdicts stay in place. The [Tactical Codebook](docs/tactical-codebook.md) documents the vocabulary for future rules; this preview does not add new tactical findings or machine learning.

## 5.3.1: Updated saved evidence

Some demos previously analyzed with an older evidence format may show **Re-scout** and **Updated evidence format required** on Home. Select **Re-scout** to create a compatible analysis in the selected read mode. CS2.AI does not reparse your library on startup, and this does not change the original demo. A compatible analysis in another mode can still be opened with its own **Open** button when available.

## 5.2.3: Identify teams in one pass

On **Home**, choose a saved folder or **See All Folders**, then click **Identify all teams**. It checks eligible unanalyzed demos in the loaded folder listing, including rows hidden by search, status filters, or pagination. It skips unchanged demos that already returned unverified teams.

If the listing is truncated, the button reads **Identify listed demos**. Only the current listing (up to 160 demos) is checked. Adjust your folder scope to work through additional demos. The **Include subfolders** preference applies when the listing is populated.

Team checks run locally, one at a time. **Stop after current** lets the current check finish and leaves the rest untouched. No demos are scouted. Session Diagnostics counts team identifications separately from parser calls.

## First run

1. Extract the **entire ZIP** to a folder you own. Keep the files together and don't run the launcher from inside the ZIP.
2. Open **Start CS2.AI.exe**. CS2.AI opens in its own Windows window. It does not launch Opera, Edge, or your default browser. This app requires the installed Microsoft Edge **WebView2 Runtime**, which is the embedded web engine, not a browser window. If CS2.AI reports that it is missing, use Microsoft's [official Evergreen x64 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/#download) if your device allows it, then reopen CS2.AI.
3. If CS2.AI asks for first-time parser setup, choose **Yes** to download the pinned local parser environment only if you want to proceed. It needs internet on first setup and does not require admin access.
4. Choose **Choose demo folder** and select your local recordings folder. CS2.AI remembers it automatically and lists the recordings without parsing them. Use **Scout** on a new recording or **Open** on a saved analysis. Use **Regulation rounds** when you want the full regulation view.

If Windows or your organization blocks the unsigned executable, stop. Don't bypass antivirus, reputation checks, or managed-device rules. See the [Windows quick start](WINDOWS-QUICKSTART.md) for supported files, replay evidence, and troubleshooting.

## Your local library

CS2.AI saves its folder and analysis database in your Windows user data, not next to the ZIP. Unchanged analyzed demos reopen from storage, including the saved replay moment where available. If a recording changes, CS2.AI asks you to scout it again. **Home** returns to the demo list. **Settings → Database** shows local storage in MB. Optimize frees unused disk space without removing analyses. Reset requires confirmation and clears saved analyses and replay positions without forgetting your folder or deleting your recordings.

## Add and switch demo folders

Use **Settings → Folders → Add folder** to add each folder you want in your library. On **Home**, choose a folder or **See All Folders**. Enable **Include subfolders** to list nested recordings. The Path column shows where each file is on disk. Listing uses file metadata only; it does not start a parse. If a list reaches its scan limit, narrow to one folder. Removing a folder from Settings does not delete files or their saved analyses.

## Find a demo by Team Matchup

On Home, long FACEIT filenames can appear as a short ID. The Path column shows the containing folder; select it to copy the full file path. Search accepts the full filename or either verified team name.

Use **Identify teams** to read the opening team snapshot of an unanalyzed demo on demand. It does not build a replay or mark the demo Analyzed. Some recordings do not contain two reliable team names; CS2.AI leaves the matchup unknown in that case. In **Tools → Session Diagnostics**, team-identification reads are listed separately from full Scout parser calls.

## Review saved demos with Tools

Open **Tools → Review Queue** to review uncertain calls, jump to the saved replay moment, and log a verdict and note. The **Evidence & Findings Inspector** provides local JSON exports on demand. Check **Tools → Session Diagnostics** to distinguish opening saved evidence from running a new Scout job. Downloads may include player names and your notes; they are not uploaded automatically.

Opening an existing 5.1 library updates its database in place and keeps the saved analyses. If you need to return to 5.1 later, set aside a backup of the closed 5.1 library before starting 5.2. Optimize, age cleanup, and analysis Reset keep review verdicts. Confirmed removal of an orphaned demo record removes its verdicts too; export them first if you want to keep them.

## What this preview supports

- Up to five trusted CS2 recordings you're authorized to use: .dem (up to 512 MiB) or .dem.zst (up to 256 MiB compressed, 512 MiB expanded).
- Dust II, Mirage, Ancient, Anubis, and CS2 Cache. Some recording builds only show event evidence, not plotted positions. The viewer is not the official game radar or continuous replay.
- **Pistol rounds** or **Regulation rounds**, with replay jump points, observed loadout filters, and available +5-second setup evidence. Overtime isn't included in the analysis. Gear and positions describe what was observed; they don't prove buy intent or why a play worked.
- Local parsing, no account, no analytics upload, and no payment. CS2.AI deletes normal parse scratch files; a crash can leave a temporary copy. Keep your original recording.

## Get a demo or recover from a failed first run

For a recent FACEIT match you can access, use **Watch Demo** in the match room to download it. If the downloaded file is a .dem.zst, select it as-is in CS2.AI; you don't need to unzip it or move it into CS2. See [FACEIT's download instructions](https://support.faceit.com/hc/en-us/articles/10622392832412-How-to-download-and-watch-a-CS2-demo). Use authorized completed matches only.

If startup stops, note the error shown in the CS2.AI window and try again once. If you contact the person who supplied the preview, tell them your Windows version and the first error, with account names, local paths, and private demo details omitted. Don't send a demo unless you've separately agreed to share it. Don't delete your recordings or disable device protections to make CS2.AI run.

If you already manage your own Python environment, see [advanced manual setup](docs/manual-windows-setup.md). Most users should use the launcher above.

### Replay minimaps

The desktop app automatically uses one illustrated backdrop for each supported map: Dust II, Anubis, Mirage, Ancient, and Cache. No in-game settings or build selection are needed. CS2.AI shows replay dots only where it can align positions to the illustration. Otherwise you can still see the map and seek recorded event times, but you won’t see guessed dots.

Look for **Local desktop package: CS2.AI Desktop Preview (desktop-w1)**. **Offline sample only** means you opened `CS2.AI-Preview.html` instead of the desktop launcher. If CS2.AI cannot verify the desktop edition, extract the complete ZIP into a fresh folder and open that copy of the launcher. Beneath Replay, CS2.AI reports the background and the dots separately. If something is missing, the diagnostic text is enough to report it; don't share private filenames, paths, address-bar contents, or recordings.

### Review a trade

Choose **Regulation rounds** before Scout. The worksheet keeps team, map, side and source round in one place. When a selected round has a source-verified trade example, open **Trade observed** under Round Story and select either moment. **Back to evidence** takes you back to the matching control without changing the replay tick. A missing card does not mean the death went untraded. This is a private preview, not a trade rate or a claim about the team's intent.

### Compare opening evidence

Some rounds offer an exact +5 and +10 second setup comparison for the same observed players. Use either jump to see the positions recorded at that moment. The comparison is not a path or a classification of a default, lurk, or rotation.

If a teammate later damages the player who got the opening kill and the recording supports both event times, look for **Teammate hit the opening killer**. That is not a trade kill. The absence of this example does not prove nobody followed up.

### Review flash follow-up

In **Regulation rounds**, **Damage during recorded flash window** appears when the demo links an opposing player's blind window to a firearm hit by the thrower or a teammate. Open it to jump to the detonation and the hit. This is timing evidence, not proof that the flash caused the hit or that the player couldn't see. No card does not mean nobody followed up.

### Verify a finding without sorting through timestamps

Open a finding to see only the replay links it can support. In **Contact and utility details**, choose the recorded contact or utility item to see its available proof. The replay slider moves between recorded samples in the selected source round; it is not continuous playback. On a narrow window, **Back to evidence** returns to the link you used without changing the current tick.

### Opening kill conversion

Choose one map and recorded team. Pick a historical side in **Regulation rounds**; **Pistol rounds** uses the selected team's CT pistol rounds. **Opening kill conversion** counts verified rounds that team won among verified rounds where it got the first opposing kill and the winner is known. It does not combine different lineups or replay builds, or count unresolved rounds or overlapping recordings as losses. The detail shows up to one exact example, preferring a loss when one is available in the group. Browsing filters can hide that example without changing the count.

### Pistol starting positions versus a setup
A single observation after freeze time is shown as starting positions, not counted as a setup. If the same five live players have the same recorded non-spawn callouts at both +5 and +10 seconds, CS2.AI can show the agreement. It does not prove they stayed in place between samples or establish a tactic. If those observations don't support a setup, review the underlying positions instead.

### Opening contact or first kill
In Pistol rounds, the round story can show the first verified opposing damage, or the first verified kill when only that is available. Open its replay link to inspect that moment. A contact location doesn't establish where the team intended to go or prove a rush.
