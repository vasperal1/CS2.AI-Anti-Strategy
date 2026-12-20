"use strict";
const test=require("node:test"), assert=require("node:assert/strict");
const scout=require("../scout-brief.js"), prep=require("../prep-brief.js");
const mapKey="de_mirage", scope={side:"T",mapKey,mode:"regulation",team:"Blue"};
const at=(row,seconds)=>row.source.freezeEndTick+seconds*64;
const open=row=>row.teamOptions.find(v=>v.side==="T").tactics.batch3;
const rows=g=>g.captures[0].report.rounds;
const summarize=(groups,s=scope,roundFilter)=>scout.summarize({groups},s,roundFilter);
const match=(p)=>JSON.stringify([mapKey,p.authority,p.id]);
function demo(number,entries,{build="14166",differentLineup=false,matchId=null}={}) {
  const digest=number.toString(16).padStart(64,"0");
  const roster=Array.from({length:10},(_,i)=>({id:String(i+1+(differentLineup?20:0)),side:i<5?"T":"CT",
    team:i<5?"Blue":"Opposition "+number,label:"Player "+(i+1)}));
  const defs=[{buy:"pistol",outcome:"unknown"},...entries];
  const list=defs.map((entry,i)=>{
    const round=i+1,start=1000+i*12000,freezeEndTick=start+640,roundEndTick=start+9800,tier=entry.buy || "full";
    const tactic={ruleset:"bobby-tactics-v1",side:"T",confidence:"unknown",loadoutTier:tier};
    const row={id:"recording-"+number+"-r"+round,nativeRoundId:digest+":r"+round,sourceOrdinal:number,
      round,evidenceKind:"recorded",mapKey,roster,teamOptions:[{team:"Blue",side:"T",tactics:tactic},
      {team:"Opposition "+number,side:"CT"}],moments:[],
      economy:{sides:{T:{coverage:"complete",classification:tier}}},
      source:{mapName:mapKey,demoSha256:digest,roundNumber:round,patchVersion:build,liveMatchStartTick:1000,
        roundStartTick:start,freezeEndTick,roundEndTick,scoreEndTick:roundEndTick,tickRate:64,tickClock:"demo",
        parser:"demoparser2",regulationHalf:1,reportMode:"regulation",roundPhase:i?"regulation_buy":"regulation_pistol",
        sourceRoundEvidence:{completedBeforeFreeze:i}}};
    const landings=Array.from({length:entry.count??(entry.smoke?1:0)},(_,k)=>{
      const tick=at(row,(entry.sec??11)+k),id="native-smoke:"+k;
      const landing={id,kind:"smoke",source:"smokegrenade_detonate",sourceOrdinal:k,side:"T",actorId:roster[0].id,zone:entry.raw?null:"WINDOW",
        zoneStatus:entry.raw?"unresolved":"verified",world:{x:250,y:321,z:-130},
        coordinateSource:"native_effect_xyz",tick,moment:"tick-"+tick};
      row.moments.push({id:landing.moment,tick});
      return landing;
    });
    const x=landings[0];
    tactic.batch3={ruleset:"bobby-scout-batch3-v1",windowSeconds:25,spawnWindowSeconds:12,loadoutTier:tier,eligible:Boolean(i),
      landingProfile:entry.raw?null:entry.profile??"mirage-window-reviewed-test-v1",
      smokeCoverage:entry.coverage??(entry.raw?"unknown":"observed"),observedLandings:landings,
      tokens:entry.smoke&&!entry.raw&&x?[{kind:"smoke",zone:"WINDOW",tick:x.tick,moment:x.moment,landingId:x.id}]:[],
      plantOutcome:entry.outcome??"unknown"};
    if (entry.outcome==="A" || entry.outcome==="B") {
      const tick=at(row,entry.plantSec??45), site=entry.outcome;
      row.plant={tick,site,nativeCallout:"Bombsite"+site,evidence:{source:"bomb_planted",sitePrecision:"native_event_planter_callout"}};
      row.plantEvidenceCoverage={status:"observed",source:"bomb_planted"};
    } else if (entry.outcome==="no_plant") {
      row.plantEvidenceCoverage={status:"none_observed",reason:"no_live_plant_in_verified_window",source:"bomb_planted"};
    }
    return row;
  });
  const p=matchId?{verified:true,scope:"match-map",authority:"fictional-test",id:matchId}:null;
  const report={mode:"regulation",real:true,mapKey,demoSha256:digest,rounds:list,strongMatchKey:p,
    recording:{sha256:digest,mapKey,patchVersion:build},
    roundCoverage:{state:"partial",complete:false,returnedRoundNumbers:list.map(r=>r.round)}};
  return {id:"source-group-"+number,mapKey,verifiedMatch:Boolean(p),captures:[{report,mapKey,source:{},matchKey:p?match(p):null}]};
}
test("opening utility deduplicates native smoke tokens per round, compares matching buy and discloses no plant vs unknown",()=>{
  const g=demo(1,[
    {smoke:true,count:3,outcome:"A"},{smoke:true,outcome:"B"},{smoke:true,outcome:"no_plant"},
    {smoke:true,outcome:"unknown"},{outcome:"A"},{outcome:"B"},{buy:"mixed",smoke:true,outcome:"B"},
    {buy:"strict_eco",smoke:true,outcome:"A"},
  ]);
  const result=summarize([g]), c=result.cohorts[0], [full,mixed]=c.openingUtility;
  assert.equal(full.smokeRounds,4);assert.equal(full.checked,6);assert.equal(full.eligible,6);
  assert.deepEqual(full.afterSmoke,{A:1,B:1,noPlant:1,unknown:1});
  assert.deepEqual(full.baseline,{A:2,B:2,noPlant:1,unknown:1});
  assert.equal(mixed.tier,"mixed");
  assert.deepEqual(mixed.afterSmoke,{A:0,B:1,noPlant:0,unknown:0});
  const txt=prep.buildFiveMinuteScoutBrief(result,1);
  assert.match(txt,/Opening Utility:/);
  assert.match(txt,/Full buy: 4\/6 checked rounds with a Window smoke · after smoke: A 1\/2, B 1\/2 · same-buy baseline: A 2\/4, B 2\/4/);
  assert.match(txt,/after smoke 1 no plant and 1 unknown/);
  assert.match(txt,/limited comparable evidence/);
  assert.doesNotMatch(txt,/Pistol|probability|predict|planned|[a-f0-9]{64}/i);
});
test("directional descriptive candidate requires independent verified matches plus post-smoke and comparison samples",()=>{
  const defs=[{smoke:true,outcome:"A"},{smoke:true,outcome:"A"},{outcome:"B"},{outcome:"B"},{outcome:"B"}];
  const a=demo(1,defs,{matchId:"match-1"}), b=demo(2,defs,{matchId:"match-2",build:"14167"});
  let x=summarize([a,b]), u=x.cohorts[0].openingUtility[0];
  assert.equal(u.status,"descriptive_candidate");assert.equal(u.dominantSite,"A");assert.equal(u.verifiedSmokeMatchCount,2);
  assert.deepEqual(x.cohorts[0].buildCoverage,[{build:"14166",eligible:6},{build:"14167",eligible:6}]);
  assert.match(prep.buildFiveMinuteScoutBrief(x,1),/A elevated in this sample/);
  for (const g of [a,b]) g.verifiedMatch=false;
  x=summarize([a,b]);u=x.cohorts[0].openingUtility[0];
  assert.equal(u.status,"limited_sample");assert.equal(u.dominantSite,null);assert.equal(u.resolvedSmokeRecordingCount,2);
  assert.doesNotMatch(prep.buildFiveMinuteScoutBrief(x,1),/elevated/);
  const c=demo(3,defs,{matchId:"same-match"}), d=demo(4,defs,{matchId:"same-match"});
  assert.equal(summarize([c,d]),null);
});
test("unreviewed and incomplete windows, failed native plants, missing provider and other buy tiers cannot overstate an opening tell",()=>{
  const g=demo(1,[
    {smoke:true,outcome:"A",sec:25},{smoke:true,outcome:"no_plant"},{smoke:true,outcome:"B",coverage:"partial"},
    {smoke:true,outcome:"A",sec:25.015625},{smoke:true,outcome:"A",plantSec:10},
    {smoke:true,raw:true,outcome:"B"},{outcome:"B"},{buy:"mixed",outcome:"A"},
  ]);
  const rr=rows(g); rr[2].plantEvidenceCoverage.status="partial";delete rr[7].teamOptions[0].tactics.batch3;
  const output=summarize([g]), item=output.cohorts[0].openingUtility[0];
  assert.equal(item.eligible,7);assert.equal(item.checked,2);assert.equal(item.smokeRounds,2);assert.equal(item.partialSmoke,1);
  assert.deepEqual(item.afterSmoke,{A:1,B:0,noPlant:0,unknown:1});
  assert.equal(output.cohorts[0].openingUtility.length,1);
  assert.equal(summarize([g],{...scope,side:"CT"}),null);
});
test("geometry revisions and incompatible historical lineups stay separate; exact duplicate imports do not vote",()=>{
  const a=demo(1,[{smoke:true,outcome:"A"}]), b=demo(2,[{smoke:true,outcome:"B",profile:"Window.v2"}]);
  const c=demo(3,[{smoke:true,outcome:"A"}],{differentLineup:true});
  let x=summarize([a,b,c]);
  assert.equal(x.cohorts.length,2);
  assert.equal(x.cohorts[0].openingUtility.length,2);
  assert.ok(x.cohorts[0].openingUtility.every(u=>u.checked===1 && u.splitProfile));
  const copy=demo(1,[{smoke:true,outcome:"A"}]);copy.id="source-group-9";
  x=summarize([a,copy,b]);
  assert.equal(x.excludedSources,2);assert.equal(x.cohorts[0].openingUtility[0].baseline.A,0);
});
test("raw real-coordinate evidence has no zone claim and stale or forged moments are not clickable",()=>{
  const g=demo(1,[{smoke:true,outcome:"A",raw:true},{smoke:true,outcome:"B"}]), [pistol,raw,verified]=rows(g);
  const rawOnly=summarize([g],scope,new Set([raw.nativeRoundId]));
  assert.equal(rawOnly.cohorts[0].openingUtility.length,0);
  assert.match(prep.buildFiveMinuteScoutBrief(rawOnly,1),/1\/1 eligible gun rounds with a verified landing/);
  const signal=scout.roundOpeningUtility(raw,"T");
  assert.deepEqual(signal,{tick:at(raw,11),moment:"tick-"+at(raw,11),outcome:"A",verifiedWindow:false,count:1,hasMoreLandings:false});
  assert.equal(scout.roundOpeningUtility(pistol,"T"),null);
  assert.equal(scout.roundOpeningUtility(raw,"CT"),null);
  const v=scout.roundOpeningUtility(verified,"T");assert.equal(v.verifiedWindow,true);
  open(verified).tokens[0].moment="tick-"+at(raw,11);
  assert.equal(scout.roundOpeningUtility(verified,"T").moment,null);
  open(verified).observedLandings[0].coordinateSource="thrower_position";
  assert.equal(scout.roundOpeningUtility(verified,"T"),null);
  assert.equal(summarize([g]).cohorts[0].openingUtility.length,0);
});
test("contradictory side or colliding native ordinal never becomes raw evidence or a token",()=>{
  const g=demo(1,[{smoke:true,outcome:"A",count:2}]), row=rows(g)[1], b=open(row);
  b.observedLandings[0].side="CT";
  assert.equal(scout.roundOpeningUtility(row,"T").verifiedWindow,false);
  assert.equal(summarize([g]).cohorts[0].openingUtility.length,0);
  b.observedLandings[0].side="T";
  b.observedLandings[1].sourceOrdinal=b.observedLandings[0].sourceOrdinal;
  assert.equal(scout.roundOpeningUtility(row,"T"),null);
  assert.equal(summarize([g]),null);
  assert.equal(scout.roundOpeningUtility(undefined,"T"),null);
});

