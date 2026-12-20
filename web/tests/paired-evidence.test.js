"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const {opening, resolveOpening} = require("../paired-evidence");

function fixture(rate = 64) {
  const hash = "a".repeat(64), mapKey = "de_mirage";
  const roster = Array.from({length:10}, (_, i) => ({
    id:"actor-" + i, side:i < 5 ? "CT" : "T", label:"private name",
  }));
  const moments = [5, 10].map(seconds => {
    const tick = 1000 + seconds * rate;
    return {id:"tick-" + tick, tick, players:roster.map((actor, i) => {
      const moved = seconds === 10 && i < 2;
      return {...actor, isAlive:true, nativeCallout:moved ? "BombsiteA" : "Jungle",
        callout:moved ? "A Site" : "Jungle", world:{x:moved ? 450 : 0, y:10, z:50}};
    })};
  });
  const [a, b] = moments;
  const sample = {
    offsetSeconds:10, targetTick:b.tick, sampleTick:b.tick, moment:b.id, tickClock:"demo",
    known:true, status:"observed", counts:{roster:5, alive:5, dead:0, labeled:5, unknown:0},
    labels:[{nativeCallout:"BombsiteA", callout:"A Site", count:2},
            {nativeCallout:"Jungle", callout:"Jungle", count:3}],
  };
  const view = {side:"CT", team:"Blue", known:true, setup:"5 Jungle", setupSnapshots:[sample]};
  const source = {demoSha256:hash, freezeEndTick:1000, roundEndTick:2400, scoreEndTick:2400,
    snapshotTick:a.tick, tickRate:rate, clockCheck:"same_rate", tickClock:"demo", mapName:mapKey,
    roundNumber:1, regulationHalf:1, reportMode:"regulation", roundPhase:"regulation_pistol"};
  const native = {id:"recording-1-r1", nativeRoundId:hash + ":r1", sourceOrdinal:1, round:1,
    mapKey, evidenceKind:"recorded", moments, roster, openingMoment:a.id, teamOptions:[view], source};
  const file = {mode:"regulation", real:true, mapKey, demoSha256:hash, recording:{mapKey, sha256:hash},
    rounds:[native]};
  const round = {...native, regulationSide:"CT"};
  const report = {real:true, focusMap:mapKey, focusTeam:"Blue", mode:"regulation",
    batch:{captures:[{mapKey, report:file}]}, rounds:[round]};
  const live = {round, report, generation:1, side:"CT", sideFilter:"", mapKey, teamKey:"Blue", focusPlayerId:null};
  return {live, report, round, native, file, moments, a, b, roster, sample, view, source};
}

test("only the same two players qualify; exact demo pins and no identities in display data", () => {
  for (const rate of [64, 128]) {
    const f = fixture(rate);
    f.b.players.reverse();
    const pair = opening(f.live);
    assert.deepEqual(pair.groups, [{count:2, from:"Jungle", to:"A Site"}]);
    assert.equal(resolveOpening(pair, f.live, 5), f.a);
    assert.equal(resolveOpening(pair, f.live, 10), f.b);
    assert.equal(resolveOpening(pair, f.live, 7), null);
  }
});

test("initial All teams scope has no explicit focusTeam; named team must match unambiguously", () => {
  const f = fixture();
  delete f.report.focusTeam;
  f.live.teamKey = "";
  assert.ok(opening(f.live));
  f.report.focusTeam = f.live.teamKey = "Red";
  assert.equal(opening(f.live), null);
  f.report.focusTeam = f.live.teamKey = "Blue";
  f.native.teamOptions.push({side:"T", team:"Blue"});
  assert.equal(opening(f.live), null);
});

test("two distinct pairs compare without inventing a three-player group", () => {
  const f = fixture();
  for (const p of f.b.players.slice(2, 4)) {
    p.nativeCallout = "BombsiteB"; p.callout = "B Site"; p.world.y += 105;
  }
  f.sample.labels[1].count = 1;
  f.sample.labels.push({nativeCallout:"BombsiteB", callout:"B Site", count:2});
  assert.deepEqual(opening(f.live).groups, [
    {count:2, from:"Jungle", to:"A Site"}, {count:2, from:"Jungle", to:"B Site"},
  ]);
});

test("withhold singletons, boundary jitter, same labels and spawn departures", () => {
  const f = fixture();
  f.b.players[0].world.x = 95.99;
  assert.equal(opening(f.live), null);
  f.b.players[0].world.x = 96;
  assert.ok(opening(f.live));
  for (const p of f.a.players.slice(0, 5)) {
    p.nativeCallout = "CTSpawn"; p.callout = "CT Spawn";
  }
  f.view.setup = "5 CT Spawn";
  assert.equal(opening(f.live), null);
  const g = fixture();
  g.b.players.slice(0, 2).forEach(p => { p.nativeCallout = "Jungle"; p.callout = "Jungle"; });
  g.sample.labels.shift(); g.sample.labels[0].count = 5;
  assert.equal(opening(g.live), null);
});

