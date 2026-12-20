"use strict";
const assert=require("node:assert/strict");
const {test}=require("node:test");
const {openingSetupsByLoadout:aggregate}=require("../opening-loadout.js");

const scope={team:"Selected",mapKey:"de_dust2",side:"CT"};
const range=n=>Array.from({length:n},(_,i)=>i);
const loadouts={full:[4,5,3,1,8],mixed:[2,4,3,1,4],strict_eco:[0,0,0,0,1]};
const strong=id=>({verified:true,scope:"match-map",authority:"synthetic",id});
const formation=(x="LongA")=>[x,x,"Middle","BombsiteB","BombsiteB"];
const sample=(side,kit)=>{
  if (kit==="unknown") return {side,classification:"unknown",coverage:"incomplete",reason:"Unavailable",counts:{completePlayers:4}};
  const [armoredRiflesOrHeavySnipers,armorPlayers,helmetPlayers,kitPlayers,grenades]=loadouts[kit]||loadouts.mixed;
  return {side,classification:kit,coverage:"complete",reason:null,counts:{rosterPlayers:5,observedPlayers:5,completePlayers:5,
    armoredRiflesOrHeavySnipers,armorPlayers,helmetPlayers,kitPlayers:side==="CT"?kitPlayers:0,grenades}};
};

function recording({letter="a",len=3,map=scope.mapKey,match,classes={},labels={},name="Selected",offset=0}={}) {
  const digest=letter.repeat(64);
  const rounds=range(len).map(i=>{
    const n=i+1, pistol=[1,13].includes(n), side=n<13?"CT":"T", other=side==="CT"?"T":"CT";
    const start=1000+3000*i+offset, freeze=start+100, end=freeze+1200, target=freeze+320, moment=`tick-${target}`;
    const phase=pistol?"regulation_pistol":"regulation_buy";
    const selected=range(5).map(idx=>({id:`p${idx}`,side,team:name}));
    const opponent=range(5).map(idx=>({id:`o${idx}`,side:other,team:"Other"}));
    const roster=[...selected,...opponent];
    const places=labels[n]||formation();
    const options=[{side,team:name,known:true,setup:"Do not group this display string"},
      {side:other,team:"Other",known:true,setup:"Unrelated top-level option"}];
    const players=roster.map((p,idx)=>({...p,isAlive:true,
      nativeCallout:idx<5?places[idx]:"TSpawn",callout:"Alias UI",world:{x:idx,y:0,z:0}}));
    const s={parser:"demoparser2",reportMode:"regulation",roundNumber:n,roundPhase:phase,regulationHalf:n<13?1:2,
      tickClock:"demo",tickRate:64,clockCheck:"same_rate",mapName:map,demoSha256:digest,patchVersion:"99999",
      liveMatchStartTick:1000+offset,roundStartTick:start,freezeEndTick:freeze,roundEndTick:end,scoreEndTick:end,
      sourceRoundEvidence:{completedBeforeFreeze:i},snapshotTick:target};
    return {round:n,id:`${digest}:r${n}`,side:other,source:s,openingMoment:moment,setup:"Wrong top-level team",known:false,
      roster,teamOptions:options,moments:[{id:moment,tick:target,players}],
      economy:{ruleset:"freeze-loadout-v1",source:"demoparser2.parse_ticks",phase,sampleTick:freeze,
        tickClock:"demo",intentInferred:false,snapshotStatus:"read",
        sides:{[side]:sample(side,pistol?"not_applicable":classes[n]||"full"),[other]:sample(other,"mixed")}}};
  });
  const coverage={state:"partial",complete:false,returnedRoundNumbers:rounds.map(r=>r.round)};
  return {demoSha256:digest,mapKey:map,mode:"regulation",rounds,roundCoverage:coverage,
    recording:{sha256:digest,mapKey:map,roundCoverage:coverage},...(match?{strongMatchKey:strong(match)}:{})};
}
const group=(reports,{id="src-a",map=scope.mapKey,overlap=false,verifiedMatch=false}={})=>({id,mapKey:map,
  requiresReview:overlap,verifiedMatch,captures:reports.map(report=>({report}))});
