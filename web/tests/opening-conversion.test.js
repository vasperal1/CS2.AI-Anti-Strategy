"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const {openingKillConversion:calculate,resolveConversionExample:resolve} = require("../opening-conversion.js");
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const browser = {window:{}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"..","library.js"),"utf8"),browser);
const {assemble} = browser.window.BobbyLibrary;

const spec = {team:"Blue",mapKey:"de_dust2",side:"CT",mode:"regulation"};
const sha = n => n.toString(16).padStart(64,"0");
const C = "CT", T = "T";
function event(n, tick, side) {
  const same = side === C;
  return {id:"player_death:"+n,kind:"kill",source:"player_death",sourceOrdinal:n,tickClock:"demo",tick,
    moment:"tick-"+tick,attackerId:same ? "1":"7",victimId:same ? "6":"2",attackerSide:side,
    victimSide:same?T:C,weapon:"hegrenade"};
}
function fixture(index=1,{mode="regulation", outcomes=[C,T,C,C,T],patch="14199",opener=C}={}) {
  const digest=sha(index), numbers=mode === "pistols" && outcomes.length === 2 ? [1,13] : outcomes.map((_,i)=>i+1);
  const rounds = numbers.map((n,i)=>{
    const start=1000*n,freeze=start+100,score=start+600,at=start+400;
    const switched = n > 12;
    const roster=Array.from({length:10},(_,j)=>({id:String(j+1),side:j<5?C:T,team:(j<5)!==switched?"Blue":"Red"}));
    return {id:"recording-"+index+"-r"+n,nativeRoundId:digest+":r"+n,evidenceKind:"recorded",sourceOrdinal:index,
      mapKey:"de_dust2",map:"Dust II",round:n,roster,
      teamOptions:[{side:C,team:switched?"Red":"Blue"},{side:T,team:switched?"Blue":"Red"}],
      source:{demoSha256:digest,mapName:"de_dust2",roundNumber:n,patchVersion:patch,liveMatchStartTick:1000,
        tickClock:"demo",parser:"demoparser2",tickRate:64,roundStartTick:start,freezeEndTick:freeze,
        roundEndTick:score,winnerSide:outcomes[i],regulationHalf:switched?2:1,
        ...(mode === "regulation" ? {reportMode:mode,roundPhase:[1,13].includes(n)?"regulation_pistol":"regulation_buy",
          scoreEndTick:score,sourceRoundEvidence:{completedBeforeFreeze:n-1},clockCheck:"same_rate"}
          : {firstPistolFireTick:freeze+16,verifiedRosterSwap:switched})},
      contacts:{coverage:{kill:"observed"},firstKill:[event(n,at,opener)]},
      moments:[{id:"tick-"+at,tick:at,players:[{id:"1",side:C,x:30,y:30},{id:"7",side:T,x:10,y:10}]},
        {id:"tick-"+score,tick:score,players:[]}],
    };
  });
  const report = {real:true,mode,demoSha256:digest,mapKey:"de_dust2",map:"Dust II",
    recording:{sha256:digest,mapKey:"de_dust2",patchVersion:patch},
    roundCoverage:mode === "regulation" ? {state:"partial",complete:false,returnedRoundNumbers:numbers} : null,rounds};
  const capture = {mapKey:report.mapKey,source:{name:"Fictional",overlap:false},report};
  return {id:"source-group-"+index,mapKey:report.mapKey,requiresReview:false,captures:[capture]};
}
function rows(group) { return group.captures[0].report.rounds; }
const batch = (...groups) => ({groups});
function valid(g) { return calculate(batch(g),spec).cohorts[0]; }

test("won/known-result denominator, loss-first exact opener and result anchors, utility opener accepted",()=>{
  const g=fixture(), b=batch(g);
  const r=calculate(b,spec), c=r.cohorts[0];
  assert.equal(c.eligible,5);
  assert.deepEqual(c.tally,{won:3,lost:2,ownOpenerUnknownWinner:0,opponentOpened:0,noOpenerRecorded:0,unverifiedOpener:0});
  assert.deepEqual(c.examples.map(e=>[e.outcome,e.roundNumber]),[["lost",2],["lost",5],["won",1],["won",3],["won",4]]);
  const found=resolve(b,spec,c.examples[0]);
  assert.equal(found.round,rows(g)[1]);
  assert.equal(found.opener.tick,2400);
  assert.equal(found.result.tick,2600);
  assert.equal(c.partialRecordings,1);
  assert.equal(c.recordings,1);
  assert.doesNotMatch(JSON.stringify(r),/attackerId|victimId|sha256|nativeRoundId|steamid/);
});

