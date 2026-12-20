# CS2.AI viewer: original CT pistol fixture contract

This is the original reviewed sample design. For the current real-demo workflow, see [Windows Quickstart](../WINDOWS-QUICKSTART.md). The live beta uses exact +5-second observations for setup frequency and can show a separate +10-second sample; it does not claim verified holds.

The viewer describes what happened in the selected sample. It does not
suggest a counter, detect tactics, or answer for the player's intent.
[`web/sample.js`](../web/sample.js) is a **synthetic, manually authored**
review fixture. Its map is schematic, its actors and ticks are fictional,
and it does not fetch, parse, or play back a demo. The review examples
match the eligibility shape in the [Dust II design](dust2-ct-pistol.md).

## What gets counted

For the selected historical team, choose its CT regulation pistol per
eligible canonical match map. Five recordings may represent four played
maps; never vote by recording, player, frame, or parser. In the example,
the target opens CT in two maps and starts CT in the second half of the
others. An incomplete opening is still an eligible round, just not a
classified one.

**Setup** is one round-level description of held positions at a common
reviewed opening window, not a tally of every region visited. For the
fixture, `0:00` is freeze end and `0:10` is the representative setup
moment. Labels are comparable under the same geometry and review rule.
Every active CT must be assigned once at that moment for a complete
classification. The position dots are representative snapshots, not
evidence of continuous motion between them.

For future real clips, a candidate review rule would call a position
*settled* only if the player was inside the same region for two seconds in
a shared pre-contact window around the setup moment, with samples at both
ends and no gaps longer than half a second. Record the actual policy and
map version; use native clock conversions only when validated. Ignore
freeze, spawn exits, and brief connector crossings. If an opening
contact cuts the review window short, tracks are incomplete, or the CT
assignments conflict, leave setup unknown. Do not count later rotations
as the opening. The UI does not apply this rule; it reads reviewed
labels. The four fixture snapshots alone cannot prove dwell.

| Fixture round | Reviewed setup | What to inspect |
|---|---|---|
| Match 1 R1 | 2 A / 1 Mid / 2 B | The B pair crosses Mid but settles B; the B smoke was bought, carried, and thrown in the opening. Sage carried and threw an HE without buying that unit. |
| Match 2 R13 | 2 A / 1 Mid / 2 B | Same setup, different smoke use: Rook carried it, but it wasn't thrown in the reviewed opening. |
| Match 3 R1 | 3 A / 1 Mid / 1 B | Kite crosses Mid and settles at A, not a second Mid holder. Rook is the sole settled B player. |
| Match 4 R13 | Unknown | Only two CT tracks and one carry observation. A missing buy or throw is unknown, not an explicit negative. |

The repeat appears in **2 of 3 classified rounds**, with **1 of 4 eligible
rounds unknown**. Across all four, the observed lower bound is 2/4 and the
upper bound is 3/4 if the unknown matched. This is a coverage bound, not
a prediction or confidence interval.

## Utility states and role

Each fixture row represents one player's one reviewed item unit. These
are independent fields, not interchangeable observations:

| Field | `true` requires | Scope |
|---|---|---|
| `bought` | Matching purchase action, not an inventory snapshot | Pregame buy window for that round |
| `carried` | That player's inventory observation | At least one verified opening moment |
| `thrown` | Attributable release action, not pickup, detonation alone, or aim animation | From freeze end through the declared opening (0:12 in this fixture, clipped before contact if necessary) |

`false` is a reviewed negative with coverage for that action and window.
`null` is unknown. A teammate can transfer an item, so a carry need not
imply a purchase. Do not collapse units or link stages in a real import
unless the item identity or reviewer evidence supports that association.
Leave toss, detonation, effect and efficacy as separate facts.

`position` is a display label for the reviewed role or region in this
window, not a roster role or a claim about the strat caller. The same
person may have a different role in a later round, and not every visible
player has a verified role. Never compute a throw rate from only the
rounds with an event; include known coverage and show unknowns separately.

## Viewer payload

The browser immediately reads `window.BOBBY_SAMPLE` from `sample.js`.

| Object | Required fields |
|---|---|
| Root | `team`, `map`, `rounds[]` |
| Round | Unique opaque `id`, display `match`, positive integer `round`, setup label `setup`, boolean `known`, text `summary`, `utility[]`, `moments[]` |
| Utility | `item`, display `player`, display `position`, independent `bought/carried/thrown` as true/false/null, `moment` as a round-local moment ID or null |
| Moment | Round-local `id`, descriptive `label`, relative `time` display string, integer native `tick`, `players[]` |
| Player | Stable `id` within this sample, short `label`, historical `side` (`CT` or `T`), finite `x/y` in [0,100] on the fixture's schematic; positive x is right, positive y is down |

For this static fixture, a utility link selects the **most relevant
visible** moment. It is not proof of all three action states. Missing
players are omitted, not drawn at zero; do not extrapolate across missing
ticks. Do not use the time label or tick value alone as a global key.

### Real 2D replay seam

The live adapter should provide each checked state (and each setup
label) with its own replay pin: **match/map/round, selected source
recording and parse run, source-round and reviewed identity decision,
native clock ID, tick interval, and evidence locator**. For a setup clip,
render positions for that clip's map geometry and version; for a utility
clip, seek the native event tick with a small, same-clock pre/post
window. Expose source-clock and approximate/missing markers to viewers.
Don't synthesize world coordinates from these example percent positions
or use them to validate a map transform.

Replay testing should verify that an interval belongs to the selected
source round, wrong native clocks cannot seek, stale pins cannot support a
current claim, repeated source recordings add no votes, missing marker
tracks stay hidden, and a utility action opens its own evidence. Check
setup and status counts without an LLM. A genuine report still requires a
verified real demo set and human checks of disputed positions and actions.
