"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {buildLoadoutPrepBrief:build} = require("../prep-brief.js");

const scope = () => ({kind:"recorded", mapKey:"de_mirage", side:"CT", kit:"full"});
const pin = (recording,round,base) => ({
  recording, round, freezeTick:base, scoreEndTick:base+2000, tickRate:64, tick:base+320, clock:"demo",
});
const place = (nativeCallout,count) => ({nativeCallout,count});
const row = (observations,positions,proofs,recordings=1) => ({observations,positions,proofs,recordings});

function fixture() {
  return {
    scope:scope(), sample:{recordingOrdinals:[1,3],partialRecordings:1,unresolvedExcluded:1},
    coverage:{gearEligible:7,gearReadable:6,gearUnknown:1,
      kitEligible:4,kitSetupVerified:4,kitSetupUnknown:0},
    patterns:[
      row(3,[place("Catwalk",2),place("BombsiteA",3)],[pin(3,4,4300),pin(1,2,1100),pin(3,5,6500)],2),
      row(1,[place("BombsiteB",3),place("Catwalk",2)],[pin(3,3,2300)])
    ]
  };
}

test("brief has both denominators, exact representative, verified alternative, and compact scope",()=>{
  const out=build(fixture());
  assert.equal(out.hasExactExample,true);
  assert.match(out.text,/^Mirage \| Selected team CT \| Rifle-heavy/m);
  assert.match(out.text,/Freeze-end gear: 6\/7 readable \(1 unknown\)/);
  assert.match(out.text,/\+5 s setups: 4\/4 verified \(0 unknown\)/);
  assert.match(out.text,/Most observed: 3 A Site \/ 2 Catwalk · 3\/4 verified · Recording 01 · R2 · demo tick 1420/);
  assert.match(out.text,/Alternative: 3 B Site \/ 2 Catwalk · Recording 03 · R3 · demo tick 2620/);
  assert.match(out.text,/2 recordings \(1 partial\); 1 unresolved group excluded\. Source rounds, not unique matches\./);
  assert.match(out.text,/Observed gear and positions, not calls\. Replay refs are local\./);
  assert.ok(out.text.length<660);
  assert.ok(out.text.split("\n").length<=6);
});

test("deterministic across patterns, raw place order, ordinals, and proof selection order",()=>{
  const expected=build(fixture()).text;
  const input=fixture();
  input.patterns.reverse();
  input.sample.recordingOrdinals.reverse();
  for (const p of input.patterns) {
    p.positions.reverse();
    p.proofs.reverse();
  }
  assert.equal(build(input).text,expected);
});

test("positive tie and unknown rows do not get a leader claim",()=>{
  const tied=fixture();
  tied.patterns[0].observations=2;
  tied.patterns[0].proofs.pop();
  tied.patterns[1].observations=2;
  assert.match(build(tied).text,/Example \(tie\)/);
  assert.doesNotMatch(build(tied).text,/Most observed/);
  const unknown=fixture();
  unknown.coverage.gearReadable=7;
  unknown.coverage.gearEligible=8;
  unknown.coverage.kitEligible=6;
  unknown.coverage.kitSetupUnknown=2;
  const out=build(unknown);
  assert.match(out.text,/\+5 s setups: 4\/6 verified \(2 unknown\)/);
  assert.match(out.text,/Example \(lead uncertain\)/);
  assert.doesNotMatch(out.text,/Most observed/);
  assert.ok(out.hasExactExample);
});

test("numeric clocks and exact live freeze-relative pin required",()=>{
  const input=fixture();
  input.patterns[0].proofs[0].clock="server";
  input.patterns[0].proofs[1].tick++;
  input.patterns[0].proofs[2].scoreEndTick=input.patterns[0].proofs[2].tick;
  input.patterns[1].proofs[0].round=13;
  const out=build(input);
  assert.equal(out.hasExactExample,false);
  assert.match(out.text,/No exact, copy-safe example available/);
  assert.doesNotMatch(out.text,/demo tick|Most observed|Alternative/);
});

test("ambiguous same-recording same-round anchor never yields even an alternative",()=>{
  const input=fixture();
  input.patterns[0].proofs=[pin(1,12,12050)];
  input.patterns[1].proofs=[pin(1,12,12051)];
  const out=build(input);
  assert.equal(out.hasExactExample,false);
  assert.doesNotMatch(out.text,/R12|Alternative|demo tick/);
});

test("safe scoped fallback when the highest pattern can't be printed or pinned",()=>{
  const input=fixture();
  input.patterns[0].positions=[place("Jamie Personalname",1),place("BombsiteA",4)];
  input.patterns[1].proofs[0].path="/Users/Jamie/demo.dem";
  input.scope.team="Private Squad";
  input.scope.nativeTeamId="native-secret-id";
  input.rawBasename="Jamies.scrim.dem.zst";
  input.patterns[1].externalLink="https://host/secret";
  input.patterns[1].positions[0].player="Private Athlete";
  const out=build(input);
  assert.match(out.text,/One verified example: 3 B Site/);
  assert.doesNotMatch(out.text,/Jamie|Private Squad|native-secret-id|scrim|https|Athlete|Most observed|Alternative/);
});

test("unallowlisted place label cannot smuggle secrets, Discord pings, paths or controls",()=>{
  for (const value of ["@everyone", "<@23903850213>", "A Site\n@here", "Bidi\u202eName", "User's Home",
      "C:\\A\\opponent.dem", "sensitive", "BombsiteA#private", "Alice Custom Alias", "https://private.local"]) {
    const input=fixture();
    for(const p of input.patterns) p.positions=[place(value,5)];
    // Both are intentionally the same canonical multiset and invalid.
    assert.throws(()=>build(input), {name:"TypeError",message:/one verified recorded scope/});
    input.patterns[1].positions=[place("Catwalk",4),place("Catwalk\u0000",1)];
    const result=build(input);
    assert.equal(result.hasExactExample,false);
    assert.doesNotMatch(result.text,/\u0000|demo tick|@|https|private|Alice|User's Home|opponent/);
  }
});

test("invalid scopes and denominator mismatches fail closed without input echo",()=>{
  for (const mutate of [
    x=>x.scope.kind="synthetic", x=>x.scope.mapKey="https://unsafe", x=>x.scope.kit="full_buy",
    x=>x.scope.side="CT\n@everyone", x=>x.coverage.kitEligible=7, x=>x.coverage.gearReadable=8,
    x=>x.patterns.pop(), x=>x.sample.recordingOrdinals=[1,1], x=>x.patterns[0].positions[0].count=1,
    x=>delete x.patterns[0],
  ]) {
    const input=fixture();
    mutate(input);
    assert.throws(()=>build(input),{name:"TypeError",message:/one verified recorded scope/});
  }
});

test("unverified setups preserve two independent counts without inventing proof",()=>{
  const input=fixture();
  input.patterns=[];
  input.coverage.kitSetupVerified=0;
  input.coverage.kitSetupUnknown=4;
  const out=build(input);
  assert.match(out.text,/6\/7 readable \(1 unknown\)/);
  assert.match(out.text,/0\/4 verified \(4 unknown\)/);
  assert.match(out.text,/No verified \+5 s setup/);
  assert.equal(out.hasExactExample,false);
});

test("one-recording repetition is never framed as a cross-match tendency",()=>{
  const input=fixture();
  input.patterns[0].recordings=1;
  input.patterns[0].proofs=[pin(3,4,4300),pin(3,5,6500)];
  const out=build(input);
  assert.match(out.text,/3\/4 verified from one recording/);
  assert.doesNotMatch(out.text,/across matches|buy intent|first kill|holds/);
});