test("opponent opener, tied/missing opener, and unknown winner are never losses",()=>{
  const g=fixture(1,{outcomes:[T,C,T,undefined,T,C,T]}), r=rows(g);
  r[1].contacts.firstKill=[event(2,2400,T)];
  r[2].contacts.firstKill.push(event(33,3400,T));
  r[4].contacts={coverage:{kill:"none_observed"},firstKill:[]};
  r[5].contacts={coverage:{kill:"unknown"},firstKill:[]};
  // Same-side first kill tie is still an ambiguous opening for this metric.
  r[6].contacts.firstKill.push({...event(34,7400,C),victimId:"8"});
  const c=valid(g);
  assert.deepEqual(c.tally,{won:0,lost:1,ownOpenerUnknownWinner:1,opponentOpened:1,noOpenerRecorded:1,unverifiedOpener:3});
  assert.equal(c.eligible,1);
  assert.equal(c.ownOpeners,2);
});

test("score-tick first kill is unverified, and missing exact positions or score pin don't invent an example",()=>{
  const g=fixture(), r=rows(g);
  r[0].contacts.firstKill=[event(1,1600,C)];
  r[1].moments.shift();
  r[2].moments.push({...r[2].moments[1]});
  const c=valid(g);
  assert.equal(c.eligible,4);
  assert.equal(c.tally.unverifiedOpener,1);
  assert.equal(c.unlinkedEligible,2);
  assert.deepEqual(c.examples.map(e=>e.roundNumber),[5,4]);
});

test("survives no sample and all-empty denominator",()=>{
  const g=fixture(), r=rows(g);
  for (const x of r) x.contacts={coverage:{kill:"none_observed"},firstKill:[]};
  const c=valid(g);
  assert.equal(c.tally.noOpenerRecorded,5);
  assert.equal(c.eligible,0);
  assert.equal(c.ownOpeners,0);
  assert.deepEqual(c.examples,[]);
  assert.equal(c.tally.lost,0);
});

test("native mode, map, digest, window, and MR12 phase identity fail closed",()=>{
  for (const [k,v] of [["roundPhase","overtime"],["roundEndTick",950],["reportMode","pistols"],
      ["mapName","de_mirage"],["demoSha256",sha(3)],["regulationHalf",2],["sourceRoundEvidence",null],
      ["parser","other"],["tickClock","server"],["roundNumber",13],["roundStartTick",0]]) {
    const g=fixture(), r=rows(g);
    r[0].source[k]=v;
    const m=calculate(batch(g),spec);
    assert.deepEqual(m.cohorts,[],k);
    assert.equal(m.roundExclusions.invalidNativeRound,1,k);
  }
  const g=fixture();
  rows(g)[2].round=1;
  assert.equal(calculate(batch(g),spec).sourceExclusions.invalidRoundScope,1);
});

test("Pistols aggregates the existing CT cohort, only documented R1/R13 and verified swap",()=>{
  const g=fixture(1,{mode:"pistols",outcomes:[T,C]});
  const p={...spec,mode:"pistols"};
  const m=calculate(batch(g),p);
  assert.equal(m.cohorts[0].eligible,1);
  assert.equal(m.cohorts[0].tally.lost,1);
  assert.equal(m.roundExclusions.otherHistoricalSide,1);
  assert.equal(calculate(batch(g),{...p,side:"T"}).scopeValid,false);
  rows(g)[1].source.verifiedRosterSwap=false;
  assert.equal(calculate(batch(g),p).roundExclusions.invalidNativeRound,1);
  assert.equal(calculate(batch(g),spec).sourceExclusions.unverifiedRecording,1);
});

test("strict active side: round viewer's selected side/alias cannot become historical membership",()=>{
  const g=fixture();
  const rowsT=rows(g);
  rowsT[0].roster[0].team="Other Blue"; // mixed names on same recorded side
  rowsT[1].teamOptions[1].team="Blue";
  rowsT[2].roster.pop();
  const r=calculate(batch(g),spec);
  assert.equal(r.cohorts[0].eligible,2);
  assert.equal(r.roundExclusions.historicalSideUnverified,2);
  assert.equal(r.roundExclusions.historicalRosterUnverified,1);
  const other=calculate(batch(g),{...spec,side:"T"});
  assert.equal(other.cohorts.length,0);
  assert.equal(other.roundExclusions.otherHistoricalSide,2);
});

test("an exact selected-five substitution or build change yields separate coverage cohorts, never a sum",()=>{
  const g=fixture();
  rows(g)[1].roster[2].id="15";
  const second=fixture(2,{patch:"14201",outcomes:[T]});
  const r=calculate(batch(g,second),spec);
  assert.equal(r.splitByLineupOrBuild,true);
  assert.deepEqual(r.cohorts.map(c=>[c.patchVersion,c.eligible]),[["14199",4],["14199",1],["14201",1]]);
  assert.equal(Object.hasOwn(r,"eligible"),false);
  rows(g)[1].source.patchVersion="14201";
  const m=calculate(batch(g,second),spec);
  assert.equal(m.roundExclusions.unverifiedRoundBuild,1);
  second.captures[0].report.recording.patchVersion=null;
  assert.equal(calculate(batch(g,second),spec).sourceExclusions.unverifiedBuild,1);
});

