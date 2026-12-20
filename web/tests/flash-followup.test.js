"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const {followups, resolveFollowup} = require("../flash-impact");

function example({offset = 10, duration = 2, rate = 64, thrower = false} = {}) {
  const hash = "2".repeat(64), mapKey = "de_dust2", nativeRoundId = hash + ":r8";
  const roster = Array.from({length:10}, (_, i) => ({
    id:String(i + 1), side:i < 5 ? "CT" : "T", label:"Not for display",
  }));
  const source = {demoSha256:hash, mapName:mapKey, freezeEndTick:500, roundEndTick:900,
    scoreEndTick:900, tickRate:rate, tickClock:"demo", clockCheck:"same_rate", roundNumber:8,
    regulationHalf:1, reportMode:"regulation", roundPhase:"regulation_buy", liveMatchStartTick:10};
  const d = {source:"flashbang_detonate", sourceOrdinal:0, tick:550, tickClock:"demo",
    entityId:15, throwerId:"2", throwerSide:"CT"};
  const b = {...d, source:"player_blind", victimId:"7", victimSide:"T", reportedSeconds:duration};
  const h = {id:"player_hurt:0", source:"player_hurt", sourceOrdinal:0, sourceEventKey:null,
    tick:550 + offset, tickClock:"demo", attackerId:thrower ? "2" : "3", attackerSide:"CT",
    victimId:"7", victimSide:"T", weapon:"mp9", weaponClass:"firearm", damageHealth:22, healthRemaining:78};
  const pair = {id:"flashbang_detonate:0/player_blind:0->player_hurt:0",
    relationship:thrower ? "thrower" : "teammate", elapsedTicks:offset, flash:d, blind:b, hit:h,
    flashMomentId:"tick-550", hitMomentId:"tick-" + h.tick};
  const packet = {rule:"bobby.flash.enemy_window.same_victim.firearm_hp.v1",
    demoSha256:hash, nativeRoundId, mapKey, roundNumber:8, matchEpochStartTick:10, tickClock:"demo",
    freezeEndTick:500, scoreEndTick:900, tickRate:rate, evidence:[pair]};
  const moments = [d.tick, h.tick].map(tick => ({tick, id:"tick-" + tick, players:[]}));
  const native = {id:"recording-1-r8", nativeRoundId, sourceOrdinal:1, round:8, mapKey, evidenceKind:"recorded",
    teamOptions:[{team:"Blue", side:"CT"}, {team:"Gold", side:"T"}], source, roster, moments,
    flashFollowupEvidence:packet};
  const file = {mode:"regulation", real:true, mapKey, demoSha256:hash, recording:{mapKey, sha256:hash},
    rounds:[native]};
  const round = {...native, regulationSide:"CT"};
  const report = {real:true, focusMap:mapKey, focusTeam:"Blue", mode:"regulation",
    batch:{captures:[{mapKey, report:file}]}, rounds:[round]};
  const live = {round, report, generation:1, side:"CT", sideFilter:"CT", mapKey, teamKey:"Blue", focusPlayerId:null};
  return {live, report, round, native, file, moments, roster, source, packet, pair, d, b, h};
}

function addRecipient(f, victim = "8") {
  const second = structuredClone(f.pair);
  second.id = "flashbang_detonate:0/player_blind:1->player_hurt:1";
  second.blind.sourceOrdinal = second.hit.sourceOrdinal = 1;
  second.blind.victimId = second.hit.victimId = victim;
  second.hit.id = "player_hurt:1";
  f.packet.evidence.push(second);
  return second;
}

test("only role, clock and HP reach display; both jumps use original exact moments", () => {
  for (const thrower of [false, true]) {
    const f = example({thrower});
    const [summary] = followups(f.live);
    assert.deepEqual(summary, {role:thrower ? "thrower" : "teammate", side:"CT", flashTick:550,
      hitTick:560, duration:2, elapsedTicks:10, tickRate:64, damage:22});
    assert.ok(Object.isFrozen(summary));
    assert.equal(resolveFollowup(summary, f.live, "flash"), f.moments[0]);
    assert.equal(resolveFollowup(summary, f.live, "hit"), f.moments[1]);
    assert.equal(resolveFollowup(summary, f.live, "other"), null);
    assert.equal(resolveFollowup({...summary}, f.live, "flash"), null);
  }
});

test("fractional native duration, strict endpoints, rate and before-score timing", () => {
  for (const rate of [64, 128]) {
    for (const offset of [-1,0,1,rate-1,rate,rate+1]) {
      const f = example({offset, duration:1, rate});
      assert.equal(followups(f.live).length, Number(offset > 0 && offset < rate));
    }
  }
  assert.equal(followups(example({offset:1, duration:0.02}).live).length, 1);
  assert.equal(followups(example({offset:2, duration:0.02}).live).length, 0);
  assert.equal(followups(example({offset:350, duration:6}).live).length, 0);
  for (const duration of [0,-1,null,"2",true,NaN,Infinity,6.01]) {
    assert.equal(followups(example({duration}).live).length, 0);
  }
});

