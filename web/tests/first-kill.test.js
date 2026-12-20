/* Synthetic source regression checks. Run node --test web/tests/first-kill.test.js. */
"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const {classifyFirstKill} = require("../first-kill.js");

function kill(i, attacker, victim, when = 150) {
  const faction = actor => actor.startsWith("ct") ? "CT" : "T";
  return {
    id: "player_death:" + i, source: "player_death", sourceOrdinal: i,
    sourceEventKey: null, kind: "kill", tick: when, tickClock: "demo",
    moment: "tick-" + when, attackerId: attacker, victimId: victim,
    attackerSide: faction(attacker), victimSide: faction(victim)
  };
}

function round(firstKill = [kill(0, "t1", "ct1")], selected = "CT") {
  return {
    regulationSide: selected,
    source: {tickClock: "demo", freezeEndTick: 100, roundEndTick: 300, scoreEndTick: 300},
    winnerSide: "CT",
    roster: ["ct1", "ct2", "t1", "t2"].map(id => ({id, side: id.startsWith("ct") ? "CT" : "T"})),
    contacts: {
      coverage: {damage: "observed", kill: "observed", finalKill: "observed"},
      coverageReason: {kill: null},
      firstDamage: [{kind: "damage", tick: 120, attackerId: "ct1", attackerSide: "CT", weapon: "hegrenade"}],
      firstKill, finalKills: [kill(88, "ct2", "t2", 300)],
    },
    moments: [{id: "tick-150", tick: 150, players: [{id: "t1", side: "T", x: 33.1, y: 45.9}]}],
  };
}

test("CT deals damage first and wins the round, but concedes the first kill", () => {
  assert.deepEqual(classifyFirstKill(round(), "CT"), {
    kind: "against", reason: "first_kill_against_historical_side",
    tick: 150, eventCount: 1, momentId: "tick-150"
  });
});

test("at the side swap, classify by the selected team's historical T side", () => {
  const afterSwap = round([kill(0, "t1", "ct1")], "T");
  assert.equal(classifyFirstKill(afterSwap, "T").kind, "for");
  assert.equal(classifyFirstKill(afterSwap, "CT").reason, "historical_side_unverified");
  assert.equal(classifyFirstKill(afterSwap, "").reason, "historical_side_unverified");
});

test("same-tick same-side multi-kill has a direction but nothing assigns player order", () => {
  const r = round([kill(1, "ct2", "t2"), kill(0, "ct1", "t1")]);
  const proof = classifyFirstKill(r, "CT");
  assert.equal(proof.kind, "for");
  assert.equal(proof.eventCount, 2);
  assert.equal(proof.tick, 150);
  r.contacts.firstKill.reverse();
  assert.deepEqual(classifyFirstKill(r,"CT"), proof);
  assert.equal(classifyFirstKill(round([kill(1, "t2", "ct2"), kill(0, "t1", "ct1")]), "CT").kind, "against");
});

test("opposing same-tick kills are unknown in direction but retain the verified tick", () => {
  const r = round([kill(0, "t1", "ct1"), kill(1, "ct1", "t1")]);
  assert.deepEqual(classifyFirstKill(r, "CT"), {
    kind: "unknown", reason: "opposing_kills_same_tick", tick: 150, eventCount: 2, momentId: "tick-150"
  });
});

test("an observed-empty checked kill window differs from missing or incomplete coverage", () => {
  const r = round([]);
  r.contacts.coverage.kill = "none_observed";
  assert.deepEqual(classifyFirstKill(r, "CT"), {
    kind: "not_observed", reason: "no_opposing_kill_recorded", tick: null, eventCount: 0, momentId: null,
  });
  r.contacts.coverage.kill = "unknown";
  assert.equal(classifyFirstKill(r, "CT").eventCount, null);
  r.contacts.coverage.kill = "observed";
  assert.equal(classifyFirstKill(r, "CT").kind, "unknown");
  r.contacts.coverage.kill = "none_observed";
  r.contacts.firstKill = [kill(0, "t1", "ct1")];
  assert.equal(classifyFirstKill(r, "CT").kind, "unknown");
});

