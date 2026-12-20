/* A local, plain-text formatter, deliberately independent of the page, parser
 * and clipboard. It never reads DOM state, files, browser storage or network.
 *
 * buildPrepBrief({
 *   map: "de_dust2", team: "Recorded team label", side: "CT",
 *   phase: "regulation_pistol",
 *   sample: {kind: "recorded", recordings: 4, distinctMapMatches: null,
 *            snapshotSeconds: 5},
 *   coverage: {eligible: 4, classified: 3, unknown: 1},
 *   patterns: [
 *     {observations: 2, positions: [{place: "Mid Doors", players: 2}, ...],
 *      support: {recording: 1, round: 13, tick: 114512, clock: "demo"}},
 *     {observations: 1, positions: [...],
 *      support: {recording: 3, round: 1, tick: 2632, clock: "demo"}}
 *   ]
 * }) -> string.
 *
 * Caller supplies a single already-reviewed map/team/side/phase/window cohort.
 * Eligible observations are split into classified and unknown. Patterns are
 * complete, mutually exclusive five-player setups; their counts sum to
 * classified. Do not include zero-count rows or merge aliases. The safe
 * support pointer is an ordinal in the *current* recording list, not a path,
 * filename, public URL, match ID, or shareable replay link. A second distinct
 * classified pattern can refute the highlighted setup with its own pointer.
 *
 * If the current recording list preserves gaps from exclusions, pass
 * sample.recordingOrdinals (unique positive integers, length equal to
 * recordings). Otherwise valid pointers range from 1 to recordings.
 * Supply distinctMapMatches only after verifying played-map identities (an
 * exact file digest alone does not count). Pistol pointers are R1/R13 only;
 * the formatter never derives economy phases, clocks, team aliases or sample
 * coverage from provenance. Extra fields are not consulted or copied.
 */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  } else {
    root.BobbyPrepBrief = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function () {
  "use strict";

  // Labels only. This table does not enable parsing or projection for any map.
  const maps = new Map([
    ["de_dust2", "Dust II"], ["de_mirage", "Mirage"], ["de_ancient", "Ancient"],
    ["de_anubis", "Anubis"], ["de_cache", "Cache"]
  ]);
  const phases = new Map([
    ["regulation_pistol", "pistol"],
    ["regulation_buy", "regulation non-pistol"],
    ["full_buy", "full buy"], ["force_buy", "force buy"], ["eco", "eco"]
  ]);

  function invalid() {
    throw new TypeError("The prep brief needs a consistent selected cohort and classified coverage.");
  }

  function object(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function integer(value, lo, hi) {
    return Number.isSafeInteger(value) && value >= lo && value <= hi;
  }

  function display(text, limit) {
    if (typeof text !== "string" || text.length === 0 || text.length > limit) return null;
    // This is a narrow display-label grammar, not a secret-redaction service.
    // Reject controls, bidi, newlines and separators even before normalization.
    if (/[\p{C}\p{Zl}\p{Zp}]/u.test(text)) return null;
    const clean = text.normalize("NFKC").replace(/ +/g, " ").trim();
    if (clean.length > limit || !/^[\p{L}\p{N}][\p{L}\p{N}\p{M} &'’-]*$/u.test(clean)) return null;
    if (/(?:[\p{L}\p{N}]{17,}|[0-9]{7,})/u.test(clean) ||
        /(?:^|[ &'-])(?:token|steamid|apikey|password)(?:$|[ &'-])/iu.test(clean) ||
        /^(?:sk|ghp|github-pat|xox[baprs])-/i.test(clean) ||
        /^(?:eyJ|bearer[ ])/i.test(clean)) return null;
    return clean;
  }

  function pin(value, recordingOrdinals, phase) {
    if (!object(value) || value.clock !== "demo" ||
        !recordingOrdinals.has(value.recording) ||
        !integer(value.round, 1, 24) ||
        !integer(value.tick, 0, 2147483647)) return null;
    const pistolRound = value.round === 1 || value.round === 13;
    if (pistolRound !== (phase === "regulation_pistol")) return null;
    const ordinal = String(value.recording).padStart(2, "0");
    return {
      key: value.recording + ":" + value.round,
      text: "Recording " + ordinal + " · R" + value.round + " · demo tick " + value.tick
    };
  }

  function compareText(left, right) {
    return left < right ? -1 : left > right ? 1 : 0;
  }

  function setup(value, recordingOrdinals, phase) {
    if (!object(value) || !integer(value.observations, 1, 100000) ||
        !Array.isArray(value.positions) || !integer(value.positions.length, 1, 5)) invalid();
    const sorted = [];
    const names = new Set();
    let players = 0;
    for (const row of value.positions) {
      if (!object(row) || typeof row.place !== "string" ||
          !integer(row.place.length, 1, 256) || !integer(row.players, 1, 5) ||
          names.has(row.place)) invalid();
      names.add(row.place);
      players += row.players;
      sorted.push({raw: row.place, label: display(row.place, 36), players: row.players});
    }
    if (players !== 5) invalid();
    // Sort for stable identity, without case folding or joining aliases.
    sorted.sort((a, b) => compareText(a.raw, b.raw));
    const labels = new Set(sorted.map(row => row.label));
    return {
      key: JSON.stringify(sorted.map(row => [row.raw, row.players])),
      observations: value.observations,
      label: labels.size === sorted.length && !labels.has(null)
        ? sorted.map(row => row.players + " " + row.label).join(" / ") : null,
      support: pin(value.support, recordingOrdinals, phase)
    };
  }

  // Optional additive tactical section. All copied fields are a bounded
  // projection of a verified map/team/side scope, never player names or paths.
  function buildTacticalPrepBrief(value) {
    if (!object(value) || !maps.has(value.map) || !["CT","T"].includes(value.side) ||
        !["regulation","regulation_pistol","regulation_buy"].includes(value.phase) ||
        !Array.isArray(value.cohorts) || value.cohorts.length > 24) return "";
    const head = [maps.get(value.map),display(value.team,56) || "Selected team",value.side + " " +
      (value.phase === "regulation" ? "regulation" : phases.get(value.phase))].join(" | ");
    const lines = [];
    function labels(rows, limit, total = null) {
      if (!Array.isArray(rows) || rows.length > 24) return [];
      const out = [], seen = new Set();
      for (const row of rows) {
        const label = display(row?.label,64);
        if (!label || seen.has(label) || !integer(row.count,1,limit)) return [];
        seen.add(label);
        out.push({label,count:row.count});
      }
      if (total !== null && out.reduce((n,row)=>n+row.count,0) > total) return [];
      return out.slice(0,3);
    }
    for (const [i,c] of value.cohorts.entries()) {
      if (!["eligible","known","partial","unknown","sourceGroups","partialSourceGroups"].every(k=>integer(c?.[k],0,120)) ||
          c.eligible !== c.known + c.partial + c.unknown || !c.eligible || !c.sourceGroups ||
          c.sourceGroups > c.eligible || c.partialSourceGroups > c.sourceGroups ||
          typeof c.patchVersion !== "string" || !/^[0-9]{4,9}$/.test(c.patchVersion)) return "";
      const builds=Array.isArray(c.buildCoverage) ? c.buildCoverage : [{build:c.patchVersion,eligible:c.eligible}];
      if (!builds.length || builds.length>24 || new Set(builds.map(b=>b?.build)).size!==builds.length ||
          builds.some(b=>typeof b?.build!=="string" || !/^[0-9]{4,9}$/.test(b.build) ||
            !integer(b.eligible,1,c.eligible)) || builds.reduce((n,b)=>n+b.eligible,0)!==c.eligible) return "";
      const plays = labels(c.patterns,c.known,c.known);
      const pushes = labels(c.aggression,c.eligible);
      if (!plays.length && !pushes.length) continue;
      lines.push("Lineup " + (i+1) + " · " + c.eligible +
        " eligible rounds · " + c.known + " classified · " + c.partial + " partial · " + c.unknown + " unknown.");
      for (const p of plays) lines.push(p.label + ": " + p.count + " observed " + (p.count === 1 ? "round" : "rounds") + ".");
      for (const a of pushes) lines.push("Early aggression example: " + a.label + " · " + a.count +
        " verified " + (a.count === 1 ? "round" : "rounds") + ".");
      lines.push("Build coverage: " + builds.map(b=>b.build+" ("+b.eligible+" eligible)").join(", ") + ".");
      if (c.partialSourceGroups) lines.push(c.partialSourceGroups + " source groups with incomplete recording coverage.");
    }
    const r = value.round;
    function pointer(p) {
      if (!object(p) || p.clock !== "demo" || !integer(p.recording,1,5) ||
          !integer(p.round,1,24) || !integer(p.tick,0,0x7fffffff) ||
          !integer(p.elapsedTenths,0,5000)) return null;
      if (value.phase !== "regulation") {
        if ([1,13].includes(p.round) !== (value.phase === "regulation_pistol")) return null;
      }
      return "Recording " + String(p.recording).padStart(2,"0") + " · R" + p.round + " · +" +
        (p.elapsedTenths/10).toFixed(1) + " s · demo tick " + p.tick;
    }
    const call = display(r?.label,64), proof = pointer(r?.pin);
    const push = display(r?.aggression?.label,64), pushProof = pointer(r?.aggression?.pin);
    if (call && proof) lines.push("Selected round: " + call + " · " + proof + ".");
    if (push && pushProof) lines.push("Selected round early aggression: " + push + " · " + pushProof + ".");
    if (!lines.length) return "";
    return [head,"Verified tactics",...lines,
      "Only aligned historical cohorts and observed rounds are described. Missing evidence does not mean no play."].join("\n");
  }

  // The 5-minute card and clipboard use exactly the same scoped observations.
  // Only the trusted local aggregator may project its already-validated counts.
  function buildFiveMinuteScoutBrief(summary,ordinal) {
    const api = typeof module === "object" && module?.exports ? require("./scout-brief.js") : globalThis.BobbyScoutBrief;
    const view = api?.textSections(summary,ordinal);
    const scope = view?.scope;
    if (!scope || !maps.has(scope.mapKey) || !["CT","T"].includes(scope.side) ||
        !["pistols","regulation"].includes(scope.mode) || !integer(view.eligible,1,120) ||
        !Array.isArray(view.sections) || view.sections.length>18) return "";
    const clean = value => typeof value === "string" && value.length>0 && value.length<=260 &&
      !/[\p{C}\p{Zl}\p{Zp}]/u.test(value) && !/(?:\\|\/[^ 0-9]|\.(?:dem|zst)\b|\b[0-9]{8,}\b)/iu.test(value);
    const groups = ["Playbook by Buy","AWP Tendencies","Opening Duels","Tempo & Lurk","Early Aggression",
      "Solo Anchors & Rotations","Retake & Save Signals","Post-Plant Habits","Opening Utility"];
    const lines=["CS2.AI 5-MIN SCOUT BRIEF — "+(display(scope.team,56) || "Selected team")+" ("+
      maps.get(scope.mapKey)+" · "+scope.side+" · "+view.eligible+" "+(view.eligible===1?"round":"rounds")+")"];
    if (view.splitByLineupOrBuild && integer(view.ordinal,1,120))
      lines.push("Lineup "+view.ordinal+"; other lineups are not pooled.");
    for (const group of groups) {
      const sections=view.sections.filter(line=>line.group===group && clean(line.label) && clean(line.body));
      if (!sections.length) continue;
      lines.push(group+":");
      for (const line of sections) lines.push("  - "+line.label+": "+line.body);
      if (group==="Post-Plant Habits" && scope.side==="T") lines.push(api.postureMethod);
    }
    if (lines.length < (view.splitByLineupOrBuild ? 4 : 3)) return "";
    const coverage=view.coverage.filter(clean);
    if (coverage.length) lines.push("Coverage: "+coverage.join("; ")+". Missing evidence is not a negative observation.");
    return lines.join("\n");
  }

  function buildPrepBrief(input) {
    if (!object(input) || !maps.has(input.map) || !phases.has(input.phase) ||
        (input.side !== "CT" && input.side !== "T")) invalid();
    const {sample, coverage} = input;
    if (!object(sample) || (sample.kind !== "recorded" && sample.kind !== "synthetic") ||
        !integer(sample.recordings, 1, 1000) ||
        !(sample.distinctMapMatches == null || integer(sample.distinctMapMatches, 1, sample.recordings)) ||
        !integer(sample.snapshotSeconds, 0, 300)) invalid();
    if (!object(coverage) || !integer(coverage.eligible, 0, 100000) ||
        !integer(coverage.classified, 0, coverage.eligible) ||
        !integer(coverage.unknown, 0, coverage.eligible) ||
        coverage.eligible !== coverage.classified + coverage.unknown ||
        !Array.isArray(input.patterns) ||
        !integer(input.patterns.length, 0, Math.min(1000, coverage.classified))) invalid();

    let recordingOrdinals;
    if (sample.recordingOrdinals === undefined) {
      recordingOrdinals = new Set(Array.from({length: sample.recordings}, (_, index) => index + 1));
    } else {
      if (!Array.isArray(sample.recordingOrdinals) ||
          sample.recordingOrdinals.length !== sample.recordings) invalid();
      recordingOrdinals = new Set();
      for (const ordinal of sample.recordingOrdinals) {
        if (!integer(ordinal, 1, 100000) || recordingOrdinals.has(ordinal)) invalid();
        recordingOrdinals.add(ordinal);
      }
    }
    const patterns = [];
    const keys = new Set();
    const pins = new Map();
    let total = 0;
    for (const row of input.patterns) {
      const observed = setup(row, recordingOrdinals, input.phase);
      if (keys.has(observed.key)) invalid();
      keys.add(observed.key);
      total += observed.observations;
      patterns.push(observed);
      if (observed.support) {
        const key = observed.support.key;
        pins.set(key, (pins.get(key) || 0) + 1);
      }
    }
    if (total !== coverage.classified) invalid();
    patterns.sort((a, b) => b.observations - a.observations || compareText(a.key, b.key));

    const lines = [];
    if (sample.kind === "synthetic") lines.push("Synthetic example · not match data");
    const tactics = sample.kind === "recorded" && input.tactics?.map === input.map &&
      input.tactics?.side === input.side && input.tactics?.team === input.team ?
      buildTacticalPrepBrief(input.tactics) : "";
    if (tactics) lines.push(tactics,"","Position notes");
    lines.push(maps.get(input.map) + " | " + (display(input.team, 56) || "Selected team") +
               " | " + input.side + " " + phases.get(input.phase));
    lines.push(coverage.eligible + " eligible round observations · " + coverage.classified +
               " classified · " + coverage.unknown + " unclassified");
    lines.push(sample.recordings + (sample.recordings === 1 ? " recording" : " recordings") +
      (sample.distinctMapMatches == null ? " · Match deduplication not verified" :
        " · " + sample.distinctMapMatches + (sample.distinctMapMatches === 1
          ? " verified distinct map played" : " verified distinct maps played")));
    lines.push("Setup snapshot at +" + sample.snapshotSeconds + " s from freeze end.");

    const [top, runnerUp] = patterns;
    if (!top) {
      lines.push("No verified setup in this sample.");
      return lines.join("\n");
    }
    if (coverage.classified === 1 && top.label !== null && top.support) {
      lines.push("Single observed setup: " + top.label + " · Not a tendency.");
      lines.push("Evidence: " + top.support.text + ".");
      return lines.join("\n");
    }
    if (top.observations < 2 || (runnerUp && runnerUp.observations === top.observations)) {
      lines.push("No clear repeated setup in this sample.");
      return lines.join("\n");
    }
    if (top.label === null) {
      lines.push("The most-observed setup contains a position label that was omitted.");
      return lines.join("\n");
    }
    if (patterns.slice(1).some(row => row.label === top.label)) {
      lines.push("Different recorded setups have the same display labels; no repeat is stated.");
      return lines.join("\n");
    }
    lines.push("Most observed: " + top.label + " · " + top.observations +
               " of " + coverage.classified + " classified.");
    const safeSupport = pattern => pattern.support && pins.get(pattern.support.key) === 1
      ? pattern.support.text : null;
    const example = safeSupport(top);
    lines.push(example ? "Evidence: " + example + "." : "Exact evidence pin unavailable.");
    const exception = patterns.slice(1).find(row => row.label !== null && safeSupport(row));
    if (exception) {
      lines.push("Example exception: " + exception.label + " · " + safeSupport(exception) + ".");
    } else if (runnerUp) {
      lines.push("Other classified setups occurred; no exact exception pin is available to copy.");
    }
    return lines.join("\n");
  }

  // Independent +5 s loadout formatting. The original pistol contract above
  // remains unchanged; the workbench passes only a safe numeric projection.
  const buildLoadoutPrepBrief = (() => {
    const MAPS = new Map([
      ["de_dust2", ["Dust II",
        "ARamp BDoors BombsiteA BombsiteB CTMid CTSpawn Catwalk ExtendedA LongA LongDoors LowerTunnel MidDoors Middle OutsideLong OutsideTunnel ShortStairs TSpawn TopofMid TunnelStairs UnderA UpperTunnel"]],
      ["de_mirage", ["Mirage",
        "Apartments BackAlley BombsiteA BombsiteB CTSpawn Catwalk Connector House Jungle Ladder Middle PalaceAlley PalaceInterior Scaffolding Shop SideAlley SnipersNest Stairs TRamp TSpawn TopofMid Truck Underpass"]],
      ["de_ancient", ["Ancient",
        "Alley BombsiteA BombsiteB CTSpawn House MainHall Middle Outside Ramp Ruins SideEntrance SideHall TSideLower TSideUpper TSpawn Tunnel Water"]],
      ["de_cache", ["Cache",
        "ABoost AHalls AMain AStairs BHalls BMain Bear BombsiteA BombsiteB Boost BusStop CTLane CTSpawn Catwalk Checkers Connector ElectricalBox ForkLift Garage Headshot Heaven Highway Ladder Lockers LongA Mid MidRoof OutsideA OutsideB Quad Rafters Red Sandbags Squeaky SunRoom TSpawn TTruck TYard Toxic TreeRoom Truck Useless Vents"]],
      ["de_anubis", ["Anubis",
        "Alley BackofB BombsiteA BombsiteB Bricks Bridge CTSideUpper CTSpawn Canal Connector Fountain Heaven LowerTunnel Main MidDoors Middle OutsideLong PalaceInterior Ruins SnipersNest Street TSideUpper TSpawn TStairs Tunnel TunnelStairs Walkway"]],
    ]);
    const GEARS = new Map([["full", "Rifle-heavy"], ["strict_eco", "Minimal kit"], ["mixed", "Mixed kit"]]);
    const DISPLAY = new Map([
      ["BombsiteA", "A Site"], ["BombsiteB", "B Site"], ["TopofMid", "Top Mid"],
      ["Middle", "Mid"], ["TRamp", "T Ramp"], ["BackofB", "Back of B"],
    ]);
    const MAX_RECORDINGS = 5;
    const MAX_BUY_ROUNDS = 22 * MAX_RECORDINGS;
    const MAX_TICK = 2147483647;

    const integer = (n, lo, hi) => Number.isSafeInteger(n) && lo <= n && n <= hi;
    const obj = value => value !== null && typeof value === "object" && !Array.isArray(value);
    const lexical = (a,b) => a < b ? -1 : a > b ? 1 : 0;
    const invalid = () => { throw new TypeError("The loadout brief requires one verified recorded scope and consistent coverage."); };

    function positionLabel(raw, allowed) {
      if (!allowed.has(raw)) return null;
      return DISPLAY.get(raw) || raw.replace(/([A-Z])([A-Z][a-z])/g, "$1 $2").replace(/([a-z])([A-Z])/g, "$1 $2");
    }

    function cleanPin(pin, ordinals) {
      if (!obj(pin) || !ordinals.has(pin.recording) || pin.clock !== "demo" ||
          !integer(pin.round, 2, 24) || pin.round === 13 || !integer(pin.tick, 0, MAX_TICK) ||
          !integer(pin.freezeTick, 0, MAX_TICK) || ![64,128].includes(pin.tickRate) ||
          pin.tick !== pin.freezeTick + 5*pin.tickRate ||
          !integer(pin.scoreEndTick, pin.tick+1, MAX_TICK)) return null;
      const {recording, round, tick} = pin;
      return {key: recording+":"+round, recording, round, tick,
        text: "Recording " + String(recording).padStart(2,"0") + " · R" + round + " · demo tick " + tick};
    }

    function readPattern(row, ordinals, allowed) {
      if (!obj(row) || !integer(row.observations, 1, MAX_BUY_ROUNDS) ||
          !integer(row.recordings, 1, Math.min(row.observations, ordinals.size)) ||
          !Array.isArray(row.positions) || !integer(row.positions.length, 1, 5) ||
          !Array.isArray(row.proofs) || row.proofs.length > row.observations) invalid();
      const names = new Set();
      let players = 0;
      const parts = [];
      for (const place of row.positions) {
        if (!obj(place) || typeof place.nativeCallout !== "string" ||
            !integer(place.nativeCallout.length, 1, 128) || names.has(place.nativeCallout) ||
            !integer(place.count, 1, 5)) invalid();
        const {nativeCallout, count} = place;
        names.add(nativeCallout);
        players += count;
        parts.push({nativeCallout, count, display:positionLabel(nativeCallout, allowed)});
      }
      if (players !== 5) invalid();
      parts.sort((a,b)=>lexical(a.nativeCallout,b.nativeCallout));
      const labels = new Set(parts.map(p=>p.display));
      const label = labels.size === parts.length && !labels.has(null)
        ? parts.map(p=>p.count+" "+p.display).join(" / ") : null;
      const proofs = row.proofs.map(pin=>cleanPin(pin,ordinals)).filter(Boolean)
        .sort((a,b)=>a.recording-b.recording || a.round-b.round || a.tick-b.tick);
      return {observations:row.observations, recordings:row.recordings, label, proofs,
        key:JSON.stringify(parts.map(place=>[place.nativeCallout,place.count]))};
    }

    /**
     * scope = {kind:"recorded",mapKey,side,kit}; the exact recorded team was
     * selected upstream. No team label appears in the rendered text.
     * sample = {recordingOrdinals:[..],partialRecordings,unresolvedExcluded}
     * coverage = {gearEligible,gearReadable,gearUnknown,
     *             kitEligible,kitSetupVerified,kitSetupUnknown}
     * patterns = [{observations, recordings, positions:[{nativeCallout,count}],
     *              proofs:[{recording,round,tick,freezeTick,scoreEndTick,tickRate,clock:"demo"}]}]
     * Pattern counts cover every classified row; proofs may be missing.
     * A proof must already be bound to the selected original capture + exact
     * round by the caller. The renderer checks arithmetic and rejects collisions.
     * No raw recording names, original IDs, player fields, links, or free text.
     */
    function buildLoadoutPrepBrief(input) {
      if (!obj(input) || !obj(input.scope) || !obj(input.sample) || !obj(input.coverage)) invalid();
      const {scope, sample, coverage} = input;
      const map = MAPS.get(scope.mapKey), gear = GEARS.get(scope.kit);
      if (scope.kind !== "recorded" || !map || !gear || !["CT","T"].includes(scope.side) ||
          !Array.isArray(sample.recordingOrdinals) || !integer(sample.recordingOrdinals.length, 1, MAX_RECORDINGS)) invalid();
      if (sample.recordingOrdinals.some(n=>!integer(n,1,MAX_RECORDINGS))) invalid();
      const ordinals = new Set(sample.recordingOrdinals);
      if (ordinals.size !== sample.recordingOrdinals.length || !integer(sample.partialRecordings,0,ordinals.size) ||
          !integer(sample.unresolvedExcluded,0,MAX_RECORDINGS)) invalid();

      const {gearEligible,gearReadable,gearUnknown,kitEligible,kitSetupVerified,kitSetupUnknown} = coverage;
      if (![gearEligible,gearReadable,gearUnknown,kitEligible,kitSetupVerified,kitSetupUnknown]
          .every(n=>integer(n,0,MAX_BUY_ROUNDS)) ||
          gearEligible !== gearReadable+gearUnknown || kitEligible < 1 || kitEligible > gearReadable ||
          kitEligible !== kitSetupVerified+kitSetupUnknown || !Array.isArray(input.patterns) ||
          input.patterns.length > kitSetupVerified) invalid();

      const allowlist = new Set(map[1].split(" "));
      const patterns = Array.from(input.patterns, row=>readPattern(row,ordinals,allowlist));
      if (patterns.reduce((n,row)=>n+row.observations,0)!==kitSetupVerified ||
          new Set(patterns.map(row=>row.key)).size !== patterns.length) invalid();
      patterns.sort((a,b)=>b.observations-a.observations || lexical(a.key,b.key));

      const claims = new Map(), labels = new Map();
      for (const row of patterns) {
        if (row.label) labels.set(row.label, (labels.get(row.label)||0)+1);
        for (const proof of row.proofs) {
          if (!claims.has(proof.key)) claims.set(proof.key,new Set());
          claims.get(proof.key).add(JSON.stringify([row.key,proof.tick]));
        }
      }
      const proved = patterns.map(row=>({...row, proof:row.label && labels.get(row.label)===1
        ? row.proofs.find(pin=>claims.get(pin.key).size===1) : null})).filter(row=>row.proof);
      const [top,runner] = patterns;
      const leadProved = proved.find(row=>row.key===top?.key);
      const tied = top && runner?.observations===top.observations;
      const unknownCouldTie = top && kitSetupUnknown > 0 && top.observations <= (runner?.observations || 0)+kitSetupUnknown;
      const first = leadProved || proved[0];
      const other = first && proved.find(row=>row.key!==first.key && row.proof.key!==first.proof.key);
      const lines = [
        map[0]+" | Selected team "+scope.side+" | "+gear,
        "Freeze-end gear: "+gearReadable+"/"+gearEligible+" readable ("+gearUnknown+" unknown).",
        "+5 s setups: "+kitSetupVerified+"/"+kitEligible+" verified ("+kitSetupUnknown+" unknown).",
      ];
      if (first) {
        const type = leadProved && !tied && !unknownCouldTie && leadProved.observations>1 ? "Most observed"
          : tied && first.observations===top.observations ? "Example (tie)" : unknownCouldTie ? "Example (lead uncertain)"
          : first.observations===1 ? "One verified example" : "Verified example";
        lines.push(type+": "+first.label+" · "+first.observations+"/"+kitSetupVerified+" verified"+
          (first.observations>1 && first.recordings===1 ? " from one recording" : "")+
          " · "+first.proof.text+".");
        if (other) lines.push("Alternative: "+other.label+" · "+other.proof.text+".");
      } else lines.push(kitSetupVerified ? "No exact, copy-safe example available." : "No verified +5 s setup.");
      const context = ordinals.size+" recording"+(ordinals.size===1?"":"s")+
        (sample.partialRecordings ? " ("+sample.partialRecordings+" partial)" : "")+
        (sample.unresolvedExcluded ? "; "+sample.unresolvedExcluded+" unresolved group"+
          (sample.unresolvedExcluded===1?"":"s")+" excluded." : ".");
      lines.push(context+" Source rounds, not unique matches. Observed gear and positions, not calls. Replay refs are local.");
      return Object.freeze({text:lines.join("\n"),hasExactExample:Boolean(first)});
    }

    return buildLoadoutPrepBrief;
  })();

  return Object.freeze({buildPrepBrief, buildLoadoutPrepBrief, buildTacticalPrepBrief, buildFiveMinuteScoutBrief});
});
