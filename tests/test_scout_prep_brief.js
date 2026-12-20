/* Pure unit tests; run: node --test tests/test_scout_prep_brief.js */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const {buildPrepBrief} = require("../web/prep-brief.js");

function fixture() {
  return {
    map: "de_dust2", team: "Example Team", side: "CT", phase: "regulation_pistol",
    sample: {kind: "recorded", recordings: 4, distinctMapMatches: null, snapshotSeconds: 5},
    coverage: {eligible: 4, classified: 3, unknown: 1},
    patterns: [
      {observations: 2, positions: [
        {place: "Mid Doors", players: 2},
        {place: "Long A", players: 2},
        {place: "CT Spawn", players: 1}
      ], support: {recording: 1, round: 13, tick: 114512, clock: "demo"}},
      {observations: 1, positions: [
        {place: "Long A", players: 3},
        {place: "Mid Doors", players: 2}
      ], support: {recording: 3, round: 1, tick: 2632, clock: "demo"}}
    ]
  };
}

test("renders the exact scoped example with a supporting round and a classified exception", () => {
  const input = fixture();
  const before = JSON.stringify(input);
  assert.equal(buildPrepBrief(input), [
    "Dust II | Example Team | CT pistol",
    "4 eligible round observations · 3 classified · 1 unclassified",
    "4 recordings · Match deduplication not verified",
    "Setup snapshot at +5 s from freeze end.",
    "Most observed: 1 CT Spawn / 2 Long A / 2 Mid Doors · 2 of 3 classified.",
    "Evidence: Recording 01 · R13 · demo tick 114512.",
    "Example exception: 3 Long A / 2 Mid Doors · Recording 03 · R1 · demo tick 2632."
  ].join("\n"));
  assert.equal(JSON.stringify(input), before);
});

test("marks synthetic evidence and claims distinct played maps only when supplied", () => {
  const input = fixture();
  input.sample.kind = "synthetic";
  input.sample.distinctMapMatches = 3;
  assert.match(buildPrepBrief(input), /^Synthetic example · not match data\n/);
  assert.match(buildPrepBrief(input), /4 recordings · 3 verified distinct maps played/);
  delete input.sample.kind;
  assert.throws(() => buildPrepBrief(input), TypeError);
});

test("ties, one observation, and unknown-only never become a dominant setup or exception", () => {
  const input = fixture();
  input.coverage = {eligible: 5, classified: 4, unknown: 1};
  input.patterns[1].observations = 2;
  const tied = buildPrepBrief(input);
  assert.match(tied, /5 eligible round observations · 4 classified · 1 unclassified/);
  assert.match(tied, /No clear repeated setup/);
  assert.doesNotMatch(tied, /Most observed|Example exception|demo tick/);
  input.coverage = {eligible: 4, classified: 1, unknown: 3};
  input.patterns = [{...input.patterns[0], observations: 1}];
  let single = buildPrepBrief(input);
  assert.match(single, /Single observed setup: .*Not a tendency/);
  assert.match(single, /Evidence: Recording 01 · R13 · demo tick 114512/);
  assert.doesNotMatch(single, /Most observed|Example exception/);
  input.patterns[0].support = null;
  assert.match(buildPrepBrief(input), /No clear repeated setup/);
  input.coverage = {eligible: 4, classified: 0, unknown: 4};
  input.patterns = [];
  const noEvidence = buildPrepBrief(input);
  assert.match(noEvidence, /No verified setup in this sample/);
  assert.match(noEvidence, /4 unclassified/);
  assert.doesNotMatch(noEvidence, /Most observed|Example exception/);
});

test("sparse source ordinals stay attached to the current contributing recordings", () => {
  const input = fixture();
  input.sample.recordingOrdinals = [2, 3, 7, 10];
  input.patterns[0].support.recording = 7;
  assert.match(buildPrepBrief(input), /Evidence: Recording 07 · R13 · demo tick 114512/);
  input.patterns[0].support.recording = 1;
  assert.match(buildPrepBrief(input), /Exact evidence pin unavailable/);
  assert.doesNotMatch(buildPrepBrief(input), /Evidence: Recording 01/);
  input.sample.recordingOrdinals = [2, 3, 7, 7];
  assert.throws(() => buildPrepBrief(input), TypeError);
});

test("no raw paths, addresses, token, user name or Steam ID fields reach the text", () => {
  const input = fixture();
  input.team = "Natus\u202e Vincere";
  input.sourceName = "JaneDoe-private.dem";
  input.localPath = "C:\\Users\\JaneDoe\\demo.dem";
  const fakeSteamId = "76561198" + "012345678";
  input.steamId = fakeSteamId;
  input.token = "0".repeat(64);
  input.matchUrl = "https://example.invalid/match";
  input.patterns[0].source = {filePath: input.localPath, userSteamId: input.steamId};
  input.patterns[0].support.filename = input.sourceName;
  input.patterns[0].support.player = "JaneDoe";
  input.patterns[0].support.sessionToken = input.token;
  const brief = buildPrepBrief(input);
  assert.match(brief, /^Dust II \| Selected team \| CT pistol/);
  for (const raw of [input.sourceName, input.localPath, input.steamId, input.token, input.matchUrl, "JaneDoe", "\u202e"]) {
    assert.equal(brief.includes(raw), false);
  }
  for (const malicious of [
    "Fake\nEvidence: another line", "@everyone", "＠everyone", "C:\\Users\\Example",
    "/tmp/example/demo", "https://example.invalid", "example.invalid", fakeSteamId,
    "abc123abc123abc123abc123abc123", "X-Bobby-Library-Token", "sk-secret",
    "Bearer secret", "<@12345>", "Team_Official"
  ]) {
    input.team = malicious;
    assert.match(buildPrepBrief(input), /^Dust II \| Selected team \| CT pistol/);
    assert.equal(buildPrepBrief(input).includes(malicious), false);
  }
  input.team = "Équipe Arc-en-Ciel";
  assert.match(buildPrepBrief(input), /^Dust II \| Équipe Arc-en-Ciel \| CT pistol/);
});

