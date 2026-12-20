/* Local counts for compatible source rounds after the team gets the first kill.
 * Data-only prototype. No networking, public IDs, rates, or inferred 5v4.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) module.exports = factory(require("./first-kill.js"));
  else root.BobbyOpeningConversion = factory(root.BobbyFirstKill);
})(globalThis, function(firstKill) {
  "use strict";
  const METHOD = "first-opposing-kill-conversion-v1";
  const SIDES = ["CT", "T"], PISTOLS = [1, 13];
  const obj = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const exactText = text => typeof text === "string" && text.trim() === text && text.length > 0 && text.length <= 128;
  const knownTeam = text => exactText(text) && !/\(name unavailable\)$/.test(text);
  const side = value => SIDES.includes(value);
  const tick = value => Number.isSafeInteger(value) && value >= 0 && value <= 0x7fffffff;
  const steam = id => typeof id === "string" && /^[1-9][0-9]{0,19}$/.test(id) &&
    (id.length !== 20 || id <= "18446744073709551615");
  const sha = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  const build = value => typeof value === "string" && /^[0-9]{4,9}$/.test(value);
  const id = value => typeof value === "string" && /^source-group-[1-9][0-9]{0,2}$/.test(value);
  const stableName = value => typeof value === "string" && /^de_[a-z0-9_]{1,36}$/.test(value);
  const increment = (set, name) => { set[name] = (set[name] || 0) + 1; };
  const issued = new WeakMap();
  const tests = Object.freeze([
    "won", "lost", "ownOpenerUnknownWinner", "opponentOpened", "noOpenerRecorded", "unverifiedOpener",
  ]);

  function eligibleSpec(spec) {
    return knownTeam(spec?.team) && stableName(spec?.mapKey) && side(spec?.side) &&
      (spec.mode === "regulation" || (spec.mode === "pistols" && spec.side === "CT"));
  }

  function compatibleReport(capture, spec) {
    const r = capture?.report;
    if (r?.real !== true || r.mode !== spec.mode || r.mapKey !== spec.mapKey ||
        capture.mapKey !== spec.mapKey || !sha(r.demoSha256) ||
        r.recording?.sha256 !== r.demoSha256 || r.recording?.mapKey !== spec.mapKey ||
        !Array.isArray(r.rounds) || !r.rounds.length || r.rounds.length > 24) {
      return "unverifiedRecording";
    }
    if (!build(r.recording.patchVersion)) return "unverifiedBuild";
    if (spec.mode === "pistols") {
      if (r.rounds.length > 2 || !r.rounds.every((round, index) => round?.round === PISTOLS[index])) {
        return "invalidRoundScope";
      }
      return null;
    }
    const c = r.roundCoverage;
    if (!Array.isArray(c?.returnedRoundNumbers) || c.returnedRoundNumbers.length !== r.rounds.length ||
        !["complete", "partial", "unverified"].includes(c.state) ||
        c.complete !== (c.state === "complete") ||
        !r.rounds.every((round, index) => round?.round === index + 1 &&
          c.returnedRoundNumbers[index] === index + 1)) return "invalidRoundScope";
    return null;
  }

  function roundScope(row, report, previous) {
    const s = row?.source, n = row?.round;
    const actualId = row?.nativeRoundId, rate = s?.tickRate;
    if (!obj(s) || row.evidenceKind !== "recorded" || row.mapKey !== report.mapKey ||
        row.sourceOrdinal !== report.rounds[0]?.sourceOrdinal ||
        !Number.isSafeInteger(row.sourceOrdinal) || row.sourceOrdinal <= 0 ||
        row.id !== "recording-" + row.sourceOrdinal + "-r" + n ||
        actualId !== report.demoSha256 + ":r" + n || s.demoSha256 !== report.demoSha256 || s.mapName !== report.mapKey ||
        s.roundNumber !== n || s.parser !== "demoparser2" || s.tickClock !== "demo" ||
        s.regulationHalf !== (n < 13 ? 1 : 2) || ![64,128].includes(rate) ||
        ![s.liveMatchStartTick, s.roundStartTick, s.freezeEndTick, s.roundEndTick].every(tick) ||
        s.roundStartTick < s.liveMatchStartTick - 2 || s.roundStartTick >= s.freezeEndTick ||
        s.freezeEndTick >= s.roundEndTick ||
        (previous && (s.liveMatchStartTick !== previous.liveMatchStartTick || s.roundStartTick <= previous.roundEndTick))) {
      return null;
    }
    if (report.mode === "regulation") {
      if (s.reportMode !== "regulation" || s.roundPhase !== (PISTOLS.includes(n) ? "regulation_pistol" : "regulation_buy") ||
          s.scoreEndTick !== s.roundEndTick || s.sourceRoundEvidence?.completedBeforeFreeze !== n - 1) return null;
    } else {
      if ((s.reportMode != null && s.reportMode !== "pistols") ||
          (s.roundPhase != null && s.roundPhase !== "regulation_pistol") ||
          (s.scoreEndTick != null && s.scoreEndTick !== s.roundEndTick) ||
          !tick(s.firstPistolFireTick) || s.firstPistolFireTick < s.freezeEndTick ||
          s.firstPistolFireTick >= s.roundEndTick || (n === 13 && s.verifiedRosterSwap !== true)) return null;
    }
    return s;
  }

  function historical(row, wanted, wantedSide) {
    const roster = row.roster, options = row.teamOptions;
    if (!Array.isArray(roster) || roster.length !== 10 || !Array.isArray(options) || options.length !== 2 ||
        new Set(roster.map(player => player?.id)).size !== 10 ||
        roster.some(player => !steam(player?.id) || !side(player.side)) ||
        SIDES.some(s => roster.filter(p => p.side === s).length !== 5 ||
          options.filter(option => option?.side === s).length !== 1)) {
      return {reason: "historicalRosterUnverified"};
    }
    const names = s => new Set(roster.filter(p => p.side === s && knownTeam(p.team)).map(p => p.team));
    const bySide = Object.fromEntries(SIDES.map(s => [s, names(s)]));
    const viewMatches = options.filter(option => option.team === wanted);
    const named = SIDES.filter(s => bySide[s].has(wanted));
    if (!viewMatches.length && !named.length) return {reason: "differentTeam"};
    if (viewMatches.length !== 1 || named.length !== 1 || viewMatches[0].side !== named[0] ||
        bySide[named[0]].size !== 1 || SIDES.some(s => bySide[s].size > 1)) {
      return {reason: "historicalSideUnverified"};
    }
    if (named[0] !== wantedSide) return {reason: "otherHistoricalSide"};
    return {lineup: roster.filter(p => p.side === wantedSide).map(p => p.id).sort()};
  }

  function exact(round, at, idAt) {
    if (!tick(at) || idAt !== "tick-" + at || !Array.isArray(round.moments)) return null;
    const matches = round.moments.filter(moment => obj(moment) && (moment.id === idAt || moment.tick === at));
    return matches.length === 1 && matches[0].id === idAt && matches[0].tick === at ?
      {momentId:idAt, tick:at} : null;
  }

  function outcome(row, s, historicalSide) {
    const reading = firstKill?.classifyFirstKill?.(row, historicalSide);
    if (reading?.kind === "not_observed") return {kind:"noOpenerRecorded"};
    const good = reading?.kind === "for" || reading?.kind === "against";
    if (!good || reading.eventCount !== 1 || reading.tick >= s.roundEndTick ||
        row.contacts?.firstKill?.[0]?.id !== "player_death:" + row.contacts?.firstKill?.[0]?.sourceOrdinal) {
      return {kind:"unverifiedOpener"};
    }
    if (reading.kind === "against") return {kind:"opponentOpened"};
    if (!side(s.winnerSide)) return {kind:"ownOpenerUnknownWinner"};
    const opener = exact(row, reading.tick, reading.momentId);
    const result = exact(row, s.roundEndTick, "tick-" + s.roundEndTick);
    return {kind:s.winnerSide === historicalSide ? "won" : "lost", opener, result};
  }

  function empty(valid, spec) {
    return {scopeValid:valid, method:METHOD,
      scope:valid ? {team:spec.team,mapKey:spec.mapKey,side:spec.side,mode:spec.mode} : null,
      sourceExclusions:{}, roundExclusions:{}, cohorts:[], splitByLineupOrBuild:false};
  }

  function makeBucket(number, patchVersion) {
    return {label:"Cohort " + number, patchVersion, tally:Object.fromEntries(tests.map(k=>[k,0])),
      eligible:0, ownOpeners:0, unlinkedEligible:0, examples:[], sources:new Set(), partialSources:new Set()};
  }

  // One strict historical-source traversal shared by the conversion and tactical
  // presentation. This exposes no lineup or recording identity to display code.
  function forEachVerifiedScope(batch, spec, out, visit) {
    const groups = new Map();
    const captures = new Set();
    // No arbitrary first-choice alternate source (only exact decoded aliases
    // were collapsed by BobbyLibrary). Every group receives at most one vote.
    const registry = new Map();
    const sourceKeys = new Map();
    for (const group of batch.groups) {
      if (group?.mapKey !== spec.mapKey || !id(group.id) || !Array.isArray(group.captures)) continue;
      groups.set(group.id, (groups.get(group.id) || 0) + 1);
      const r = group.captures.length === 1 && group.captures[0]?.report;
      if (!sha(r?.demoSha256)) continue;
      sourceKeys.set(r.demoSha256,(sourceKeys.get(r.demoSha256) || 0) + 1);
      // Protect direct model callers too, not just BobbyLibrary's verified
      // alternate group construction.
      const k = group.captures[0]?.matchKey;
      if (exactText(k)) registry.set(k,(registry.get(k) || 0) + 1);
    }
    for (const group of batch.groups) {
      if (group?.mapKey !== spec.mapKey || !id(group.id) || !Array.isArray(group.captures)) continue;
      const omit = reason => increment(out.sourceExclusions,reason);
      if (groups.get(group.id) !== 1) {omit("duplicateSourceGroup");continue;}
      if (group.requiresReview === true || group.captures.some(slot=>slot.source?.overlap === true)) {
        omit("possibleRecordingOverlap"); continue;
      }
      if (group.captures.length !== 1) {omit("alternateRecordingsUnresolved");continue;}
      const capture = group.captures[0], r = capture?.report;
      const incompatible = compatibleReport(capture,spec);
      if (incompatible) {omit(incompatible);continue;}
      if (sourceKeys.get(r.demoSha256) !== 1 || (registry.get(capture.matchKey) || 0) > 1 ||
          captures.has(r.demoSha256)) {omit("duplicateRecording");continue;}
      captures.add(r.demoSha256);
      let previous = null;
      for (const row of r.rounds) {
        const drop = reason => increment(out.roundExclusions,reason);
        const s = roundScope(row,r,previous);
        if (!s) {drop("invalidNativeRound");break;}
        previous = s;
        if (s.patchVersion !== r.recording.patchVersion) {drop("unverifiedRoundBuild");continue;}
        const chosen = historical(row,spec.team,spec.side);
        if (chosen.reason) {drop(chosen.reason);continue;}
        visit(group,r,row,s,chosen.lineup);
      }
    }
  }

  function openingKillConversion(batch, spec) {
    const valid = eligibleSpec(spec) && Array.isArray(batch?.groups) && typeof firstKill?.classifyFirstKill === "function";
    const out = empty(valid,spec);
    if (!valid) return out;
    const buckets = new Map();
    forEachVerifiedScope(batch,spec,out,(group,r,row,s,lineup) => {
        // Founder identity is only local: do not put player IDs in the output.
        const scopeKey = JSON.stringify([r.recording.patchVersion,lineup]);
        if (!buckets.has(scopeKey)) buckets.set(scopeKey,makeBucket(buckets.size + 1,r.recording.patchVersion));
        const bucket = buckets.get(scopeKey);
        bucket.sources.add(group.id);
        if ((r.mode === "regulation" && r.roundCoverage.complete !== true) ||
            (r.mode === "pistols" && r.rounds.length < 2)) bucket.partialSources.add(group.id);
        const reading = outcome(row,s,spec.side);
        bucket.tally[reading.kind]++;
        if (!["won","lost"].includes(reading.kind)) return;
        if (!reading.opener || !reading.result) {bucket.unlinkedEligible++;return;}
        const anchor = {groupId:group.id, captureIndex:0, sourceOrdinal:row.sourceOrdinal,
          roundNumber:row.round, outcome:reading.kind, opener:reading.opener, result:reading.result};
        issued.set(anchor,{batch,row});
        bucket.examples.push(anchor);
    });
    out.splitByLineupOrBuild = buckets.size > 1;
    for (const bucket of buckets.values()) {
      const {tally,examples,sources,partialSources,...rest} = bucket;
      const eligible = tally.won + tally.lost;
      const losingFirst = ((a,b) => Number(a.outcome !== "lost") - Number(b.outcome !== "lost") ||
        a.sourceOrdinal - b.sourceOrdinal || a.roundNumber - b.roundNumber);
      out.cohorts.push({...rest,tally,eligible,ownOpeners:eligible + tally.ownOpenerUnknownWinner,
        examples:examples.sort(losingFirst),recordings:sources.size,partialRecordings:partialSources.size});
    }
    return out;
  }

  // Findings can merge patches only after source, map, team, historical side,
  // and exact five-player lineup pass the same strict checks as before.
  function tacticSpec(spec) {
    return eligibleSpec(spec) || (spec?.mode === "pistols" && spec.side === "T" &&
      eligibleSpec({...spec,side:"CT"}));
  }
  function partitionKey(patch,lineup,mergeBuilds) {
    return JSON.stringify([mergeBuilds ? null : patch,lineup]);
  }
  function buildNotes(builds) {
    return [...builds].sort(([a],[b]) => Number(a)-Number(b)).map(([build,c])=>({build,...c}));
  }
  function tallyBuild(cohort,build) {
    if (!cohort.builds.has(build)) cohort.builds.set(build,{eligible:0,known:0,partial:0,unknown:0});
    const note=cohort.builds.get(build);note.eligible++;return note;
  }

  function tacticalCohorts(batch,spec,read,eligibleRounds,policy={}) {
    const valid = tacticSpec(spec) && Array.isArray(batch?.groups) && typeof read === "function";
    const out = empty(valid,spec);
    if (!valid) return out;
    const grouped = new Map();
    forEachVerifiedScope(batch,spec,out,(group,r,row,s,lineup) => {
      if (eligibleRounds instanceof Set && !eligibleRounds.has(row.nativeRoundId)) return;
      const build = r.recording.patchVersion, key = partitionKey(build,lineup,policy.mergeBuilds===true);
      if (!grouped.has(key)) grouped.set(key,{label:"Cohort " + (grouped.size+1),
        patchVersion:r.recording.patchVersion, counts:new Map(), aggression:new Map(),
        known:0,partial:0,unknown:0,builds:new Map(),records:new Set(),partialSources:new Set()});
      const cohort = grouped.get(key);
      const note = tallyBuild(cohort,build);
      cohort.records.add(group.id);
      if ((r.mode === "regulation" && r.roundCoverage.complete !== true) ||
          (r.mode === "pistols" && r.rounds.length < 2)) cohort.partialSources.add(group.id);
      const tactic = read(row,spec.side);
      if (tactic?.confidence === "observed" && tactic.primaryLabel && tactic.pin) {
        cohort.known++;note.known++;
        cohort.counts.set(tactic.primaryLabel,(cohort.counts.get(tactic.primaryLabel) || 0) + 1);
      } else if (tactic?.confidence === "partial") {cohort.partial++;note.partial++;}
      else {cohort.unknown++;note.unknown++;}
      // Positive counts only: an unobserved or incomplete early window never
      // means no push. Multiple entries for the same zone count once per round.
      const zones = new Set((tactic?.aggression || []).filter(item=>item.pin).map(item=>item.label));
      for (const label of zones) cohort.aggression.set(label,(cohort.aggression.get(label) || 0) + 1);
    });
    out.splitByLineupOrBuild = grouped.size > 1;
    const ranked = map => [...map].sort(([a,x],[b,y]) => y-x || (a<b?-1:a>b?1:0))
      .map(([label,count]) => ({label,count}));
    for (const {counts,aggression,records,partialSources,builds,...cohort} of grouped.values()) {
      out.cohorts.push({...cohort, buildCoverage:buildNotes(builds), eligible:cohort.known+cohort.partial+cohort.unknown,
        sourceGroups:records.size,partialSourceGroups:partialSources.size,
        patterns:ranked(counts),aggression:ranked(aggression)});
    }
    return out;
  }

  // Read-only cohort partition for local metrics. Return input row references, not
  // identifiers for display. The public aggregate strips all row references.
  function scopedRoundCohorts(batch,spec,eligibleRounds,policy={}) {
    const valid = tacticSpec(spec);
    const out = empty(valid && Array.isArray(batch?.groups),spec);
    if (!out.scopeValid) return out;
    const grouped = new Map();
    forEachVerifiedScope(batch,spec,out,(group,r,row,s,lineup) => {
      if (eligibleRounds instanceof Set && !eligibleRounds.has(row.nativeRoundId)) return;
      const build = r.recording.patchVersion, key = partitionKey(build,lineup,policy.mergeBuilds===true);
      if (!grouped.has(key)) grouped.set(key,{ordinal:grouped.size+1,
        patchVersion:r.recording.patchVersion, rows:[], builds:new Map(), sourceGroups:new Set(),partialSourceGroups:new Set()});
      const target = grouped.get(key);
      target.rows.push(row);
      target.builds.set(build,(target.builds.get(build)||0)+1);
      target.sourceGroups.add(group.id);
      if ((r.mode === "regulation" && r.roundCoverage.complete !== true) ||
          (r.mode === "pistols" && r.rounds.length < 2)) target.partialSourceGroups.add(group.id);
    });
    out.splitByLineupOrBuild = grouped.size > 1;
    for (const {sourceGroups,partialSourceGroups,builds,...cohort} of grouped.values()) {
      out.cohorts.push({...cohort,buildCoverage:[...builds].sort(([a],[b])=>Number(a)-Number(b))
        .map(([build,eligible])=>({build,eligible})),sourceGroups:sourceGroups.size,partialSourceGroups:partialSourceGroups.size});
    }
    return out;
  }

  // Verify the anchor against the same current cohort before using a seek.
  // Caller checks active report/scope/generation, and matches the visible
  // round/objects in the user's current browser list. Never seek by tick alone.
  function resolveConversionExample(batch,spec,anchor) {
    const previous = obj(anchor) && issued.get(anchor);
    if (!previous || previous.batch !== batch) return null;
    const model = openingKillConversion(batch,spec);
    const known = model.cohorts.flatMap(x=>x.examples).filter(example =>
      ["groupId","captureIndex","sourceOrdinal","roundNumber","outcome"].every(k=>example[k] === anchor[k]) &&
      ["opener","result"].every(k=>example[k].tick === anchor[k]?.tick && example[k].momentId === anchor[k]?.momentId));
    if (known.length !== 1) return null;
    const example = known[0];
    const captures = batch.groups.find(g=>g.id===example.groupId)?.captures;
    const rows = captures?.[example.captureIndex]?.report?.rounds;
    const row = rows?.find(r=>r.sourceOrdinal===example.sourceOrdinal && r.round===example.roundNumber);
    if (!row || row !== previous.row) return null;
    const get = k => row.moments.find(m=>m.tick===example[k].tick && m.id===example[k].momentId);
    return {round:row, opener:get("opener"), result:get("result")};
  }
  return Object.freeze({openingKillConversion,tacticalCohorts,scopedRoundCohorts,resolveConversionExample});
});
