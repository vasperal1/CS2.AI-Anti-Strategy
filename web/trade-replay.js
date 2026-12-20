/* PRIVATE shadow prototype. No UI wiring, counts, negative labels, or KAST. */
(function(root, make) {
  if (typeof module === "object" && module.exports) module.exports = make();
  else root.BobbyPrivateTradeReplay = make();
})(globalThis, function() {
  "use strict";
  const RULE = "bobby.trade.same_round.strictly_later.5s.v1";
  const side = value => value === "CT" || value === "T";
  const tick = value => Number.isSafeInteger(value) && value >= 0;
  const sha = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  const actor = value => typeof value === "string" && /^[A-Za-z0-9_-]{1,96}$/.test(value) &&
    value !== "None" && value !== "0";
  const obj = value => value !== null && typeof value === "object" && !Array.isArray(value);

  function auditRound(round, recording, expectedSide) {
    if (!obj(round) || !obj(recording) || !side(expectedSide) || round.evidenceKind !== "recorded" ||
        (round.regulationSide !== undefined && round.regulationSide !== expectedSide)) return null;
    const s = round.source, p = round.tradeEvidence, number = round.round;
    if (!obj(s) || !obj(p) || !Array.isArray(round.roster) || round.roster.length > 10 ||
        !Array.isArray(round.moments) || !Array.isArray(p.evidence) || p.evidence.length < 1 ||
        p.evidence.length > 10 || p.scope !== "observed_pairs_only" || p.rule !== RULE ||
        typeof p.linksLimited !== "boolean" || !sha(recording.sha256) || !Number.isSafeInteger(number) ||
        number < 1 || number > 24 || s.reportMode !== "regulation" || s.roundNumber !== number ||
        p.roundNumber !== number || round.nativeRoundId !== recording.sha256 + ":r" + number ||
        p.nativeRoundId !== round.nativeRoundId || typeof round.mapKey !== "string" ||
        recording.mapKey !== round.mapKey || p.mapKey !== round.mapKey || s.mapName !== round.mapKey ||
        (s.regulationHalf !== (number <= 12 ? 1 : 2)) ||
        (s.roundPhase !== ([1, 13].includes(number) ? "regulation_pistol" : "regulation_buy")) ||
        s.demoSha256 !== recording.sha256 || p.demoSha256 !== recording.sha256 ||
        s.tickClock !== "demo" || p.tickClock !== "demo" || !tick(s.freezeEndTick) ||
        !tick(s.scoreEndTick) || s.roundEndTick !== s.scoreEndTick || s.freezeEndTick >= s.scoreEndTick ||
        p.freezeEndTick !== s.freezeEndTick || p.scoreEndTick !== s.scoreEndTick ||
        s.tickRate !== p.tickRate || !Number.isSafeInteger(p.tickRate) || p.tickRate < 1 || p.tickRate > 256) {
      return null;
    }
    const roster = new Map();
    for (const person of round.roster) {
      if (!obj(person) || !actor(person.id) || !side(person.side) || roster.has(person.id)) return null;
      roster.set(person.id, person);
    }
    return {p, roster};
  }
  function eventPin(round, endpoint, packet, roster) {
    if (!obj(endpoint) || !obj(endpoint.receipt)) return null;
    const e = endpoint.receipt;
    if (!tick(e.tick) || e.tick < packet.freezeEndTick || e.tick > packet.scoreEndTick ||
        e.tick !== endpoint.tick || endpoint.momentId !== "tick-" + e.tick ||
        e.tickClock !== "demo" || e.source !== "player_death" || !tick(e.sourceOrdinal) ||
        e.sourceOrdinal >= 10000 || e.id !== "player_death:" + e.sourceOrdinal ||
        !side(e.attackerSide) || !side(e.victimSide) || e.attackerSide === e.victimSide ||
        e.attackerId === e.victimId || roster.get(e.attackerId)?.side !== e.attackerSide ||
        roster.get(e.victimId)?.side !== e.victimSide) return null;
    const hits = round.moments.filter(m => obj(m) && (m.id === endpoint.momentId || m.tick === e.tick));
    if (hits.length !== 1 || hits[0].id !== endpoint.momentId || hits[0].tick !== e.tick) return null;
    return {receipt: e, pin: hits[0]};
  }

  function collect(round, recording, expectedSide) {
    const audit = auditRound(round, recording, expectedSide);
    if (!audit) return [];
    const {p, roster} = audit;
    const ids = new Set(), initialDeaths = new Set();
    const result = [];
    for (const item of p.evidence) {
      if (!obj(item) || ids.has(item.id)) return [];
      const initial = eventPin(round, item.initial, p, roster);
      const response = eventPin(round, item.response, p, roster);
      if (!initial || !response) return [];
      const {receipt: a} = initial, {receipt: b} = response;
      if (item.id !== a.id + "->" + b.id || initialDeaths.has(a.id) || b.tick <= a.tick ||
          b.tick - a.tick !== item.elapsedTicks || item.elapsedTicks > 5 * p.tickRate ||
          b.attackerAliveAtEvent !== true || b.victimId !== a.attackerId ||
          b.attackerId === a.victimId || b.attackerSide !== a.victimSide) return [];
      initialDeaths.add(a.id);
      ids.add(item.id);
      if (a.victimSide === expectedSide) {
        result.push({id: item.id, label: "Trade observed", clock: "demo",
          elapsedTicks: item.elapsedTicks, tickRate: p.tickRate,
          initialPin: initial.pin, responsePin: response.pin});
      }
    }
    return result;
  }
  function resolve(round, recording, expectedSide, pairId, which) {
    const pair = collect(round, recording, expectedSide).find(row => row.id === pairId);
    return which === "initial" ? pair?.initialPin ?? null :
      which === "response" ? pair?.responsePin ?? null : null;
  }
  return Object.freeze({collect, resolve});
});