test("an exact kill on the score tick is valid; out-of-bounds and conflicting clocks are not", () => {
  for (const edge of [100, 300]) {
    const r = round([kill(0, "t1", "ct1", edge)]);
    assert.equal(classifyFirstKill(r, "CT").tick, edge);
  }
  for (const edge of [99, 301, -1, 150.5]) {
    const r = round([kill(0, "t1", "ct1", edge)]);
    assert.equal(classifyFirstKill(r, "CT").kind, "unknown");
    assert.equal(classifyFirstKill(r, "CT").tick, null);
  }
  const r = round();
  r.source.scoreEndTick = 301;
  assert.equal(classifyFirstKill(r, "CT").reason, "round_bounds_unverified");
  r.source.scoreEndTick = 300;
  r.contacts.firstKill[0].tickClock = "server";
  assert.equal(classifyFirstKill(r, "CT").kind, "unknown");
});

test("do not classify only the credible subset of a sourceless, duplicated, or mixed-tick group", () => {
  const invalidGroups = [
    [kill(0, "t1", "ct1"), kill(1, "t2", "ct2", 151)],
    [kill(0, "t1", "ct1"), {...kill(1, "t2", "ct2"), source: "player_hurt"}],
    [kill(0, "t1", "ct1"), {...kill(1, "t2", "ct2"), attackerSide: "CT"}],
    [kill(0, "t1", "ct1"), kill(1, "t3", "ct2")],
    [kill(0, "t1", "ct1"), kill(1, "t1", "t2")],
    [kill(0, "t1", "ct1"), kill(1, "t2", "ct1")],
    [kill(0, "t1", "ct1"), kill(0, "t2", "ct2")],
    [kill(0, "t1", "ct1"), {...kill(1, "t2", "ct2"), sourceOrdinal: 0}],
    [{...kill(0, "t1", "ct1"), sourceEventKey: "native-7"},
     {...kill(1, "t2", "ct2"), sourceEventKey: "native-7"}],
    [kill(0, "t1", "ct1"), {...kill(1, "t2", "ct2"), moment: "tick-151"}],
    [kill(0, "t1", "ct1"), null],
  ];
  for (const group of invalidGroups) {
    const result = classifyFirstKill(round(group), "CT");
    assert.equal(result.kind, "unknown");
    assert.equal(result.tick, null);
    assert.equal(result.eventCount, null);
  }
});

test("result contains no player identifiers; exact marker only when native sample is available", () => {
  const r = round();
  r.moments[0].players = [{id: "t2", side: "T", x: 44, y: 42}];
  let result = classifyFirstKill(r, "CT");
  assert.equal(result.kind, "against");
  assert.equal(result.momentId, null);
  assert.equal(result.tick, 150);
  r.contacts.firstKill[0].victimPosition = {
    id: "ct1", side: "CT", x: 46, y: 50, positionSource: "parse_ticks_exact", positionSampleTick: 150
  };
  result = classifyFirstKill(r, "CT");
  assert.equal(result.momentId, "tick-150");
  assert.doesNotMatch(JSON.stringify(result), /ct1|t1/);
  r.moments.push({id: "shadow-pin", tick: 150, players: []});
  assert.equal(classifyFirstKill(r, "CT").momentId, null);
});

test("an unverified roster or coverage reason fails closed", () => {
  const r = round();
  r.roster.push({id: "ct1", side: "T"});
  assert.equal(classifyFirstKill(r, "CT").reason, "historical_roster_unverified");
  r.roster.pop();
  r.contacts.coverageReason.kill = "Unverified event could change the opening";
  assert.equal(classifyFirstKill(r, "CT").kind, "unknown");
});

test("exact native evidence can seek without projection, but a bare or stale label cannot", () => {
  const r = round();
  r.moments[0].players[0] = {
    id: "t1", side: "T", x: null, y: null, projectionStatus: "patch_not_verified",
    world: {x: 1800, y: -705, z: 16},
  };
  assert.equal(classifyFirstKill(r, "CT").momentId, "tick-150");
  delete r.moments[0].players[0].world;
  r.moments[0].players[0].nativeCallout = "B Doors";
  assert.equal(classifyFirstKill(r, "CT").momentId, null);
  r.contacts.firstKill[0].attackerPosition = {
    id: "t1", side: "T", positionSource: "parse_ticks_exact",
    positionSampleTick: 149, nativeCallout: "B Doors",
  };
  assert.equal(classifyFirstKill(r, "CT").momentId, null);
  r.contacts.firstKill[0].attackerPosition.positionSampleTick = 150;
  assert.equal(classifyFirstKill(r, "CT").momentId, "tick-150");
});
