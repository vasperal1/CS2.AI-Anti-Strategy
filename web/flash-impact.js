/* Attested opening flash effects and separate full-round timing receipts. */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  } else {
    root.BobbyFlashImpact = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function () {
  "use strict";
  const SIDES = Object.freeze(["enemy", "teammate", "self"]);
  const SIZE = 10;
  const LIMIT = Object.freeze({enemy:5, teammate:4, self:1});
  const CHECKED = "native_effects_not_guaranteed_complete";
  function safeTick(value) {
    return Number.isSafeInteger(value) && value >= 0;
  }
  function insideWindow(t, source) {
    return safeTick(t) && source?.tickClock === "demo" && safeTick(source.freezeEndTick) &&
      safeTick(source.openingEndTick) && safeTick(source.roundEndTick) &&
      source.freezeEndTick <= t && t <= Math.min(source.openingEndTick, source.roundEndTick);
  }
  function exactMoment(impact, round) {
    const t = impact.detonationTick;
    if (impact.moment !== "tick-" + t) return null;
    const matched = Array.isArray(round.moments) && round.moments.filter(p => p?.id === impact.moment || p?.tick === t);
    return matched && matched.length === 1 && matched[0].id === impact.moment &&
      matched[0].tick === t ? matched[0] : null;
  }
  function displayImpact(impact, round, utility) {
    if (!impact || !round || impact.coverage !== CHECKED ||
        !insideWindow(impact.detonationTick, round.source) ||
        !/^flash-effect-[1-9][0-9]{0,2}$/.test(impact.effectRef || "") ||
        utility?.item !== "Flashbang" || !Array.isArray(utility.evidence?.effect) ||
        !utility.evidence.effect.some(event => event?.source === "flashbang_detonate" &&
          event.tick === impact.detonationTick)) return null;
    const moment = exactMoment(impact, round);
    if (!moment && impact.moment !== null) return null;
    const unknown = () => ({momentId: null, tick: impact.detonationTick,
                            label: "Flash impact not established", known: false});
    const counts = impact.confirmedCounts, durations = impact.reportedDurationsSeconds;
    if (!moment || impact.status !== "observed" || impact.reason !== null || !counts || !durations) return unknown();
    let total = 0;
    const components = [];
    for (const side of SIDES) {
      const count = counts[side], seconds = durations[side];
      if (!Number.isInteger(count) || count < 0 || count > LIMIT[side] ||
          !Array.isArray(seconds) || seconds.length !== count ||
          seconds.some(x => typeof x !== "number" || !Number.isFinite(x) || x <= 0 || x > 30)) return unknown();
      total += count;
      if (count > 0) components.push(side === "self" ? "self" :
        count + (side === "enemy" ? (count === 1 ? " opponent" : " opponents") : (count === 1 ? " teammate" : " teammates")));
    }
    if (!total || total > SIZE) return unknown();
    const times = durations.enemy;
    const bound = n => n < .005 ? "<0.01" : (Math.round(n * 100) / 100).toString();
    const low = times.length ? bound(Math.min(...times)) : null;
    const high = times.length ? bound(Math.max(...times)) : null;
    const duration = low && high ? "Opponents: " + (low === high ? low : low + "–" + high) + " s recorded." : "";
    return {momentId: moment.id, tick: moment.tick, label: "Recorded blind: " + components.join(", "),
            duration, known: true};
  }

  // Full-round, positive-only timing evidence. Not an opening utility count.
  const FLASH_RULE = "bobby.flash.enemy_window.same_victim.firearm_hp.v1";
  const guns = new Set((
    "glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver " +
    "mac10 mp9 mp7 mp5sd ump45 p90 bizon nova xm1014 mag7 sawedoff m249 negev " +
    "ak47 m4a1 m4a1_silencer famas galilar aug sg556 awp ssg08 scar20 g3sg1"
  ).split(" "));
  const proof = new WeakMap();
  const validSide = side => side === "CT" || side === "T";
  const validActor = id => typeof id === "string" && /^[1-9][0-9]{0,19}$/.test(id) &&
    (id.length < 20 || id <= "18446744073709551615");

  function unique(items, condition) {
    const matching = Array.isArray(items) && items.filter(condition);
    return matching?.length === 1 ? matching[0] : null;
  }

  function flashScope(live) {
    if (!live || live.focusPlayerId) return null;
    const {report, round, generation, side, sideFilter, teamKey, mapKey} = live;
    const packet = round?.flashFollowupEvidence;
    if (!packet || packet.rule !== FLASH_RULE || !Array.isArray(packet.evidence) ||
        !packet.evidence.length || packet.evidence.length > 160 || !Number.isSafeInteger(generation) ||
        report?.real !== true || report.mode !== "regulation" || !validSide(side) ||
        (sideFilter !== "" && sideFilter !== side) || typeof teamKey !== "string" ||
        teamKey !== (report.focusTeam ?? "") || typeof mapKey !== "string" || !mapKey ||
        report.focusMap !== mapKey || mapKey !== round.mapKey || round.evidenceKind !== "recorded" ||
        unique(report.rounds, item => item?.id === round.id) !== round) return null;
    const source = round.source, hash = source?.demoSha256, number = round.round;
    if (typeof hash !== "string" || !/^[a-f0-9]{64}$/.test(hash) || packet.demoSha256 !== hash ||
        !Number.isInteger(number) || number < 1 || number > 24 || source.roundNumber !== number ||
        !Number.isSafeInteger(round.sourceOrdinal) || round.sourceOrdinal < 1 ||
        round.id !== "recording-" + round.sourceOrdinal + "-r" + number ||
        round.nativeRoundId !== hash + ":r" + number || packet.nativeRoundId !== round.nativeRoundId ||
        packet.roundNumber !== number || packet.mapKey !== mapKey || source.mapName !== mapKey ||
        source.reportMode !== "regulation" || source.regulationHalf !== (number <= 12 ? 1 : 2) ||
        source.roundPhase !== ([1, 13].includes(number) ? "regulation_pistol" : "regulation_buy") ||
        source.tickClock !== "demo" || packet.tickClock !== "demo" || source.clockCheck !== "same_rate" ||
        ![64, 128].includes(packet.tickRate) || packet.tickRate !== source.tickRate ||
        !safeTick(source.liveMatchStartTick) || source.liveMatchStartTick !== packet.matchEpochStartTick ||
        !safeTick(source.freezeEndTick) || source.freezeEndTick !== packet.freezeEndTick ||
        !safeTick(source.scoreEndTick) || source.scoreEndTick !== packet.scoreEndTick ||
        source.scoreEndTick !== source.roundEndTick || source.liveMatchStartTick > source.freezeEndTick ||
        source.freezeEndTick >= source.scoreEndTick) return null;
    const capture = unique(report.batch?.captures, item => item?.report?.demoSha256 === hash);
    const file = capture?.report, recording = file?.recording;
    if (capture?.mapKey !== mapKey || file?.real !== true || file.mode !== "regulation" ||
        file.mapKey !== mapKey || recording?.sha256 !== hash || recording.mapKey !== mapKey) return null;
    const native = unique(file.rounds, item => item?.round === number || item?.id === round.id);
    if (native?.id !== round.id || native.round !== number || native.mapKey !== mapKey ||
        native.nativeRoundId !== round.nativeRoundId || native.evidenceKind !== "recorded" ||
        native.sourceOrdinal !== round.sourceOrdinal || native.source !== source ||
        native.flashFollowupEvidence !== packet || native.moments !== round.moments ||
        native.roster !== round.roster || native.teamOptions !== round.teamOptions ||
        !Array.isArray(round.roster) || round.roster.length !== 10) return null;
    const view = unique(native.teamOptions, item => item?.side === side);
    if (!view || (teamKey && (view.teamNameRecorded === false ||
        unique(native.teamOptions, item => item?.team === teamKey) !== view))) return null;
    return {report, round, generation, side, sideFilter, teamKey, mapKey, capture, file, recording,
      native, source, hash, number, packet, view, roster:round.roster, moments:round.moments,
      rate:packet.tickRate, start:packet.freezeEndTick, end:packet.scoreEndTick, epoch:packet.matchEpochStartTick};
  }

  function nativeRow(row, stream, limit) {
    return row?.source === stream && row.tickClock === "demo" && safeTick(row.tick) &&
      safeTick(row.sourceOrdinal) && row.sourceOrdinal < limit;
  }

  function exactPin(moments, tick, id) {
    if (id !== "tick-" + tick) return null;
    const pin = unique(moments, item => item?.id === id || item?.tick === tick);
    return pin?.tick === tick && pin.id === id ? pin : null;
  }

  function inspectFollowups(live) {
    const scope = flashScope(live);
    if (!scope) return [];
    const roster = new Map();
    for (const actor of scope.roster) {
      if (!validActor(actor?.id) || !validSide(actor.side) || roster.has(actor.id)) return [];
      roster.set(actor.id, actor.side);
    }
    if ([...roster.values()].filter(s => s === scope.side).length !== 5) return [];
    const detonations = new Map(), occurrences = new Map(), windows = new Map();
    const blinds = new Set(), hits = new Set(), keys = new Set();
    const found = [];
    for (const pair of scope.packet.evidence) {
      const d = pair?.flash, b = pair?.blind, h = pair?.hit;
      if (!nativeRow(d, "flashbang_detonate", 4000) || !nativeRow(b, "player_blind", 10000) ||
          !nativeRow(h, "player_hurt", 50000) || !Number.isInteger(d.entityId) ||
          d.entityId <= 0 || d.entityId > 65535 || d.entityId !== b.entityId ||
          b.tick !== d.tick || d.tick < scope.start || h.tick >= scope.end ||
          !Number.isFinite(b.reportedSeconds) || b.reportedSeconds <= 0 || b.reportedSeconds > 6 ||
          pair.elapsedTicks !== h.tick - d.tick || pair.elapsedTicks <= 0 ||
          pair.elapsedTicks / scope.rate >= b.reportedSeconds ||
          h.id !== "player_hurt:" + h.sourceOrdinal ||
          pair.id !== "flashbang_detonate:" + d.sourceOrdinal + "/player_blind:" + b.sourceOrdinal + "->" + h.id ||
          (h.sourceEventKey !== null && (typeof h.sourceEventKey !== "string" || !h.sourceEventKey.trim() ||
            h.sourceEventKey.length > 128 || keys.has(h.sourceEventKey))) ||
          !validSide(d.throwerSide) || !validSide(b.victimSide) || d.throwerSide === b.victimSide ||
          d.throwerId !== b.throwerId || d.throwerSide !== b.throwerSide ||
          b.victimId !== h.victimId || b.victimSide !== h.victimSide ||
          d.throwerSide !== h.attackerSide || roster.get(d.throwerId) !== d.throwerSide ||
          roster.get(h.attackerId) !== h.attackerSide || roster.get(b.victimId) !== b.victimSide ||
          pair.relationship !== (h.attackerId === d.throwerId ? "thrower" : "teammate") ||
          h.weaponClass !== "firearm" || !guns.has(h.weapon) || !Number.isInteger(h.damageHealth) ||
          !Number.isInteger(h.healthRemaining) || h.damageHealth < 1 || h.healthRemaining < 1 ||
          h.healthRemaining + h.damageHealth > 100 || blinds.has(b.sourceOrdinal) || hits.has(h.sourceOrdinal)) return [];
      // Several recipients can share a detonation, but not an individual
      // blind or damage receipt. Entity numbers may be reused later.
      const occurrence = d.tick + ":" + d.entityId;
      const detonation = occurrence + ":" + d.throwerId;
      if ((detonations.has(d.sourceOrdinal) && detonations.get(d.sourceOrdinal) !== detonation) ||
          (occurrences.has(occurrence) && occurrences.get(occurrence) !== d.sourceOrdinal)) return [];
      const previous = windows.get(b.victimId) || [];
      if (previous.some(prior => b.tick >= prior.tick
          ? b.tick - prior.tick <= prior.reportedSeconds * scope.rate
          : prior.tick - b.tick <= b.reportedSeconds * scope.rate)) return [];
      previous.push(b);
      windows.set(b.victimId, previous);
      detonations.set(d.sourceOrdinal, detonation);
      occurrences.set(occurrence, d.sourceOrdinal);
      blinds.add(b.sourceOrdinal);
      hits.add(h.sourceOrdinal);
      if (h.sourceEventKey !== null) keys.add(h.sourceEventKey);
      const flash = exactPin(scope.moments, d.tick, pair.flashMomentId);
      const hit = exactPin(scope.moments, h.tick, pair.hitMomentId);
      if (!flash || !hit) return [];
      if (d.throwerSide !== scope.side) continue;
      // Keep recording and actor identifiers private; the display contract
      // has only role, side, native times, reported duration and HP.
      const summary = Object.freeze({role:pair.relationship, side:scope.side, flashTick:d.tick,
        hitTick:h.tick, duration:b.reportedSeconds, elapsedTicks:pair.elapsedTicks,
        tickRate:scope.rate, damage:h.damageHealth});
      const signature = JSON.stringify([pair.id, d.entityId, d.throwerId, h.attackerId,
        h.victimId, h.weapon, h.healthRemaining, h.sourceEventKey, summary]);
      found.push({summary, scope, pair, signature, flash, hit});
    }
    return found.sort((x, y) => x.summary.flashTick - y.summary.flashTick ||
      x.summary.hitTick - y.summary.hitTick || x.pair.blind.sourceOrdinal - y.pair.blind.sourceOrdinal);
  }

  function followups(live) {
    return inspectFollowups(live).map((record, index) => {
      proof.set(record.summary, {...record, index});
      return record.summary;
    });
  }

  function resolveFollowup(summary, live, which) {
    if (which !== "flash" && which !== "hit") return null;
    const saved = proof.get(summary);
    if (!saved) return null;
    const latest = inspectFollowups(live)[saved.index];
    if (!latest || latest.pair !== saved.pair || latest.signature !== saved.signature ||
        latest.flash !== saved.flash || latest.hit !== saved.hit ||
        Object.keys(saved.scope).some(k => saved.scope[k] !== latest.scope[k])) return null;
    return latest[which];
  }

  return Object.freeze({displayImpact, followups, resolveFollowup});
});