test("local recording fallback never promotes mathematical separation to a site tell",()=>{
  const defs=[{smoke:true,outcome:"A"},{smoke:true,outcome:"A"},{outcome:"B"},{outcome:"B"},{outcome:"B"}];
  const a=demo(1,defs), b=demo(2,defs,{build:"14167"});
  for (const groups of [[a,b],[a,demo(3,defs,{matchId:"external"})]]) {
    const x=summarize(groups), u=x.cohorts[0].openingUtility[0];
    assert.deepEqual(u.recordingFallback,{count:2,support:"descriptive"});
    assert.equal(u.status,"limited_sample");
    assert.equal(u.dominantSite,null);
    assert.equal(u.verifiedSmokeMatchCount,groups[1].verifiedMatch?1:0);
    const view=scout.textSections(x,1), txt=prep.buildFiveMinuteScoutBrief(x,1);
    const line=view.sections.find(v=>v.group==="Opening Utility");
    assert.match(line.body,/after smoke: A 4\/4, B 0\/4 .*same-buy baseline: A 4\/10, B 6\/10/);
    assert.match(line.body,/descriptive pattern only; unverified match uniqueness across 2 recordings/);
    assert.ok(txt.includes(line.body));
    assert.doesNotMatch(txt,/elevated|predict|site tell|independent matches/i);
  }
});

