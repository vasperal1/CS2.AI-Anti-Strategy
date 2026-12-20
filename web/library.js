/* Local recording inventory. A SHA-256 match is file identity, not match identity. */
(function (root) {
  "use strict";

  // Web Crypto's digest reads a whole buffer. Check the size before reading,
  // and process files sequentially so a multi-file selection stays bounded.
  const MAX_HASH_BYTES = 128 * 1024 * 1024;
  const MAX_RECORDINGS = 5;
  // These limits apply before rendering or following another subdirectory.
  const MAX_FOLDER_ENTRIES = 160;
  const MAX_FOLDER_SCAN = 2000;
  const MAX_FOLDER_DEPTH = 8;

  // This script runs first, before dashboard code or the health request. The
  // launcher credential exists only inside this closure for this page instance.
  // It is never exposed as a property, logged, or written to browser storage.
  const localLauncherOrigin = root.location?.protocol === "http:" && root.location?.hostname === "127.0.0.1";
  const launcherToken = (() => {
    const location = root.location;
    if (!location?.hash) return null;
    const fragment = new URLSearchParams(location.hash.slice(1));
    if (!fragment.has("bobby_token")) return null;
    const values = fragment.getAll("bobby_token");
    fragment.delete("bobby_token");
    const remaining = fragment.toString();
    try {
      root.history.replaceState(root.history.state, "", location.pathname + location.search + (remaining ? "#" + remaining : ""));
    } catch {
      return null;
    }
    return localLauncherOrigin && values.length === 1 && /^[a-f0-9]{64}$/.test(values[0]) ? values[0] : null;
  })();
  let rememberedEnabled = false;
  const studioActions = new Set(["studio-catalog","studio-open","studio-list","studio-save","studio-delete","studio-export","studio-verdict-save","studio-codebook","studio-sprint","studio-refresh-player-states"]);

  function enableRemembered(health) {
    rememberedEnabled = Boolean(launcherToken && localLauncherOrigin && health?.ok === true &&
      health.api === "bobby-scout" && health.rememberedLibraryAvailable === true);
    return rememberedEnabled;
  }

  async function rememberedRequest(action, {signal, id, mode, data, keepalive, rawJson, archiveBlob} = {}) {
    const studio=studioActions.has(action);
    const dataset=["dataset-import","dataset-round","dataset-sets","dataset-export","dataset-inspect-set","dataset-delete","dataset-reset","dataset-clear-quarantine","dataset-review"].includes(action);
    if (!rememberedEnabled || !studio && !dataset && !["inventory","pick","disconnect","scout","start","job","open","state","storage","cleanup-preview","cleanup","optimize","review-queue","review-save","export-audit","diagnostics","identify-teams"].includes(action)) {
      throw new Error("Open CS2.AI from the local launcher to use a remembered folder.");
    }
    const options = {method: ["dataset-sets","dataset-export","dataset-inspect-set"].includes(action)?"GET":action==="dataset-delete"?"DELETE":"POST", credentials: "omit", cache: "no-store", redirect: "error", signal,
      headers: {"X-Bobby-Library-Token": launcherToken}};
    if (action === "scout") {
      if (typeof id !== "string" || !/^[a-f0-9]{32}$/.test(id)) throw new Error("Select a recording from the local folder list.");
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(mode === "regulation" ? {id, mode} : {id});
    }
    if ((action === "inventory" || action === "pick") && mode === "regulation")
      options.headers["X-Bobby-Scout-Mode"] = mode;
    if (["inventory","disconnect"].includes(action) && typeof data?.rootId==="string" &&
        (/^[0-9a-f]{32}$/.test(data.rootId) || action==="inventory" && data.rootId==="all")) {
      options.headers["Content-Type"]="application/json";
      options.body=JSON.stringify({rootId:data.rootId});
    } else if (action === "inventory" && typeof data?.includeSubfolders === "boolean") {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify({includeSubfolders:data.includeSubfolders});
    }
    if (studio || ["start","open","job","state","cleanup-preview","cleanup","review-queue","review-save","export-audit"].includes(action)) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(data || {id,mode});
    }
    if (action === "identify-teams") {
      if (typeof id!=="string" || !/^[a-f0-9]{32}$/.test(id)) throw new Error("Select a current recording from the local library.");
      options.headers["Content-Type"]="application/json";
      options.body=JSON.stringify({id});
    }
    if (action === "state" && keepalive) options.keepalive = true;
    if (action==="dataset-import") {
      const limit=32*1024*1024;
      if(archiveBlob instanceof Blob) {
        if(!archiveBlob.size || archiveBlob.size>limit)throw new Error("Choose a ZIP up to 32 MiB.");
        options.headers["Content-Type"]="application/zip";
        options.headers["X-Bobby-Dataset-Options"]=JSON.stringify(data);
        options.body=archiveBlob;
      } else {
        if(typeof rawJson!=="string" || !rawJson.length)throw new Error("Choose a JSON or ZIP file first.");
        options.headers["Content-Type"]="application/json";
        // Preserve original JSON for duplicate-key validation on the server.
        options.body=JSON.stringify(data).slice(0,-1)+',"payload":'+rawJson+'}';
        if(new TextEncoder().encode(options.body).byteLength>limit)
          throw new Error("This import exceeds the 32 MiB desktop limit.");
      }
    }
    if (["dataset-round","dataset-reset","dataset-clear-quarantine","dataset-review"].includes(action)) {
      options.headers["Content-Type"]="application/json";
      options.body=JSON.stringify(data);
    }
    let endpoint=dataset?"/api/datasets/"+action.slice(8):"/api/library/"+action;
    if(action==="dataset-delete") {
      if(typeof data?.set_id!=="string" || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(data.set_id))
        throw new Error("Choose an imported dataset set.");
      endpoint="/api/datasets/sets/"+encodeURIComponent(data.set_id);
    } else if(["dataset-export","dataset-inspect-set"].includes(action) && data) {
      endpoint+="?"+new URLSearchParams(Object.entries(data).filter(([,value])=>value));
    }
    const response = await root.fetch(endpoint, options);
    if(action==="dataset-export" && response.ok)return response.blob();
    let result;
    try { result = await response.json(); } catch {
      throw new Error("The CS2.AI local library returned an unreadable response.");
    }
    if (!response.ok) {
      const error = new Error(typeof result?.error === "string" ? result.error : "The CS2.AI local library couldn’t finish.");
      error.status = response.status;
      throw error;
    }
    return result;
  }
  const checked = new WeakMap();
  const localIds = new WeakMap();
  let nextLocalId = 0;

  function localId(file) {
    if (!localIds.has(file)) localIds.set(file, "local:" + (++nextLocalId));
    return localIds.get(file);
  }

  function describe(file) {
    const name = (typeof file.name === "string" && file.name.length) ? file.name : "Unnamed file";
    const dot = name.lastIndexOf(".");
    const extension = dot > 0 && dot < name.length - 1 ? name.slice(dot).toLowerCase() : "";
    const size = Number.isSafeInteger(file.size) && file.size >= 0 ? file.size : null;
    return {name, extension, size};
  }

  async function hash(file, size) {
    const digest = root.crypto && root.crypto.subtle;
    if (size === null) return {reason: "File size could not be verified."};
    if (size > MAX_HASH_BYTES) return {reason: "File exceeds the 128 MiB local byte-check limit."};
    if (checked.has(file)) return checked.get(file);
    if (!digest || typeof digest.digest !== "function") {
      return {reason: "This browser does not support local SHA-256 here."};
    }
    if (typeof file.arrayBuffer !== "function") return {reason: "Local file bytes are not readable here."};
    try {
      const bytes = await file.arrayBuffer();
      if (bytes.byteLength !== size) return {reason: "The available file bytes did not match the selected size."};
      const result = new Uint8Array(await digest.digest("SHA-256", bytes));
      if (result.length !== 32) return {reason: "Local SHA-256 could not be verified."};
      const sha256 = Array.from(result, byte => byte.toString(16).padStart(2, "0")).join("");
      const verified = {sha256};
      checked.set(file, verified);
      return verified;
    } catch (_error) {
      return {reason: "This file could not be read and checked locally."};
    }
  }

  /**
   * List selected files. Exact repeated bytes share one row and list other
   * filenames as aliases. Uninspected files are never merged by name or size.
   * Keep the File objects if you want to include them in a later inspection.
   */
  async function inspect(files) {
    const items = [];
    const exact = new Map();
    const localOccurrences = new Map();
    for (const file of Array.from(files || [])) {
      if (typeof file !== "object" || file === null) continue;
      const {name, size, extension} = describe(file);
      const result = await hash(file, size);
      const sha256 = result.sha256 || null;
      if (sha256 && exact.has(sha256)) {
        const row = exact.get(sha256);
        row.copies += 1;
        if (name !== row.name && !row.aliases.includes(name)) row.aliases.push(name);
        continue;
      }
      let id = sha256 ? "sha256:" + sha256 : localId(file);
      if (!sha256) {
        const count = (localOccurrences.get(id) || 0) + 1;
        localOccurrences.set(id, count);
        if (count > 1) id += ":" + count;
      }
      const row = {
        id, name, aliases: [], size, extension, sha256,
        status: sha256 ? "verified" : "uninspected",
        copies: 1,
        reason: result.reason || null,
      };
      items.push(row);
      if (sha256) exact.set(sha256, row);
    }
    return items;
  }

  const isRecordingName = name => typeof name === "string" && /\.dem(?:\.zst)?$/i.test(name);
  const pathPart = part => typeof part === "string" && part.length > 0 &&
    part !== "." && part !== ".." && !/[/\\\u0000]/.test(part);

  function folderError(message, name) {
    return typeof root.DOMException === "function" ? new root.DOMException(message, name) :
      Object.assign(new Error(message), {name});
  }

  // Call only from a user-initiated picker action. This permission is not
  // persisted by CS2.AI; a fresh page/session must choose the folder again.
  async function requestFolder() {
    if (typeof root.showDirectoryPicker !== "function") {
      throw folderError("Use the browser's Choose Folder control.", "NotSupportedError");
    }
    try {
      return await root.showDirectoryPicker({mode: "read"});
    } catch (error) {
      if (error?.name === "AbortError") return null;
      throw error;
    }
  }

  /**
   * Inventory a directory selected by the user, or a webkitdirectory
   * FileList. The File references remain in memory. Only getFile()/File
   * metadata is touched, never bytes, hash state, parsing, or a network.
   */
  async function inventoryFolder(source, {signal} = {}) {
    const entries = [];
    let scanned = 0, omitted = 0, unavailable = 0, limited = false;
    const checkAbort = () => {
      if (signal?.aborted) throw folderError("Folder inventory canceled.", "AbortError");
    };
    const available = () => {
      checkAbort();
      if (scanned >= MAX_FOLDER_SCAN || entries.length >= MAX_FOLDER_ENTRIES) {
        limited = true;
        return false;
      }
      return true;
    };
    function add(file, parts) {
      if (!file || !isRecordingName(file.name) || !pathPart(file.name) ||
          !parts.every(pathPart) || parts.at(-1) !== file.name) {
        omitted++;
        return;
      }
      entries.push({
        id: localId(file) + ":" + scanned,
        file,
        name: file.name,
        relativePath: parts.join("/"),
        size: Number.isSafeInteger(file.size) && file.size >= 0 ? file.size : null,
        lastModified: Number.isSafeInteger(file.lastModified) && file.lastModified >= 0 ? file.lastModified : null,
      });
    }

    async function scanHandle(dir, parentParts) {
      try {
        for await (const [name, handle] of dir.entries()) {
          if (!available()) return;
          scanned++;
          if (!pathPart(name)) {
            omitted++;
            continue;
          }
          const parts = [...parentParts, name];
          if (handle?.kind === "directory") {
            if (parts.length > MAX_FOLDER_DEPTH) limited = true;
            else await scanHandle(handle, parts);
          } else if (handle?.kind === "file" && isRecordingName(name)) {
            try {
              const file = await handle.getFile();
              checkAbort();
              add(file, parts);
            } catch (_error) {
              checkAbort();
              unavailable++;
              omitted++;
            }
          } else omitted++;
        }
      } catch (_error) {
        checkAbort();
        unavailable++;
      }
    }

    checkAbort();
    if (source?.kind === "directory" && typeof source.entries === "function") {
      await scanHandle(source, []);
    } else {
      // Do not Array.from an arbitrarily large FileList. Browser-selected
      // paths start with the chosen root; strip it before displaying paths.
      const count = source?.length;
      if (Number.isSafeInteger(count) && count >= 0) for (let i = 0; i < count; i++) {
        if (!available()) break;
        scanned++;
        const file = source[i];
        if (!file || !isRecordingName(file.name)) {
          omitted++;
          continue;
        }
        const rawPath = file.webkitRelativePath;
        const parts = typeof rawPath === "string" && rawPath.includes("/")
          ? rawPath.split("/").slice(1) : [file.name];
        if (parts.length > MAX_FOLDER_DEPTH + 1) {
          limited = true;
          omitted++;
        } else add(file, parts);
      }
    }
    checkAbort();
    entries.sort((a, b) => a.relativePath.localeCompare(b.relativePath) || a.id.localeCompare(b.id));
    return {entries, scanned, omitted, unavailable, limited,
      status: limited || unavailable ? "partial" : entries.length ? "ready" : "empty"};
  }

  function roundOptions(round) {
    const options = new Map();
    function take(observation) {
      if (observation && typeof observation.team === "string" && observation.team.trim() &&
          observation.teamNameRecorded !== false && !/^(?:CT|T) team \(name unavailable\)$/.test(observation.team) &&
          ["T", "CT"].includes(observation.side) && !options.has(observation.side)) {
        options.set(observation.side, observation);
      }
    }
    if (Array.isArray(round.teamOptions)) round.teamOptions.forEach(take);
    take(round);
    for (const side of ["T", "CT"]) {
      if (options.has(side) || !Array.isArray(round.roster)) continue;
      const names = [...new Set(round.roster.filter(p => p.side === side && typeof p.team === "string" && p.team.trim())
        .map(p => p.team))];
      if (names.length === 1) take({side, team: names[0], known: false});
    }
    return [...options.values()];
  }

  const maps = Object.freeze([
    Object.freeze({key: "de_dust2", label: "Dust II", projection: "dust2-world-northup-v1", aliases: ["dust ii", "dust2", "dust 2"]}),
    Object.freeze({key: "de_mirage", label: "Mirage", projection: "mirage-world-northup-v1", aliases: ["mirage"]}),
    Object.freeze({key: "de_ancient", label: "Ancient", projection: "ancient-world-northup-v1", aliases: ["ancient"]}),
    Object.freeze({key: "de_cache", label: "Cache", projection: "cs2-cache-world-northup-14191-candidate-v1",
      candidatePatch: "14191", aliases: ["cache"]}),
    Object.freeze({key: "de_anubis", label: "Anubis", projection: "anubis-world-northup-14191-candidate-v1",
      candidatePatch: "14191", aliases: ["anubis"]}),
  ]);

  function mapMeta(value) {
    if (typeof value !== "string") return null;
    const key = value.trim().toLowerCase();
    return maps.find(map => map.key === key || map.aliases.includes(key)) || null;
  }

  function savedDemoMap(value) {
    if (typeof value !== "string") return {key:"unknown",label:"Map unavailable"};
    const normalized=value.trim().toLowerCase(), known=mapMeta(normalized);
    if (known) return {key:known.key,label:known.label};
    if (["inferno","de_inferno","nuke","de_nuke"].includes(normalized)) {
      const key=normalized.replace(/^de_/,"");
      return {key:"de_"+key,label:key[0].toUpperCase()+key.slice(1)};
    }
    return {key:"unknown",label:"Map unavailable"};
  }

  function savedDemoLabel({filename, map_name, team_names}={}) {
    // See the actual file name on hover. Never substitute a hash for a missing file,
    // invent a team, or show a path if malformed metadata reaches a local picker.
    const leaf=typeof filename==="string" && filename.trim() && filename.length<=255 &&
      !/[\\/:\x00-\x1f\x7f]/.test(filename)?filename:"";
    const teams=Array.isArray(team_names)?team_names.slice(0,2).filter(name=>
      typeof name==="string" && name.trim() && name.length<=160 && !/[\x00-\x1f\x7f]/.test(name)
    ).map(name=>name.trim()):[];
    const match=[...new Map(teams.map(name=>[name.toLowerCase(),name])).values()].join(" vs ");
    const map=savedDemoMap(map_name);
    return {text:[match,map.label,leaf?Array.from(leaf).slice(0,8).join(""):"Saved recording"].filter(Boolean).join(" · "),
      title:leaf,match,mapKey:map.key,mapLabel:map.label};
  }

  function projectionFor(round) {
    const map = mapMeta(round?.mapKey || round?.map || round?.source?.mapName);
    const source = round?.source;
    if (!map || !source || source.projection !== map.projection ||
        (source.mapName != null && source.mapName !== map.key)) return "unavailable";
    if (map.candidatePatch && (source.projectionMode !== "coordinate_only" ||
        source.projectionStatus !== "candidate_projected")) return "unavailable";
    // Legacy profile names identify data formats. Current native imports
    // explicitly mark unreviewed alignment, but use the same XY affine.
    return source.projectionAlignment === "unverified" ? "overview" :
      map.candidatePatch ? "candidate" : "verified";
  }

  function validatedMatchKey(report, mapKey) {
    // Default adapters currently cannot prove a shared match. Accept only an
    // explicit, verified match-map identifier in a named authority namespace.
    const key = report.strongMatchKey;
    return key?.verified === true && key.scope === "match-map" &&
      typeof key.authority === "string" && key.authority.trim() &&
      typeof key.id === "string" && key.id.trim() ? JSON.stringify([mapKey, key.authority, key.id]) : null;
  }

  function teamPair(report) {
    const teams = roundOptions(report.rounds[0]).map(option => option.team);
    return teams.length === 2 && teams[0] !== teams[1] ? JSON.stringify(teams.sort()) : null;
  }

  // Preserve every source label. Collapse only byte identity proven by the
  // parser's decoded-demo SHA, or an explicit verified match-map identifier.
  // Same pair of team names is an overlap warning, never a merge rule.
  function assemble(jobs) {
    const sources = [];
    const captures = [];
    const byHash = new Map();
    const byMatch = new Map();
    const groups = [];
    const teamNames = new Set();
    const mapTeams = new Map();
    for (const job of jobs) {
      const source = {name: job.name, error: job.error || "", state: job.error ? "error" : "imported", overlap: false};
      sources.push(source);
      if (!job.report || job.error) continue;
      const report = job.report;
      const digest = typeof report.demoSha256 === "string" && /^[0-9a-f]{64}$/i.test(report.demoSha256)
        ? report.demoSha256.toLowerCase() : null;
      const same = digest && byHash.get(digest);
      if (same) {
        source.state = "exact copy";
        source.sameAs = same.source.name;
        continue;
      }
      const mapKey = mapMeta(report.mapKey || report.map)?.key || null;
      const capture = {source, report, mapKey, matchKey: validatedMatchKey(report, mapKey), teamPair: teamPair(report)};
      captures.push(capture);
      if (digest) byHash.set(digest, capture);
      else source.unverifiedBytes = true;
      if (!mapTeams.has(mapKey)) mapTeams.set(mapKey, new Set());
      for (const round of report.rounds) for (const option of roundOptions(round)) {
        mapTeams.get(mapKey).add(option.team);
        teamNames.add(option.team);
      }
      const match = capture.matchKey && byMatch.get(capture.matchKey);
      if (match) {
        match.captures.push(capture);
        source.state = "verified same match";
        source.sameAs = match.captures[0].source.name;
      } else {
        const group = {id: "source-group-" + (groups.length + 1), captures: [capture],
          verifiedMatch: !!capture.matchKey, mapKey};
        groups.push(group);
        if (capture.matchKey) byMatch.set(capture.matchKey, group);
      }
    }
    for (let i = 0; i < captures.length; i++) for (let j = i + 1; j < captures.length; j++) {
      const a = captures[i], b = captures[j];
      if (a.mapKey === b.mapKey && a.teamPair && a.teamPair === b.teamPair && !(a.matchKey && b.matchKey)) {
        a.source.overlap = b.source.overlap = true;
      }
    }
    for (const group of groups) group.requiresReview = group.captures.some(capture => capture.source.overlap);
    const mapOptions = maps.filter(map => mapTeams.has(map.key)).map(map => ({
      key: map.key, label: map.label, teamNames: [...mapTeams.get(map.key)].sort((a, b) => a.localeCompare(b)),
    }));
    return {sources, captures, groups, mapOptions, teamNames: [...teamNames].sort((a, b) => a.localeCompare(b))};
  }

  function spawnCallout(text) {
    return typeof text === "string" && /^(?:(?:ct|t|counterterrorist|terrorist)?spawn)(?:area)?$/
      .test(text.toLowerCase().replace(/[^a-z0-9]/g, ""));
  }

  function setupHasSpawn(text) {
    return typeof text === "string" && text.split(/[,/]/).some(part => spawnCallout(part.trim().replace(/^\d+\s+/, "")));
  }

  function cohort(batch, team, includedOverlapGroups = [], map, side = "CT") {
    const rounds = [];
    const ranked = new Map();
    const reviewed = new Set(includedOverlapGroups);
    let noConfirmedSide = 0;
    let excludedOtherTeam = 0;
    let conflicts = 0;
    let ambiguousTeam = 0;
    let excludedForOverlap = 0;
    let verifiedEligible = 0;
    const wanted = mapMeta(map)?.key || (!map && batch.mapOptions.length === 1 ? batch.mapOptions[0].key : null);
    const requiresMap = !wanted && (Boolean(map) || batch.mapOptions.length > 1);
    const groups = requiresMap || !["CT","T"].includes(side) ? [] : batch.groups.filter(group => group.mapKey === wanted);
    for (const group of groups) {
      let teamRecorded = false;
      let sameNameBothSides = false;
      const byRound = new Map();
      for (const capture of group.captures) for (const round of capture.report.rounds) {
        const options = roundOptions(round);
        if (options.some(option => option.team === team)) teamRecorded = true;
        if (options.filter(option => option.team === team).length > 1) {
          sameNameBothSides = true;
          continue;
        }
        const historical = options.find(option => option.side === side && option.team === team);
        if (!historical) continue;
        if (!byRound.has(round.round)) byRound.set(round.round, []);
        byRound.get(round.round).push({round, historical});
      }
      if (group.requiresReview && !reviewed.has(group.id) && teamRecorded) {
        excludedForOverlap++;
        continue;
      }
      if (sameNameBothSides || byRound.size > 1) {
        ambiguousTeam++;
        continue;
      }
      if (!byRound.size) {
        if (teamRecorded) noConfirmedSide++;
        else excludedOtherTeam++;
      }
      for (const observations of byRound.values()) {
        const labels = new Set(observations
          .filter(({historical}) => historical.known === true && typeof historical.setup === "string" &&
            historical.setup.trim() && !setupHasSpawn(historical.setup))
          .map(({historical}) => historical.setup.trim()));
        const setup = labels.size === 1 ? [...labels][0] : null;
        const best = (setup ? observations.find(({historical}) => historical.known === true &&
          historical.setup?.trim() === setup && !setupHasSpawn(historical.setup)) : null) || observations[0];
        const conflict = labels.size > 1;
        if (group.verifiedMatch) verifiedEligible++;
        if (conflict) conflicts++;
        if (setup) ranked.set(setup, (ranked.get(setup) || 0) + 1);
        rounds.push({...best.round, cohortSide:side,cohortSetup: setup, cohortConflict: conflict, cohortKnown: Boolean(setup)});
      }
    }
    const rankings = [...ranked.entries()].sort(([a, x], [b, y]) => (y - x) || a.localeCompare(b));
    const classified = rankings.reduce((sum, [, count]) => sum + count, 0);
    return {rounds, rankings, eligible: rounds.length, classified, unknown: rounds.length - classified,
      side,noConfirmedSide,noConfirmedCT:side === "CT" ? noConfirmedSide : 0, excludedOtherTeam, conflicts, ambiguousTeam, excludedForOverlap, verifiedEligible,
      mapKey: wanted, requiresMap};
  }

  root.BobbyLibrary = Object.freeze({
    inspect, MAX_HASH_BYTES, MAX_RECORDINGS, assemble, cohort, mapMeta, maps, projectionFor, savedDemoLabel,
    setupHasSpawn,
    inventoryFolder, requestFolder, MAX_FOLDER_ENTRIES, MAX_FOLDER_SCAN, MAX_FOLDER_DEPTH,
    enableRemembered, rememberedRequest,
    cachedSha256: file => checked.get(file)?.sha256 || null,
  });
})(window);
