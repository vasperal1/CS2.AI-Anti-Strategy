"use strict";
const test = require("node:test"), assert = require("node:assert/strict");
const api = require("../scout-brief.js"), {buildFiveMinuteScoutBrief} = require("../prep-brief.js");
const ruleset="bobby-scout-batch2-v1", mapKey="de_dust2";
const scope={mapKey,team:"Blue",side:"CT",mode:"regulation"};
function create(n,count,{side="CT",build="14091",mode="regulation",team="Blue",changed=false}={}) {
  const digest=n.toString(16).padStart(64,"0");
  const roster=Array.from({length:10},(_,j)=>({id:String((changed?100:0)+j+1),side:j<5?side:side==="CT"?"T":"CT",
    label:["Cole","Mitch","Joey","Seb","Vasp"][j] || "Opponent "+(j+1),team:j<5?team:"Opposition"}));
  const rounds=Array.from({length:count},(_,i)=>{
    const round=i+1,roundStartTick=1000+10000*i,freezeEndTick=roundStartTick+640,roundEndTick=roundStartTick+9000,
      id=digest+":r"+round, at=secs=>freezeEndTick+64*secs;
    const source={demoSha256:digest,mapName:mapKey,roundNumber:round,patchVersion:build,liveMatchStartTick:1000,
      tickClock:"demo",parser:"demoparser2",tickRate:64,regulationHalf:1,roundStartTick,freezeEndTick,roundEndTick,
      ...(mode==="pistols"?{firstPistolFireTick:at(1)}:{reportMode:"regulation",scoreEndTick:roundEndTick,
        roundPhase:i?"regulation_buy":"regulation_pistol",sourceRoundEvidence:{completedBeforeFreeze:i}})};
    const b={ruleset,soloCoverage:"unknown",soloAnchors:[],rotationResponse:null,postPlant:null};
    const tactic={ruleset:"bobby-tactics-v1",side,confidence:"unknown",batch2:b};
    return {id:"recording-"+n+"-r"+round,nativeRoundId:id,source,round,evidenceKind:"recorded",sourceOrdinal:n,mapKey,roster,
      teamOptions:[{side,team,tactics:tactic},{side:side==="CT"?"T":"CT",team:"Opposition"}],
      moments:[8,15,21,23,45,53].map(s=>({id:"tick-"+at(s),tick:at(s)}))};
  });
  const report={real:true,mapKey,mode,demoSha256:digest,recording:{sha256:digest,mapKey,patchVersion:build},
    rounds,roundCoverage:mode==="pistols"?null:{state:"partial",complete:false,returnedRoundNumbers:rounds.map(r=>r.round)}};
  return {id:"source-group-"+n,mapKey,captures:[{mapKey,source:{},report}]};
}
const rounds=g=>g.captures[0].report.rounds, b=r=>r.teamOptions[0].tactics.batch2, at=(r,s)=>r.source.freezeEndTick+r.source.tickRate*s;
const summary=(groups,s=scope,filter)=>api.summarize({groups},s,filter);
function solo(row,site="B",i=0,{died=null,untraded=null}={}) {
  b(row).soloCoverage="observed";
  b(row).soloAnchors.push({site,playerId:row.roster[i].id,player:"Forged name ignored",settleTick:at(row,8),settleMoment:"tick-"+at(row,8),
    diedBeforeSupport:died,untraded,deathTick:died===true?at(row,21):null,deathCoverage:died===true?"observed":"unknown",
    tradeCoverage:untraded===null?"unknown":"observed"});
}
function rotation(row,classification,delay,{coverage="observed",sec=15,kind="combat",site="A"}={}) {
  const triggerTick=at(row,sec),leaveTick=delay===null?null:triggerTick+Math.round(delay*64);
  b(row).rotationResponse={triggerSite:site,triggerKind:kind,triggerCoverage:coverage,triggerTick,
    triggerMoment:"tick-"+triggerTick,classification,fastestLeaveSeconds:delay,
    fastestObservedLeaveSeconds:delay,timingCoverage:delay===null?"unknown":"observed",rotators:[{playerId:row.roster[1].id,
      player:"Ignored",leftSite:delay!==null,leaveTick,leaveMoment:leaveTick===null?null:"tick-"+leaveTick,leaveDelaySeconds:delay}]};
}
function plant(row,site,{ct=3,t=4,decision="unknown",on=null,off=null,lanes=[]}={}) {
  const tick=at(row,45),moment="tick-"+tick;
  row.plant={tick,moment,site,nativeCallout:"Bombsite"+site,evidence:{source:"bomb_planted",
    sitePrecision:"native_event_planter_callout",anchorCoverage:"exact_tick_retained"}};
  row.plantEvidenceCoverage={status:"observed",source:"bomb_planted"};
  b(row).postPlant={site,plantTick:tick,plantMoment:moment,ctAliveAtPlant:ct,tAliveAtPlant:t,ctDownPlayers:ct<t,
    tPosture:on===null?"unknown":on>off?"on_site":off>on?"off_site":"split",postureTick:on===null?null:at(row,53),
    onSiteCount:on,offSiteCount:off,topOffSiteLanes:lanes,ctDecision:decision,
    ctDecisionCoverage:decision==="unknown"?"unknown":"observed",
    ctDecisionBasis:decision==="save"?"disengagement":decision==="retake"?"distance_approach":null,
    postPlantCombat:decision==="save"?"none_observed":"unknown"};
}
test("solo anchor rates use checked formations, trades use checked anchor deaths, and roster names stay scoped",()=>{
  const g=create(1,5), [a,bRow,c,d,e]=rounds(g);
  solo(a,"A",0,{died:true,untraded:true});solo(a,"B",1,{died:true,untraded:false});solo(bRow,"A",0,{died:true});
  solo(c,"A",0,{died:false,untraded:false});
  Object.assign(b(c).soloAnchors[0],{deathTick:at(c,23),deathCoverage:"observed"});
  b(d).soloCoverage="observed"; // checked and no solo anchors
  solo(e);b(e).soloCoverage="unknown"; // positive-looking unsupported observation
  const x=summary([g]), v=x.cohorts[0];
  assert.deepEqual(v.ctSoloAnchors,[
    {site:"A",eligible:4,players:[{player:"Cole",rounds:3,supportChecked:3,unsupported:2,tradeChecked:2,untraded:1}]},
    {site:"B",eligible:4,players:[{player:"Mitch",rounds:1,supportChecked:1,unsupported:1,tradeChecked:1,untraded:0}]},
  ]);
  const txt=buildFiveMinuteScoutBrief(x,1);
  assert.match(txt,/A solo: Cole 3\/4 · 1\/2 untraded of checked deaths · 2\/3 died before support/);
  assert.match(txt,/4\/5 settled formations checked for solo anchors/);
  assert.doesNotMatch(txt,/Forged|Retake & Save Signals|Post-Plant Habits/);
});
test("site coverage stays separate when only one settled site is verified",()=>{
  const g=create(1,3), [a,c,d]=rounds(g);
  solo(a,"A");solo(a,"B",1);solo(c,"B");
  b(c).soloCoverage="partial";b(c).soloSiteCoverage={A:"unknown",B:"observed"};
  b(d).soloCoverage="partial";b(d).soloSiteCoverage={A:"unknown",B:"observed"};
  const x=summary([g]);
  assert.deepEqual(x.cohorts[0].ctSoloAnchors.map(s=>[s.site,s.eligible]),[["A",1],["B",3]]);
  assert.match(buildFiveMinuteScoutBrief(x,1),/A 1\/3 checked, B 3\/3 checked/);
});
test("rotation classification and means expose both response and trigger denominators",()=>{
  const g=create(1,6), [a,bRow,c,d,e,f]=rounds(g);
  rotation(a,"fast",3);rotation(bRow,"standard",8,{kind:"utility"});rotation(c,"held",null);
  rotation(d,"unknown",null);rotation(e,"fast",1,{coverage:"partial"});rotation(f,"held",null,{sec:124});
  const x=summary([g]), cv=x.cohorts[0];
  assert.deepEqual(cv.ctRotations,{triggers:5,classified:3,fast:1,standard:1,held:1,leaveSamples:2,avgFastestLeaveSeconds:5.5});
  const txt=buildFiveMinuteScoutBrief(x,1);
  assert.match(txt,/Fast 1\/3, standard 1\/3, held 1\/3 · 3\/5 pressure triggers classified/);
  assert.match(txt,/5\.5 s mean earliest observed departure \(2\/3 with verified timing\)/);
  assert.doesNotMatch(txt,/weak|over-rotat/i);
});
test("a known departure with unproved earliest timing does not classify a speed or enter the mean",()=>{
  const g=create(1,2), [a,c]=rounds(g);
  rotation(a,"fast",3);rotation(c,"fast",4);
  b(c).rotationResponse.fastestLeaveSeconds=null;b(c).rotationResponse.timingCoverage="partial";
  b(c).rotationResponse.rotators.push({playerId:c.roster[2].id,leftSite:null,leaveTick:null,leaveDelaySeconds:null});
  const signals=api.roundSignals(c,"CT");
  assert.equal(signals.rotation.classification,null);
  assert.equal(signals.rotation.leave,null);
  const v=summary([g]).cohorts[0].ctRotations;
  assert.equal(v.fast,1);assert.equal(v.classified,1);assert.equal(v.triggers,2);
  assert.equal(v.leaveSamples,1);assert.equal(v.avgFastestLeaveSeconds,3);
});
test("CT site rates separate man-down, all observed fallback, uncertain responses and unknown plant site",()=>{
  const g=create(1,7), [a,bRow,c,d,e,f,h]=rounds(g);
  plant(a,"A",{decision:"retake"});plant(bRow,"A",{decision:"save"});plant(c,"A",{decision:"unknown"});
  plant(d,"A",{ct:5,t:4,decision:"retake"});plant(e,"B",{decision:"save"});plant(f,"B",{ct:5,t:4,decision:"retake"});
  plant(h,"B",{ct:5,t:4,decision:"retake"});h.plant.evidence.sitePrecision="conflicting_native_callouts";
  const x=summary([g]);
  assert.deepEqual(x.cohorts[0].postPlantSummary.map(p=>[p.site,p.overall,p.manDown]),[
    ["A",{eligible:4,observed:3,retake:2,save:1},{eligible:3,observed:2,retake:1,save:1}],
    ["B",{eligible:2,observed:2,retake:1,save:1},{eligible:1,observed:1,retake:0,save:1}],
  ]);
  const txt=buildFiveMinuteScoutBrief(x,1);
  assert.match(txt,/A man-down: 1\/2 retake, 1\/2 save · 2\/3 verified/);
  assert.match(txt,/B overall: 1\/2 retake, 1\/2 save · 2\/2 verified · 1\/1 man-down verified/);
  assert.doesNotMatch(txt,/Post-Plant Habits|BOBBY.* · T · /);
});
test("T postures use exact sample/counts and rank real reported lane labels",()=>{
  const tScope={...scope,side:"T"}, g=create(1,6,{side:"T"}), [a,bRow,c,d,e,f]=rounds(g);
  plant(a,"A",{on:1,off:3,lanes:["A_LONG","A_SHORT","A_LONG"]});plant(bRow,"A",{on:3,off:1,lanes:["TUNS"]});
  plant(c,"A",{on:2,off:2,lanes:["A_LONG","T_SPAWN"]});plant(d,"A");plant(e,"B",{on:1,off:2,lanes:["B_APPS"]});
  plant(f,"B",{on:2,off:0});b(e).postPlant.postureTick+=25; // real +8.390625s frame
  assert.equal(api.roundSignals(e,"T").post.postureSeconds,8.390625);
  b(f).postPlant.postureTick+=65; // out of range, regardless of claimed posture
  const x=summary([g],tScope), v=x.cohorts[0].postPlantSummary;
  assert.deepEqual(v.map(p=>[p.site,p.positioned,p.eligible,p.postures,p.lanes]),[
    ["A",3,4,{on_site:1,off_site:1,split:1},[{label:"A Long",count:2},{label:"A Short",count:1},{label:"Tunnels",count:1}]],
    ["B",1,2,{on_site:0,off_site:1,split:0},[{label:"B Apartments",count:1}]],
  ]);
  const txt=buildFiveMinuteScoutBrief(x,1);
  assert.match(txt,/A plant: On-site majority 1\/3 · Off-site majority 1\/3 · Split 1\/3 · 3\/4 plants with verified posture/);
  assert.ok(txt.includes(api.postureMethod));
  assert.equal(api.postureElapsedLabel(8),"+8.0 s");
  assert.equal(api.postureElapsedLabel(8.046875),"+8.046875 s");
  assert.equal(api.postureElapsedLabel(9),"+9.0 s");
  assert.equal(api.postureElapsedLabel(null),"");
  assert.doesNotMatch(txt,/Retake & Save Signals|Solo Anchors & Rotations|Spawn/);
  assert.equal(summary([g],scope),null);
});
test("checked-empty and unavailable-only inputs do not leak empty panels or clipboard headings",()=>{
  const g=create(1,2), [a,r2]=rounds(g);
  b(a).soloCoverage="observed";rotation(a,"unknown",null);plant(a,"A");plant(r2,"A",{decision:"save"});
  b(r2).postPlant.postPlantCombat="observed"; // contradictory save
  assert.equal(api.roundSignals(r2,"CT").post.decision,null);
  b(r2).postPlant.postPlantCombat="none_observed";
  b(r2).postPlant.ctAliveAtPlant=6; // impossible population cannot vote
  assert.equal(api.roundSignals(r2,"CT").post.decision,null);
  assert.equal(summary([g]),null);
  assert.equal(buildFiveMinuteScoutBrief(null,1),"");
  const p=create(2,1,{mode:"pistols"});solo(rounds(p)[0]);
  const x=summary([p],{...scope,mode:"pistols"});
  assert.match(buildFiveMinuteScoutBrief(x,1),/B solo: Cole 1\/1/);
});
test("Batch 2 inherits historical-side/lineup/source restrictions, and does not duplicate a replay",()=>{
  const a=create(1,1), alt=create(2,1,{build:"14092"}), copy=create(1,1), diff=create(3,1,{changed:true});
  copy.id="source-group-4";
  for (const g of [a,alt,copy,diff]) solo(rounds(g)[0]);
  let x=summary([a,alt,diff]);
  assert.deepEqual(x.cohorts.map(c=>c.ctSoloAnchors[0].players[0].rounds),[2,1]);
  assert.equal(x.splitByLineupOrBuild,true);
  assert.deepEqual(x.cohorts[0].buildCoverage,[{build:"14091",eligible:1},{build:"14092",eligible:1}]);
  x=summary([a,copy,alt]);assert.equal(x.excludedSources,2);assert.equal(x.cohorts[0].ctSoloAnchors[0].eligible,1);
  x=summary([a,alt],scope,new Set([rounds(alt)[0].nativeRoundId]));
  assert.equal(x.cohorts[0].ctSoloAnchors[0].players[0].rounds,1);
});
test("current-round anchor checks reject stale or duplicate pins and do not invent unsupported signals",()=>{
  const g=create(1,2), [a,other]=rounds(g);rotation(a,"fast",3);plant(a,"A",{decision:"retake"});
  let out=api.roundSignals(a,"CT");
  assert.equal(out.rotation.moment,"tick-"+at(a,15));assert.equal(out.post.moment,"tick-"+at(a,45));
  assert.equal(api.roundSignals(a,"T"),null);
  b(a).rotationResponse.triggerMoment="tick-"+at(other,15);
  a.moments.push({...a.moments.find(m=>m.tick===at(a,45))});
  out=api.roundSignals(a,"CT");
  assert.equal(out.rotation.moment,null);assert.equal(out.post.moment,null);
  assert.equal(out.rotation.classification,"fast");assert.equal(out.post.decision,"retake");
  b(a).postPlant.plantTick++;assert.equal(api.roundSignals(a,"CT").post,null);
});