test("fallback coverage distinguishes small and tied samples without claiming a site",()=>{
  const a=demo(1,[{smoke:true,outcome:"A"},{outcome:"B"}]);
  const b=demo(2,[{smoke:true,outcome:"A"},{outcome:"B"}]);
  let x=summarize([a,b]), u=x.cohorts[0].openingUtility[0];
  assert.deepEqual(u.recordingFallback,{count:2,support:"limited_sample"});
  assert.match(prep.buildFiveMinuteScoutBrief(x,1),/limited comparable evidence; unverified match uniqueness across 2 recordings/);
  const tie=[{smoke:true,outcome:"A"},{smoke:true,outcome:"B"},{outcome:"B"},{outcome:"B"}];
  x=summarize([demo(1,tie),demo(2,tie)]);u=x.cohorts[0].openingUtility[0];
  assert.deepEqual(u.recordingFallback,{count:2,support:"below_threshold"});
  assert.equal(u.dominantSite,null);
  const txt=prep.buildFiveMinuteScoutBrief(x,1);
  assert.match(txt,/no clear separation in this sample; unverified match uniqueness across 2 recordings/);
  assert.doesNotMatch(txt,/descriptive pattern only|elevated/);
});

test("unresolved plants, duplicate recordings and explicitly overlapping local groups cannot supply fallback support",()=>{
  const defs=[{smoke:true,outcome:"A"},{smoke:true,outcome:"A"},{outcome:"B"},{outcome:"B"}];
  const a=demo(1,defs), unknown=demo(2,[{smoke:true,outcome:"no_plant"},{smoke:true,outcome:"unknown"},{outcome:"B"}]),
    copy=demo(1,defs), overlap=demo(3,defs);
  copy.id="source-group-4";
  overlap.requiresReview=true;
  let x=summarize([a,unknown,overlap]),u=x.cohorts[0].openingUtility[0];
  assert.equal(u.smokeRecordingCount,2);
  assert.equal(u.resolvedSmokeRecordingCount,1);
  assert.equal(u.recordingFallback,null);
  assert.equal(x.excludedSources,1);
  assert.doesNotMatch(prep.buildFiveMinuteScoutBrief(x,1),/unverified match uniqueness/);
  x=summarize([a,copy,unknown]);u=x.cohorts[0].openingUtility[0];
  assert.equal(x.excludedSources,2);
  assert.equal(u.verifiedSmokeMatchCount,0);
  assert.equal(u.recordingFallback,null);
});

test("raw-only multi-recording reports disclose recording overlap uncertainty without naming a site or zone",()=>{
  const a=demo(1,[{smoke:true,raw:true,outcome:"A"}]), b=demo(2,[{smoke:true,raw:true,outcome:"unknown"}]);
  const x=summarize([a,b]), c=x.cohorts[0];
  assert.deepEqual(c.openingUtility,[]);
  assert.deepEqual(c.openingUtilityRaw,{samples:2,eligible:2,unverifiedRecordingCount:2});
  const txt=prep.buildFiveMinuteScoutBrief(x,1);
  assert.match(txt,/2\/2 eligible gun rounds with a verified landing\. No verified landing-zone comparison\./);
  assert.match(txt,/Raw coverage only; unverified match uniqueness across 2 recordings/);
  assert.doesNotMatch(txt,/Window|elevated|after smoke|same-buy baseline|descriptive pattern only/);
});
