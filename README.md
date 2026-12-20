# CS2.AI

**What did they actually do last time?** CS2.AI is my local Counter-Strike 2 demo workbench. I built it to turn recordings into something I can use before a match: what a team showed, how often it happened, and the exact replay tick I can jump to and check.

A team showing B isn't the same as a B plant. A player alone isn't automatically lurking. When the evidence isn't there, I'd rather see **Unknown** than get a confident bad call.

![CS2.AI scouting findings beside an offline Dust II round replay](docs/images/round-replay.webp)

*Offline sample: a synthetic Dust II pistol report with findings, a round picker, and a tick-linked replay.*

## How I use it

1. **Scout a demo.** Add a folder of local recordings, select a demo, and Scout it. Reopen saved analyses without running the parser again.
2. **Check the round.** Pick a map, team, and side. Jump from a finding to the replay and check player positions, utility, or contact where the demo supports it.
3. **Label what happened.** Use Tactical Studio to draw on the minimap, tag a beat, attach players, and save a round call. Export a Training Pack when you want to share or compare labels.

![CS2.AI Tactical Studio with a Dust II minimap, ten sample players, and tactical labeling tools](docs/images/tactical-studio.webp)

*Tactical Studio with synthetic player and annotation data. Minimap by [setpos.gg](https://setpos.gg).*

## Try it

- **No setup:** Download or clone the repo, open `web/index.html` in Chrome or Edge, then choose **Use synthetic sample → Confirm & Scout**. The standalone preview does not parse raw demos.
- **Work with a demo:** See the [scouting guide](docs/scouting-guide.md) for the local Python CLI and `.dem` support. This snapshot contains source, not the compiled Windows launcher. [Launcher build notes](launcher/BUILD.md) describe the desktop build.

## What’s underneath

**CS2 demo → Python parser → SQLite evidence → Replay, findings, and Studio.** The desktop app uses demoparser2 to read demos locally. Scouting rules work from recorded evidence and keep unknowns explicit. Tactical Studio stores human labels separately from imported agent datasets, so comparing results doesn't overwrite the ground truth. The local scouting pass does not call a model or upload demos.

Map, zone, and replay alignment coverage vary by recording. Pistol rounds are the default scouting view; supported regulation rounds can be opened separately.

[Technical guide and reproducible example](docs/scouting-guide.md) · [Tactical codebook](docs/tactical-codebook.md) · [Training data](docs/DATASET-STORE.md) · [Changelog](CHANGELOG.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
