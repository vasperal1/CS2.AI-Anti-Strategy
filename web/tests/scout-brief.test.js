"use strict";
const test = require("node:test"), assert = require("node:assert/strict");
const api = require("../scout-brief.js"), {buildFiveMinuteScoutBrief} = require("../prep-brief.js");
const C="CT", T="T", mapKey="de_dust2", defaultScope={team:"Blue",mapKey,side:T,mode:"regulation"};
function source(i=1,{pistol=false,side=T,build="14199",overlap=false}={}) {
  const digest=i.toString(16).padStart(64,"0"), counts=pistol?[1]:[1,2,3,4,5,6];
  const roster=Array.from({length:10},(_,idx)=>({id:String(idx+1),side:idx<5?side:side===T?C:T,
    team:idx<5?"Blue":"Opponent",label:idx<5 ? ["Sample Ace","Joey","Mitch","Seb","Lurker"][idx] : "Opponent "+(idx+1)}));
  const rounds=counts.map((round,j)=>{
    const start=10000*(j+1),freeze=start+300,end=start+9000,kill=freeze+320,
      at=s=>freeze+s*64;
    const tiers=["pistol","full","full","mixed","strict_eco","unknown"];
    const type=j===0?"regulation_pistol":"regulation_buy";
    const id=digest+":r"+round;
    const view={ruleset:"bobby-tactics-v1",batch1Ruleset:"bobby-scout-batch1-v1",side,loadoutTier:tiers[j],
      primaryLabel:j===1?"A Split":j===3?"Fast B hit":"5 up Mid",confidence:j===2?"partial":"observed",
      anchorMoment:"tick-"+at(12),anchorTick:at(12), evidence:[{tick:at(12),moment:"tick-"+at(12),kind:"formed"}],
      awpCoverage:j===2?"partial":"observed",awpPositions:[1,2,3].includes(j)?[
        {playerId:"1",player:"forged name ignored",earlyLane:j===1?"MID":"A_LONG",earlyTick:at(12),earlyBasis:"exact"},
      ]:[],
      earlyAggression: side===C && j===1 ? [{label:"Upper Tunnel Push",zone:"UpperTunnel",startTick:at(12),moment:"tick-"+at(12),
        playerIds:["2"],entries:[{playerId:"2",tick:at(12)}]}] : [],
      tempoBucket:side===T?["fast","mid","late","late",null,null][j]:null,
      commitTick:side===T?[at(34),at(35),at(76),at(82),null,null][j]:null,commitBasis:side===T&&j<4?"site":null,
      lurkCoverage:j===0?"observed":j===1?"observed":j===2?"partial":"unknown",
      lurk:j===0?{playerId:"5",lane:"TUNS",targetSite:"A",tick:at(34),distanceVerified:true,distanceUnits:1650}:
        j===2?{playerId:"5",lane:"TUNS",targetSite:"A",tick:at(76),distanceVerified:false,distanceUnits:null}:null,
      lurkCandidates:[],
      openingDuel:j===5?null:{contactCoverage:"observed",killCoverage:"observed",contactTick:kill-64,killTick:kill,
        firstContactRole:"attacker",firstContactPlayerId:"2",firstContactLane:j===1?"A_SHORT":"TUNS",
        firstKillAttackerId:j===2?"6":"2",firstKillVictimId:j===2?"2":"6",teamGotFirstKill:j!==2},
    };
    const contact=(k,tick,actor,victim)=>{
      const stream=k==="damage"?"player_hurt":"player_death";
      return {id:stream+":"+j,kind:k,source:stream,sourceOrdinal:j,tickClock:"demo",tick,moment:"tick-"+tick,
        attackerId:actor.id,attackerSide:actor.side,victimId:victim.id,victimSide:victim.side};
    };
    return {id:"recording-"+i+"-r"+round,nativeRoundId:id,evidenceKind:"recorded",sourceOrdinal:i,mapKey,round,roster,
      teamOptions:[{side,team:"Blue",tactics:view},{side:side===T?C:T,team:"Opponent"}],
      moments:[{id:"tick-"+at(12),tick:at(12)}],
      contacts:{coverage:j===5?{}:{damage:"observed",kill:"observed"},
        firstDamage:j===5?[]:[contact("damage",kill-64,roster[1],roster[5])],
        firstKill:j===5?[]:[contact("kill",kill,...(j===2?[roster[5],roster[1]]:[roster[1],roster[5]]))]},
      economy:{sides:{[side]:{classification:tiers[j],coverage:j===5?"incomplete":"complete"}}},
      source:{demoSha256:digest,mapName:mapKey,roundNumber:round,patchVersion:build,liveMatchStartTick:10000,
        tickClock:"demo",parser:"demoparser2",tickRate:64,roundStartTick:start,freezeEndTick:freeze,roundEndTick:end,
        regulationHalf:1,...(pistol?{firstPistolFireTick:freeze+16}:{reportMode:"regulation",roundPhase:type,
          scoreEndTick:end,sourceRoundEvidence:{completedBeforeFreeze:round-1}})},
    };
  });
  const report={real:true,mapKey,mode:pistol?"pistols":"regulation",demoSha256:digest,recording:{sha256:digest,mapKey,patchVersion:build},
    rounds,roundCoverage:pistol?null:{state:"partial",complete:false,returnedRoundNumbers:counts}};
  return {id:"source-group-"+i,mapKey,requiresReview:overlap,captures:[{mapKey,source:{overlap},report}]};
}
function outcome(groups=[source()],scope=defaultScope,filter) { return api.summarize({groups},scope,filter); }
const rows=g=>g.captures[0].report.rounds;
test("four separate buy tiers, exact eligible totals, omit unknown and incomplete tiers",()=>{
  const [c]=outcome().cohorts;
  assert.deepEqual(c.playbook.map(r=>[r.tier,r.eligible,r.classified]),[
    ["pistol",1,1],["full",2,1],["mixed",1,1],["strict_eco",1,1]]);
  assert.deepEqual(c.playbook[1].calls,[{label:"A Split",count:1}]);
  const g=source(); rows(g)[1].economy.sides.T.coverage="incomplete";
  assert.equal(outcome([g]).cohorts[0].playbook.some(r=>r.tier==="full"),false,"remaining full round has only partial tactics");
});
test("known AWP carrier can have unverified lane; first damage and kill win/loss are separate",()=>{
  const g=source();rows(g)[3].teamOptions[0].tactics.awpPositions[0].earlyTick++;
  const c=outcome([g]).cohorts[0];
  assert.equal(c.awpInventoryCovered,5);
  assert.deepEqual(c.awp,[{player:"Sample Ace",rounds:2,lanes:[{label:"Mid",count:1}],positioned:1,preDeath:0}]);
  assert.equal(c.contactCovered,5);
  assert.deepEqual(c.opening,[{player:"Joey",contacts:5,wins:4,losses:1,lane:"Tunnels"}]);
});
test("lurk denominator is distance-checked commits; lane only is not verified and tempo has exact boundaries",()=>{
  const c=outcome().cohorts[0];
  assert.deepEqual(c.tempo,[{key:"fast",count:1},{key:"mid",count:1},{key:"late",count:2}]);
  assert.equal(c.verifiedCommits,4); assert.equal(c.lurkChecked,2);assert.equal(c.laneOnlyLurk,1);
  assert.deepEqual(c.lurk,[{player:"Lurker",rounds:1,lanes:[{label:"Tunnels",count:1}]}]);
});
test("dedicated-pistol scope omits empty economies and AWP; copy shows only observed rows",()=>{
  const scoped=outcome([source(1,{pistol:true,side:C})],{...defaultScope,side:C,mode:"pistols"});
  const c=scoped.cohorts[0];
  assert.deepEqual(c.playbook.map(t=>t.tier),["pistol"]);
  assert.equal(c.awp.length,0);assert.equal(c.tempo.length,0);
  const text=buildFiveMinuteScoutBrief(scoped,c.ordinal);
  assert.match(text,/CS2\.AI 5-MIN SCOUT BRIEF — Blue \(Dust II · CT · 1 round\)/);
  assert.match(text,/Pistol: 5 up Mid 1\/1/);
  assert.doesNotMatch(text,/Eco|AWP Tendencies|Tempo & Lurk|7656119|\.dem/);
});
test("scope merges builds only for the same lineup, and deduplicates identical input",()=>{
  const a=source(1),duplicate=source(1),alt=source(2,{build:"14198"}),review=source(3,{overlap:true});
  duplicate.id="source-group-20";
  let m=outcome([a,duplicate,alt,review]);assert.equal(m.cohorts.length,1);
  assert.equal(m.cohorts[0].patchVersion,"14198");assert.equal(m.excludedSources,3);
  m=outcome([a,alt]);assert.equal(m.splitByLineupOrBuild,false);
  assert.deepEqual(m.cohorts.map(c=>c.eligible),[12]);
  assert.deepEqual(m.cohorts[0].buildCoverage,[{build:"14198",eligible:6},{build:"14199",eligible:6}]);
  assert.match(buildFiveMinuteScoutBrief(m,1),/Builds: 14198 \(6 eligible\), 14199 \(6 eligible\)/);
  const different=source(4,{build:"14198"});
  for (const r of rows(different)) {
    const player=r.roster.find(p=>p.id==="5");
    if (player) player.id="25";
  }
  m=outcome([a,alt,different]);assert.equal(m.splitByLineupOrBuild,true);
  assert.deepEqual(m.cohorts.map(c=>c.eligible),[12,6]);
  assert.equal(outcome([a],{...defaultScope,side:C}),null);
  assert.equal(outcome([a],{...defaultScope,mapKey:"de_mirage"}),null);
  m=outcome([a],defaultScope,new Set([a.captures[0].report.rounds[1].nativeRoundId]));
  assert.equal(m.cohorts[0].eligible,1);
  assert.doesNotMatch(JSON.stringify(m),/recording-1|source-group-|sourceOrdinal/);
});
