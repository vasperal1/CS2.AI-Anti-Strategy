/* Two exact moments within one selected source round. Never infer a route. */
(function (root, make) {
  if (typeof module === "object" && module.exports) module.exports = make();
  else root.BobbyPairedEvidence = make();
})(globalThis, function () {
  "use strict";
  const validSide = side => side === "CT" || side === "T";
  const validTick = tick => Number.isSafeInteger(tick) && tick >= 0;
  const validLabel = name => typeof name === "string" && /^[A-Za-z0-9 _'-]{1,80}$/.test(name) &&
    name.trim() === name && name !== "Unknown";
  const validActor = id => typeof id === "string" && /^[A-Za-z0-9_-]{1,96}$/.test(id) &&
    id !== "0" && id !== "None";
  const spawn = new Set(["CTSpawn", "TSpawn", "CT Spawn", "T Spawn"]);

  function unique(items, matches) {
    if (!Array.isArray(items)) return null;
    const found = items.filter(matches);
    return found.length === 1 ? found[0] : null;
  }

  function exact(round, tick) {
    if (!validTick(tick)) return null;
    const id = "tick-" + tick;
    const pin = unique(round.moments, item => item?.id === id || item?.tick === tick);
    return pin?.tick === tick && pin.id === id ? pin : null;
  }

  // Display rounds are shallow copies. A tick or round number can occur in
  // multiple recordings: require the exact backing capture and objects too.
  function bind(live) {
    if (!live || live.focusPlayerId) return null;
    const {report, round, generation, mapKey, teamKey, side, sideFilter} = live;
    if (report?.real !== true || report.mode !== "regulation" || !Number.isSafeInteger(generation) ||
        !validSide(side) || (sideFilter !== "" && sideFilter !== side) ||
        typeof mapKey !== "string" || !mapKey || mapKey !== report.focusMap ||
        typeof teamKey !== "string" || teamKey !== (report.focusTeam ?? "") ||
        !round || round.mapKey !== mapKey || round.evidenceKind !== "recorded" ||
        unique(report.rounds, row => row?.id === round.id) !== round) return null;
    const source = round.source, number = round.round, hash = source?.demoSha256;
    if (typeof hash !== "string" || !/^[a-f0-9]{64}$/.test(hash) ||
        !Number.isInteger(number) || number < 1 || number > 24 ||
        !Number.isSafeInteger(round.sourceOrdinal) || round.sourceOrdinal < 1 ||
        round.id !== "recording-" + round.sourceOrdinal + "-r" + number ||
        round.nativeRoundId !== hash + ":r" + number || source.roundNumber !== number ||
        source.regulationHalf !== (number <= 12 ? 1 : 2) ||
        source.roundPhase !== ([1, 13].includes(number) ? "regulation_pistol" : "regulation_buy") ||
        source.mapName !== mapKey || source.reportMode !== "regulation" ||
        source.tickClock !== "demo" || source.clockCheck !== "same_rate" ||
        ![64, 128].includes(source.tickRate) || !validTick(source.freezeEndTick) ||
        !validTick(source.scoreEndTick) || source.roundEndTick !== source.scoreEndTick ||
        source.freezeEndTick >= source.scoreEndTick) return null;
    const capture = unique(report.batch?.captures, item => item?.report?.demoSha256 === hash);
    const file = capture?.report, recording = file?.recording;
    if (capture?.mapKey !== mapKey || file?.mode !== "regulation" || file.mapKey !== mapKey ||
        file.real !== true || recording?.mapKey !== mapKey || recording.sha256 !== hash) return null;
    const native = unique(file.rounds, item => item?.round === number || item?.id === round.id);
    if (native?.id !== round.id || native.nativeRoundId !== round.nativeRoundId ||
        native.sourceOrdinal !== round.sourceOrdinal || native.evidenceKind !== "recorded" ||
        native.mapKey !== mapKey || native.round !== number || native.source !== source ||
        native.moments !== round.moments || native.roster !== round.roster ||
        native.teamOptions !== round.teamOptions) return null;
    const view = unique(native.teamOptions, item => item?.side === side);
    if (!view || (teamKey && (view.teamNameRecorded === false ||
        unique(native.teamOptions, item => item?.team === teamKey) !== view))) return null;
    return {report, round, generation, mapKey, teamKey, side, sideFilter, source, capture, file,
      recording, native, view, number, hash, rate:source.tickRate, freeze:source.freezeEndTick,
      end:source.scoreEndTick, moments:native.moments, roster:native.roster};
  }

  function sameScope(saved, current) {
    return !!saved && !!current && Object.keys(saved).every(key => saved[key] === current[key]);
  }

  function positions(pin, roster, side) {
    if (!Array.isArray(pin?.players) || pin.players.length > 10) return null;
    const index = new Map(), seen = new Set();
    for (const player of pin.players) {
      if (!player || !roster.has(player.id) || roster.get(player.id) !== player.side ||
          seen.has(player.id)) return null;
      seen.add(player.id);
      if (player.side !== side) continue;
      const world = player.world;
      if (player.isAlive !== true || !validLabel(player.nativeCallout) || !validLabel(player.callout) ||
          !world || ![world.x, world.y, world.z].every(Number.isFinite)) return null;
      index.set(player.id, player);
    }
    return index.size === 5 ? index : null;
  }

  function setupMatches(setup, positions) {
    // Match the existing +5 s readout from the native extractor, not an overlay.
    const counts = new Map();
    for (const player of positions.values()) counts.set(player.callout, (counts.get(player.callout) || 0) + 1);
    const byCount = [...counts].sort(([a, x], [b, y]) => y - x || (a < b ? -1 : a > b ? 1 : 0));
    return setup === byCount.map(([name, count]) => count + " " + name).join(", ");
  }

  function censusMatches(sample, pin, positions) {
    const counts = sample?.counts;
    if (sample?.status !== "observed" || sample.known !== true || sample.tickClock !== "demo" ||
        sample.targetTick !== pin.tick || sample.sampleTick !== pin.tick || sample.moment !== pin.id ||
        counts?.roster !== 5 || counts.alive !== 5 || counts.labeled !== 5 || counts.dead !== 0 ||
        counts.unknown !== 0 || !Array.isArray(sample.labels) || sample.labels.length > 5) return false;
    const labels = new Map();
    for (const player of positions.values()) {
      const key = JSON.stringify([player.nativeCallout, player.callout]);
      labels.set(key, (labels.get(key) || 0) + 1);
    }
    for (const label of sample.labels) {
      if (!validLabel(label?.nativeCallout) || !validLabel(label.callout)) return false;
      const key = JSON.stringify([label.nativeCallout, label.callout]);
      if (labels.get(key) !== label.count || !labels.delete(key)) return false;
    }
    return labels.size === 0;
  }

  function opening(live) {
    const scope = bind(live);
    if (!scope || scope.view.known !== true) return null;
    const {native, side, view, freeze, rate, source, round} = scope;
    const early = freeze + 5 * rate, later = freeze + 10 * rate;
    if (later >= scope.end || source.snapshotTick !== early || native.openingMoment !== "tick-" + early ||
        round.openingMoment !== native.openingMoment || !Array.isArray(native.roster) ||
        native.roster.length !== 10) return null;
    const roster = new Map();
    for (const actor of native.roster) {
      if (!validActor(actor?.id) || !validSide(actor.side) || roster.has(actor.id)) return null;
      roster.set(actor.id, actor.side);
    }
    if ([...roster.values()].filter(value => value === side).length !== 5) return null;
    const a = exact(native, early), b = exact(native, later);
    const first = positions(a, roster, side), second = positions(b, roster, side);
    const sample = unique(view.setupSnapshots, item => item?.offsetSeconds === 10);
    if (!first || !second || !setupMatches(view.setup, first) || !censusMatches(sample, b, second)) return null;

    const bins = new Map();
    for (const [id, p] of first) {
      const q = second.get(id);  // Both samples contain the same five roster IDs.
      if (p.nativeCallout === q.nativeCallout || p.callout === q.callout || spawn.has(p.nativeCallout)) continue;
      // Suppress small boundary jitter; this is not a minimum speed or a verified path.
      const distance = Math.hypot(p.world.x - q.world.x, p.world.y - q.world.y);
      if (!Number.isFinite(distance) || distance < 96) continue;
      const key = JSON.stringify([p.nativeCallout, q.nativeCallout, p.callout, q.callout]);
      if (!bins.has(key)) bins.set(key, {from:p.callout, to:q.callout, count:0});
      bins.get(key).count++;
    }
    const groups = [...bins.values()].filter(group => group.count >= 2)
      .sort((a, b) => b.count - a.count || a.from.localeCompare(b.from) || a.to.localeCompare(b.to));
    if (!groups.length) return null;
    return {scope, a, b, early, later, groups};
  }

  function resolveOpening(saved, live, offset) {
    if (offset !== 5 && offset !== 10) return null;
    const fresh = opening(live);
    if (!fresh || !sameScope(saved?.scope, fresh.scope) || saved.a !== fresh.a || saved.b !== fresh.b ||
        saved.early !== fresh.early || saved.later !== fresh.later ||
        JSON.stringify(saved.groups) !== JSON.stringify(fresh.groups)) return null;
    return offset === 5 ? fresh.a : fresh.b;
  }

  // An optional positive hit is a separate observation from a trade. The
  // opening event is one opposing kill, not the first sight of another player.
  const followupRule = "bobby.entry.opening_kill.teammate_firearm_hit.5s.v1";
  const guns = new Set((
    "glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver " +
    "mac10 mp9 mp7 mp5sd ump45 p90 bizon nova xm1014 mag7 sawedoff m249 negev " +
    "ak47 m4a1 m4a1_silencer famas galilar aug sg556 awp ssg08 scar20 g3sg1"
  ).split(" "));
  const receiptFields = ["id", "source", "sourceOrdinal", "sourceEventKey", "tick", "tickClock",
    "attackerId", "attackerSide", "victimId", "victimSide", "weapon"];

  function eventPin(scope, endpoint, stream, roster) {
    const event = endpoint?.receipt;
    if (!event || event.source !== stream || !validTick(event.sourceOrdinal) ||
        event.sourceOrdinal >= (stream === "player_death" ? 10000 : 50000) ||
        event.id !== stream + ":" + event.sourceOrdinal ||
        (event.sourceEventKey !== null && (typeof event.sourceEventKey !== "string" ||
          !event.sourceEventKey.trim() || event.sourceEventKey.length > 128)) ||
        !validTick(event.tick) || event.tick !== endpoint.tick || event.tickClock !== "demo" ||
        event.tick < scope.freeze || event.tick >= scope.end || endpoint.momentId !== "tick-" + event.tick ||
        !validSide(event.attackerSide) || !validSide(event.victimSide) ||
        event.attackerSide === event.victimSide || roster.get(event.attackerId) !== event.attackerSide ||
        roster.get(event.victimId) !== event.victimSide || event.attackerAliveAtSample !== true ||
        event.weaponClass !== "firearm" || !guns.has(event.weapon)) return null;
    return exact(scope.native, event.tick);
  }

  function openingHit(live) {
    const scope = bind(live);
    if (!scope) return null;
    const {round, native, hash, mapKey, number, freeze, end, rate, side} = scope;
    const packet = round.entryFollowup;
    if (!packet || packet !== native.entryFollowup || packet.rule !== followupRule ||
        packet.demoSha256 !== hash || packet.nativeRoundId !== native.nativeRoundId ||
        packet.mapKey !== mapKey || packet.roundNumber !== number || packet.tickClock !== "demo" ||
        packet.tickRate !== rate || packet.freezeEndTick !== freeze || packet.scoreEndTick !== end ||
        !Number.isSafeInteger(packet.elapsedTicks) || packet.elapsedTicks < 1 || packet.elapsedTicks > 5 * rate ||
        !Array.isArray(native.roster) || native.roster.length !== 10) return null;
    const roster = new Map();
    for (const actor of native.roster) {
      if (!validActor(actor?.id) || !validSide(actor.side) || roster.has(actor.id)) return null;
      roster.set(actor.id, actor.side);
    }
    if ([...roster.values()].filter(value => value === side).length !== 5) return null;
    const a = eventPin(scope, packet.initial, "player_death", roster);
    const b = eventPin(scope, packet.response, "player_hurt", roster);
    if (!a || !b || b.tick - a.tick !== packet.elapsedTicks) return null;
    const kill = packet.initial.receipt, hit = packet.response.receipt;
    if (kill.victimSide !== side || hit.attackerSide !== side || hit.attackerId === kill.victimId ||
        hit.victimId !== kill.attackerId || !Number.isInteger(hit.damageHealth) || hit.damageHealth < 1 ||
        !Number.isInteger(hit.healthRemaining) || hit.healthRemaining < 1 ||
        hit.damageHealth + hit.healthRemaining > 100) return null;

    const contact = native.contacts;
    if (round.contacts !== contact || contact?.coverage?.kill !== "observed" ||
        contact.coverageReason?.kill != null || !Array.isArray(contact.firstKill) ||
        contact.firstKill.length !== 1) return null;
    const first = contact.firstKill[0];
    if (first?.kind !== "kill" || first.weaponStatus !== "reported" || first.moment !== a.id ||
        receiptFields.some(key => first[key] !== kill[key]) || !Array.isArray(first.weaponEvidence) ||
        first.weaponEvidence.length !== 2 || ["player_death", "weapon_fire"].some(stream =>
          !first.weaponEvidence.some(item => item?.source === stream && item.weapon === kill.weapon))) return null;
    // Never duplicate an existing opening-death trade under an additional label.
    const trades = native.tradeEvidence;
    if (round.tradeEvidence !== trades || (trades != null && (!Array.isArray(trades.evidence) ||
        trades.evidence.length > 10 || trades.evidence.some(item => !item?.initial?.receipt ||
          item.initial.tick === kill.tick || item.initial.receipt.id === kill.id)))) return null;
    const key = JSON.stringify([kill, hit].map(event => receiptFields.map(name => event[name])));
    return {scope, packet, a, b, key, initialTick:a.tick, responseTick:b.tick,
      elapsed:packet.elapsedTicks, damage:hit.damageHealth, remaining:hit.healthRemaining};
  }

  function resolveHit(saved, live, endpoint) {
    if (endpoint !== "initial" && endpoint !== "response") return null;
    const fresh = openingHit(live);
    if (!fresh || !sameScope(saved?.scope, fresh.scope) || saved.packet !== fresh.packet ||
        saved.a !== fresh.a || saved.b !== fresh.b || saved.initialTick !== fresh.initialTick ||
        saved.responseTick !== fresh.responseTick || saved.key !== fresh.key ||
        saved.damage !== fresh.damage || saved.remaining !== fresh.remaining) return null;
    return endpoint === "initial" ? fresh.a : fresh.b;
  }

  return Object.freeze({opening, resolveOpening, openingHit, resolveHit});
});