const run=(d,spec=scope,options)=>aggregate({groups:[group([d])]},spec,options);
const round=(d,n=2)=>d.rounds[n-1];

function assertBalance(result) {
  assert.equal(result.eligible,result.rows.length);
  assert.equal(Object.values(result.buckets).reduce((n,b)=>n+b.eligible,0),result.eligible);
  assert.equal(result.eligible-result.loadoutUnknown-result.setupUnknown+result.bothUnknown,result.paired);
  for (const bucket of Object.values(result.buckets)) {
    assert.equal(bucket.eligible,bucket.setupVerified+bucket.setupUnknown);
    assert.equal(bucket.setups.reduce((n,p)=>n+p.count,0),bucket.setupVerified);
  }
}

test("groups exact native multiset ignoring actor order/positions and top-level team's setup",()=>{
  const d=recording();
  round(d,3).moments[0].players.reverse();
  const result=run(d), bucket=result.buckets.full;
  assertBalance(result);
  assert.deepEqual([result.eligible,result.paired,result.exclusions.pistol_round],[2,2,1]);
  assert.deepEqual(result.sources,{included:1,partial:1});
  assert.equal(bucket.leadingState,"repeated_within_recording");
  assert.equal(bucket.setups[0].count,2);
  assert.deepEqual(bucket.setups[0].places,[{nativeCallout:"BombsiteB",count:2},{nativeCallout:"LongA",count:2},
    {nativeCallout:"Middle",count:1}]);
  assert.deepEqual(bucket.setups[0].examples[0],{groupId:"src-a",captureIndex:0,round:2,
    momentId:`tick-${round(d).source.snapshotTick}`,tick:round(d).source.snapshotTick,freezeSampleTick:round(d).source.freezeEndTick});
  assert.doesNotMatch(JSON.stringify(result),/[a-f0-9]{64}|"id":"p0"|Alias UI|Do not group/);
  assert.equal(result.intentInferred,false);
});

test("rifle-heavy, minimal and mixed are separate verified freeze-loadout classes",()=>{
  const d=recording({len:4,classes:{2:"full",3:"strict_eco",4:"mixed"}});
  const result=run(d);
  assertBalance(result);
  assert.deepEqual([result.eligible,result.paired,result.loadoutUnknown],[3,3,0]);
  assert.deepEqual([result.buckets.full.label,result.buckets.strict_eco.label,result.buckets.mixed.label],
    ["Rifle-heavy","Minimal kit","Mixed kit"]);
  for (const label of ["full","strict_eco","mixed"]) assert.equal(result.buckets[label].leadingState,"single_example");
});

test("known+unknown axes include the eligible denominator without double counting the pair",()=>{
  const d=recording({len:5,classes:{3:"unknown",4:"unknown"}});
  round(d,4).teamOptions[0].known=false;
  round(d,5).teamOptions[0].known=false;
  const result=run(d);
  assertBalance(result);
  assert.deepEqual([result.eligible,result.paired,result.setupUnknown,result.loadoutUnknown,result.bothUnknown],[4,1,2,2,1]);
  assert.deepEqual([result.buckets.unknown.eligible,result.buckets.unknown.setupVerified,result.buckets.unknown.setupUnknown],[2,1,1]);
  assert.equal(result.unknownReasons.incomplete_freeze_loadout,2);
  assert.equal(result.unknownReasons.incomplete_plus5_native_labels,2);
});