test("unsafe labels are not printed and normalization never merges setup identities", () => {
  const input = fixture();
  input.patterns[0].positions[0].place = "C:\\private\\file.dem";
  let text = buildPrepBrief(input);
  assert.match(text, /position label that was omitted/);
  assert.doesNotMatch(text, /private|file\.dem|Most observed/);

  input.patterns[0].positions = [{place: "B", players: 5}];
  input.patterns[1].positions = [{place: "Ｂ", players: 5}];
  text = buildPrepBrief(input);
  assert.match(text, /Different recorded setups have the same display labels; no repeat is stated/);
  assert.doesNotMatch(text, /Most observed:|Example exception:/);
});

test("missing or conflicting pins never fabricate an exact jump or an unknown exception", () => {
  const input = fixture();
  const pin = {recording: 1, round: 13, tick: 114512, clock: "demo"};
  input.patterns[0].support = pin;
  input.patterns[1].support = {...pin, tick: 114515};
  const conflict = buildPrepBrief(input);
  assert.match(conflict, /Exact evidence pin unavailable/);
  assert.match(conflict, /no exact exception pin is available/);
  assert.doesNotMatch(conflict, /demo tick|Example exception:/);

  for (const invalid of [
    {...pin, round: 12}, {...pin, recording: 5}, {...pin, tick: -1},
    {...pin, tick: "114512"}, {...pin, tick: 9007199254740991}, {...pin, clock: "server"}
  ]) {
    input.patterns[0].support = invalid;
    input.patterns[1].support = null;
    assert.doesNotMatch(buildPrepBrief(input), /demo tick/);
  }

  input.patterns = [{...input.patterns[0], observations: 3, support: pin}];
  assert.doesNotMatch(buildPrepBrief(input), /Exception|exception/);
});

test("refuses contradictory scope or coverage instead of fixing input silently", () => {
  for (const mutate of [
    f => {f.map = "de_unknown";},
    f => {f.side = "observer";},
    f => {f.phase = "rotations";},
    f => {f.coverage.unknown = 2;},
    f => {f.patterns[1].observations = 2;},
    f => {f.patterns[1].positions = f.patterns[0].positions.slice().reverse();},
    f => {f.patterns[0].positions[0].players = 1;},
    f => {f.sample.distinctMapMatches = 5;},
    f => {f.sample.snapshotSeconds = Number.NaN;}
  ]) {
    const input = fixture();
    mutate(input);
    assert.throws(() => buildPrepBrief(input), /consistent selected cohort/);
  }
});

test("browser export formats without contacting the DOM, network, storage, or clipboard", () => {
  const contents = fs.readFileSync(path.join(__dirname, "../web/prep-brief.js"), "utf8");
  const context = {};
  for (const name of ["document", "fetch", "navigator", "localStorage", "sessionStorage", "location"]) {
    Object.defineProperty(context, name, {
      get() { throw new Error("Unexpected browser access: " + name); }
    });
  }
  vm.createContext(context);
  vm.runInContext(contents, context);
  assert.equal(context.BobbyPrepBrief.buildPrepBrief(fixture()), buildPrepBrief(fixture()));
});

test("tactical copy leads with scoped counts and exact safe source ordinals only",()=>{
  const B=require("../web/prep-brief.js");
  const tactic={map:"de_dust2",side:"CT",team:"Team Alpha",phase:"regulation_pistol",
    cohorts:[{eligible:3, known:2, partial:1, unknown:0, sourceGroups:2,partialSourceGroups:1,
      patchVersion:"14199",patterns:[{label:"2A - 1Mid - 2B",count:2}],
      aggression:[{label:"Upper Tunnel Push",count:1}]}],
    round:{label:"2A - 1Mid - 2B",pin:{recording:1,round:1,tick:101010,clock:"demo",elapsedTenths:120}},
    ignoredFile:"C:/private/user/example.dem",playerId:"TEST-PRIVATE-PLAYER-ID"};
  const text=B.buildTacticalPrepBrief(tactic);
  assert.match(text,/3 eligible rounds · 2 classified · 1 partial · 0 unknown/);
  assert.match(text,/2A - 1Mid - 2B: 2 observed rounds/);
  assert.match(text,/Recording 01 · R1 · \+12\.0 s · demo tick 101010/);
  assert.doesNotMatch(text,/private|TEST-PRIVATE-PLAYER-ID|7656119|%/);
  assert.equal(B.buildTacticalPrepBrief({...tactic,cohorts:[],round:{...tactic.round,pin:{...tactic.round.pin,round:4}}}),"");
  const injected=B.buildTacticalPrepBrief({...tactic,cohorts:[],round:{...tactic.round,label:"C:/Secret.dem"}});
  assert.equal(injected,"");
  assert.equal(B.buildTacticalPrepBrief({...tactic,cohorts:[{...tactic.cohorts[0],partial:0}]}),"");
});
