/* Observed freeze-end loadout × exact +5 native positions. No network or replay I/O. */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  } else {
    root.BobbyOpeningLoadout = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function () {
"use strict";
const RULESET = "freeze-loadout-v1";
const METHOD = "exact-plus-five-native-callout-multiset-v1";
const LABELS = Object.freeze({full:"Rifle-heavy", strict_eco:"Minimal kit", mixed:"Mixed kit", unknown:"Loadout unknown"});
const SIDES = ["CT", "T"];
const PISTOLS = [1,13];
const SHA = /^[a-f0-9]{64}$/;
const name = s => typeof s === "string" && s.trim() === s && s.length > 0 && s.length <= 128;
const eq = (a,b) => a.length === b.length && a.every((x,i) => x === b[i]);
const tick = n => Number.isSafeInteger(n) && n >= 0 && n <= 0x7fffffff;
const intIn = (n,max) => Number.isInteger(n) && n >= 0 && n <= max;
const lexical = (a,b) => a < b ? -1 : a > b ? 1 : 0;
const digest = r => typeof r?.demoSha256 === "string" && SHA.test(r.demoSha256) &&
  r.recording?.sha256 === r.demoSha256 ? r.demoSha256 : null;
const sideOk = s => SIDES.includes(s);
const increment = (o,k) => {o[k] = (o[k] || 0)+1;};
const knownTeam = v => name(v) && !/\(name unavailable\)$/.test(v);
const knownSpec = s => knownTeam(s?.team) && sideOk(s?.side) && typeof s?.mapKey === "string" && /^de_[a-z0-9_]+$/.test(s.mapKey);
const obj = v => v && typeof v === "object" && !Array.isArray(v);

function recordingCoverage(r) {
  const transport = r?.recording?.roundCoverage, client = r?.roundCoverage;
  if (transport && client && (transport.state !== client.state || transport.complete !== client.complete ||
      !Array.isArray(transport.returnedRoundNumbers) || !Array.isArray(client.returnedRoundNumbers) ||
      !eq(transport.returnedRoundNumbers,client.returnedRoundNumbers))) return null;
  return client ?? transport;
}

function validCapture(r,mapKey) {
  const rounds = r?.rounds, cover = recordingCoverage(r);
  return digest(r) !== null && r.mode === "regulation" && r.mapKey === mapKey && r.recording?.mapKey === mapKey &&
    Array.isArray(rounds) && rounds.length > 0 && rounds.length <= 24 &&
    Array.isArray(cover?.returnedRoundNumbers) && cover.returnedRoundNumbers.length === rounds.length &&
    cover.returnedRoundNumbers.every((n,i)=>n===i+1 && rounds[i]?.round===n) &&
    ["complete","partial","unverified"].includes(cover.state) && (cover.state === "complete") === cover.complete;
}

function nativeRound(row,report,n,previous) {
  const s = row?.source;
  const nativeId = Object.hasOwn(row || {}, "nativeRoundId") ? row.nativeRoundId :
    row?.evidenceKind === "recorded" ? null : row?.id;
  const phase = PISTOLS.includes(n) ? "regulation_pistol" : "regulation_buy";
  if (!obj(s) || nativeId !== `${report.demoSha256}:r${n}` || s.demoSha256 !== report.demoSha256 ||
      s.mapName !== report.mapKey || s.parser !== "demoparser2" || s.tickClock !== "demo" || s.reportMode !== "regulation" ||
      s.roundNumber !== n || s.roundPhase !== phase || s.regulationHalf !== (n < 13 ? 1 : 2) ||
      ![s.liveMatchStartTick,s.roundStartTick,s.freezeEndTick,s.roundEndTick].every(tick) ||
      s.roundStartTick < s.liveMatchStartTick - 2 || s.roundStartTick >= s.freezeEndTick ||
      s.freezeEndTick >= s.roundEndTick || s.scoreEndTick !== s.roundEndTick ||
      s.sourceRoundEvidence?.completedBeforeFreeze !== n - 1 ||
      (previous && (s.liveMatchStartTick !== previous.liveMatchStartTick || s.roundStartTick <= previous.roundEndTick))) return null;
  return s;
}

function historical(row,spec) {
  const options = row.teamOptions, roster = row.roster;
  if (!Array.isArray(options) || options.length !== 2 || SIDES.some(side=>options.filter(v=>v?.side===side).length!==1) ||
      !Array.isArray(roster) || roster.length > 10 || roster.some(p=>!name(p?.id) || !sideOk(p.side)) ||
      new Set(roster.map(p=>p.id)).size !== roster.length) return {reason:"historical_side_unverified"};
  const views = options.filter(v=>v.team===spec.team);
  const named = side => new Set(roster.filter(p=>p.side===side && knownTeam(p.team)).map(p=>p.team));
  if (!views.length) {
    return {reason:SIDES.some(side=>named(side).has(spec.team)) ? "historical_side_unverified" : "team_not_recorded"};
  }
  if (views.length !== 1) return {reason:"historical_side_unverified"};
  const view = views[0], other = view.side === "CT" ? "T" : "CT";
  const sideNames = named(view.side);
  if (sideNames.size !== 1 || !sideNames.has(spec.team) || named(other).has(spec.team))
    return {reason:"historical_side_unverified"};
  if (view.side !== spec.side) return {reason:"other_historical_side"};
  return {view, rosterIds:new Set(roster.filter(p=>p.side===spec.side).map(p=>p.id))};
}

function loadout(row,s,side,rosterIds) {
  const e = row.economy, u = e?.sides?.[side];
  const unknown = reason => ({class:"unknown", reason, sampleTick:null});
  if (!e || e.snapshotStatus === "unavailable") return unknown("freeze_inventory_unavailable");
  if (e.ruleset !== RULESET || e.source !== "demoparser2.parse_ticks" || e.tickClock !== "demo" ||
      e.phase !== "regulation_buy" || e.sampleTick !== s.freezeEndTick || e.snapshotStatus !== "read" ||
      e.intentInferred !== false || u?.side !== side) return unknown("freeze_inventory_unverified");
  if (u.classification === "unknown" && u.coverage === "incomplete") return unknown("incomplete_freeze_loadout");
  const label = u.classification, c = u.counts;
  if (!["full","strict_eco","mixed"].includes(label) || u.coverage !== "complete" || u.reason !== null ||
      !obj(c) || rosterIds.size !== 5 || [c.rosterPlayers,c.observedPlayers,c.completePlayers].some(n=>n!==5) ||
      ![c.armoredRiflesOrHeavySnipers,c.armorPlayers,c.helmetPlayers,c.kitPlayers].every(n=>intIn(n,5)) ||
      !intIn(c.grenades,100) || c.armoredRiflesOrHeavySnipers > c.armorPlayers || c.helmetPlayers > c.armorPlayers ||
      (side === "T" && c.kitPlayers !== 0) || (label === "full") !== (c.armoredRiflesOrHeavySnipers >= 4) ||
      (label === "strict_eco" && (c.armorPlayers || c.kitPlayers || c.helmetPlayers || c.grenades>1)))
    return unknown("freeze_inventory_unverified");
  return {class:label, reason:null, sampleTick:e.sampleTick};
}

function setup(row,s,view,rosterIds) {
  const unknown = reason => ({key:null, places:null, reason, pin:null});
  if (![64,128].includes(s.tickRate) || s.clockCheck !== "same_rate") return unknown("plus5_clock_unverified");
  const target = s.freezeEndTick + 5 * s.tickRate, id = `tick-${target}`;
  if (target >= s.roundEndTick) return unknown("no_live_plus5_sample");
  if (s.snapshotTick !== target || row.openingMoment !== id || !Array.isArray(row.moments)) return unknown("plus5_pin_unverified");
  const pins = row.moments.filter(p=>p?.id===id || p?.tick===target);
  if (pins.length!==1 || pins[0].id!==id || pins[0].tick!==target || !Array.isArray(pins[0].players))
    return unknown("plus5_pin_unverified");
  const players = pins[0].players.filter(p=>p?.side===view.side || rosterIds.has(p?.id));
  if (view.known !== true || rosterIds.size!==5 || players.length!==5 || new Set(players.map(p=>p.id)).size!==5 ||
      players.some(p=>p.side!==view.side || !rosterIds.has(p.id) || p.isAlive!==true || !name(p.nativeCallout) ||
                    !obj(p.world) || ![p.world.x,p.world.y,p.world.z].every(Number.isFinite)))
    return unknown("incomplete_plus5_native_labels");
  const counts = new Map();
  for (const {nativeCallout} of players) counts.set(nativeCallout,(counts.get(nativeCallout)||0)+1);
  // Use original native spellings and counts as the grouping identity. Local
  // polygons, viewer aliases, player roles, and player order never affect it.
  const entries = [...counts.entries()].sort(([a],[b])=>lexical(a,b));
  const places = entries.map(([nativeCallout,count])=>({nativeCallout,count}));
  return {key:JSON.stringify(entries), places, reason:null, pin:{tick:target,momentId:id}};
}

function strongMatch(r) {
  const m = r?.strongMatchKey;
  return m?.verified === true && m.scope === "match-map" && name(m.authority) && name(m.id) ?
    JSON.stringify([r.mapKey,m.authority,m.id]) : null;
}

function empty(scopeValid) {
  return {scopeValid,ruleset:RULESET,setupMethod:METHOD,intentInferred:false,
    eligible:0,paired:0,loadoutUnknown:0,setupUnknown:0,bothUnknown:0,
    sources:{included:0,partial:0}, exclusions:Object.create(null), unknownReasons:Object.create(null), rows:[],
    buckets:Object.fromEntries(Object.entries(LABELS).map(([key,label])=>[key,
      {label,eligible:0,setupVerified:0,setupUnknown:0,leadingState:"no_examples",setups:[]}]))};
}

/** Aggregate a BobbyLibrary.assemble() result for exactly one recorded cohort.
 * A verified multi-capture group does not silently pick or merge alternate
 * views. Use a user-reviewed primary slot via options.primaryByGroup (Map).
 * Unresolved possible overlaps remain out of the analysis entirely.
 */
function openingSetupsByLoadout(batch,spec,{primaryByGroup=new Map()}={}) {
  const scopeValid = knownSpec(spec) && Array.isArray(batch?.groups);
  const result = empty(scopeValid);
  if (!scopeValid) return result;
  const seen = new Set(), grouped = new Map();
  for (const group of batch.groups) {
    if (group?.mapKey !== spec.mapKey || !Array.isArray(group.captures) || !name(group.id)) continue;
    if (group.requiresReview === true) {increment(result.exclusions,"possible_overlap_group");continue;}
    const slots=[], within=new Set();
    let unbound=0;
    for (const [index,slot] of group.captures.entries()) {
      const report=slot?.report, sha=digest(report);
      if (!sha) {unbound++;increment(result.exclusions,"unverified_recording");continue;}
      if (within.has(sha) || seen.has(sha)) {increment(result.exclusions,"decoded_alias");continue;}
      within.add(sha);
      slots.push({index,report,sha,valid:validCapture(report,spec.mapKey)});
    }
    if (!slots.length) continue;
    let primary=slots[0];
    if (slots.length > 1 || unbound > 0) {
      const strongKeys = slots.map(slot=>strongMatch(slot.report));
      if (unbound > 0 || group.verifiedMatch !== true || !strongKeys[0] || !eq(strongKeys,slots.map(()=>strongKeys[0]))) {
        increment(result.exclusions,"unverified_alternate_group");continue;
      }
      primary=slots.find(slot=>slot.index===primaryByGroup.get(group.id));
      if (!primary) {increment(result.exclusions,"verified_alternate_requires_primary");continue;}
    }
    if (!primary.valid) {increment(result.exclusions,"unverified_recording");continue;}
    for (const {sha} of slots) seen.add(sha);
    const {report,index}=primary;
    let previous=null, admitted=false;
    for (const [i,row] of report.rounds.entries()) {
      const s=nativeRound(row,report,i+1,previous);
      if (!s) {increment(result.exclusions,"invalid_regulation_prefix");break;}
      previous=s;
      const side=historical(row,spec);
      if (side.reason) {increment(result.exclusions,side.reason);continue;}
      if (s.roundPhase === "regulation_pistol") {increment(result.exclusions,"pistol_round");continue;}
      admitted=true;
      const kit=loadout(row,s,spec.side,side.rosterIds), positions=setup(row,s,side.view,side.rosterIds);
      const bucket=result.buckets[kit.class];
      const anchor={groupId:group.id,captureIndex:index,round:i+1};
      result.eligible++;
      bucket.eligible++;
      if (positions.pin) {
        bucket.setupVerified++;
        if (kit.class !== "unknown") result.paired++;
        const key=JSON.stringify([kit.class,positions.key]);
        if (!grouped.has(key)) grouped.set(key,{kit:kit.class,key:positions.key,places:positions.places,
          count:0,groups:new Set(),examples:[],patches:new Set()});
        const cluster=grouped.get(key);
        cluster.count++;
        cluster.groups.add(group.id);
        cluster.examples.push({...anchor,...positions.pin,freezeSampleTick:kit.sampleTick});
        if (name(s.patchVersion)) cluster.patches.add(s.patchVersion);
      } else {
        result.setupUnknown++;
        bucket.setupUnknown++;
        increment(result.unknownReasons,positions.reason);
      }
      if (kit.class === "unknown") {
        result.loadoutUnknown++;
        if (!positions.pin) result.bothUnknown++;
        increment(result.unknownReasons,kit.reason);
      }
      result.rows.push({...anchor,loadout:kit.class,loadoutReason:kit.reason,freezeSampleTick:kit.sampleTick,
        setup:positions.places,setupReason:positions.reason,setupPin:positions.pin});
    }
    if (admitted) {
      result.sources.included++;
      if (recordingCoverage(report).state !== "complete") result.sources.partial++;
    }
  }
  for (const cluster of grouped.values()) {
    const {kit,key,places,count,groups,examples,patches}=cluster;
    result.buckets[kit].setups.push({key,places,count,sourceGroups:groups.size,
      observedPatchVersions:[...patches].sort(lexical),examples});
  }
  for (const bucket of Object.values(result.buckets)) {
    const ranked=bucket.setups.sort((a,b)=>b.count-a.count || lexical(a.key,b.key));
    const [first,second]=ranked;
    if (!first) continue;
    bucket.leadingState=second?.count === first.count ? "tied_examples" : first.count === 1 ? "single_example" :
      first.sourceGroups === 1 ? "repeated_within_recording" : "repeated_across_recordings";
    bucket.unknownSetupCouldTieOrChangeTop = bucket.setupUnknown > 0 && first.count <= (second?.count || 0)+bucket.setupUnknown;
  }
  return result;
}

return Object.freeze({openingSetupsByLoadout});
});