test("historical side follows team after halftime; both pistols are separate exclusions",()=>{
  const d=recording({len:14});
  const ct=run(d), t=run(d,{...scope,side:"T"});
  assertBalance(ct);assertBalance(t);
  assert.deepEqual(ct.rows.map(r=>r.round),range(11).map(i=>i+2));
  assert.deepEqual(t.rows.map(r=>r.round),[14]);
  assert.equal(ct.exclusions.pistol_round,1);
  assert.equal(t.exclusions.pistol_round,1);
  assert.equal(t.exclusions.other_historical_side,12);
});

test("same displayed alias does not merge exact native strings; tied single examples stay ties",()=>{
  const result=run(recording({labels:{2:formation("LongA"),3:formation("OtherNative")}}));
  const bucket=result.buckets.full;
  assert.equal(bucket.leadingState,"tied_examples");
  assert.equal(bucket.setups.length,2);
  assert.deepEqual(bucket.setups.map(r=>r.count),[1,1]);
});

test("same setup across two distinct source groups is a repeated observation, not a tendency",()=>{
  const a=recording({len:2}),b=recording({letter:"b",len:2,offset:100});
  const result=aggregate({groups:[group([a]),group([b],{id:"src-b"})]},scope);
  assertBalance(result);
  assert.equal(result.eligible,2);
  assert.equal(result.buckets.full.leadingState,"repeated_across_recordings");
  assert.equal(result.buckets.full.setups[0].sourceGroups,2);
  assert.equal(result.buckets.full.setups[0].examples[1].tick,round(b).source.snapshotTick);
});

test("later 10-second pin and nearest tick do not substitute for the exact five-second sample",()=>{
  const d=recording({len:2}), r=round(d);
  const previous=r.moments[0], ten=r.source.freezeEndTick+640;
  r.moments=[{...previous,tick:previous.tick+1},{...previous,tick:ten,id:`tick-${ten}`}];
  r.teamOptions[0].setupSnapshots=[{offsetSeconds:10,status:"observed",known:true,sampleTick:ten}];
  const result=run(d);
  assert.equal(result.rows[0].setupReason,"plus5_pin_unverified");
  assert.equal(result.paired,0);
  assert.equal(result.buckets.full.eligible,1);
});

test("a score-tick position is not a live +5 proof, while existing freeze classification survives",()=>{
  const d=recording({len:2}), r=round(d);
  r.source.roundEndTick=r.source.scoreEndTick=r.source.snapshotTick;
  const result=run(d);
  assert.equal(result.rows[0].setupReason,"no_live_plus5_sample");
  assert.equal(result.rows[0].loadout,"full");
});

test("a dead actor, missing raw label, duplicate pin, foreign actor or duplicate actor is never a five-player setup",()=>{
  const disrupt=[
    (r,p)=>p[0].isAlive=false,
    (r,p)=>delete p[0].nativeCallout,
    r=>r.moments.push({...r.moments[0]}),
    (r,p)=>p[0].id="unknown",
    (r,p)=>p[0].id=p[1].id,
    (r,p)=>p[0].side="T",
    (r,p)=>p[0].world.x=Infinity,
    (r,p)=>p[0].calloutEvidence={candidates:[{name:"Local alias"}],selected:"Local alias"} && delete p[0].nativeCallout,
  ];
  for (const fn of disrupt) {
    const d=recording({len:2}),r=round(d);
    fn(r,r.moments[0].players);
    assert.equal(run(d).setupUnknown,1);
  }
});

test("loadout cannot fill from opposite side, a different tick, future ruleset or incomplete counts",()=>{
  for (const mutate of [
    e=>delete e.sides.CT, e=>e.sampleTick--, e=>e.ruleset="freeze-loadout-v2", e=>e.snapshotStatus="unavailable",
    e=>e.intentInferred=true, e=>e.sides.CT.counts.completePlayers=4,
    e=>e.sides.CT.counts.armoredRiflesOrHeavySnipers=3, e=>e.sides.CT.classification="strict_eco",
  ]) {
    const d=recording({len:2});
    mutate(round(d).economy);
    const r=run(d);
    assertBalance(r);
    assert.deepEqual([r.eligible,r.paired,r.loadoutUnknown,r.setupUnknown],[1,0,1,0]);
  }
});