test("actual library collapses raw/compressed decoded aliases; unresolved alternate captures don't inflate",()=>{
  const g=fixture(), r=g.captures[0].report;
  const assembled=assemble([{name:"first.dem",report:r},{name:"copy.dem.zst",report:r}]);
  assert.equal(calculate(assembled,spec).cohorts[0].eligible,5);
  assert.equal(assembled.sources[1].state,"exact copy");
  const alt=fixture(2);
  const uncertain=assemble([{name:"first.dem",report:r},{name:"other.dem",report:alt.captures[0].report}]);
  assert.equal(calculate(uncertain,spec).sourceExclusions.possibleRecordingOverlap,2);
  g.captures.push(alt.captures[0]);
  assert.equal(calculate(batch(g),spec).sourceExclusions.alternateRecordingsUnresolved,1);
  g.captures.pop();
  const clone={...g,id:"source-group-3"};
  const conflict=calculate(batch(g,clone),spec);
  assert.equal(conflict.sourceExclusions.duplicateRecording,2);
  assert.deepEqual(conflict.cohorts,[]);
});

test("scope changes and replacement objects cannot resolve a stale moment without reviewed equality",()=>{
  const g=fixture();
  const current=batch(g);
  const anchor=calculate(current,spec).cohorts[0].examples[0];
  assert.ok(resolve(current,spec,anchor));
  assert.equal(resolve(current,{...spec,side:T},anchor),null);
  assert.equal(resolve(current,{...spec,mapKey:"de_mirage"},anchor),null);
  assert.equal(resolve(current,spec,{...anchor,roundNumber:1}),null);
  assert.equal(resolve(current,spec,{...anchor,opener:{momentId:"tick-2401",tick:2401}}),null);
  // A new batch with the same mixed fields/ordinals cannot reuse an issued
  // anchor. Replacing the original row with an equal object also fails.
  const sameTicks=fixture();
  assert.equal(resolve(batch(sameTicks),spec,anchor),null);
  rows(g)[1]={...rows(g)[1]};
  assert.equal(resolve(current,spec,anchor),null);
});

test("tactics uses strict source identity and separates partial / unknown, builds and lineups",()=>{
  const {tacticalCohorts}=require("../opening-conversion.js");
  const track=(row,side)=>({
    confidence:row.round===2?"partial":row.round===3?"unknown":"observed",
    primaryLabel:side+" formation",pin:{tick:row.moments[0].tick},
    aggression:row.round===2 ? [{label:"One observed push",pin:{tick:row.moments[0].tick}},
      {label:"One observed push",pin:{tick:row.moments[0].tick}}] : [],
  });
  let g=fixture(), alt=fixture(2,{patch:"14198"}), same=fixture(3), duplicate=fixture(4);
  rows(same)[0].roster[0].id="39";
  duplicate.captures[0].report.demoSha256=alt.captures[0].report.demoSha256;
  duplicate.requiresReview=true;
  let m=tacticalCohorts(batch(g,alt,same),spec,track);
  assert.equal(m.splitByLineupOrBuild,true);
  const [leader]=m.cohorts;
  assert.deepEqual([leader.eligible,leader.known,leader.partial,leader.unknown],[9,5,2,2]);
  assert.deepEqual(leader.patterns,[{label:"CT formation",count:5}]);
  assert.deepEqual(leader.aggression,[{label:"One observed push",count:2}]);
  assert.ok(!JSON.stringify(m).includes(rows(g)[0].nativeRoundId));
  m=tacticalCohorts(batch(g,alt,duplicate),spec,track,new Set([rows(g)[1].nativeRoundId]));
  assert.equal(m.cohorts.length,1);
  assert.equal(m.cohorts[0].partial,1);
  assert.equal(m.cohorts[0].patterns.length,0);
  assert.ok(m.sourceExclusions.possibleRecordingOverlap);
});

test("Findings opt-in joins builds only for an identical lineage, with accurate collapsed build denominators",()=>{
  const {tacticalCohorts}=require("../opening-conversion.js");
  const a=fixture(1),alt=fixture(2,{patch:"14201"}),other=fixture(9);
  for (const r of rows(other)) r.roster[0].id="20";
  const track=row=>({confidence:row.round===1?"partial":"observed",primaryLabel:"Verified sample",pin:{tick:row.moments[0].tick}});
  const model=tacticalCohorts(batch(a,alt,other),spec,track,null,{mergeBuilds:true});
  assert.deepEqual(model.cohorts.map(c=>c.eligible),[10,5]);
  assert.deepEqual(model.cohorts[0].buildCoverage,[{build:"14199",eligible:5,known:4,partial:1,unknown:0},
    {build:"14201",eligible:5,known:4,partial:1,unknown:0}]);
  assert.equal(calculate(batch(a,alt),spec).cohorts.length,2,"legacy opening conversion should still reject mixed builds");
});