test("missing, duplicate, changed-side, dead or illegible actors are not roster evidence", () => {
  for (const mutate of [
    f => f.a.players.shift(),
    f => { f.b.players[0].id = "replacement"; },
    f => { f.a.players[0].isAlive = false; },
    f => { f.b.players[0].isAlive = null; },
    f => { f.b.players[0].world.z = NaN; },
    f => { f.b.players[0].world.y = undefined; },
    f => { f.b.players[0].side = "T"; },
    f => { f.b.players[5] = f.b.players[0]; },
    f => { f.roster[0].id = f.roster[1].id; },
    f => { f.roster[1] = null; },
    f => { f.a.players[0].nativeCallout = " "; },
    f => { f.a.players[0].callout = "Unknown"; },
    f => { f.a.players[0].nativeCallout = "<svg>"; },
  ]) {
    const f = fixture();
    mutate(f);
    assert.equal(opening(f.live), null, String(mutate));
  }
});

test("both sample readouts, phase, clock, census and score bounds must agree", () => {
  for (const mutate of [
    f => { f.sample.labels = [null]; },
    f => { f.sample.labels[0].count++; },
    f => { f.view.setup = "3 Jungle"; },
    f => { f.view.known = false; },
    f => { f.sample.counts.dead++; },
    f => { f.sample.counts.alive--; },
    f => { f.sample.counts.unknown++; },
    f => { f.sample.tickClock = "server"; },
    f => { f.sample.sampleTick--; },
    f => { f.sample.targetTick--; },
    f => { f.sample.status = "unknown"; },
    f => { f.sample.moment = f.a.id; },
    f => f.view.setupSnapshots.push(f.sample),
    f => { f.source.snapshotTick++; },
    f => { f.source.tickRate = 63; },
    f => { f.source.tickClock = "server"; },
    f => { f.source.clockCheck = "unknown"; },
    f => { f.source.regulationHalf = 2; },
    f => { f.source.roundPhase = "overtime"; },
    f => { f.source.roundEndTick = f.source.scoreEndTick = f.b.tick; },
    f => { f.report.mode = "pistols"; },
    f => { f.report.real = false; },
    f => { f.round.openingMoment = f.b.id; },
    f => { f.moments.push({...f.b, id:"duplicate-tick"}); },
    f => { f.moments.push({...f.a, tick:f.a.tick + 1}); },
  ]) {
    const f = fixture();
    mutate(f);
    assert.equal(opening(f.live), null, String(mutate));
  }
});

test("a copied display or native record cannot replace the actual source", () => {
  for (const mutate of [
    f => { f.file.recording.sha256 = "b".repeat(64); },
    f => { f.native.nativeRoundId = "other"; },
    f => { f.round.source = {...f.source}; },
    f => { f.round.moments = [...f.moments]; },
    f => { f.round.roster = [...f.roster]; },
    f => { f.round.teamOptions = [...f.native.teamOptions]; },
    f => { f.round.sourceOrdinal = 3; },
    f => f.report.rounds.push({...f.round}),
    f => f.report.batch.captures.push({...f.report.batch.captures[0]}),
    f => f.file.rounds.push({...f.native}),
  ]) {
    const f = fixture();
    mutate(f);
    assert.equal(opening(f.live), null, String(mutate));
  }
});

test("stale actions fail even when another capture or sample reuses the exact tick numbers", () => {
  for (const mutate of [
    f => { f.live = fixture().live; },
    f => { f.live.generation++; },
    f => { f.live.side = "T"; },
    f => { f.live.sideFilter = "CT"; },
    f => { f.live.mapKey = "de_dust2"; },
    f => { f.live.teamKey = ""; },
    f => { f.live.focusPlayerId = "actor-1"; },
    f => { f.file.recording = {...f.file.recording}; },
    f => { f.moments[1] = {...f.b}; },
    f => { f.a.players[0].world.x = 449; },
    f => {
      f.b.players.slice(0,2).forEach(p => { p.callout = "Other"; });
      f.sample.labels[0].callout = "Other";
    },
  ]) {
    const f = fixture(), pair = opening(f.live);
    assert.ok(pair);
    mutate(f);
    assert.equal(resolveOpening(pair, f.live, 5), null, String(mutate));
    assert.equal(resolveOpening(pair, f.live, 10), null, String(mutate));
  }
});