test("alias dedup requires exact decoded digest; same map/team alone is no identity proof",()=>{
  const a=recording({len:2}), copy=structuredClone(a), b=recording({letter:"b",len:2});
  const result=aggregate({groups:[group([a,copy]),group([copy],{id:"repeat"}),group([b],{id:"filtered",overlap:true})]},scope);
  assertBalance(result);
  assert.equal(result.eligible,1);
  assert.equal(result.exclusions.decoded_alias,2);
  assert.equal(result.exclusions.possible_overlap_group,1);
});

test("verified alternate captures require explicit primary and cannot donate an absent phase or unavailable setup",()=>{
  const a=recording({len:2,match:"m"}),b=recording({letter:"b",len:3,match:"m"});
  round(a).moments=[];
  const batch={groups:[group([a,b],{verifiedMatch:true})]};
  const unselected=aggregate(batch,scope);
  assert.equal(unselected.eligible,0);
  assert.equal(unselected.exclusions.verified_alternate_requires_primary,1);
  const first=aggregate(batch,scope,{primaryByGroup:new Map([["src-a",0]])});
  assert.deepEqual([first.eligible,first.paired,first.setupUnknown],[1,0,1]);
  const second=aggregate(batch,scope,{primaryByGroup:new Map([["src-a",1]])});
  assert.deepEqual([second.eligible,second.paired,second.setupUnknown],[2,2,0]);
  assert.equal(second.rows[0].captureIndex,1);
});

test("different unverifiable recording hashes are not automatically merged even with a match flag",()=>{
  const batch={groups:[group([recording({match:"m"}),recording({letter:"b",match:"n"})],{verifiedMatch:true})]};
  const r=aggregate(batch,scope,{primaryByGroup:new Map([["src-a",0]])});
  assert.equal(r.eligible,0);
  assert.equal(r.exclusions.unverified_alternate_group,1);
});

test("scope is exact by native map, historical side and recorded team, no aliases or missing names",()=>{
  const a=recording({len:2}), b=recording({letter:"b",len:2,map:"de_mirage"});
  const batch={groups:[group([a]),group([b],{id:"src-b",map:"de_mirage"})]};
  assert.equal(aggregate(batch,scope).eligible,1);
  assert.equal(aggregate(batch,{...scope,team:"selected"}).eligible,0);
  assert.equal(aggregate(batch,{...scope,team:"CT team (name unavailable)"}).scopeValid,false);
  assert.equal(aggregate(batch,{...scope,side:"both"}).scopeValid,false);
  round(a).teamOptions[1].team=scope.team;
  assert.equal(run(a).exclusions.historical_side_unverified,1);
  assert.equal(run(a).eligible,0);
});

test("invalid recording binding, out-of-order verified prefix and unverified clock do not acquire a paired setup",()=>{
  const a=recording({len:3});
  round(a).source.demoSha256="b".repeat(64);
  const r=run(a);
  assert.equal(r.eligible,0);
  assert.equal(r.exclusions.invalid_regulation_prefix,1);
  const b=recording({len:2});
  round(b).source.clockCheck="unverified_local_game_time";
  assert.equal(run(b).rows[0].setupReason,"plus5_clock_unverified");
  const c=recording({len:2});
  c.roundCoverage.returnedRoundNumbers=[2,1];
  assert.equal(run(c).exclusions.unverified_recording,1);
});

test("missing setup can tie or change a leading observed count",()=>{
  const d=recording({len:4,labels:{3:formation("different")}});
  round(d,4).teamOptions[0].known=false;
  assert.equal(run(d).buckets.full.leadingState,"tied_examples");
  round(d,3).moments[0].players.filter(p=>p.side==="CT").forEach((p,i)=>p.nativeCallout=formation()[i]);
  const b=run(d).buckets.full;
  assert.equal(b.leadingState,"repeated_within_recording");
  assert.equal(b.unknownSetupCouldTieOrChangeTop,false);
});


