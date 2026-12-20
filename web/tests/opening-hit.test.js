"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {openingHit, resolveHit} = require("../paired-evidence");

function fixture(gap = 79, rate = 64) {
  const hash = "c".repeat(64), mapKey = "de_dust2", nativeRoundId = hash + ":r8";
  const roster = Array.from({length:10}, (_, i) => ({id:String(i + 1), side:i < 5 ? "CT" : "T"}));
  const source = {demoSha256:hash, freezeEndTick:5000, roundEndTick:9000, scoreEndTick:9000,
    tickRate:rate, clockCheck:"same_rate", tickClock:"demo", mapName:mapKey,
    roundNumber:8, regulationHalf:1, reportMode:"regulation", roundPhase:"regulation_buy"};
  function event(stream, ordinal, tick, attacker, victim, weapon) {
    const receipt = {id:stream + ":" + ordinal, source:stream, sourceOrdinal:ordinal, sourceEventKey:null,
      tick, tickClock:"demo", attackerId:String(attacker), attackerSide:roster[attacker - 1].side,
      victimId:String(victim), victimSide:roster[victim - 1].side, weapon, weaponClass:"firearm",
      attackerAliveAtSample:true};
    return {tick, momentId:"tick-" + tick, receipt};
  }
  const initial = event("player_death", 14, 7200, 2, 7, "mp9");
  const response = event("player_hurt", 49, 7200 + gap, 8, 2, "ak47");
  response.receipt.damageHealth = 27;
  response.receipt.healthRemaining = 73;
  const packet = {rule:"bobby.entry.opening_kill.teammate_firearm_hit.5s.v1",
    demoSha256:hash, nativeRoundId, roundNumber:8, mapKey, tickClock:"demo", tickRate:rate,
    freezeEndTick:5000, scoreEndTick:9000, elapsedTicks:gap, initial, response};
  const first = {...initial.receipt, kind:"kill", moment:initial.momentId, weaponStatus:"reported",
    weaponEvidence:[{source:"player_death",weapon:"mp9"}, {source:"weapon_fire",weapon:"mp9"}]};
  const contacts = {coverage:{kill:"observed"}, firstKill:[first]};
  const moments = [initial, response].map(e => ({id:e.momentId, tick:e.tick, players:[]}));
  const native = {id:"recording-1-r8", nativeRoundId, sourceOrdinal:1, round:8, mapKey, evidenceKind:"recorded",
    teamOptions:[{team:"Blue", side:"CT"}, {team:"Gold", side:"T"}], source, roster, contacts, moments,
    entryFollowup:packet};
  const file = {mode:"regulation", real:true, mapKey, demoSha256:hash, recording:{mapKey, sha256:hash},
    rounds:[native]};
  const round = {...native, regulationSide:"T"};
  const report = {real:true, focusMap:mapKey, focusTeam:"Gold", mode:"regulation",
    batch:{captures:[{mapKey, report:file}]}, rounds:[round]};
  const live = {round, report, generation:1, side:"T", sideFilter:"T", mapKey, teamKey:"Gold", focusPlayerId:null};
  return {live, report, round, native, file, moments, roster, source, packet, contacts, first,
    initial, response, kill:initial.receipt, hit:response.receipt};
}

test("two exact pins, a clock-derived gap and HP receipt within five seconds", () => {
  for (const [gap, rate] of [[79,64],[1,128],[320,64],[640,128]]) {
    const f = fixture(gap, rate), pair = openingHit(f.live);
    assert.deepEqual([pair.elapsed, pair.damage, pair.remaining], [gap, 27, 73]);
    assert.equal(resolveHit(pair, f.live, "initial"), f.moments[0]);
    assert.equal(resolveHit(pair, f.live, "response"), f.moments[1]);
    assert.equal(resolveHit(pair, f.live, "other"), null);
  }
  for (const [gap, rate] of [[-5,64],[0,64],[321,64],[641,128]]) {
    assert.equal(openingHit(fixture(gap, rate).live), null);
  }
});

function rejected(mutations) {
  for (const mutate of mutations) {
    const f = fixture();
    mutate(f);
    assert.equal(openingHit(f.live), null, String(mutate));
  }
}

