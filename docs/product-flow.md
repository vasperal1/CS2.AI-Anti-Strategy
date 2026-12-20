# CS2.AI: the IGL's scouting desk

Product design notes, not a list of shipped features. See [Windows Quickstart](../WINDOWS-QUICKSTART.md) for the tested beta workflow.

## The first session

1. **Team Library:** pick the bundled sample, select recordings, or choose a local folder. List the folder without starting parser work until Scout. Show raw recording labels and what is actually known. An exact byte duplicate is not an additional recording to scout. Different files can still describe one played map; that needs match reconciliation, not filename guessing.
2. **Scout:** frequency first. Show the dominant CT setup, readable rounds and unknowns, then utility by position. Bought, carried to the position, and thrown are different columns, not interchangeable evidence. Show other formations and how rounds broke only when asked.
3. **Verify:** clicking a setup, round or actual throw changes the paused moment in the same replay panel. Keep round, native tick and player context together. The bundled sample is synthetic. Real replays show discrete extracted positions on coordinate grids where calibration is supported, not Valve radar assets or continuous demo playback.

Check whether a new IGL can answer “How often are there two B, and did they throw the incendiary?” within 30 seconds. Do not introduce another page to solve an information-density problem. Keep incomplete coverage in view.

## Accuracy policy for real callouts

Production should classify world-space X, Y and Z against a version-matched map geometry or reviewed custom region overlay. A 2D radar projection is for rendering, not the underlying source of a location label. The original demo's last-known map label is useful for comparison, but it can lag. A polygon/volume hit and a callout alias are distinct; keep both the source label and the normalized label. If multiple equally valid regions cover the point, the geometry is missing, or the last-known label contradicts a fresh positional match, surface the uncertainty and provide evidence. Team library users can keep familiar aliases without changing the source labels.

Minimum reviewed replay set before calling Dust II ready: Mid Doors inside, Catwalk inside at the upper elevation, positions near each boundary, transitions across a boundary, a sample gap, and a stale native label. Include at least two different game builds if claiming compatibility across both. Separately test moving through a callout versus holding there. A region alone does not prove a team assignment.

A claim carries recording, resolved match and round, parser run, native clock/tick or interval, player identity, geometry/overlay version, and label method. Show verification state when it changes the answer. A correction should be an append-only review linked to the exact evidence, not a rewrite of the parser's output.

- [Awpy map callouts and navigation](https://awpy.readthedocs.io/en/latest/nav.html)
- [demoparser2 player properties](https://github.com/LaihoE/demoparser/blob/main/README.md)
- [CS2 Demo Format field contract](https://github.com/Starfie1d1272/cs2-demo-format/blob/main/docs/field-contract.md)