test("distinct recipients can share a detonation, but not a receipt or overlapping effect", () => {
  const f = example(), second = addRecipient(f);
  assert.equal(followups(f.live).length, 2);
  second.hit.sourceOrdinal = 0;
  second.hit.id = "player_hurt:0";
  second.id = "flashbang_detonate:0/player_blind:1->player_hurt:0";
  assert.equal(followups(f.live).length, 0);
  const overlap = example();
  addRecipient(overlap,"7");
  assert.equal(followups(overlap.live).length, 0);
  const duplicate = example();
  addRecipient(duplicate).blind.sourceOrdinal = 0;
  assert.equal(followups(duplicate.live).length, 0);
  const conflict = example();
  const other = addRecipient(conflict);
  other.flash.entityId = other.blind.entityId = 23;
  assert.equal(followups(conflict.live).length, 0);
});

function reject(mutations) {
  for (const mutate of mutations) {
    const f = example();
    mutate(f);
    assert.deepEqual(followups(f.live), [], String(mutate));
  }
}

test("missing native pins, differing clocks, phase, round and capture cannot be substituted", () => {
  reject([
    f => { f.packet.rule += "-later"; },
    f => { f.packet.demoSha256 = "1".repeat(64); },
    f => { f.file.recording.sha256 = "1".repeat(64); },
    f => { f.packet.matchEpochStartTick++; },
    f => { f.source.freezeEndTick++; },
    f => { f.source.roundPhase = "overtime"; },
    f => { f.packet.tickClock = "server"; },
    f => { f.packet.tickRate = 128; },
    f => { f.h.tickClock = "server"; },
    f => { f.source.clockCheck = "unknown"; },
    f => { f.source.roundNumber++; },
    f => { f.source.mapName = "de_cache"; },
    f => { f.packet.nativeRoundId = "unrelated"; },
    f => { f.round.source = {...f.source}; },
    f => { f.round.roster = [...f.roster]; },
    f => { f.round.moments = [...f.moments]; },
    f => { f.round.flashFollowupEvidence = structuredClone(f.packet); },
    f => { f.moments[0].tick++; },
    f => { f.moments.pop(); },
    f => { f.moments.push({...f.moments[0], id:"other"}); },
    f => { f.pair.hitMomentId = "tick-559"; },
    f => { f.report.mode = "pistols"; },
    f => { f.report.real = false; },
    f => { f.live.teamKey = f.report.focusTeam = "Gold"; },
    f => { f.live.sideFilter = "T"; },
    f => { f.packet.evidence = [null]; },
    f => { f.packet.evidence = Array(161).fill(f.pair); },
  ]);
});

test("require directly linked opponents, gun damage, unique roster, correct role and health", () => {
  reject([
    f => { f.d.entityId = 0; },
    f => { f.d.entityId = f.b.entityId = 65536; },
    f => { f.d.sourceOrdinal = 4000; },
    f => { f.d.tick++; },
    f => { f.d.throwerId = "1"; },
    f => { f.b.throwerSide = "T"; },
    f => { f.b.victimId = "8"; },
    f => { f.h.victimId = "6"; },
    f => { f.h.victimSide = "CT"; },
    f => { f.h.attackerSide = "T"; },
    f => { f.h.attackerId = "2"; },
    f => { f.h.attackerId = "11"; },
    f => { f.h.source = "player_death"; },
    f => { f.h.sourceEventKey = 0; },
    f => { f.h.weaponClass = "utility"; },
    f => { f.h.weapon = "hegrenade"; },
    f => { f.h.weapon = "knife"; },
    f => { f.h.damageHealth = 0; },
    f => { f.h.damageHealth = "22"; },
    f => { f.h.healthRemaining = 0; },
    f => { f.h.healthRemaining = 79; },
    f => { f.roster[3] = null; },
    f => { f.roster[4].side = "T"; },
    f => { f.roster[5].id = "5"; },
    f => { f.roster[0].id = "18446744073709551616"; },
    f => { f.pair.relationship = "thrower"; },
    f => { f.pair.elapsedTicks--; },
    f => { f.pair.id += "-other"; },
  ]);
});

test("invalidate both controls on a stale report, filter, player, packet or changed receipt", () => {
  for (const mutate of [
    f => { f.live = example().live; },
    f => { f.live.generation++; },
    f => { f.live.side = "T"; },
    f => { f.live.sideFilter = ""; },
    f => { f.live.focusPlayerId = "3"; },
    f => { f.live.teamKey = f.report.focusTeam = ""; },
    f => { f.live.mapKey = "de_mirage"; },
    f => { f.report.batch.captures[0] = {...f.report.batch.captures[0]}; },
    f => { f.moments[1] = {...f.moments[1]}; },
    f => { f.h.attackerId = "4"; },
    f => { f.b.victimId = f.h.victimId = "8"; },
    f => { f.h.damageHealth = 19; },
    f => { f.b.reportedSeconds = 1.5; },
    f => { f.packet.evidence[0] = structuredClone(f.pair); },
  ]) {
    const f = example(), [record] = followups(f.live);
    mutate(f);
    for (const which of ["flash","hit"]) assert.equal(resolveFollowup(record, f.live, which), null, String(mutate));
  }
});
