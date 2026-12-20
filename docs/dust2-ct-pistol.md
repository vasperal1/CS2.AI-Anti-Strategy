# First CS2.AI release question: Team A's Dust II CT pistols

**User workflow:** import five Dust II demo files, select the canonical Team A, then ask what they did on CT pistol across the set. The five files are inputs, **not** the denominator.

1. **Resolve the sample.** Determine which match map each file represents. If two recordings represent the same played map, count it once. If good evidence is missing, surface an unresolved candidate rather than silently deduplicating or guessing.
2. **Resolve team and pistol eligibility.** Match the selected canonical team to its round-specific CT assignment. Establish the qualifying regulation half opener from validated match phase, rules and round evidence, or a human designation. Never use equipment purchases, a hard-coded global round number, or the team name on only one side of the initial scoreboard as a fallback. Exclude warmup, knife rounds, superseded attempts and unconfirmed overtime. [ESL's MR12 change](https://pro.eslgaming.com/tour/2023/10/esl-pro-tour-fall-2023-rule-book-update/) and [FACEIT's configurable match settings](https://support.faceit.com/hc/en-us/articles/17063642043292-Setup-Game-settings-Counter-Strike-2) explain why the ruleset and actual demo need to agree.
3. **Describe the opening, not the final round.** Start with an explicitly versioned window after freeze time. A first useful label might describe opening positions by map area, early utility or an observed push. Track movements after first enemy contact as a separate rotation/reaction phase. Avoid describing a five-player finish as a five-player opening. Keep labels and the geometry/callout version together.
4. **Prove the denominator.** Report files supplied, unique included match maps, observed eligible Team A CT pistols, classifiable openings, unknowns and exclusions. Unknowns stay in view; do not treat them as explicit negatives. If labels overlap, say so and don't add their counts as though mutually exclusive. Group only compatible detector/geometry versions or explain the difference.
5. **Give the AI evidence, not authority.** Use a SQL result for counts and a referenced evidence bundle per claim. Each bundle carries match, round and a replay window in its native clock. The AI turns the record into scouting language; it cannot invent names, intent, plays, confidence or match outcomes. Escalate material disagreements to human review.
6. **Keep the report reproducible.** Record exact parser and detector versions, configs, input runs, match/round decisions and annotation revisions. Later corrections generate a new result with a link back to the previous one.

## Failure cases to test before using this with a team

| Risk | Expected behavior |
|---|---|
| Duplicate or split GOTV/POV recordings | Keep sources separate; canonical map and eligible pistol count once. Mark POV coverage incomplete when other players are not observable. |
| Team A starts T in some matches, CT in others | Select its actual CT assignment for each eligible round, including a half switch. Don't mix in the opposing team's CT pistol. |
| Missing half, interrupted replay, coach/bot identity, or standing-in player | Surface coverage or identity limits. Don't infer an observed path or negative from absent positions. |
| Different map build or mismatched coordinate system | Quarantine or re-map before comparing positions; never silently mix geometry versions. |
| Simultaneous events, post-result plants, partial ticks | Native ordering and clock provenance survive. Exclude post-result events from scoring-window measures without deleting raw observations. |
| Tactical call is ambiguous or shared by few rounds | Report what was visible and cite counterexamples. A pattern over five demos is a lead, not a guarantee of a future call. |

A useful answer should sound like: “Across **N verified Team A CT pistols**, I could classify **K** openings. **Pattern P** occurred in **X** of those; here are the round windows. **Y** openings lack enough evidence. Here is what changed in the exception rounds.” This is the output shape, not a finding about Jack's demos. No five-demo set for Team A was supplied in this conversation.

**Product decision from Jack:** start with the opponent’s observed behavior, frequency, exceptions, and replay evidence. Do not lead with what the user should call. If CS2.AI offers an optional suggestion, label it separately and explain which supported observation motivates it.