test("the recorded opener must match exactly one verified first opposing kill", () => {
  rejected([
    f => { f.contacts.coverage.kill = "unknown"; },
    f => { f.contacts.coverageReason = {kill:"unreadable"}; },
    f => { f.contacts.firstKill.push({...f.first}); },
    f => { f.contacts.firstKill = []; },
    f => { f.first.kind = "damage"; },
    f => { f.first.sourceEventKey = "changed"; },
    f => { f.first.id = "other"; },
    f => { f.first.attackerId = "3"; },
    f => { f.first.tick++; },
    f => { f.first.weaponStatus = "conflicting"; },
    f => { f.first.weaponEvidence.pop(); },
    f => { f.first.weaponEvidence[1].weapon = "aug"; },
    f => { f.first.weapon = "other"; },
    f => { f.first.moment = f.response.momentId; },
    f => { f.round.contacts = {...f.contacts}; },
  ]);
});

test("no same-actor, wrong opponent, team swap, dead attacker, utility, lethal or impossible HP", () => {
  rejected([
    f => { f.hit.attackerId = f.kill.victimId; },
    f => { f.hit.attackerId = "1"; f.hit.attackerSide = "CT"; },
    f => { f.hit.victimId = "3"; },
    f => { f.hit.victimSide = "T"; },
    f => { f.roster[2].id = "7"; },
    f => { f.roster[4].side = "T"; },
    f => { f.roster.pop(); },
    f => { f.kill.attackerAliveAtSample = false; },
    f => { f.hit.attackerAliveAtSample = undefined; },
    f => { f.hit.weapon = "knife"; },
    f => { f.hit.weapon = "inferno"; },
    f => { f.hit.weaponClass = "utility"; },
    f => { f.hit.damageHealth = 0; },
    f => { f.hit.damageHealth = "27"; },
    f => { f.hit.damageHealth = true; },
    f => { f.hit.healthRemaining = 0; },
    f => { f.hit.healthRemaining = 74; },
    f => { f.hit.healthRemaining = undefined; },
  ]);
});

test("do not duplicate an opening trade or accept an unbound hit clock, ordinal or endpoint", () => {
  rejected([
    f => { f.round.tradeEvidence = f.native.tradeEvidence = {evidence:[{initial:f.initial}]}; },
    f => { f.round.tradeEvidence = f.native.tradeEvidence = {evidence:[null]}; },
    f => { f.packet.rule += "-unverified"; },
    f => { f.packet.elapsedTicks++; },
    f => { f.packet.scoreEndTick++; },
    f => { f.source.roundEndTick = f.source.scoreEndTick = f.packet.scoreEndTick = f.hit.tick; },
    f => { f.packet.tickRate = 128; },
    f => { f.packet.roundNumber++; },
    f => { f.packet.mapKey = "de_mirage"; },
    f => { f.packet.nativeRoundId = "other"; },
    f => { f.packet.demoSha256 = "0".repeat(64); },
    f => { f.packet.tickClock = "server"; },
    f => { f.hit.tickClock = "server"; },
    f => { f.hit.tick++; },
    f => { f.hit.source = "player_death"; },
    f => { f.hit.sourceOrdinal = 50000; f.hit.id = "player_hurt:50000"; },
    f => { f.hit.sourceEventKey = {}; },
    f => { f.hit.id = "player_hurt:50"; },
    f => { f.response.momentId = "other"; },
    f => { f.moments.push({...f.moments[0]}); },
    f => { f.moments.pop(); },
    f => { f.round.entryFollowup = {...f.packet}; },
  ]);
});

test("both buttons expire on scope, capture, side, actor, source or receipt change", () => {
  for (const mutate of [
    f => { f.live = fixture().live; },
    f => { f.live.side = f.live.sideFilter = "CT"; f.live.teamKey = f.report.focusTeam = "Blue"; },
    f => { f.live.generation++; },
    f => { f.live.focusPlayerId = "8"; },
    f => { f.live.teamKey = f.report.focusTeam = ""; },
    f => { f.moments[0] = {...f.moments[0]}; },
    f => { f.moments[1] = {...f.moments[1]}; },
    f => { f.hit.attackerId = "9"; },
    f => { f.hit.damageHealth = 25; },
    f => { f.hit.healthRemaining = 70; },
    f => { f.hit.weapon = "aug"; },
    f => { f.file.recording = {...f.file.recording}; },
  ]) {
    const f = fixture(), pair = openingHit(f.live);
    assert.ok(pair);
    mutate(f);
    for (const which of ["initial", "response"]) assert.equal(resolveHit(pair, f.live, which), null, String(mutate));
  }
});
