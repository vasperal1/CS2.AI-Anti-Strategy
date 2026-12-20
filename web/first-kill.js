/* Classify first opposing kill direction inside an already selected scope.
 *
 * classifyFirstKill(round, historicalSide) takes Bobby's normalized *real*
 * source round, and the selected team's already verified side for that round.
 * It does not infer an alias, a winning duel, or a trade. Existing decoder
 * coverage is a prerequisite: this function does not reconstruct missing
 * source events. The output contains no actor or recording identifiers.
 */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  } else {
    root.BobbyFirstKill = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function () {
  "use strict";

  function object(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function side(value) {
    return value === "CT" || value === "T";
  }

  function tick(value) {
    return Number.isSafeInteger(value) && value >= 0 && value <= 2147483647;
  }

  function id(value) {
    return typeof value === "string" && /^[A-Za-z0-9:_-]{1,128}$/.test(value);
  }

  function answer(kind, reason, eventTick = null, eventCount = null, momentId = null) {
    return {kind, reason, tick: eventTick, eventCount, momentId};
  }

  function unknown(reason) {
    return answer("unknown", reason);
  }

  function bounds(source) {
    if (!object(source) || source.tickClock !== "demo" || !tick(source.freezeEndTick) ||
        !tick(source.roundEndTick) || source.roundEndTick < source.freezeEndTick ||
        (source.scoreEndTick !== undefined && source.scoreEndTick !== source.roundEndTick)) {
      return null;
    }
    return {start: source.freezeEndTick, end: source.roundEndTick};
  }

  function rosterSides(roster) {
    if (!Array.isArray(roster) || roster.length < 2 || roster.length > 10) return null;
    const players = new Map();
    for (const actor of roster) {
      if (!object(actor) || !id(actor.id) || !side(actor.side) || players.has(actor.id)) return null;
      players.set(actor.id, actor.side);
    }
    const sides = new Set(players.values());
    return sides.size === 2 ? players : null;
  }

  function plotted(point) {
    return object(point) && Number.isFinite(point.x) && Number.isFinite(point.y) &&
      point.x >= 0 && point.x <= 100 && point.y >= 0 && point.y <= 100;
  }

  function positioned(point, eventTick) {
    if (!object(point)) return false;
    if (plotted(point)) return true;
    const world = point.world;
    if (object(world) && [world.x, world.y, world.z].every(Number.isFinite)) return true;
    return point.positionSource === "parse_ticks_exact" && point.positionSampleTick === eventTick &&
      typeof point.nativeCallout === "string" && point.nativeCallout.trim().length > 0;
  }

  function replayPin(round, group, players, eventTick) {
    if (!Array.isArray(round.moments)) return null;
    const momentId = "tick-" + eventTick;
    // A missing or duplicated marker is not a reason to rewrite a native kill
    // tick. It just removes the optional exact position jump.
    const pins = round.moments.filter(moment =>
      object(moment) && (moment.id === momentId || moment.tick === eventTick));
    if (pins.length !== 1 || pins[0].id !== momentId || pins[0].tick !== eventTick) return null;
    const actors = new Set(group.flatMap(event => [event.attackerId, event.victimId]));
    if (Array.isArray(pins[0].players) && pins[0].players.some(point =>
      positioned(point, eventTick) && actors.has(point.id) && point.side === players.get(point.id))) {
      return momentId;
    }
    const hasExactActorPosition = group.some(event =>
      ["attacker", "victim"].some(role => {
        const point = event[role + "Position"], actor = event[role + "Id"];
        return positioned(point, eventTick) && point.id === actor && point.side === players.get(actor) &&
          point.positionSource === "parse_ticks_exact" && point.positionSampleTick === eventTick;
      }));
    return hasExactActorPosition ? momentId : null;
  }

  function classifyFirstKill(round, historicalSide) {
    if (!object(round) || !side(historicalSide) ||
        (round.regulationSide !== undefined && round.regulationSide !== historicalSide)) {
      return unknown("historical_side_unverified");
    }
    const window = bounds(round.source);
    if (!window) return unknown("round_bounds_unverified");
    const players = rosterSides(round.roster);
    if (!players) return unknown("historical_roster_unverified");

    const contact = round.contacts;
    const coverage = contact?.coverage?.kill;
    const group = contact?.firstKill;
    if (coverage !== "observed" && coverage !== "none_observed") {
      return unknown("kill_coverage_unavailable");
    }
    if (!Array.isArray(group) || group.length > 10 || contact.coverageReason?.kill != null) {
      return unknown("kill_group_invalid_or_incomplete");
    }
    if (coverage === "none_observed") {
      return group.length === 0 ? answer("not_observed", "no_opposing_kill_recorded", null, 0)
        : unknown("kill_group_invalid_or_incomplete");
    }
    if (group.length === 0) return unknown("kill_group_invalid_or_incomplete");

    const eventIds = new Set(), ordinals = new Set(), explicitSourceKeys = new Set();
    const victims = new Set(), attackerSides = new Set();
    const eventTick = group[0]?.tick;
    if (!tick(eventTick) || eventTick < window.start || eventTick > window.end) {
      return unknown("kill_group_outside_round_or_missing_tick");
    }
    for (const event of group) {
      if (!object(event) || event.kind !== "kill" || event.source !== "player_death" ||
          event.tickClock !== "demo" || !id(event.id) || !tick(event.sourceOrdinal) ||
          event.tick !== eventTick || event.moment !== "tick-" + eventTick ||
          eventIds.has(event.id) || ordinals.has(event.sourceOrdinal) ||
          !id(event.attackerId) || !id(event.victimId) || event.attackerId === event.victimId ||
          !side(event.attackerSide) || !side(event.victimSide) || event.attackerSide === event.victimSide ||
          players.get(event.attackerId) !== event.attackerSide ||
          players.get(event.victimId) !== event.victimSide || victims.has(event.victimId) ||
          (event.sourceEventKey != null &&
           (!id(event.sourceEventKey) || explicitSourceKeys.has(event.sourceEventKey)))) {
        return unknown("kill_group_invalid_or_incomplete");
      }
      eventIds.add(event.id);
      ordinals.add(event.sourceOrdinal);
      victims.add(event.victimId);
      if (event.sourceEventKey != null) explicitSourceKeys.add(event.sourceEventKey);
      attackerSides.add(event.attackerSide);
    }
    const momentId = replayPin(round, group, players, eventTick);
    if (attackerSides.size !== 1) {
      return answer("unknown", "opposing_kills_same_tick", eventTick, group.length, momentId);
    }
    const forSide = attackerSides.has(historicalSide);
    return answer(forSide ? "for" : "against",
                  forSide ? "first_kill_for_historical_side" : "first_kill_against_historical_side",
                  eventTick, group.length, momentId);
  }

  return Object.freeze({classifyFirstKill});
});