test("an invalid selected alternate cannot silently turn the other recording into the primary",()=>{
  const a=recording({len:2,match:"m"}),b=recording({letter:"b",len:2,match:"m"});
  a.roundCoverage.returnedRoundNumbers=[2,1];
  const batch={groups:[group([a,b],{verifiedMatch:true})]};
  assert.equal(aggregate(batch,scope).exclusions.verified_alternate_requires_primary,1);
  const bad=aggregate(batch,scope,{primaryByGroup:new Map([["src-a",0]])});
  assert.equal(bad.eligible,0);
  assert.equal(bad.exclusions.unverified_recording,1);
  assert.equal(aggregate(batch,scope,{primaryByGroup:new Map([["src-a",1]])}).eligible,1);
});

function projectBrowser(report) {
  return {...report,real:true,recording:{sha256:report.recording.sha256,mapKey:report.recording.mapKey},
    rounds:report.rounds.map(r=>({...r,id:`recording-0-r${r.round}`,nativeRoundId:r.id,evidenceKind:"recorded"}))};
}

test("browser projection can preserve native proof without changing its UI replay IDs",()=>{
  const raw=recording({len:2}), normalized=projectBrowser(raw);
  assert.equal(run(normalized).paired,1);
  assert.deepEqual(run(normalized).rows,run(raw).rows);
  assert.equal(round(normalized).id,"recording-0-r2");
});

test("normalized rows fail closed on absent, null, wrong-capture, or wrong-ordinal native proof",()=>{
  for (const mutate of [
    r=>delete r.nativeRoundId,r=>r.nativeRoundId=null,r=>r.nativeRoundId=`${"b".repeat(64)}:r2`,
    r=>r.nativeRoundId=`${"a".repeat(64)}:r3`,r=>{r.id=`${"a".repeat(64)}:r2`;r.nativeRoundId=null;},
    r=>{r.id=`${"a".repeat(64)}:r2`;delete r.nativeRoundId;},
  ]) {
    const d=projectBrowser(recording({len:2}));
    mutate(round(d));
    assert.equal(run(d).eligible,0);
    assert.equal(run(d).exclusions.invalid_regulation_prefix,1);
  }
});

test("unknown or disagreeing recording hash/map proofs do not enter the denominator",()=>{
  for (const mutate of [
    d=>delete d.recording,d=>d.recording.sha256="c".repeat(64),d=>d.recording.mapKey="de_mirage",
    d=>d.demoSha256="placeholder",d=>d.mode="pistols",
  ]) {
    const d=projectBrowser(recording({len:2}));
    mutate(d);
    assert.equal(run(d).eligible,0);
    assert.equal(run(d).exclusions.unverified_recording,1);
  }
});

test("standalone asset exposes only the expected browser helper when require is absent",()=>{
  const vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
  const browser={};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../opening-loadout.js"),"utf8"),browser);
  assert.deepEqual(Object.keys(browser.BobbyOpeningLoadout),["openingSetupsByLoadout"]);
  assert.equal(browser.BobbyOpeningLoadout.openingSetupsByLoadout({groups:[group([recording({len:2})])]},scope).paired,1);
});


test("current server nested coverage and UI top-level coverage agree; disagreement abstains",()=>{
  const d=recording({len:2});
  delete d.roundCoverage;
  assert.equal(run(d).paired,1);
  const ui=projectBrowser({...d,roundCoverage:d.recording.roundCoverage});
  assert.deepEqual(run(ui),run(d));
  d.roundCoverage={...d.recording.roundCoverage,returnedRoundNumbers:[1]};
  assert.equal(run(d).exclusions.unverified_recording,1);
});
