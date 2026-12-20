/* Workbench presentation only. No inventory reads, parsing, storage, or cohort calculation. */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.BobbyWorkbenchStates = api;
})(globalThis, function (root) {
  "use strict";
  const versions = new WeakMap();
  let localTime;
  function prettyBytes(value) {
    if (!Number.isSafeInteger(value) || value < 0) return "Unavailable";
    if (value < 1024) return value + " B";
    const exp = Math.min(Math.floor(Math.log2(value) / 10), 3);
    return (value / 1024 ** exp).toFixed(1) + " " + ["B", "KiB", "MiB", "GiB"][exp];
  }
  function inventoryModel(entry) {
    const pieces = typeof entry?.relativePath === "string" ? entry.relativePath.split("/") : [];
    const leaf = v => typeof v === "string" && v.length > 0 && ![".", ".."].includes(v) &&
      !/[\u0000-\u001f\u007f:\/\\]/.test(v);
    const safe = pieces.length > 0 && pieces.every(leaf) && pieces.at(-1) === entry?.name;
    const name = leaf(entry?.name) ? entry.name : "Unnamed recording";
    const folder = !safe ? "Unavailable" : pieces.length > 1 ? pieces.slice(0,-1).join("/") : "Selected folder";
    const stamp = entry?.lastModified;
    const date = Number.isSafeInteger(stamp) && stamp >= 0 && stamp <= 8640000000000000 ? new Date(stamp) : null;
    if (date && !localTime) localTime = new Intl.DateTimeFormat(undefined, {year:"numeric", month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"});
    return {name, folder, modified: date ? localTime.format(date) : "Unavailable", iso: date?.toISOString() ?? null,
      size: prettyBytes(entry?.size)};
  }
  function el(d, tag, cls, text) {
    const e = d.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function inventoryHeader(d) {
    const head = el(d, "div", "inventory-columns");
    head.setAttribute("aria-hidden", "true");
    const matchup=el(d,"span","inv-matchup","Team Matchup");matchup.hidden=true;
    head.append(el(d, "span", "inv-marker", ""), el(d, "span", "inv-name", "Filename"),
      el(d, "span", "inv-folder", "Folder"), matchup, el(d, "span", "inv-modified", "Modified"),
      el(d, "span", "inv-size", "Size"));
    return head;
  }
  // Names are only shortened in the visible native inventory. File identity,
  // search, the tooltip, and recorded evidence keep the complete basename.
  function inventoryDisplayNames(names) {
    const faceit=/^([0-9]+-[0-9a-f]{8})(-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(-[0-9]+-[0-9]+)?\.dem(?:\.zst)?$/i;
    const groups=new Map(), found=new Map();
    for (const name of names) {
      if (typeof name!=="string") continue;
      const match=faceit.exec(name);
      if (!match) continue;
      const [,prefix,middle,suffix=""]=match;
      const key=prefix.toLowerCase();
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push({name,full:name.toLowerCase(),prefix,stem:prefix+middle,suffix});
    }
    for(const group of groups.values()){
      for(const row of group){
        if(group.length===1){found.set(row.name,row.prefix+"…");continue;}
        const peers=group.filter(p=>p.suffix===row.suffix&&p.full!==row.full);
        const own=row.stem.toLowerCase();
        let end=row.prefix.length;
        for(const peer of peers){
          const other=peer.stem.toLowerCase();
          let common=0;
          while(common<own.length&&common<other.length&&own[common]===other[common])common++;
          end=Math.max(end,common+1);
        }
        found.set(row.name,end>=row.stem.length?row.name:row.stem.slice(0,end)+"…"+row.suffix);
      }
    }
    return found;
  }
  function containingFolderPath(path) {
    if (typeof path!=="string") return "";
    const split=Math.max(path.lastIndexOf("\\"),path.lastIndexOf("/"));
    if (split<0) return "";
    const parent=path.slice(0,split);
    // Preserve the separator in filesystem and drive roots, including Win32
    // extended drive syntax. UNC and nested roots keep spelling as recorded.
    return !parent || /(?:^|[\\/])[a-z]:$/i.test(parent)?path.slice(0,split+1):parent;
  }
  function searchWords(value) {
    return String(value || "").normalize("NFKD").toLowerCase().replace(/\p{M}+/gu,"")
      .replace(/[^\p{L}\p{N}]+/gu," ").trim();
  }
  function matchupMatches(pair, query) {
    if (!Array.isArray(pair) || pair.length!==2) return false;
    const words=searchWords(query);
    if (!words) return false;
    const recorded=searchWords(pair.join(" vs "));
    return words.split(" ").every(token=>recorded.includes(token));
  }
  function inventoryCells(d, entry, displayName) {
    const row = inventoryModel(entry), result = d.createDocumentFragment();
    const compact=displayName && displayName!==row.name;
    const name = el(d, "strong", compact ? "inv-name inv-name-compact" : "inv-name", displayName || row.name);
    const folder = el(d,"span","inv-folder",row.folder.split("/").at(-1));
    const modified = el(d, row.iso ? "time" : "span", "inv-modified", row.modified), size = el(d,"span","inv-size",row.size);
    name.title = row.name;
    folder.title = "Relative folder: " + row.folder;
    modified.title = "Last modified on disk: " + row.modified;
    size.title = "Recording file size: " + row.size;
    if (row.iso) modified.dateTime = row.iso;
    result.append(name, folder, modified, size);
    return result;
  }
  function pistolReportHeading(side) {
    return side === "T" || side === "CT" ? side + " PISTOL REPORT" : "Pistol round study";
  }
  function replayMomentLabels(round, source, mode) {
    const moments = Array.isArray(round?.moments) ? round.moments : [];
    // A pistol may have genuine utility events and exact times. Relabel only the
    // parser's generic closing pin, not player events, positions, or their clock.
    const pistol = (mode === "pistols" || source?.roundPhase === "regulation_pistol") &&
      (round?.round === 1 || round?.round === 13);
    if (!pistol || !moments.some(m => m?.label === "Opening utility window ends")) return moments;
    return moments.map(m => m?.label === "Opening utility window ends" ? {...m,
      label:Number.isSafeInteger(m.tick) && m.tick === source?.roundEndTick ? "Round result" : "Pistol replay sample"} : m);
  }
  function scopeModel(report, hasReplay) {
    if (!report?.real || hasReplay || !Array.isArray(report.batch?.mapOptions)) return {field:null, hidden:true};
    const {batch} = report;
    const maps = batch.mapOptions.filter(map => typeof map?.key === "string" && map.key &&
      typeof map?.label === "string" && map.label && Array.isArray(map.teamNames));
    const options = new Map(maps.map(m => [m.key, m]));
    const map = options.get(report.focusMap);
    const regulation = report.mode === "regulation";
    const captures = Array.isArray(batch.captures) ? batch.captures : [];
    if (!map && maps.length) return {field:"map", heading:"Choose a map",
      note:regulation ? "Open the recorded regulation rounds for one map. Team and side filters come next." :
        "Choose one map from these recordings for the historical pistol report. Results stay separate by map.",
      choices: [...options.values()].map(m => {
        const sourceFiles = captures.filter(c => c?.mapKey === m.key);
        const n = sourceFiles.length;
        const round = sourceFiles.flatMap(c => Array.isArray(c?.report?.rounds) ? c.report.rounds : [])
          .find(r => r?.evidenceKind === "recorded" && r.mapKey === m.key && r.source?.mapName === m.key);
        return {value:m.key, label:m.label, meta:n ? n + (n === 1 ? " recording" : " recordings") : "Recorded map", round};
      })};
    if (map && !regulation && !report.focusTeam && report.multi && map.teamNames.length)
      return {field:"team", heading:"Choose a recorded team", note:map.label + " · Only that team’s pistols on the selected historical side count.",
        choices:[...new Set(map.teamNames)].filter(n => typeof n === "string" && n.trim()).map(n => ({value:n,label:n,meta:"Recorded team"}))};
    let heading, note;
    if (!map) {heading="No recorded map"; note="No usable map is available from this selection. Choose different recordings in the library.";}
    else if (regulation) {heading="No rounds match"; note="Check the round filters or choose another map. No replay is available for the current selection.";}
    else if (!report.focusTeam && !map.teamNames.length) {heading="No recorded team"; note=map.label+" · The recording did not identify a team for this report.";}
    else {heading="No eligible " + (report.pistolSide || "CT") + " pistol rounds"; note="No source round can be opened for this selection. Choose another team or recording.";}
    return {field:null, heading,note,choices:[]};
  }
  function renderScope(stage, report, onPick, hasReplay = false) {
    if (!stage) return;
    const version = (versions.get(stage) || 0) + 1;
    versions.set(stage,version);
    const title = stage.querySelector("#scope-heading"), note = stage.querySelector("#scope-note"), list = stage.querySelector("#scope-choices");
    if (!title || !note || !list) throw new Error("Missing scope workbench content");
    const d = stage.ownerDocument, view = scopeModel(report, hasReplay);
    list.replaceChildren();
    note.replaceChildren();
    title.textContent = "";
    stage.hidden = Boolean(view.hidden);
    if (stage.hidden) {delete stage.dataset.step; return;}
    stage.dataset.step = view.field || "empty";
    title.textContent = view.heading;
    title.tabIndex = -1;
    note.textContent = view.note;
    // A tile is a second entry point to the native select, not a separate source of state.
    // Map illustrations load through the exact same bounded, local, integrity-checked loader as replay.
    let credited = false;
    for (const option of view.choices) {
      const tile = el(d,"button","scope-tile");
      tile.type = "button";
      tile.dataset.scopeField = view.field; tile.dataset.scopeValue = option.value;
      tile.setAttribute("aria-label", "Choose " + (view.field === "team" ? "recorded team " : "map ") + option.label);
      const mark = el(d, "span", "scope-thumb", option.label.trim().slice(0,2).toUpperCase());
      mark.setAttribute("aria-hidden","true");
      tile.append(mark, el(d,"span","scope-option-label",option.label), el(d,"span","scope-option-meta",option.meta));
      tile.addEventListener("click", () => {
        if (versions.get(stage) !== version || !stage.isConnected || !stage.contains(tile)) return;
        const hadFocus = d.activeElement === tile;
        onPick?.({field:view.field,value:option.value});
        // The shell batches scope transitions in a microtask. Restore focus after
        // that render, without stealing it from a control explicitly focused by the app.
        if (hadFocus) queueMicrotask(() => {
          if (tile.isConnected || (d.activeElement && d.activeElement !== d.body)) return;
          const next = !stage.hidden ? title : d.getElementById("scout-heading");
          if (next && !next.closest("[hidden]")) next.focus({preventScroll:true});
        });
      });
      list.append(tile);
      if (view.field !== "map" || !option.round || !root.BobbySetposRadar?.loadBackdrop) continue;
      root.BobbySetposRadar.loadBackdrop(option.round).then(asset => {
        if (versions.get(stage) !== version || !tile.isConnected || !asset?.objectUrl?.startsWith("blob:")) return;
        const img = el(d,"img","scope-radar"); img.alt = ""; img.src = asset.objectUrl;
        mark.replaceChildren(img);
        if (!credited) {
          credited = true;
          note.append(d.createTextNode(" "));
          const credit = el(d,"a","scope-art-credit","Minimaps by setpos.gg");
          credit.href = "https://setpos.gg"; credit.target = "_blank"; credit.rel = "noopener noreferrer";
          note.append(credit);
        }
      }).catch(() => {}); // Labels and keyboard selection never depend on artwork.
    }
  }
  return Object.freeze({inventoryModel,inventoryHeader,inventoryCells,inventoryDisplayNames,containingFolderPath,matchupMatches,scopeModel,renderScope,pistolReportHeading,replayMomentLabels});
});

/* Local UI: bundled examples and parsed loopback evidence are separate inputs. */
(() => {
  "use strict";

  // Keep browser/page zoom separate from the replay's map viewport controls.
  // Capture before the viewer gets the event: modified wheel is not map zoom.
  const blockZoom = event => {
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  window.addEventListener("wheel", event => {
    if (event.ctrlKey || event.metaKey) blockZoom(event);
  }, {capture:true, passive:false});
  const pageZoomKeys = new Set(["+", "-", "=", "0"]);
  const keypadZoomCodes = new Set(["NumpadAdd", "NumpadSubtract", "NumpadEqual"]);
  window.addEventListener("keydown", event => {
    if (!(event.ctrlKey || event.metaKey) || event.getModifierState("AltGraph")) return;
    // Num Lock off maps Numpad0 to Insert, whose Ctrl shortcut remains Copy.
    if (pageZoomKeys.has(event.key) || keypadZoomCodes.has(event.code) ||
        event.key==="Unidentified" && event.code==="Numpad0") blockZoom(event);
  }, true);

  const $ = (id) => document.getElementById(id);
  const sampleButton = $("sample-button");
  const fileInput = $("demo-files");
  const folderInput = $("demo-folder");
  const folderList = $("folder-file-list");
  const folderSearch = $("folder-search");
  const scoutButton = $("scout-button");
  const scoutMode = $("scout-mode");
  const resultPanel = $("result-panel");
  const librarySelection = $("library-selection");
  const fileList = $("file-list");
  const roundList = $("round-list");
  const status = $("status");
  const viewer = $("viewer");
  const replayBack = $("replay-back-evidence");
  const replayStacked = window.matchMedia("(max-width: 790px)");
  const maxRecordings = window.BobbyLibrary?.MAX_RECORDINGS || 5;
  const folderPageSize = 24;

  const testFixtures = window.__BOBBY_TEST_FIXTURES__ === true;
  document.body.classList.toggle("test-fixtures", testFixtures);
  sampleButton.hidden = !testFixtures;
  if (testFixtures) {
    folderInput.setAttribute("webkitdirectory", "");
    $("folder-picker-label").hidden = false;
  }
  let localLibrary = false;
  // Same-document browser state stores only an opaque session marker and index.
  // Verified reports and unsaved Tools drafts stay in a bounded in-memory stack.
  const navigationEntries = new Map();
  let navigationSession = null, navigationIndex = 0, navigationTimer = null, navigationMoving = false;
  const navigationLimit = 12;

  let toolsActive = false, reviewReplay = false, nativeHome = false;
  let openedFiles = new Map(); // verified recording SHA -> opaque file handle; never keyed by ordinal/name
  let restoringState = false;
  let scopeExplicit = false;
  let mode = "empty";
  let inputGeneration = 0;
  let report = null;
  let currentRound = null;
  let liveApi = null;
  let selectedFiles = [];
  let inventoryReady = false;
  let allBytesChecked = false;
  let importRequest = null;
  let replayMomentId = null;
  let evidenceAnchor = null;
  let openingComparison = null;
  let openingHit = null;
  let flashWindowVersion = null;
  let loadoutSetupScope = null;
  let loadoutPrepBrief = null;
  let focusSide = null;
  let focusPlayerId = null;
  let folderEntries = [];
  let folderChecked = new Set();
  let folderVisibleLimit = folderPageSize;
  let folderScan = null;
  let parserState = "offline";
  let radarPhase = "pending";
  let rememberedAdvertised = false;
  let rememberedAuthorized = false;
  let rememberedData = null;
  let rememberedControl = null, rememberedSubfolderPending = null, rememberedRootPending = null;
  let identifyingTeam = null, identifyBatch = null;
  let rememberedNeedsRefresh = false;
  let rememberedNotice = "";
  let prepBriefText = "";
  let prepBriefVersion = 0;
  let prepBriefCopyTimer = null;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function say(message) {
    status.textContent = message;
  }

  function showError(message = "") {
    $("library-alert").textContent = message;
    $("library-alert").hidden = !message;
  }

  function cancelImport() {
    importRequest?.abort();
    importRequest = null;
    scoutButton.removeAttribute("aria-busy");
    scoutMode.disabled = false;
  }

  function setLibraryDisclosure(expanded = false) {
    const button = $("library-edit");
    const summary = $("library-summary");
    const sources = report?.real ? report.batch?.sources : null;
    const compact = Array.isArray(sources) && report.batch.captures.length > 0;
    const closed = compact && !expanded;
    button.hidden = !compact || localLibrary;
    summary.hidden = !compact;
    const results = $("batch-results");
    const importPopover = $("import-popover");
    if (!compact && importPopover.matches(":popover-open")) importPopover.hidePopover();
    const slot = compact && localLibrary ? $("scope-toolbar-summary") : $("library-heading").parentElement;
    if (summary.parentElement !== slot) slot.append(summary,importPopover);
    const destination = compact ? importPopover : $("batch-results-home");
    if (results.parentElement !== destination) destination.append(results);
    $("library-source-actions").hidden = $("library-settings").hidden = closed;
    button.setAttribute("aria-expanded", String(!closed));
    button.textContent = closed ? "Change selection" : "Hide selection";
    if (!compact) {
      summary.textContent = "";
      return;
    }
    const count = report.batch.captures.length;
    const failed = sources.filter(source => source.state === "error").length;
    summary.textContent = [count + " recording" + (count === 1 ? "" : "s") + " loaded",
      report.mode === "regulation" ? "Regulation" : "Pistols",
      failed ? failed + " failed to parse" : "",
      sources.some(source => source.overlap) ? "Possible overlap; review selection" : ""].filter(Boolean).join(" · ");
  }

  // Shell presentation never selects a source, changes report scope, or starts a parse.
  const inventoryPanel = $("folder-inventory");
  const inventoryScroll = $("folder-table-scroll");
  const workspaceCanvas = $("workbench-canvas");
  const inventoryScrollSurface = () => localLibrary ? workspaceCanvas : inventoryScroll;
  const tableHeader = window.BobbyWorkbenchStates.inventoryHeader(document);
  folderList.before(tableHeader);
  function placeInventoryControls(activeInventory) {
    const destination = $(activeInventory ? "folder-cta-slot" : "scout-home");
    if (scoutButton.parentElement !== destination) destination.append(scoutButton);
    const count = activeInventory ? " (" + folderChecked.size + "/" + maxRecordings + ")" : "";
    const scoped = localLibrary && mode === "remembered";
    const chosen = scoped && selectedFiles.length ? librarySelectionMode(selectedFiles) : "";
    const cached = chosen ? selectedFiles.filter(file => hasCachedMode(file,chosen)).length : 0;
    $("scout-label").textContent = (scoped && count && cached ? cached===selectedFiles.length ? "Open selected" : "Scout & open" : "Confirm & Scout") + count;
  }
  function syncToolsTrail() {
    $("workspace-crumb-label").hidden=toolsActive;
    $("workspace-crumb-home").hidden=!toolsActive;
    $("tools-crumb-group").hidden=!toolsActive||toolsController.currentPage()==="hub";
    if (toolsActive) $("workbench-crumb").textContent=toolsController.title();
  }
  function dockNativeLibrary() {
    const rail=$("library-pane"), dock=$("workspace-controls");
    const intake=rail.querySelector(":scope > section.intake");
    if (!intake) return;
    const focused=document.activeElement;
    dock.append(intake);
    dock.hidden=false;
    rail.setAttribute("aria-label","Workspace icon rail");
    if (dock.contains(focused)) focused.focus({preventScroll:true});
  }
  for (const fallback of $("library-nav").querySelectorAll("[data-workspace-icon]")) {
    const icon=window.BobbyIcons?.glyph?.(fallback.dataset.workspaceIcon,{size:18,className:"sidebar-nav-icon"});
    if (icon) fallback.replaceWith(icon);
  }
  for (const item of $("library-nav").querySelectorAll(".rail-item")) {
    const reset=()=>delete item.dataset.tooltipDismissed;
    item.addEventListener("pointerleave",reset);
    item.addEventListener("focusout",event=>{if (!item.contains(event.relatedTarget)) reset();});
  }
  document.addEventListener("keydown",event=>{
    if (event.key!=="Escape") return;
    for (const item of $("library-nav").querySelectorAll(".rail-item")) {
      if (item.matches(":hover, :focus-within")) item.dataset.tooltipDismissed="true";
    }
  });
  function telemetryRefreshTarget() {
    if (liveApi?.playerTelemetryRefreshAvailable!==true || !localLibrary || !rememberedAuthorized ||
        rememberedNeedsRefresh || mode!=="remembered" || toolsActive || reviewReplay ||
        !report?.real || report.multi || !currentRound) return null;
    const samples=currentRound.player_states?.samples;
    if (samples && typeof samples==="object" && !Array.isArray(samples) &&
        Object.values(samples).some(players=>players && typeof players==="object" &&
          !Array.isArray(players) && Object.keys(players).length)) return null;
    const id=openedFiles.get(currentRound.librarySha);
    const entry=folderEntries.find(candidate=>candidate.id===id);
    if (!entry || !hasCachedMode(entry.file,report.mode) || fileIssue(entry.file)) return null;
    return entry;
  }
  function syncTelemetryRefresh() {
    const action=$("refresh-player-stats"), target=telemetryRefreshTarget();
    action.hidden=!target;
    action.disabled=!target || Boolean(importRequest || rememberedControl || navigationMoving || identifyBusy());
  }
  function updateWorkbench() {
    syncNavigationControls();
    syncTelemetryRefresh();
    const hasInventory = !inventoryPanel.hidden && !$("library-settings").hidden;
    const activeInventory = !toolsActive && (hasInventory || nativeHome && !report);
    $("inventory-home-empty").hidden = !activeInventory || hasInventory;
    $("tools-view").hidden=!toolsActive;
    $("workspace-controls").hidden=!localLibrary||toolsActive||Boolean(report);
    renderToolbarRecordings();
    syncToolsTrail();
    syncInventoryPaths();
    document.body.classList.toggle("tools-open",toolsActive);
    $("replay-back-tools").hidden=!reviewReplay || toolsActive;
    if (!toolsActive && !report) $("home-button").setAttribute("aria-current","page");
    else $("home-button").removeAttribute("aria-current");
    if (toolsActive) $("tools-open").setAttribute("aria-current","page");
    else $("tools-open").removeAttribute("aria-current");
    document.body.classList.toggle("inventory-open", activeInventory);
    if (toolsActive) {
      $("inventory-desk").hidden=$("report-view").hidden=true;
      placeInventoryControls(false);
      $("workbench-mode").textContent="Tools";
      return;
    }
    $("report-view").hidden = activeInventory;
    $("inventory-desk").hidden = !activeInventory;
    placeInventoryControls(activeInventory && hasInventory);
    const hasReplay = Boolean(report && currentRound && !$("replay-panel").hidden);
    const map = report?.focusMap && report.batch?.mapOptions?.find(m => m.key === report.focusMap)?.label;
    const lane = activeInventory ? (hasInventory?"Folder inventory":"Demo library") : !report ? "Team library" : hasReplay ?
      [report.focusTeam, map || report.map, currentRound && "Round " + currentRound.round].filter(Boolean).join(" / ") :
      report.mode === "regulation" ? "Regulation report" : window.BobbyWorkbenchStates.pistolReportHeading(pistolSide());
    $("workbench-crumb").textContent = lane;
    $("workbench-mode").textContent = activeInventory ? "Inventory" : hasReplay ? "Replay" : report ? "Scope selection" : "Library";
    window.BobbyWorkbenchStates.renderScope($("scope-workbench"), report, selected => {
      const selector = $(selected.field === "map" ? "batch-map" : "batch-team");
      if (selector.disabled || !Array.from(selector.options).some(o => o.value === selected.value)) return;
      selector.value = selected.value;
      selector.dispatchEvent(new Event("change", {bubbles:true}));
    }, hasReplay);
    const stage = $("scope-workbench"), recovery = $("scope-recovery");
    recovery.replaceChildren();
    if (stage.hidden || stage.dataset.step !== "empty" || !report?.real) return;
    const active = report;
    function action(label, operation) {
      const button = el("button","quiet",label);
      button.type = "button";
      button.addEventListener("click", () => {
        if (report !== active || !button.isConnected || stage.hidden || stage.dataset.step !== "empty") return;
        operation();
        queueMicrotask(() => {
          if (document.activeElement !== document.body) return;
          const target = !resultPanel.hidden ? stage.hidden ? $("scout-heading") : $("scope-heading") : scoutButton;
          if (!target.closest("[hidden]") && !target.disabled) target.focus({preventScroll:true});
        });
      });
      recovery.append(button);
    }
    if (report.mode !== "regulation" && report.focusTeam && report.focusMap) {
      const opposite = pistolSide() === "T" ? "CT" : "T";
      if (window.BobbyLibrary.cohort(report.batch,report.focusTeam,report.includedOverlapGroups,report.focusMap,opposite).eligible)
        action("Show " + opposite + " pistols", () => {
          $("pistol-side").value = opposite;
          $("pistol-side").dispatchEvent(new Event("change",{bubbles:true}));
        });
    }
    if (report.mode === "regulation" && [$("regulation-side"),$("regulation-economy"),$("regulation-first-kill")].some(s => s.value))
      action("Clear round filters", () => {
        $("regulation-side").value = $("regulation-economy").value = $("regulation-first-kill").value = "";
        recomputeRegulation();
      });
    if (liveApi && !scoutMode.disabled) {
      const other = report.mode === "regulation" ? "pistols" : "regulation";
      action(other === "regulation" ? "Choose regulation rounds" : "Choose pistol rounds", () => {
        scoutMode.value = other;
        scoutMode.dispatchEvent(new Event("change",{bubbles:true}));
        // Parsing still needs a separate explicit Confirm & Scout.
      });
    }
  }
  // These transitions are synchronous; refreshing once per turn avoids an intermediate
  // stale team or source while the existing evidence-first state machine recomputes.
  let shellRefresh = false;
  function requestWorkbench() {
    if (shellRefresh) return;
    shellRefresh = true;
    queueMicrotask(() => { shellRefresh = false; updateWorkbench(); });
  }
  new MutationObserver(requestWorkbench).observe(inventoryPanel,{attributes:true,attributeFilter:["hidden"]});
  new MutationObserver(requestWorkbench).observe($("library-settings"),{attributes:true,attributeFilter:["hidden"]});
  requestWorkbench();

  function closeReport() {
    reviewReplay=false;
    requestWorkbench();
    resetOpeningConversion();
    clearEvidenceAnchor();
    resetTradeStory();
    resetOpeningComparison();
    resetLoadoutSetups();
    setRegulationScopeControls(false);
    openedFiles.clear();
    report = null;
    currentRound = null;
    batchOne = null;
    drawBatchOne();
    setLibraryDisclosure();
    resetPrepBrief();
    resultPanel.hidden = true;
    document.body.classList.remove("has-scout");
    $("welcome-panel").hidden = false;
    $("route-controls").hidden = true;
    $("route-segments").hidden = true;
    $("batch-team-controls").hidden = true;
    $("regulation-browser").hidden = true;
    $("regulation-first-kill-proof").hidden = true;
    $("contact-panel").hidden = true;
    $("round-story").hidden = true;
    $("setup-snapshot-details").hidden = true;
    $("setup-snapshot-details").open = false;
    $("round-evidence").open = false;
    $("route-details").hidden = true;
    $("route-details").open = false;
    replayMomentId = null;
    focusSide = null;
    focusPlayerId = null;
    viewer.replaceChildren();
  }

  function setSelection(detail) {
    librarySelection.hidden = false;
    $("selection-meta").textContent = detail;
  }

  function usingRecordings() {
    return mode === "files" || mode === "folder" || mode === "remembered";
  }

  function clearFolder() {
    folderScan?.abort();
    folderScan = null;
    folderInput.value = "";
    folderEntries = [];
    folderChecked = new Set();
    folderVisibleLimit = folderPageSize;
    folderSearch.value = "";
    folderList.replaceChildren();
    $("folder-inventory").hidden = true;
    $("folder-tools").hidden = true;
    $("folder-empty-filter").hidden = true;
    $("folder-more").hidden = true;
    $("folder-session-note").hidden = false;
    $("folder-remembered-note").hidden = true;
  }

  function initialLibraryCopy() {
    if (!testFixtures) return localLibrary
      ? "Choose a demo folder once. Scout new recordings or open saved analyses."
      : "Open CS2.AI on Windows and choose your local demo folder.";
    if (liveApi) return "Choose a .dem or .dem.zst file, pick up to " + maxRecordings +
      " recordings from a folder, or try the synthetic sample.";
    if (parserState === "checking") return "Checking for the local parser. You can choose files or a folder now; Scout waits for confirmation.";
    return "Choose local files or a folder to build your selection. In this view, only the synthetic sample runs Scout.";
  }

  function chooseSample() {
    ++inputGeneration;
    cancelImport();
    showError();
    $("batch-results").hidden = true;
    selectedFiles = [];
    inventoryReady = false;
    clearFolder();
    fileInput.value = "";
    fileList.hidden = true;
    fileList.replaceChildren();
    closeReport();
    if (!Array.isArray(window.BOBBY_SAMPLE?.rounds) || !window.BOBBY_SAMPLE.rounds.length) {
      mode = "empty";
      setSelection("Synthetic sample not available.");
      $("library-note").textContent = "Keep sample.js beside index.html to run the sample.";
      scoutButton.disabled = true;
      say("Synthetic sample not available.");
      return;
    }
    mode = "sample";
    syncRememberedPanel();
    const sample = window.BOBBY_SAMPLE;
    setSelection(sample.team + "  ·  " + sample.map + "  ·  " + sample.rounds.length + " synthetic CT pistol rounds");
    $("library-note").textContent = "Ready to scout the bundled sample. These are invented rounds and utility records.";
    scoutButton.disabled = false;
    say("Synthetic sample ready. Choose Confirm and Scout.");
  }

  function fileIssue(file) {
    if (!/\.dem(?:\.zst)?$/i.test(file.name)) return "Local parsing accepts .dem or .dem.zst recordings only.";
    const limit = /\.zst$/i.test(file.name) ? liveApi.maxCompressedBytes : liveApi.maxDemoBytes;
    if (file.size === 0) return "This file contains no demo data.";
    if (file.size > limit) return "This recording exceeds the local parser’s " + (limit / 1048576) + " MiB input limit.";
    return "";
  }

  function batchIssue() {
    if (!selectedFiles.length || selectedFiles.length > maxRecordings) {
      return "Select between 1 and " + maxRecordings + " recordings for the local parser.";
    }
    if (selectedFiles.every(file => fileIssue(file))) {
      return selectedFiles.length === 1 ? fileIssue(selectedFiles[0]) : "None of the selected files can be parsed locally.";
    }
    return "";
  }

  function updateInventoryNote() {
    if (!usingRecordings() || !inventoryReady || importRequest || report) return;
    if (identifyBusy()) {
      scoutButton.disabled=true;
      $("library-note").textContent="Identifying teams locally. This does not scout the recording.";
      return;
    }
    if (rememberedControl) {
      scoutButton.disabled = true;
      $("library-note").textContent = "Finish the remembered-folder request before scouting.";
      return;
    }
    if (mode === "remembered" && (!rememberedAuthorized || rememberedNeedsRefresh)) {
      scoutButton.disabled = true;
      $("library-note").textContent = rememberedAuthorized
        ? "Refresh the remembered folder before scouting again."
        : "Reopen CS2.AI from the Windows launcher to use the remembered folder, or choose files directly.";
      return;
    }
    if ((mode === "folder" || mode === "remembered") && !selectedFiles.length) {
      $("library-note").textContent = folderEntries.length
        ? "Choose up to " + maxRecordings + " recordings from this folder."
        : !testFixtures ? "No demo recordings in this folder. Choose another folder." :
          "No selectable recordings in this inventory. Choose another folder, individual files, or the synthetic sample.";
      if (!liveApi && folderEntries.length) {
        $("library-note").textContent += " Real files can’t run Scout without the local parser.";
      }
      scoutButton.disabled = true;
      return;
    }
    const check = allBytesChecked ? "Exact byte copies are grouped. " : "Some files could not be byte-checked. ";
    const inventoryNotice = mode !== "files" ? "Folder entries have not been read or byte-checked. " : check;
    if (!liveApi) {
      $("library-note").textContent = inventoryNotice +
        "Different captures of the same match are not merged here. Real files can’t run Scout in this preview.";
      scoutButton.disabled = true;
      return;
    }
    const issue = batchIssue();
    scoutButton.disabled = Boolean(issue);
    if (localLibrary && mode === "remembered") {
      const chosen=librarySelectionMode(selectedFiles), cached=selectedFiles.filter(f=>hasCachedMode(f,chosen)).length;
      $("library-note").textContent = issue || [chosen==="pistols"?"Pistols":"Regulation", cached+" saved", (selectedFiles.length-cached)+" to scout"].join(" · ")+". Your demos stay on this PC.";
      return;
    }
    if (mode === "remembered") {
      $("library-note").textContent = issue || "Confirm to parse " + selectedFiles.length +
        " selected recording" + (selectedFiles.length === 1 ? "" : "s") + " from the remembered folder, one at a time. No files are uploaded.";
      return;
    }
    $("library-note").textContent = issue || (selectedFiles.length === 1
      ? "Ready to inspect " + (scoutMode.value === "regulation" ? "regulation" : "pistol") + " rounds from this recording. CS2.AI identifies the map after parsing."
      : "Ready to parse " + selectedFiles.length + " selections one at a time. Choose the same recorded team after import.") +
      " Files go only to CS2.AI’s local parser when you confirm.";
  }

  function setParserEdition() {
    const note = $("parser-edition");
    const result = window.BobbyRadarDiagnostics?.session(liveApi,location);
    if (!result) return;
    note.dataset.packageState = result.code;
    const chip = $("edition-chip");
    chip.textContent = result.code === "edition-confirmed" ? "5.5.8 Desktop Preview" :
      result.code === "offline-html" ? "Offline preview" :
      result.code === "edition-unconfirmed" ? "Edition unverified" : "Local workspace";
    chip.title = result.text;
    note.textContent = result.text;
  }

  function setRadarDiagnostic(round, phase) {
    const node = $("radar-diagnostic");
    const mode = window.BobbyLibrary?.projectionFor(round);
    const result = window.BobbyRadarDiagnostics?.replay({
      api: liveApi, round, canAlign: !!window.BobbySetposRadar?.profile(round,mode), phase,
      surface: phase === "pending" ? null : viewer.firstChild?.getAttribute?.("data-bobby-surface"),
      positionPhase: phase === "pending" ? null : viewer.firstChild?.getAttribute?.("data-bobby-space"),
      artMode: phase === "pending" ? null : viewer.firstChild?.getAttribute?.("data-bobby-art"),
      reviewedBuilds: window.BobbySetposRadar?.backdropProfile?.(round)?.patches,
    });
    node.hidden = !result;
    node.textContent = result?.text || "";
    const details=viewer.querySelector("[data-bobby-replay-diagnostic]");
    if (details) {details.textContent=node.textContent;details.hidden=!node.textContent;}
    if (result) {
      node.dataset.artState = result.artCode;
      node.dataset.dotState = result.dotCode;
    } else {
      delete node.dataset.artState;
      delete node.dataset.dotState;
    }
  }

  async function detectLocalParser() {
    setParserEdition();
    if (!/^https?:$/.test(location.protocol) ||
        !["127.0.0.1", "localhost", "[::1]"].includes(location.hostname)) return;
    parserState = "checking";
    $("parser-status").textContent = "Checking local parser…";
    $("parser-detail").textContent = "Checking whether this browser session is connected to CS2.AI’s local parser.";
    if (mode === "empty") $("library-note").textContent = initialLibraryCopy();
    const timeout = new AbortController();
    const timer = setTimeout(() => timeout.abort(), 5000);
    try {
      const res = await fetch("/api/health", {cache: "no-store", redirect: "error", credentials: "omit", signal: timeout.signal});
      if (!res.ok || !res.headers.get("content-type")?.includes("application/json")) throw new Error("Local parser unavailable");
      const info = await res.json();
      if (info?.ok !== true || info.api !== "bobby-scout" ||
          !Number.isInteger(info.maxDemoBytes) || !Number.isInteger(info.maxCompressedBytes) ||
          info.maxDemoBytes <= 0 || info.maxCompressedBytes <= 0) throw new Error("Local parser unavailable");
      liveApi = info;
      const canRegulation = Array.isArray(info.scoutModes) && info.scoutModes.includes("regulation");
      $("scout-mode-control").hidden = !canRegulation;
      if (!canRegulation) scoutMode.value = "pistols";
      parserState = "ready";
      $("parser-status").className = "workbench-status is-ready";
      $("parser-status").textContent = "Local parser ready";
      const supported = Array.isArray(info.supportedMaps) ? info.supportedMaps : ["de_dust2"];
      const labels = [...new Set(supported.map(value => window.BobbyLibrary.mapMeta(
        typeof value === "string" ? value : value?.key || value?.label
      )?.label).filter(Boolean))];
      const scopeLabel = canRegulation ? "verified regulation" : "pistols";
      $("supported-maps-heading").textContent = labels.length ? labels.join(" / ") + " · " + scopeLabel
        : canRegulation ? "Verified regulation rounds" : "Pistol rounds";
      const projectionNote = $("projection-capability");
      projectionNote.hidden = !labels.length;
      projectionNote.textContent = "Supported maps use the same overview across builds. " +
        "CS2.AI shows where recorded coordinates project and notes unreviewed alignment.";
      $("parser-detail").textContent = "CS2.AI can parse up to " + maxRecordings +
        " local .dem or .dem.zst recordings in one Scout run. Nothing is parsed before you confirm.";
      if (info.supportsSecondPistol === false) {
        $("pistol-scope").textContent = "This parser supports R1 only. It can show historical CT setup counts, timestamped utility, and sampled player routes.";
      }
      if (canRegulation) {
        $("pistol-scope").textContent = "Pistols by default. All verified regulation adds later rounds and freeze-end gear snapshots. Overtime is not included.";
      }
      $("overlay-capability").hidden = info.calloutOverlayConfigured !== true;
      $("welcome-note").textContent = "Confirm a file or folder selection to see the Scout results and replay here. The synthetic sample stays separate.";
      localLibrary = info.localDemoLibraryAvailable === true && !testFixtures;
      document.body.classList.toggle("local-demo-library",localLibrary);
      if (localLibrary) dockNativeLibrary();
      if (!testFixtures) $("welcome-note").textContent = "Choose your demo folder to scout new recordings or open a saved replay.";
      connectRemembered(info);
      $("home-button").hidden = !localLibrary;
      $("settings-open").hidden = !(localLibrary && rememberedAuthorized);
      if (canRegulation) {
        $("unavailable-capabilities").textContent = "Out of scope: overtime replay, unsupported maps, inferred buy intent, and automatic match reconciliation.";
      }

    } catch {
      parserState = "unavailable";
      $("parser-status").textContent = "Local parser not connected";
      $("parser-detail").textContent = testFixtures ? "File and folder inventory still work. Start CS2.AI’s local parser to scout real demos, or use the synthetic sample." : "Open CS2.AI from its Windows launcher to connect the local library.";
    } finally {
      clearTimeout(timer);
      setParserEdition();
      if (mode === "empty") $("library-note").textContent = initialLibraryCopy();
      if (mode === "folder") {
        // A late health response can supply the per-file size limit.
        folderChecked = new Set([...folderChecked].filter(id => folderEntries.some(e =>
          e.id === id && (!liveApi || !fileIssue(e.file)))));
        renderFolderEntries();
        refreshFolderChecks();
      }
      updateInventoryNote();
    }
  }

  function localRows(files) {
    return files.map((file) => ({name: file.name, aliases: [], copies: 1, size: file.size, status: "uninspected"}));
  }

  function displayLeaf(value) {
    return typeof value === "string" && value.trim() && value.length <= 255 &&
      !/[\\/:\x00-\x1f\x7f]/.test(value) ? value : "";
  }

  function displayLocalPath(value) {
    // User-facing native metadata only. Do not put it on file or report objects.
    return typeof value === "string" && value.length <= 32767 &&
      /^(?:[A-Za-z]:[\\/]|\\\\|\/)/.test(value) && !/[\x00-\x1f\x7f]/.test(value) ? value : "";
  }

  function verifiedTeams(pair) {
    return Array.isArray(pair) && pair.length===2 && pair.every(team=>typeof team==="string" &&
      team.trim() && team.length<=256 && !/[\x00-\x1f\x7f]/.test(team)) ? pair.map(team=>team.trim()) : null;
  }

  function rememberedInventory(payload) {
    if (!payload || !["ready", "not-configured", "stale"].includes(payload.status)) {
      throw new Error("The local folder service did not return a usable inventory.");
    }
    const native = localLibrary && rememberedAuthorized;
    const roots=[],rootIds=new Set();
    if (native && Array.isArray(payload.roots)) {
      for (const raw of payload.roots.slice(0,8)) {
        if (!raw || typeof raw.id!=="string" || !/^[a-f0-9]{32}$/.test(raw.id) || rootIds.has(raw.id)) continue;
        const path=displayLocalPath(raw.folderPath);
        roots.push({id:raw.id,folderPath:path,name:displayLeaf(raw.name)||"Saved folder",
          status:["ready","stale","unknown"].includes(raw.status)?raw.status:"unknown"});
        rootIds.add(raw.id);
      }
    }
    const rootId=payload.rootId==="all"||rootIds.has(payload.rootId) ? payload.rootId : null;
    const selectedRoot=roots.find(root=>root.id===rootId);
    const entries = [];
    const seen = new Set();
    if (payload.status === "ready") {
      if (!Array.isArray(payload.entries)) throw new Error("The local folder service did not return a usable inventory.");
      for (const raw of payload.entries.slice(0, 200)) {
        const name = displayLeaf(raw?.name);
        if (!name || !/\.dem(?:\.zst)?$/i.test(name) || !/^[a-f0-9]{32}$/.test(raw.id) ||
            seen.has(raw.id) || !Number.isSafeInteger(raw.size) || raw.size <= 0) continue;
        seen.add(raw.id);
        const file = {id: raw.id, name, size: raw.size,
          lastModified: Number.isSafeInteger(raw.lastModified) ? raw.lastModified : null};
        if (localLibrary) {
          file.status = Object.hasOwn(libraryStatuses, raw.status) ? raw.status : "unknown";
          file.error = typeof raw.error === "string" ? raw.error.slice(0,500) : "";
          file.mapName = typeof raw.mapName === "string" ? raw.mapName.slice(0,70) : "";
          file.availableModes = Array.isArray(raw.availableModes) ? raw.availableModes.filter(m=>m==="regulation"||m==="pistols") : [];
          file.lastViewedMode = file.availableModes.includes(raw.lastViewedMode) ? raw.lastViewedMode : null;
        }
        const teamMatchup=native ? verifiedTeams(raw.teamMatchup) : null;
        entries.push({...file, file, relativePath: name, teamMatchup,
          canIdentifyTeams:native && raw.canIdentifyTeams===true,
          identificationStatus:native && raw.identificationStatus==="unknown" ? "unknown" : "",
          displayPath: native ? displayLocalPath(raw.filePath) : "", rootId:rootIds.has(raw.rootId)?raw.rootId:null});
      }
    }
    return {status: payload.status, folderName: displayLeaf(payload.folderName) ||
        (rootId==="all" ? "All folders" : selectedRoot?.name || ""), entries, roots,rootId,
      folderPath: native && payload.status==="ready" && (rootId!=="all" || roots.length===1) ? displayLocalPath(payload.folderPath) : "",
      includeSubfolders: native && payload.includeSubfolders===true,
      matchupsPending: native && payload.matchupsPending===true,
      skipped: native && Number.isSafeInteger(payload.skipped) && payload.skipped>0 ? payload.skipped : 0,
      limited: payload.limited === true || (payload.entries?.length || 0) > 200};
  }

  function rememberedError(message = "") {
    $("remembered-error").textContent = message;
    $("remembered-error").hidden = !message;
  }

  function syncRootSelector() {
    const select=$("remembered-root");
    const visible = localLibrary && rememberedAuthorized && !report && !toolsActive && rememberedData?.roots?.length>0;
    $("remembered-root-label").hidden=!visible;
    if (!visible) {select.replaceChildren();select.removeAttribute("title");return;}
    const roots=rememberedData.roots;
    const all=el("option","","See All Folders");all.value="all";
    const parentOf=root=>root.folderPath?.split(/[\\/]/).filter(Boolean).at(-2) || "";
    const options=roots.map(root=>{
      const siblings=roots.filter(r=>r.id!==root.id&&r.name.toLocaleLowerCase()===root.name.toLocaleLowerCase());
      let text=root.name;
      if (siblings.length) {
        const parent=parentOf(root);
        text+=" ("+(parent && !siblings.some(r=>parentOf(r).toLocaleLowerCase()===parent.toLocaleLowerCase()) ? parent : root.folderPath||root.id.slice(0,8))+")";
      }
      if (root.status!=="ready") text+=" · "+(root.status==="stale"?"Unavailable":"Not checked");
      const option=el("option","",text);option.value=root.id;return option;
    });
    select.replaceChildren(all,...options);
    select.value=rememberedRootPending || rememberedData.rootId || "all";
    const path=roots.find(root=>root.id===select.value)?.folderPath;
    if(path) select.title=path;else select.removeAttribute("title");
    select.disabled=Boolean(rememberedControl || importRequest || identifyBusy());
  }

  function syncInventoryPaths() {
    syncRootSelector();
    const current = localLibrary && rememberedAuthorized && !rememberedNeedsRefresh && !toolsActive &&
      rememberedRootPending===null && rememberedControl!=="disconnect" &&
      mode === "remembered" && rememberedData?.status === "ready" && !inventoryPanel.hidden && !$("library-settings").hidden;
    const folderPath=current ? rememberedData.folderPath : "";
    const known=current ? new Map(folderEntries.map(entry=>[entry.id,entry])) : new Map();
    const showColumn=Boolean(current);
    inventoryScroll.classList.toggle("native-paths",showColumn);
    tableHeader.querySelector(".inv-folder").textContent=showColumn?"Path":"Folder";
    tableHeader.querySelector(".inv-matchup").hidden=!showColumn;
    folderSearch.placeholder=showColumn?"Filter by filename or team":"Filter by filename";
    const folderButton=$("folder-location-view");
    $("folder-location").hidden=!folderPath;
    folderButton.textContent=folderPath;
    if (folderPath) folderButton.title=folderPath; else folderButton.removeAttribute("title");
    for (const button of folderList.querySelectorAll(".inventory-file-path")) {
      const fullPath=known.get(button.dataset.inventoryId)?.displayPath;
      const folder=window.BobbyWorkbenchStates.containingFolderPath(fullPath);
      button.textContent=showColumn?(folder || "Unavailable"):"";
      button.hidden=!showColumn;
      button.disabled=!fullPath;
      if (folder) button.title=folder; else button.removeAttribute("title");
    }
    for (const cell of folderList.querySelectorAll(".inv-matchup")) {
      const entry=known.get(cell.dataset.inventoryId);
      const label=entry?.teamMatchup?.join(" vs ") || "";
      const busy=Boolean(entry && identifyingTeam===entry.id);
      const value=cell.querySelector(".matchup-label"), identify=cell.querySelector(".identify-teams");
      const can=Boolean(entry?.canIdentifyTeams && !label && effectiveStatus(entry.file)==="not_analyzed" && !fileIssue(entry.file));
      cell.hidden=!showColumn;
      cell.classList.toggle("matchup-unavailable",!label);
      value.textContent=showColumn?label || (busy ? "Identifying teams…" :
        entry?.identificationStatus==="unknown" ? "Teams not verified" : "—"):"";
      identify.hidden=!can || busy;
      identify.disabled=!can || Boolean(identifyBusy() || importRequest || rememberedControl);
      identify.textContent=identify.hidden?"":"Identify teams";
      if (entry) for (const action of cell.closest(".local-row").querySelectorAll(".library-row-action button"))
        action.disabled=Boolean(identifyBusy() || importRequest || rememberedControl || fileIssue(entry.file) ||
          ["analyzing","unknown"].includes(effectiveStatus(entry.file)));
      if (showColumn) cell.title=label || "Team matchup not available";
      else cell.removeAttribute("title");
    }
    syncIdentifyBatchPanel(current);
    if (!current && $("inventory-path-dialog").open) {
      $("inventory-path-value").value="";
      $("inventory-path-dialog").close();
    }
  }

  function showInventoryPath(path,label,{file=false}={}) {
    const dialog=$("inventory-path-dialog");
    if (!path || dialog.open || !inventoryScroll.classList.contains("native-paths")) return;
    $("inventory-path-title").textContent=label;
    $("inventory-path-label").textContent=file?"Full file path":"Folder path";
    $("inventory-path-copy").textContent=file?"Copy full file path":"Copy folder path";
    $("inventory-path-value").value=path;
    $("inventory-path-status").textContent="";
    dialog.showModal();
    $("inventory-path-value").focus();
  }

  function identifyBusy() {
    return Boolean(identifyingTeam || identifyBatch?.active);
  }

  function canIdentify(entry) {
    return Boolean(entry?.canIdentifyTeams && !entry.teamMatchup &&
      effectiveStatus(entry.file)==="not_analyzed" && !fileIssue(entry.file));
  }

  function batchCandidates() {
    return folderEntries.filter(entry=>canIdentify(entry)&&entry.identificationStatus!=="unknown");
  }

  function batchScopeReady() {
    return localLibrary && rememberedAuthorized && !rememberedNeedsRefresh && !toolsActive &&
      mode==="remembered" && rememberedData?.status==="ready" && inventoryReady &&
      !inventoryPanel.hidden && !$("library-settings").hidden;
  }

  function syncIdentifyBatchPanel(visible=batchScopeReady()) {
    const panel=$("identify-batch"),start=$("identify-all-teams"),stop=$("identify-batch-stop");
    const hint=$("identify-batch-note"),status=$("identify-batch-status"),run=identifyBatch;
    panel.hidden=!visible && !run?.active && !run?.reason;
    if (panel.hidden) {
      status.textContent=hint.textContent="";
      return;
    }
    const scope=rememberedData?.rootId==="all"?"See All Folders":rememberedData?.folderName || "Selected folder";
    const left=visible?batchCandidates().length:0;
    const capped=rememberedData?.limited ? " Only listed demos are included (up to 160). Narrow the folder scope to see other recordings." : "";
    start.textContent=rememberedData?.limited?"Identify listed demos":"Identify all teams";
    hint.textContent=scope+" · "+left+" eligible in the loaded list. Ignores search and status filters. No Scout run."+capped;
    start.disabled=!visible || !left || identifyBusy() || Boolean(importRequest || rememberedControl);
    stop.hidden=!run?.active;stop.disabled=Boolean(run?.stopRequested);
    if (!run) {status.textContent="";return;}
    if (run.active) {
      status.textContent=run.stopRequested ? "Stopping after the current demo…" :
        "Identifying "+Math.min(run.done+1,run.total)+" of "+run.total+(run.current?" · "+run.current:"")+"…";
    } else {
      const skipped=run.total-run.done;
      const skippedText=skipped ? " "+skipped+" not attempted." : "";
      status.textContent=(run.reason || (run.stopRequested?"Stopped.":"Finished."))+" "+run.identified+" identified · "+
        run.unknown+" not verified · "+run.failed+" failed."+skippedText+" No demos were scouted.";
    }
  }

  function identifyTicketStale(error) {
    // Older local endpoints return this ticket failure as 422, like other
    // invalid inputs. Only stop for the known stale/changed messages.
    return error?.status===409 || error?.status===422 && [
      "The recording changed or is unavailable. Refresh the folder before scouting.",
      "This recording changed. Choose Re-scout instead.",
    ].includes(error.message);
  }

  async function readTeamIdentity(entry) {
    const result=await window.BobbyLibrary.rememberedRequest("identify-teams",{id:entry.id});
    const names=verifiedTeams(result?.teamMatchup);
    if (!["identified","unknown"].includes(result?.identificationStatus) ||
        (result.identificationStatus==="identified")!==Boolean(names)) {
      throw new Error("The local library returned an incomplete team identification.");
    }
    entry.teamMatchup=names;
    entry.identificationStatus=names?"identified":"unknown";
    return names;
  }

  async function identifyAllTeams() {
    if (!batchScopeReady() || identifyBusy() || importRequest || rememberedControl) return;
    const candidates=batchCandidates();
    if (!candidates.length) return;
    const scopeEntries=folderEntries, scope=rememberedData.rootId, include=rememberedData.includeSubfolders;
    const run={active:true,stopRequested:false,reason:"",current:"",total:candidates.length,done:0,identified:0,unknown:0,failed:0};
    identifyBatch=run;
    rememberedError("");
    scoutMode.disabled=true;
    syncRememberedPanel();updateInventoryNote();
    $("identify-batch-stop").focus({preventScroll:true});
    try {
      for (const entry of candidates) {
        if (run.stopRequested) break;
        if (!batchScopeReady() || folderEntries!==scopeEntries || rememberedData.rootId!==scope ||
            rememberedData.includeSubfolders!==include) {
          run.reason="Folder scope changed. Batch stopped.";
          break;
        }
        if (!canIdentify(entry) || entry.identificationStatus==="unknown") continue;
        identifyingTeam=entry.id;run.current=entry.name;
        syncRememberedPanel();
        try {
          if (await readTeamIdentity(entry)) run.identified++;
          else run.unknown++;
        } catch(error) {
          run.failed++;
          if (error?.status===401 || error?.status===403 || error?.status===404) {
            rememberedAuthorized=false;run.reason="Local library session ended. Reopen CS2.AI to continue.";
          } else if (identifyTicketStale(error)) {
            rememberedNeedsRefresh=true;run.reason="A recording changed or is unavailable. Refresh the folder before continuing.";
          } else if (error?.status===429 || error?.status===503 ||
              error?.status===422 && error.message==="Wait until Scout has finished before identifying teams.") {
            run.reason="The local library is busy. Try again after it finishes.";
          } else if (error instanceof TypeError) {
            run.reason="The local library could not be reached. Reopen CS2.AI to continue.";
          }
        } finally {
          run.done++;identifyingTeam=null;
        }
        if (run.reason || run.stopRequested) break;
        // Give the browser an event turn to deliver a Stop click even when
        // several cached requests finish quickly. Never abort the active read.
        await new Promise(resolve=>setTimeout(resolve,0));
      }
    } finally {
      run.active=false;
      scoutMode.disabled=Boolean(importRequest);
      const stop=$("identify-batch-stop"), moveFocus=document.activeElement===stop || document.activeElement===document.body;
      syncRememberedPanel();updateInventoryNote();
      if (moveFocus) $("identify-batch-status").focus({preventScroll:true});
    }
  }

  async function identifyTeams(entry,trigger) {
    if (!localLibrary || !rememberedAuthorized || rememberedNeedsRefresh || mode!=="remembered" || toolsActive ||
        inventoryPanel.hidden || !folderEntries.includes(entry) || !entry.canIdentifyTeams || entry.teamMatchup ||
        effectiveStatus(entry.file)!=="not_analyzed" || fileIssue(entry.file) || identifyBusy() || importRequest || rememberedControl) return;
    identifyingTeam=entry.id;
    const row=trigger.closest(".folder-file");
    rememberedError("");syncRememberedPanel();updateInventoryNote();
    say("Identifying teams locally without scouting the recording.");
    try {
      const names=await readTeamIdentity(entry);
      say(names?"Teams identified: "+names.join(" vs ")+". Recording is not analyzed.":"Teams could not be verified. Recording is not analyzed.");
    } catch(error) {
      if (identifyTicketStale(error)) rememberedNeedsRefresh=true;
      if (error?.status===403) rememberedAuthorized=false;
      rememberedError(error?.message || "Could not identify teams. The recording was not analyzed.");
      say("Could not identify teams.");
    } finally {
      identifyingTeam=null;
      syncRememberedPanel();updateInventoryNote();
      if (!toolsActive && row?.isConnected && document.activeElement===document.body) {
        (trigger.hidden || trigger.disabled ? row.querySelector("input") : trigger)?.focus({preventScroll:true});
      }
    }
  }

  function syncRememberedPanel() {
    const panel = $("remembered-library");
    panel.hidden = !rememberedAdvertised;
    syncInventoryPaths();
    syncSettingsFolders();
    if (!rememberedAdvertised) return;
    const controls = $("remembered-controls");
    controls.hidden = !rememberedAuthorized;
    if (localLibrary) {
      $("settings-open").hidden = $("tools-open").hidden = !rememberedAuthorized;
      $("settings-open").disabled = $("tools-open").disabled = Boolean(importRequest || rememberedControl || identifyBusy());
      $("home-button").disabled = Boolean(importRequest || rememberedControl || identifyBusy());
      syncNavigationControls();
      syncTelemetryRefresh();
    }
    const text = $("remembered-status");
    if (mode === "remembered" && !inventoryPanel.hidden) {
      const n = folderEntries.length;
      $("folder-inventory-status").textContent = !rememberedAuthorized ? "Launcher session unavailable. This listing is no longer current." :
        rememberedNeedsRefresh ? "Listing needs refresh. A recording changed or is no longer available." :
        (rememberedData?.folderName || "Remembered folder") + " · " + n + " demo recording" + (n === 1 ? "" : "s") +
        " listed without reading file contents." + (rememberedData?.limited ? (localLibrary && rememberedData.rootId==="all" ?
          " Partial list: up to 160 demos. Select a single folder to narrow it." : " Partial inventory; listing limit reached.") : "") +
        (rememberedData?.skipped ? " Some entries were skipped." : "") +
        (rememberedData?.matchupsPending ? " Refresh to load more team matchups from saved analyses." : "");
    }
    if (!rememberedAuthorized) {
      text.textContent = localLibrary ? "Open CS2.AI from its Windows launcher to access your saved local library." :
        "Reopen CS2.AI from the Windows launcher to use the remembered folder. You can still choose files or a folder manually.";
      return;
    }
    const ready = rememberedData?.status === "ready";
    const stale = rememberedData?.status === "stale";
    const busy = Boolean(rememberedControl || importRequest || identifyBusy());
    const subfolders=$("remembered-subfolders");
    $("remembered-subfolders-label").hidden=!localLibrary || !ready && !stale;
    subfolders.checked=rememberedSubfolderPending ?? rememberedData?.includeSubfolders ?? false;
    subfolders.disabled=busy;
    const pick = $("remembered-pick");
    const roots=rememberedData?.roots || [];
    pick.textContent = localLibrary ? "Add folder" : ready || stale ? "Choose a different folder" : "Choose a folder to remember";
    pick.hidden=localLibrary && roots.length>0;
    pick.disabled=busy;
    const manage=$("remembered-manage");
    manage.hidden=!localLibrary || !roots.length;
    manage.disabled=busy;
    const show = $("remembered-use");
    show.hidden = !ready || mode === "remembered";
    show.disabled = busy || rememberedNeedsRefresh;
    $("remembered-refresh").disabled = busy;
    const remove=$("remembered-disconnect");
    remove.textContent=localLibrary?"Remove folder":"Forget folder";
    remove.hidden=localLibrary && roots.length>0;
    remove.disabled = busy || (!ready && !stale) || localLibrary && roots.length>0 && !roots.some(root=>root.id===rememberedData.rootId);
    remove.title=localLibrary ? "Remove the selected folder from this library. Demo files and saved analyses are kept." : "";
    if (identifyBusy()) {
      text.textContent="Identifying teams locally. No Scout run started.";
    } else if (rememberedControl) {
      text.textContent = rememberedControl === "pick"
        ? "Finish or cancel the Windows folder chooser."
        : rememberedControl === "disconnect" ? "Removing the folder from the library. Demo files are not changed."
        : (rememberedSubfolderPending ?? rememberedData?.includeSubfolders) ?
          "Reading this folder and its subfolders. No demos are parsed." : "Checking remembered folder metadata only…";
    } else if (rememberedNeedsRefresh) {
      text.textContent = "A selected recording changed or is no longer available. Refresh the remembered folder before scouting again.";
    } else if (ready) {
      const unavailable=roots.filter(root=>root.status==="stale").length;
      text.textContent = (rememberedNotice ? rememberedNotice + " " : "") + (rememberedData.rootId==="all"?"All folders":"Remembered: "+
        (rememberedData.folderName || "Selected folder")) + " · " + rememberedData.entries.length + " recordings listed." +
        (rememberedData.rootId==="all" && unavailable ? " "+unavailable+" "+(unavailable===1?"folder is":"folders are")+" unavailable; other folders are shown." : "");
    } else if (stale) {
      text.textContent = localLibrary ? "The saved folder scope is unavailable. Reconnect it and refresh, or select another folder." :
        "Remembered folder unavailable. It may have moved or be inaccessible. Choose it again or forget it.";
    } else {
      text.textContent = rememberedNotice || (localLibrary ? "No folders saved. Add a local demo folder to start." :
        "No folder remembered. Choose a local demo folder to remember on this computer.");
    }
  }

  function openRememberedInventory(preserveSelection = false) {
    if (!rememberedAuthorized || rememberedData?.status !== "ready" || rememberedNeedsRefresh) return;
    const prior = preserveSelection && mode === "remembered" ? new Set(folderChecked) : new Set();
    identifyBatch=null;
    ++inputGeneration;
    cancelImport();
    closeReport();
    showError();
    clearFolder();
    fileInput.value = "";
    fileList.replaceChildren();
    fileList.hidden = true;
    $("batch-results").hidden = true;
    mode = "remembered";
    inventoryReady = true;
    allBytesChecked = false;
    folderEntries = rememberedData.entries;
    $("folder-filter-label").hidden = !localLibrary;
    if (localLibrary) $("folder-remembered-note").textContent = "Folders and analyses stay on this PC. Opening a saved analysis does not parse its demo again.";
    folderChecked = new Set(folderEntries.filter(entry => prior.has(entry.id) && (!localLibrary || !blocksBulkSelection(entry.file))).map(entry => entry.id));
    setSelection("Remembered folder · " + (rememberedData.folderName || "Selected folder"));
    $("folder-inventory").hidden = false;
    $("folder-tools").hidden = !folderEntries.length;
    $("folder-session-note").hidden = true;
    $("folder-remembered-note").hidden = false;
    $("folder-inventory-status").textContent = folderEntries.length + " demo recording" + (folderEntries.length === 1 ? "" : "s") +
      " listed without reading file contents." + (rememberedData.limited ? " Partial inventory; listing limit reached." : "");
    renderFolderEntries();
    refreshFolderChecks();
    syncRememberedPanel();
  }

  function closeRememberedInventory() {
    if (mode !== "remembered") return;
    ++inputGeneration;
    closeReport();
    clearFolder();
    mode = "empty";
    folderEntries = [];
    selectedFiles = [];
    inventoryReady = false;
    librarySelection.hidden = true;
    $("batch-results").hidden = true;
    scoutButton.disabled = true;
    $("library-note").textContent = initialLibraryCopy();
  }

  async function requestRemembered(action, {startup = false, includeSubfolders = null, rootId = null} = {}) {
    if (!rememberedAuthorized || rememberedControl || importRequest || identifyBusy()) return;
    const generation = inputGeneration;
    rememberedControl = action;
    rememberedSubfolderPending = localLibrary && action==="inventory" && typeof includeSubfolders==="boolean" ? includeSubfolders : null;
    rememberedRootPending = localLibrary && typeof rootId==="string" && (rootId==="all" || /^[a-f0-9]{32}$/.test(rootId)) ? rootId : null;
    rememberedNotice = "";
    rememberedError();
    syncRememberedPanel();
    updateInventoryNote();
    try {
      const data=rememberedRootPending!==null ? {rootId:rememberedRootPending} :
        rememberedSubfolderPending===null ? undefined : {includeSubfolders:rememberedSubfolderPending};
      const payload = await window.BobbyLibrary.rememberedRequest(action, {mode:scoutMode.value,data});
      const next = rememberedInventory(payload);
      if (payload.cancelled === true) {
        // The picker did not replace the selected folder. Its response may
        // carry refreshed metadata; never pair those counts with older rows.
        if (mode !== "remembered") rememberedData = next;
        rememberedNotice = "Folder choice cancelled.";
        if (mode === "remembered" && selectedFiles.some(file => !next.entries.some(entry => entry.id === file.id))) {
          rememberedNeedsRefresh = true;
        }
        return;
      }
      rememberedData = next;
      rememberedNeedsRefresh = false;
      if (localLibrary && !toolsActive && (rememberedRootPending!==null || next.roots.length)) nativeHome=true;
      if (action === "disconnect") {
        rememberedNotice = localLibrary ? "Folder removed from the library. Demo files and saved analyses were kept." : "Folder forgotten. No demo files were deleted.";
        if (localLibrary && next.status==="ready") openRememberedInventory(true);
        else closeRememberedInventory();
      } else if (next.status !== "ready") {
        closeRememberedInventory();
      } else if (generation === inputGeneration && (action === "pick" || mode === "remembered" ||
          mode === "empty" && (startup || localLibrary && nativeHome && !toolsActive))) {
        openRememberedInventory(action === "inventory" && !startup);
      }
    } catch (error) {
      if (error?.status === 403 || error?.status === 404) rememberedAuthorized = false;
      rememberedError(error?.status === 403 || error?.status === 404
        ? (localLibrary ? "This session is unavailable. Reopen CS2.AI from its Windows launcher." : "This launcher session is unavailable. Reopen CS2.AI or choose local files manually.")
        : error?.message || "Could not finish the remembered-folder request.");
    } finally {
      rememberedControl = null;
      rememberedSubfolderPending = null;
      rememberedRootPending = null;
      if (localLibrary && mode === "remembered") {renderFolderEntries();refreshFolderChecks();}
      syncRememberedPanel();
      updateInventoryNote();
    }
  }

  function connectRemembered(info) {
    rememberedAdvertised = info.rememberedLibraryAvailable === true;
    rememberedAuthorized = window.BobbyLibrary.enableRemembered(info);
    syncRememberedPanel();
    if (rememberedAuthorized) {
      $("unavailable-capabilities").textContent = "Out of scope: full-buy and eco rounds, maps outside the supported list, and automatic match reconciliation.";
      requestRemembered("inventory", {startup: true});
    }
  }

  const libraryStatuses=Object.freeze({
    not_analyzed:["Not analyzed","Scout"],analyzing:["Analyzing…","Working…"],analyzed:["Analyzed","Open"],
    changed:["Changed","Re-scout"],needs_rescout:["Needs re-scout","Re-scout"],failed:["Failed","Retry"],unknown:["Unavailable","Unavailable"]
  });
  function effectiveStatus(file) {
    if (!scopeExplicit && file.status==="not_analyzed" && file.availableModes?.length) return "analyzed";
    return file.status || "unknown";
  }
  function blocksBulkSelection(file) {
    return ["changed","needs_rescout","analyzing","unknown"].includes(effectiveStatus(file));
  }
  function hasCachedMode(file, scope) {
    if (file.status==="needs_rescout") {
      // Only an explicitly chosen compatible alternate mode may open. Never
      // interpret last-viewed/legacy metadata as a current cache in this scope.
      return scope!==scoutMode.value && Boolean(file.availableModes?.includes(scope));
    }
    return (file.status==="analyzed" || file.status==="not_analyzed") &&
      (file.availableModes?.includes(scope) || file.status==="analyzed" && scoutMode.value===scope);
  }
  function librarySelectionMode(files) {
    const selected=scoutMode.value==="regulation"?"regulation":"pistols";
    if (scopeExplicit || !files.length || files.some(file=>file.status==="needs_rescout")) return selected;
    // An explicit scope always wins. Otherwise reopen the last-viewed or common cached scope.
    if (files.length===1 && files[0].lastViewedMode && hasCachedMode(files[0],files[0].lastViewedMode)) return files[0].lastViewedMode;
    if (files.every(file=>hasCachedMode(file,selected))) return selected;
    const other=selected==="pistols" ? "regulation" : "pistols";
    return files.every(file=>hasCachedMode(file,other)) ? other : selected;
  }
  function fStatus(file,status,message) {file.status=status;file.error=message;renderFolderEntries();}
  function sizeLabel(bytes) {
    if (!Number.isFinite(bytes)) return "";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / 1048576).toFixed(1) + " MB";
  }

  async function inventory() {
    const generation = ++inputGeneration;
    const files = Array.from(fileInput.files || []);
    cancelImport();
    showError();
    clearFolder();
    $("batch-results").hidden = true;
    selectedFiles = files;
    inventoryReady = false;
    closeReport();
    scoutButton.disabled = true;
    fileList.replaceChildren();
    fileList.hidden = true;
    if (!files.length) {
      mode = "empty";
      syncRememberedPanel();
      librarySelection.hidden = true;
      $("library-note").textContent = initialLibraryCopy();
      return;
    }
    mode = "files";
    syncRememberedPanel();
    setSelection("Checking " + files.length + " local file" + (files.length === 1 ? "" : "s") + "…");
    $("library-note").textContent = "Inventory only. A local byte check can group identical files. No upload, demo parsing, or match reconciliation.";
    let rows = localRows(files);
    if (window.BobbyLibrary?.inspect && files.length <= maxRecordings) {
      try {
        rows = await window.BobbyLibrary.inspect(files);
      } catch {
        // In environments without a local hashing API, retain file names.
      }
    }
    if (generation !== inputGeneration) return;
    allBytesChecked = rows.every((row) => row.status === "verified");
    setSelection("Individual files · " + files.length + " selected · " + rows.length +
      " inventory entr" + (rows.length === 1 ? "y" : "ies"));
    for (const row of rows) {
      const line = el("li", "file-line");
      const file = el("div", "file-label");
      file.append(el("strong", "", row.name), el("span", "file-size", sizeLabel(row.size)));
      if (row.aliases?.length) file.append(el("span", "file-aliases", "Also selected as: " + row.aliases.join(", ")));
      const detail = row.copies > 1 ? row.copies + " identical copies" :
        row.status === "verified" ? "Byte-checked" : "Not byte-checked";
      const badge = el("span", "pill file-status", detail);
      if (row.reason) badge.title = row.reason;
      line.append(file, badge);
      fileList.append(line);
    }
    fileList.hidden = false;
    inventoryReady = true;
    updateInventoryNote();
    say(files.length + " files added to local inventory." + (liveApi ? "" : " Demo parsing is not available in this preview."));
  }

  function keepInventoryFocusVisible(control) {
    if (!(control instanceof HTMLElement) || !folderList.contains(control) || !control.matches(":focus-visible")) return;
    const bounds = control.getBoundingClientRect(), header = tableHeader.getBoundingClientRect();
    const scroller=inventoryScrollSurface(), viewport=scroller.getBoundingClientRect();
    // Keep the tab stop, not the full row, clear of the sticky heading.
    // Moving a pointer-focused button here would retarget the pending click.
    if (bounds.top < Math.max(viewport.top,header.bottom)) scroller.scrollTop -= Math.max(viewport.top,header.bottom) - bounds.top + 4;
    else if (bounds.bottom > viewport.bottom) scroller.scrollTop += bounds.bottom - viewport.bottom + 4;
  }

  function refreshFolderChecks() {
    selectedFiles = folderEntries.filter(entry => folderChecked.has(entry.id)).map(entry => entry.file);
    const count = selectedFiles.length;
    placeInventoryControls(!inventoryPanel.hidden && !$("library-settings").hidden);
    $("folder-selection-count").textContent = count + " of " + maxRecordings + " selected";
    $("folder-clear").disabled = count === 0;
    for (const checkbox of folderList.querySelectorAll("input[type=checkbox]")) {
      const entry = folderEntries.find(item => String(item.id) === checkbox.value);
      checkbox.checked = !!entry && folderChecked.has(entry.id);
      checkbox.disabled = !entry || (liveApi && !!fileIssue(entry.file)) ||
        (localLibrary && mode==="remembered" && (Boolean(importRequest) || blocksBulkSelection(entry.file))) ||
        (!checkbox.checked && count >= maxRecordings);
    }
    updateInventoryNote();
    keepInventoryFocusVisible(document.activeElement);
  }

  function changeFolderSelection(change) {
    ++inputGeneration;
    cancelImport();
    closeReport();
    showError();
    $("batch-results").hidden = true;
    change();
    refreshFolderChecks();
  }

  function renderFolderEntries() {
    const search = folderSearch.value.trim().toLocaleLowerCase();
    const filter = localLibrary && mode === "remembered" ? $("folder-analysis-filter").value : "all";
    const shown = folderEntries.filter(entry =>
      (entry.relativePath.toLocaleLowerCase().includes(search) ||
        localLibrary && mode==="remembered" && window.BobbyWorkbenchStates.matchupMatches(entry.teamMatchup,search))
      && (filter === "all" || effectiveStatus(entry.file) === filter));
    folderList.replaceChildren();
    const visible=shown.slice(0,folderVisibleLimit);
    const displayNames=localLibrary && mode==="remembered" ?
      window.BobbyWorkbenchStates.inventoryDisplayNames(visible.map(entry=>entry.name)) : new Map();
    for (const entry of visible) {
      const row = el("li", "folder-file");
      const label = el("label", "folder-entry-label");
      const check = el("input", "");
      check.type = "checkbox";
      check.value = String(entry.id);
      check.setAttribute("aria-describedby", "folder-selection-count");
      const shortName=displayNames.get(entry.name);
      if (shortName && shortName!==entry.name) check.setAttribute("aria-label","Select "+entry.name);
      const cells = window.BobbyWorkbenchStates.inventoryCells(document, entry, shortName);
      const detail = cells.querySelector(".inv-name");
      const relative = window.BobbyWorkbenchStates.inventoryModel(entry);
      // On narrow layouts the Folder column collapses. Preserve enough relative
      // path to distinguish identically named recordings without revealing an absolute path.
      if (relative.folder !== "Unavailable" && entry.relativePath === relative.folder + "/" + relative.name)
        detail.prepend(el("span", "inv-prefix", relative.folder + "/"));
      const issue = liveApi && fileIssue(entry.file);
      if (localLibrary && mode==="remembered") check.disabled=Boolean(importRequest) || blocksBulkSelection(entry.file);
      if (issue) {
        const warning = el("span","folder-entry-warning",issue);
        warning.id = "folder-issue-" + folderList.children.length;
        check.setAttribute("aria-describedby","folder-selection-count " + warning.id);
        row.append(warning);
      }
      check.addEventListener("change", () => {
        if (check.checked && (localLibrary && mode==="remembered" && blocksBulkSelection(entry.file) ||
            (folderChecked.size>=maxRecordings || issue) && !folderChecked.has(entry.id))) {
          check.checked = false;
          return;
        }
        changeFolderSelection(() => {
          if (check.checked) folderChecked.add(entry.id);
          else folderChecked.delete(entry.id);
        });
      });
      label.append(check, cells);
      row.prepend(label);
      if (localLibrary && mode === "remembered") {
        row.classList.add("local-row");
        const f = entry.file, st = effectiveStatus(f);
        const pathButton=el("button","quiet path-button inventory-file-path");
        pathButton.type="button";pathButton.hidden=true;
        pathButton.dataset.inventoryId=entry.id;
        pathButton.setAttribute("aria-label","Show full path for "+f.name);
        pathButton.setAttribute("aria-haspopup","dialog");
        pathButton.setAttribute("aria-controls","inventory-path-dialog");
        pathButton.onclick=()=>showInventoryPath(entry.displayPath,"Full file path",{file:true});
        const matchup=el("div","inv-matchup");matchup.hidden=true;
        matchup.dataset.inventoryId=entry.id;
        const identify=el("button","quiet identify-teams");
        identify.type="button";identify.hidden=true;
        identify.setAttribute("aria-label","Identify teams for "+f.name);
        identify.onclick=()=>identifyTeams(entry,identify);
        matchup.append(el("span","matchup-label"),identify);
        row.append(pathButton,matchup);
        row.dataset.analysisStatus = st;
        const controls = el("div","library-row-action");
        const badge = el("span","pill",st==="analyzed" && f.availableModes.length===1 ? "Analyzed · "+(f.availableModes[0]==="regulation"?"Regulation":"Pistols") : libraryStatuses[st][0]);
        badge.dataset.status = st;
        if (f.mapName) badge.title = f.mapName;
        const action = el("button","quiet",libraryStatuses[st][1]);
        action.type="button";
        action.setAttribute("aria-label",action.textContent + " " + f.name);
        action.disabled = !!issue || !!importRequest || !!rememberedControl || ["analyzing","unknown"].includes(st);
        action.onclick = () => {
          if (importRequest || rememberedControl || identifyBusy() || !folderEntries.includes(entry)) return;
          folderChecked = new Set([entry.id]);
          refreshFolderChecks();
          scout();
        };
        controls.append(badge,action);
        const alternateModes=f.availableModes.filter(value=>value!==scoutMode.value);
        if ((scopeExplicit && st==="not_analyzed" || st==="needs_rescout") && alternateModes.length) {
          const alt=alternateModes.includes(f.lastViewedMode)?f.lastViewedMode:alternateModes[0];
          const altAction=el("button","quiet","Open "+(alt==="regulation"?"Regulation":"Pistols"));
          altAction.type="button";altAction.disabled=action.disabled;
          altAction.setAttribute("aria-label",altAction.textContent+" "+f.name);
          altAction.onclick=()=>{if (importRequest || rememberedControl || identifyBusy() || !folderEntries.includes(entry)) return;
            folderChecked=new Set([entry.id]);refreshFolderChecks();scout(alt);};
          controls.append(altAction);
        }
        row.append(controls);
        if (st==="needs_rescout") {
          const warning=el("small","folder-entry-warning evidence-update-warning","Updated evidence format required");
          warning.id="evidence-update-"+entry.id;
          action.setAttribute("aria-describedby",warning.id);
          row.append(warning);
        } else if (f.error && st==="failed") row.append(el("small","folder-entry-warning",f.error));
      }
      folderList.append(row);
    }
    syncInventoryPaths();
    $("folder-empty-filter").hidden = !folderEntries.length || !!shown.length;
    $("folder-more").hidden = shown.length <= folderVisibleLimit;
    $("folder-more").textContent = "Show more recordings (" + Math.max(shown.length - folderVisibleLimit, 0) + ")";
  }

  async function openFolderInventory(source, name) {
    const generation = ++inputGeneration;
    cancelImport();
    closeReport();
    showError();
    clearFolder();
    fileInput.value = "";
    fileList.replaceChildren();
    fileList.hidden = true;
    $("batch-results").hidden = true;
    mode = "folder";
    syncRememberedPanel();
    selectedFiles = [];
    allBytesChecked = false;
    inventoryReady = false;
    scoutButton.disabled = true;
    setSelection("Folder source · " + (name || "Selected folder"));
    $("folder-inventory").hidden = false;
    $("folder-selection-count").textContent = "0 of " + maxRecordings + " selected";
    $("folder-inventory-status").textContent = "Listing demo filenames and sizes…";
    $("library-note").textContent = "Checking folder metadata only. Recording bytes will not be read.";
    const scan = new AbortController();
    folderScan = scan;
    try {
      const result = await window.BobbyLibrary.inventoryFolder(source, {signal: scan.signal});
      if (generation !== inputGeneration || scan.signal.aborted) return;
      folderEntries = result.entries;
      const bits = [folderEntries.length + " demo recording" + (folderEntries.length === 1 ? "" : "s") + " listed."];
      if (result.limited) bits.push("Partial inventory; folder listing limit reached.");
      if (result.unavailable) bits.push("Some folder entries were unavailable.");
      if (result.omitted && !result.limited) bits.push(result.omitted + " other entries not listed.");
      $("folder-inventory-status").textContent = bits.join(" ");
      $("folder-tools").hidden = !folderEntries.length;
    } catch {
      if (generation !== inputGeneration || scan.signal.aborted) return;
      $("folder-inventory-status").textContent = "Folder inventory unavailable.";
      showError("Could not list that folder. Choose the demo files directly or try a different folder.");
    } finally {
      if (folderScan === scan) folderScan = null;
    }
    inventoryReady = true;
    renderFolderEntries();
    refreshFolderChecks();
    say(folderEntries.length + " demo recordings listed. Nothing has been parsed.");
  }

  function chooseNativeFolder() {
    const selected = folderInput.files;
    const files = [];
    // Keep one item beyond the scan cap so the inventory can disclose that
    // more entries exist, without making a full copy of a giant FileList.
    const limit = (window.BobbyLibrary.MAX_FOLDER_SCAN || 2000) + 1;
    for (let i = 0; selected && i < selected.length && i < limit; i++) files.push(selected[i]);
    const root = files[0]?.webkitRelativePath?.split("/")[0];
    openFolderInventory(files, root);
  }

  async function chooseFolderHandle() {
    const generation = inputGeneration;
    try {
      const handle = await window.BobbyLibrary.requestFolder();
      if (handle && generation === inputGeneration) openFolderInventory(handle, handle.name);
    } catch {
      if (generation === inputGeneration) showError("Could not open the folder picker. Choose local files instead.");
    }
  }

  function verifiedSetupLabel(view) {
    return view?.known === true && typeof view.setup === "string" && view.setup.trim() &&
      !window.BobbyLibrary.setupHasSpawn(view.setup);
  }

  function setupIsKnown(round) {
    if (typeof round?.cohortKnown === "boolean") return round.cohortKnown;
    return Boolean(verifiedSetupLabel(round));
  }

  function openingPositionEvidence(round, side) {
    const sample = teamEvidence(round, side)?.openingPositionSample;
    const source = round.source;
    if (!sample || !source || sample.tickClock !== "demo" || source.tickClock !== "demo" ||
        sample.offsetSeconds !== 5 || ![64,128].includes(source.tickRate) ||
        !Number.isSafeInteger(source.freezeEndTick) || !Number.isSafeInteger(source.roundEndTick) ||
        sample.tick !== source.snapshotTick || sample.tick !== source.freezeEndTick + 5 * source.tickRate ||
        sample.tick >= source.roundEndTick || sample.moment !== "tick-" + sample.tick ||
        !Array.isArray(sample.labels) || sample.labels.length < 1 || sample.labels.length > 5 ||
        !sample.labels.every(v => typeof v?.callout === "string" && v.callout.trim() &&
          typeof v.nativeCallout === "string" && Number.isSafeInteger(v.count) && v.count > 0 && v.count <= 5)) return null;
    const total = sample.labels.reduce((n,v)=>n+v.count,0);
    const spawns = sample.labels.filter(v=>window.BobbyLibrary.setupHasSpawn(v.nativeCallout))
      .reduce((n,v)=>n+v.count,0);
    const pin = exactReplayPin(round, sample.moment, sample.tick);
    if (!pin || total !== sample.labeled || total > 5 || spawns !== sample.spawnCount) return null;
    return {sample,pin,spawns};
  }

  function setSetupUtility(setup) {
    const container = $("setup-utility");
    container.replaceChildren();
    container.hidden = true;
    if (!setup) return;
    const rounds = report.rounds.filter((round) => setupIsKnown(round) && round.setup.trim() === setup);
    const items = new Map();
    const stages = ["bought", "carried", "thrown"];
    for (const round of rounds) {
      for (const utility of round.utility || []) {
        if (!/^B\b/i.test(utility.position || "")) continue;
        const key = JSON.stringify([utility.player, utility.item]);
        if (!items.has(key)) items.set(key, {player: utility.player, item: utility.item, observed: new Map()});
        const observed = items.get(key).observed;
        if (!observed.has(round.id)) observed.set(round.id, []);
        observed.get(round.id).push(utility);
      }
    }
    const awards = [];
    for (const item of items.values()) {
      const counts = {};
      for (const stage of stages) {
        let yes = 0, known = 0;
        for (const entries of item.observed.values()) {
          if (entries.some((entry) => entry[stage] === true)) {
            yes++;
            known++;
          } else if (entries.every((entry) => entry[stage] === false)) {
            known++;
          }
        }
        counts[stage] = {yes, known};
      }
      if (counts.carried.yes) awards.push({item, counts});
    }
    awards.sort((a, b) => b.counts.carried.yes - a.counts.carried.yes ||
      b.counts.thrown.yes - a.counts.thrown.yes ||
      (a.item.player + a.item.item).localeCompare(b.item.player + b.item.item));
    if (!awards.length) return;
    const {item, counts} = awards[0];
    container.hidden = false;
    container.append(el("strong", "", "B utility in this setup: " + item.player + " · " + item.item));
    const stageText = stages.map((stage) => {
      const {yes, known} = counts[stage];
      const unknown = rounds.length - known;
      return stage.charAt(0).toUpperCase() + stage.slice(1) + " " + yes + "/" + rounds.length +
        (unknown ? " (" + unknown + " unknown)" : "");
    });
    container.append(el("span", "", stageText.join(" · ")));
  }

  function setFindingsContext(summary, methodology = "") {
    const note = $("evidence-note");
    const content = $("findings-method-content");
    const details = $("findings-method");
    note.textContent = summary;
    if (content.textContent !== methodology || !methodology) details.open = false;
    content.textContent = methodology;
    details.hidden = !methodology;
  }

  // Tactics are optional native evidence, not inferred from the old snapshots.
  function tacticalText(value, max = 144) {
    return typeof value === "string" && value.trim() === value && value.length > 0 &&
      value.length <= max && !/[\p{C}\p{Zl}\p{Zp}]/u.test(value) ? value : "";
  }

  function readTactic(round, side) {
    if (round?.evidenceKind !== "recorded" || !["CT","T"].includes(side)) return null;
    const options = Array.isArray(round.teamOptions) ? round.teamOptions.filter(item=>item?.side === side) : [];
    if (options.length !== 1 && (options.length || round.side !== side || round.teamOptions?.length)) return null;
    const tactic = options.length === 1 ? options[0].tactics : round.tactics;
    if (tactic?.ruleset !== "bobby-tactics-v1" || tactic.side !== side ||
        !["observed","partial","unknown"].includes(tactic.confidence)) return null;
    const s = round.source;
    const exact = (id, tick) => s?.tickClock === "demo" && [64,128].includes(s.tickRate) &&
      Number.isSafeInteger(s.freezeEndTick) && Number.isSafeInteger(s.roundEndTick) &&
      Number.isSafeInteger(tick) && tick >= s.freezeEndTick && tick < s.roundEndTick &&
      id === "tick-" + tick ? exactReplayPin(round,id,tick) : null;
    const pin = exact(tactic.anchorMoment,tactic.anchorTick);
    const primaryLabel = tacticalText(tactic.primaryLabel,64);
    const detail = tacticalText(tactic.detail,220);
    const laneCounts = Object.entries(tactic.laneCounts || {});
    const plausibleLanes = laneCounts.length > 0 && laneCounts.length <= 12 &&
      laneCounts.every(([lane,count]) => /^[A-Z][A-Z0-9_]{0,23}$/.test(lane) &&
        Number.isInteger(count) && count > 0 && count <= 5);
    const backing = pin && Array.isArray(tactic.evidence) && tactic.evidence.some(item =>
      item?.tick === pin.tick && item?.moment === pin.id && tacticalText(item.kind,60));
    const observed = tactic.confidence === "observed" && Boolean(pin && backing && plausibleLanes && primaryLabel && detail);
    const formation=tactic.formationSnapshot, formationLanes=formation?.laneCounts;
    const settledCT=Boolean(observed && side==="CT" && formation?.method==="single-exact-ct-lanes-v2" &&
      formation.tick===pin.tick && formation.moment===pin.id && formation.label===primaryLabel &&
      formationLanes && Object.keys(formationLanes).length===laneCounts.length &&
      laneCounts.every(([lane,count])=>["A","MID","B"].includes(lane) && formationLanes[lane]===count) &&
      laneCounts.reduce((sum,[,count])=>sum+count,0)===5);
    const roster = Array.isArray(round.roster) ? round.roster.filter(p=>p?.side === side) : [];
    const ids = new Map(roster.map(player=>[player.id,player]));
    const aggression = Array.isArray(tactic.earlyAggression) ? tactic.earlyAggression.slice(0,16).flatMap(item => {
      const label = tacticalText(item?.label,64), zone = tacticalText(item?.zone,48);
      const at = exact(item?.moment,item?.startTick), entries = item?.entries, players = item?.playerIds;
      // One independently sampled entry proof per named actor; the exact retained
      // timeline shows the earliest entry. Unlisted or unretained remains unknown.
      if (!label || !zone || !at || !Array.isArray(players) || !Array.isArray(entries) ||
          players.length < 1 || players.length > 5 || entries.length !== players.length ||
          new Set(players).size !== players.length || new Set(entries.map(entry=>entry?.playerId)).size !== entries.length ||
          !players.every(id=>ids.has(id) && entries.some(entry=>entry?.playerId === id)) ||
          entries.some(entry=>!Number.isSafeInteger(entry?.tick) || entry.tick < at.tick ||
            entry.tick > at.tick + 2 * s.tickRate || entry.tick >= s.roundEndTick) ||
          !entries.some(entry=>entry.tick === at.tick)) return [];
      const entrants = entries.slice().sort((a,b)=>a.tick-b.tick).map(entry=>({
        tick:entry.tick, player:tacticalText(ids.get(entry.playerId).label || ids.get(entry.playerId).name,64) || "Unidentified player",
      }));
      return [{label,zone,pin:at,entrants}];
    }).sort((a,b)=>a.pin.tick-b.pin.tick || a.label.localeCompare(b.label,"en")) : [];
    const confidence = observed ? "observed" : tactic.confidence === "unknown" ? "unknown" : "partial";
    const lanes = plausibleLanes ? laneCounts.map(([lane,count]) =>
      count + " " + lane.replace(/_/g," ").replace(/^TUNS$/,"TUNNELS")).join(" / ") : "";
    return {confidence,primaryLabel:observed ? primaryLabel : "",detail:observed || tactic.confidence === "partial" ? detail : "",
      pin:observed ? pin : null, settledCT, lanes, aggression,
      tempo: observed && ["Fast","Default","Late","Hold","Aggressive"].includes(tactic.tempo) ? tactic.tempo : null,
    };
  }

  function pistolSide() {
    if (!report?.real || report.mode === "regulation") return "";
    return ["CT","T"].includes(report.pistolSide) ? report.pistolSide : "";
  }

  function selectedReportSide() {
    return report?.mode === "regulation" ? $("regulation-side").value :
      pistolSide() || (report?.focusTeam ? "CT" : "");
  }

  function verifiedVisibleIds() {
    return new Set((report?.rounds || []).map(row=>row.nativeRoundId).filter(Boolean));
  }

  function tacticalModel() {
    if (!report?.real) return null;
    const mapKey = report.focusMap, team = report.focusTeam;
    const side = selectedReportSide();
    const spec = {team,mapKey,side,mode:report.mode};
    if (!team || !mapKey || !["CT","T"].includes(side) ||
        !report.batch?.captures?.some(c=>c.mapKey === mapKey && c.report.rounds.some(round=>readTactic(round,side)))) return null;
    const eligible = verifiedVisibleIds();
    return window.BobbyOpeningConversion?.tacticalCohorts?.(report.batch,spec,readTactic,eligible,{mergeBuilds:true}) || null;
  }

  function renderTacticalFinding() {
    const side = focusSide || currentRound?.side;
    const one = report?.real ? readTactic(currentRound,side) : null;
    const model = tacticalModel();
    if (!one && !model) return false;
    const finding = $("finding");
    finding.replaceChildren();
    const map = window.BobbyLibrary.mapMeta(model?.scope?.mapKey || currentRound?.mapKey);
    const team = model?.scope?.team || (currentRound ? teamFor(currentRound,side) : "");
    const sideLabel = model?.scope?.side || side;
    const phase = report.mode === "regulation" ? "Regulation" : "Pistols";
    const scope = [map?.label,team,sideLabel,phase].filter(Boolean).join(" · ");
    finding.append(el("span","eyebrow",model ? scope : [scope,currentRound && "R" + currentRound.round].filter(Boolean).join(" · ")));
    const context = $("findings-method");
    context.classList.add("tactical-method");
    $("findings-method-label").textContent = "Coverage & methodology";
    $("findings-method-label").ariaLabel = "Coverage & methodology";
    setSetupUtility(null);
    if (model) {
      const covered = model.cohorts.filter(c => c.known || c.aggression.length);
      const showCT=one?.settledCT && model.scope.side==="CT";
      if (showCT) finding.append(el("p","pattern-stat","Round "+currentRound.round+" · Settled CT positions: "+one.primaryLabel));
      if (!covered.length) finding.append(el("p",showCT?"story-proof":"pattern",
        showCT ? "Not enough verified rounds for a team tendency." : "No verified team tactic in this scope"));
      for (const c of model.cohorts) {
        const block = el("div","tactical-cohort");
        if (model.splitByLineupOrBuild) block.append(el("h4","tactical-scope",c.label + " · distinct lineup"));
        const leads = c.patterns.slice(0,3), pushes = c.aggression.slice(0,2);
        if (leads.length || pushes.length) {
          const rows = el("ul","tactical-counts");
          for (const p of [...leads,...pushes]) {
            const item = el("li","");
            item.append(el("strong","",p.label),el("span","",p.count + (p.count === 1 ? " observed round" : " observed rounds")));
            rows.append(item);
          }
          block.append(rows);
        } else if (covered.length) block.append(el("p","story-proof","No verified example for this lineup."));
        block.append(el("p","story-proof",c.eligible + " eligible rounds · " + c.known + " classified · " +
          c.partial + " partial · " + c.unknown + " unknown"));
        if (c.partialSourceGroups) block.append(el("p","story-proof",
          c.partialSourceGroups + " of " + c.sourceGroups + " source groups have incomplete recording coverage."));
        finding.append(block);
      }
      const coverage = model.cohorts.length ? (model.splitByLineupOrBuild ? "Different lineups kept separate" : "Counts are observed examples") :
        "No source group qualified for this scope";
      const excluded = Object.values(model.sourceExclusions).reduce((a,b)=>a+b,0);
      setFindingsContext(coverage,[
        "Counts use one verified native source per non-overlapping group. Only the same map, recorded team, historical side and exact lineup can combine across builds.",
        ...model.cohorts.map(c => c.label + " builds: " + c.buildCoverage.map(b => b.build + " (" + b.eligible +
          " eligible, " + b.known + " classified, " + b.partial + " partial, " + b.unknown + " unknown)").join("; ") + "."),
        "Team tendencies require five verified players per historical side; ambiguous rosters are not pooled.",
        "A CT formation is a single recorded sample, not a demonstrated hold; early contact may precede it.",
        "Partial and unknown rounds are not no-play observations. No occurrence rate is inferred from missing coverage.",
        "Early aggression counts are verified examples only; an unlisted round does not mean no push.",
        excluded ? excluded + " source groups excluded for ambiguous, overlapping or unverified evidence." : "",
        "Raw +5 s and +10 s positions are samples. Even matching samples do not prove a continuous hold.",
        "The scout describes the recorded movement and event window, not the team's call or intent.",
      ].filter(Boolean).join(" "));
    } else {
      const best = one.primaryLabel || one.aggression[0]?.label;
      finding.append(el("p","pattern",one.settledCT ? "Settled CT positions: "+best :
        best || "Tactic not verified for this side"));
      if (one.pin) finding.append(el("p","pattern-stat",one.detail));
      setFindingsContext(one.confidence === "observed" ? "Verified round observation" :
        one.confidence === "partial" ? "Partial round evidence" : "Unverified tactical evidence",
        "One recorded round, not a team tendency. Replay links are exact observed evidence, not a team call.");
    }
    return true;
  }

  let batchOne = null;
  function drawBatchOne() {
    const summary = batchOne?.summary, api = window.BobbyScoutBrief;
    const view = summary && api.textSections(summary,batchOne.ordinal);
    const card = $("scout-brief-card");
    const rows = $("scout-brief-rows");
    const scope = $("scout-brief-scope");
    card.hidden = !view?.sections?.length;
    rows.replaceChildren();
    scope.textContent = "";
    $("scout-brief-batch2-note").hidden = true;
    $("scout-brief-utility-note").hidden = true;
    if (card.hidden) return;
    const {team,side,mapKey,mode} = view.scope;
    const name = window.BobbyLibrary.mapMeta(mapKey)?.label || mapKey;
    scope.textContent = [team,name,side,mode === "pistols" ? "Pistols" : "Regulation",
      view.eligible + " eligible " + (view.eligible === 1 ? "round" : "rounds")].join(" · ");
    const groups = new Map();
    for (const section of view.sections) {
      const key = ["AWP Tendencies","Opening Duels"].includes(section.group) ? "AWP & opening duels" : section.group;
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(section);
    }
    for (const [label,items] of groups) {
      const chunk = el("div","scout-brief-row");
      const data = el("dd","");
      for (const item of items) {
        const line=el("p","scout-brief-line");
        line.append(el("strong","",item.label),document.createTextNode(": "+item.body));
        data.append(line);
      }
      chunk.append(el("dt","",label),data);
      rows.append(chunk);
    }
    $("scout-brief-note").textContent =
      view.coverage.join(" · ") + ". Counts use the current map, team, historical side, and selected round filters. " +
      (summary.splitByLineupOrBuild ? "Different lineups are separate. " : "") +
      "The same verified lineup can combine across builds." +
      " Missing evidence is not a negative observation.";
    const method=$("scout-brief-batch2-note");
    method.hidden=!view.sections.some(row=>["Solo Anchors & Rotations","Retake & Save Signals","Post-Plant Habits"].includes(row.group));
    method.textContent=side==="CT" ?
      "Solo anchors describe one settled sample. Rotation, retake and save are observed signals, not team intent." :
      window.BobbyScoutBrief.postureMethod;
    $("scout-brief-utility-note").hidden=!view.sections.some(row=>row.group==="Opening Utility");
  }

  function updateBatchOne() {
    const last=batchOne;
    if (!report?.real || !report.focusMap || !report.focusTeam || !window.BobbyScoutBrief) {
      batchOne=null; drawBatchOne(); return;
    }
    const side = selectedReportSide();
    const eligible = verifiedVisibleIds();
    const summary = window.BobbyScoutBrief.summarize(report.batch,{
      team:report.focusTeam,mapKey:report.focusMap,side,mode:report.mode,
    },eligible);
    if (!summary) {batchOne=null;drawBatchOne();return;}
    const populated=summary.cohorts.filter(window.BobbyScoutBrief.hasData);
    if (!populated.length) {batchOne=null;drawBatchOne();return;}
    const same=last?.report===report && last.generation===inputGeneration &&
      ["team","mapKey","side","mode"].every(k=>last.summary.scope[k]===summary.scope[k]) &&
      last.eligibleKey === ([...(eligible || [])].join("|"));
    const ordinal=same && populated.some(c=>c.ordinal===last.ordinal) ? last.ordinal : populated[0].ordinal;
    batchOne={report,generation:inputGeneration,summary,ordinal,eligibleKey:[...(eligible || [])].join("|")};
    const picker=$("scout-brief-cohort");
    $("scout-brief-cohort-choice").hidden = populated.length<2;
    picker.replaceChildren(...populated.map(c=>{
      const option=el("option","","Lineup "+c.ordinal+" · "+c.eligible+" rounds");
      option.value=String(c.ordinal);
      return option;
    }));
    picker.value=String(ordinal);
    if (!same) $("scout-brief-coverage").open=false;
    drawBatchOne();
  }

  function setFinding() {
    updateBatchOne();
    const method = $("findings-method"), methodLabel = $("findings-method-label");
    if (renderTacticalFinding()) {
      $("findings-method-extra").append($("opening-conversion-coverage"));
      return;
    }
    if (method.classList.contains("tactical-method")) {
      method.classList.remove("tactical-method");
      methodLabel.textContent = "?";
      methodLabel.ariaLabel = "How findings are counted";
      $("findings-context-home").after($("opening-conversion-coverage"));
    }
    if (report.mode === "regulation") {
      const finding = $("finding");
      const map = window.BobbyLibrary.mapMeta(report.focusMap);
      const summary = map ? [map.label, report.focusTeam || "", $("regulation-side").value].filter(Boolean).join(" · ")
        : "Choose one map";
      finding.replaceChildren(el("p", "pattern", summary));
      if (!map) finding.append(el("p", "pattern-stat", "Rounds stay separate by map."));
      setFindingsContext(map ? report.rounds.length + " verified source-round entries" : "Choose a map before browsing its rounds.", map
        ? "Only verified regulation windows are listed. Loadout filters use observed freeze-end gear, not guessed buy intent." : "");
      setSetupUtility(null);
      return;
    }
    if (report.real && (!report.focusMap || report.teamCohort || report.multi)) {
      const side = pistolSide() || "CT";
      const finding = $("finding");
      finding.replaceChildren();
      setSetupUtility(null);
      if (!report.teamCohort) {
        finding.append(el("span", "eyebrow", "HISTORICAL " + side + " PISTOLS"),
          el("p", "pattern", !report.focusMap ? "Choose one map" :
            reportTeamNames().length ? "Choose a recorded team" : "Team name unavailable"));
        setFindingsContext(!report.focusMap
          ? "Setups never pool across maps. Select a map first."
          : reportTeamNames().length ? "Recordings are not pooled across different teams."
          : "The parsed recordings for this map did not contain usable team names.");
        return;
      }
      const c = report.teamCohort;
      finding.append(el("span", "eyebrow", "RECORDED " + side + " PISTOL SETUPS"),
        el("p", "pattern", report.focusTeam + " · " + window.BobbyLibrary.mapMeta(report.focusMap)?.label));
      const bySource = c.eligible === 0 || c.verifiedEligible !== c.eligible;
      const denominator = bySource ? "source groups" : "verified match maps";
      if (c.rankings.length) {
        const ranks = el("ol", "ranked-setups");
        for (const [label, count] of c.rankings) {
          ranks.append(el("li", "", label + " · " + count + " of " + c.classified + " classified " + denominator));
        }
        finding.append(ranks);
      } else {
        finding.append(el("p", "pattern-stat", c.eligible ? "No confirmed setups across both samples." : "No verified " + side + " pistol for this team."));
      }
      const counts = c.eligible + " eligible " + (c.eligible === 1 ? denominator.slice(0,-1) : denominator) +
        " · " + c.classified + " classified · " + c.unknown + " unknown";
      const details = [];
      if (c.noConfirmedSide) details.push(c.noConfirmedSide + " source group(s) had this team but no verified " +
        side + " pistol; not in the denominator.");
      if (c.excludedOtherTeam) details.push(c.excludedOtherTeam + " source group(s) did not record that exact team name.");
      if (c.conflicts) details.push(c.conflicts + " round(s) had conflicting setup labels across verified matching sources; counted unknown.");
      if (c.ambiguousTeam) details.push(c.ambiguousTeam + " source group(s) had ambiguous historical sides for this team; not counted.");
      if (report.batch.sources.some(source => source.overlap)) {
        if (c.excludedForOverlap) details.push(c.excludedForOverlap + " possible overlap group(s) excluded pending your review.");
        details.push("Potential duplicates are not automatically merged. Count an overlapping group only if you verified it should vote separately.");
      }
      if (bySource) details.push("Counts are by source group, not verified distinct matches.");
      details.push("A ranked setup repeats non-spawn labels for the same five players at +5 s and +10 s. This does not show a hold or a called play.");
      setFindingsContext(counts, details.join(" "));
      return;
    }
    if (report.real) {
      const round = currentRound || report.rounds[0];
      const showing = focusSide || round.side;
      const team = teamFor(round, showing);
      const finding = $("finding");
      const group = [team, showing].filter(Boolean).join(" · ");
      finding.replaceChildren(el("span", "eyebrow", "ONE RECORDED ROUND"),
        el("p", "pattern", group || "Observed opening"),
        el("p", "pattern-stat", "Round " + round.round + " · " +
          (round.source?.regulationHalf === 2 ? "second-half pistol" : "first-half pistol")));
      const source = round.source || {};
      const focus = teamEvidence(round, showing);
      const parserName = [source.parser, source.parserVersion].filter(Boolean).join(" ");
      setFindingsContext("1 recorded round", [
        verifiedSetupLabel(focus) && !focus.openingSetupRule ? "Recorded positions: " + focus.setup + "." : "",
        "Single-round evidence, not a team tendency.", parserName,
        Number.isInteger(source.freezeEndTick) ? "Freeze ends at tick " + source.freezeEndTick + "." : "",
        source.tickClock ? "Clock: " + source.tickClock + "." : "",
      ].filter(Boolean).join(" "));
      setSetupUtility(null);
      return;
    }
    const counts = new Map();
    for (const round of report.rounds) {
      if (!setupIsKnown(round)) continue;
      const label = round.setup.trim();
      counts.set(label, (counts.get(label) || 0) + 1);
    }
    const groups = [...counts].sort(([ka, a], [kb, b]) => (b - a) || (ka < kb ? -1 : ka > kb ? 1 : 0));
    const total = report.rounds.length;
    const known = groups.reduce((sum, group) => sum + group[1], 0);
    const unknown = total - known;
    const finding = $("finding");
    finding.replaceChildren();
    let topSetup = null;
    if (groups.length) {
      const count = groups[0][1];
      const leaders = groups.filter((group) => group[1] === count);
      if (leaders.length === 1) topSetup = leaders[0][0];
      finding.append(el("span", "eyebrow", leaders.length > 1 ? "TIED TOP OBSERVATIONS" :
        count > 1 ? "MOST FREQUENT OBSERVED SETUP" : "TOP OBSERVED SETUP"));
      finding.append(el("p", "pattern", leaders.map(([setup]) => setup).join(" · ")));
      finding.append(el("p", "pattern-stat", count + " of " + total + " sampled rounds" +
        (leaders.length > 1 ? " each" : "")));
    } else {
      finding.append(el("span", "eyebrow", "NO CLASSIFIED SETUP"),
        el("p", "pattern", "Not enough evidence"));
    }
    setFindingsContext(total + " sampled rounds · " + known + " classified · " + unknown + " unknown",
      "Counts describe synthetic sample snapshots, not a called strategy or a forecast.");
    setSetupUtility(topSetup);
  }

  function recordingPickerLabel(round) {
    return window.BobbyLibrary.savedDemoLabel({filename:round?.match,map_name:round?.mapKey,
      team_names:round?.recordingTeamNames});
  }

  function renderToolbarRecordings() {
    const picker = $("report-recording"), label = $("report-recording-control");
    const eligible = new Map();
    if (report?.real && report.multi) for (const round of report.rounds) {
      if (Number.isSafeInteger(round.sourceOrdinal) && round.sourceOrdinal > 0 && !eligible.has(round.sourceOrdinal))
        eligible.set(round.sourceOrdinal, recordingPickerLabel(round));
    }
    label.hidden = eligible.size < 2;
    const signature=JSON.stringify([...eligible]);
    if (picker.dataset.sources !== signature) {
      picker.dataset.sources=signature;
      const names=[...eligible.values()].map(item=>item.text);
      picker.replaceChildren(...Array.from(eligible,([ordinal,item])=>{
        const repeated=names.filter(text=>text===item.text).length > 1;
        const option=el("option","",item.text+(repeated?" · Recording "+ordinal:""));
        option.value=String(ordinal);
        option.title=item.title;
        return option;
      }));
    }
    const ordinal=String(currentRound?.sourceOrdinal || eligible.keys().next().value || "");
    if (picker.value!==ordinal) picker.value=ordinal;
    picker.title=eligible.get(Number(ordinal))?.title || "";
  }

  function setRoundButtons() {
    const list=report.mode === "regulation" ? $("regulation-pills") : roundList;
    list.replaceChildren();
    list.hidden=report.mode === "regulation" && !report.rounds.length;
    for (const round of report.rounds) {
      const button = el("button", "round-button" + (setupIsKnown(round) ? "" : " is-unknown"));
      button.type = "button";
      button.dataset.roundId = round.id;
      button.setAttribute("aria-pressed", "false");
      const source = report.real ? "Recording " + round.sourceOrdinal : round.match;
      const top = el("span", "round-card-header");
      const badges = el("span", "round-card-badges");
      badges.append(el("strong", "round-card-number", "R" + round.round));
      const scopeSide = report.real ? (report.mode==="regulation" ? round.regulationSide || round.side : pistolSide() || round.side) : round.side;
      button.title = [source,report.real?round.match:"","Round "+round.round].filter(Boolean).join(" · ");
      const tactic = report.real ? readTactic(round,scopeSide) : null;
      if (tactic && tactic.confidence !== "unknown") {
        const full = tactic.primaryLabel || "Partial";
        const short = /^\dA - \dMid - \dB$/.test(full) ? full.replaceAll(" ","").replace("Mid","M") :
          full.length > 17 ? "Tactic" : full;
        const badge = el("span","round-button-badge tactical-badge",short);
        badge.title = full;
        badge.dataset.confidence = tactic.confidence;
        badges.append(badge);
      } else if (!setupIsKnown(round) && (!report.real || report.teamCohort || tactic)) {
        badges.append(el("span", "round-button-badge", "Unknown"));
      }
      top.append(el("span", "round-button-match", source), badges);
      button.append(top);
      if (report.real) {
        const filename = el("span", "round-card-filename", round.match);
        filename.title = round.match;
        button.append(filename);
      }
      button.addEventListener("click", () => {
        if (report?.rounds.includes(round)) selectRound(round);
      });
      list.append(button);
    }
  }

  function signal(value) {
    const [kind, label] = value === true ? ["yes", "Yes"] : value === false ? ["no", "No"] : ["unknown", "Unknown"];
    return el("span", "signal signal--" + kind, label);
  }

  function exactReplayPin(round, id, tick) {
    if (typeof id !== "string" || !Number.isInteger(tick) || tick < 0) return null;
    const matches = round.moments?.filter(moment => moment.id === id || moment.tick === tick);
    return matches?.length === 1 && matches[0].id === id && matches[0].tick === tick ? matches[0] : null;
  }

  function storyTime(round, tick) {
    const start = round.source?.freezeEndTick;
    const rate = round.source?.tickRate;
    return Number.isInteger(tick) && Number.isInteger(start) && tick >= start && Number.isFinite(rate) && rate > 0
      ? "+" + ((tick - start) / rate).toFixed(1) + " s" : Number.isInteger(tick) ? "tick " + tick : "";
  }

  function storyPerson(round, id, snapshot) {
    const player = getRoster(round).find(p => p.id === String(id)) || snapshot;
    const label = player?.label || player?.name || "Unknown player";
    return ["T", "CT"].includes(player?.side) ? label + " (" + player.side + ")" : label;
  }

  function storyContact(round, kind, field) {
    const record = round.contacts;
    const items = record?.[field];
    if (record?.coverage?.[kind] !== "observed" || !Array.isArray(items) || !items.length ||
        !Number.isInteger(items[0]?.tick) || items[0].tick < 0 ||
        items.some(item => item?.tick !== items[0].tick)) return null;
    const event = items[0];
    const tied = items.length > 1;
    const location = event.victimPosition?.positionSampleTick === event.tick
      ? event.victimPosition.nativeCallout : null;
    const description = tied ? items.length + " opposing events at the same tick; order unknown"
      : storyPerson(round, event.attackerId, event.attackerPosition) + " → " +
        storyPerson(round, event.victimId, event.victimPosition) + (location ? " at " + location : "");
    return {label: description, tick: event.tick};
  }

  function pistolOpeningLocation(round) {
    const source = round?.source, contacts = round?.contacts;
    if (report?.real !== true || report.mode === "regulation" || source?.tickClock !== "demo" ||
        !Number.isSafeInteger(source.freezeEndTick) || !Number.isSafeInteger(source.roundEndTick)) return null;
    for (const [kind, field, stream] of [["damage","firstDamage","player_hurt"],["kill","firstKill","player_death"]]) {
      const rows = contacts?.[field];
      if (contacts?.coverage?.[kind] !== "observed" || contacts.coverageReason?.[kind] != null ||
          !Array.isArray(rows) || rows.length !== 1) continue;
      const event = rows[0], victim = event?.victimPosition;
      if (!event || event.kind !== kind || event.source !== stream || event.tickClock !== "demo" ||
          !Number.isSafeInteger(event.sourceOrdinal) || event.sourceOrdinal < 0 ||
          event.id !== stream + ":" + event.sourceOrdinal ||
          !Number.isSafeInteger(event.tick) || event.tick < source.freezeEndTick || event.tick >= source.roundEndTick ||
          !["CT","T"].includes(event.attackerSide) || !["CT","T"].includes(event.victimSide) ||
          event.attackerSide === event.victimSide ||
          !victim || victim.id !== event.victimId || victim.side !== event.victimSide ||
          victim.positionSource !== "parse_ticks_exact" || victim.positionSampleTick !== event.tick ||
          typeof victim.nativeCallout !== "string" || !victim.nativeCallout.trim()) continue;
      const roster = round.roster || [];
      const victims = roster.filter(actor=>actor.id === event.victimId);
      const attackers = roster.filter(actor=>actor.id === event.attackerId);
      if (victims.length !== 1 || victims[0].side !== event.victimSide ||
          attackers.length !== 1 || attackers[0].side !== event.attackerSide) continue;
      const pin = exactReplayPin(round,event.moment,event.tick);
      const location = typeof victim.callout === "string" && victim.callout.trim() || victim.nativeCallout.trim();
      if (pin) return {kind,event,pin,location};
    }
    return null;
  }

  function storyUtility(round, side) {
    const option = teamEvidence(round, side);
    const items = Array.isArray(option?.utility) ? option.utility : side === round.side && Array.isArray(round.utility)
      ? round.utility : [];
    function first(stage, field) {
      const events = items.filter(item => item[stage] === true &&
        Number.isInteger(item[field]) && item[field] >= 0).sort((a,b) => a[field] - b[field]);
      if (!events.length) return null;
      const item = events[0];
      const tick = item[field];
      const ties = events.filter(event => event[field] === tick);
      return {
        tick,
        label: ties.length > 1 ? ties.length + " utility events at one tick; order unknown"
          : [item.player, item.item].filter(Boolean).join(" · ") || "Recorded utility",
      };
    }
    return {release: first("thrown", "throwTick"), effect: first("detonated", "detonationTick")};
  }

  function verifiedTenSecondPin(round, sample) {
    const source = round.source;
    const target = sample.targetTick;
    const freeze = source?.freezeEndTick;
    const rate = source?.tickRate;
    const end = source?.roundEndTick;
    if (sample.tickClock !== "demo" || source?.tickClock !== "demo" || !Number.isSafeInteger(target) ||
        !Number.isSafeInteger(freeze) || !Number.isSafeInteger(rate) || !Number.isSafeInteger(end) ||
        rate <= 0 || target !== freeze + 10 * rate || target >= end || sample.sampleTick !== target ||
        typeof sample.moment !== "string" || !sample.moment) return null;
    const pins = round.moments.filter(moment => moment.id === sample.moment || moment.tick === target);
    return pins.length === 1 && pins[0].id === sample.moment && pins[0].tick === target ? pins[0] : null;
  }

  function tenSecondLabels(sample, pin, side) {
    const counts = sample.counts;
    if (!counts || !["roster", "alive", "dead", "labeled", "unknown"].every(
      key => Number.isInteger(counts[key]) && counts[key] >= 0 && counts[key] <= 10) ||
      counts.alive + counts.dead + counts.unknown !== counts.roster || counts.labeled > counts.alive ||
      !Array.isArray(sample.labels) || sample.labels.length > 10 ||
      !["observed", "unknown"].includes(sample.status)) return null;
    const names = new Map();
    for (const label of sample.labels) {
      if (typeof label?.nativeCallout !== "string" || !label.nativeCallout ||
          typeof label.callout !== "string" || !label.callout ||
          !Number.isInteger(label.count) || label.count < 1 || label.count > 10) return null;
      const key = JSON.stringify([label.nativeCallout, label.callout]);
      if (names.has(key)) return null;
      names.set(key, label.count);
    }
    const seen = new Set();
    const recorded = new Map();
    for (const player of pin.players || []) {
      if (player?.side !== side || player.isAlive !== true || !player.nativeCallout || !player.callout) continue;
      if (typeof player.id !== "string" || !player.id || seen.has(player.id)) return null;
      seen.add(player.id);
      const key = JSON.stringify([player.nativeCallout, player.callout]);
      recorded.set(key, (recorded.get(key) || 0) + 1);
    }
    if (seen.size !== counts.labeled || names.size !== recorded.size ||
        [...names].some(([key, count]) => recorded.get(key) !== count)) return null;
    return {
      counts,
      observed: sample.status === "observed" && sample.known === true && counts.roster === 5 &&
        counts.unknown === 0 && counts.alive > 0 && counts.alive === counts.labeled,
      labels: sample.labels.map(label => label.count + " " + label.callout),
    };
  }

  function tenSecondContact(round, sample) {
    const relation = sample.firstOpposingDamage;
    const tick = relation?.tick;
    const events = round.contacts?.firstDamage;
    if (round.contacts?.coverage?.damage !== "observed" || !Number.isSafeInteger(tick) ||
        !Array.isArray(events) || !events.length || events.some(event => event.tick !== tick) ||
        !exactReplayPin(round, relation.moment, tick)) return "";
    const target = sample.targetTick;
    if (tick < target && relation.relation === "before_snapshot") return "First recorded opposing damage was before this sample.";
    if (tick > target && relation.relation === "after_snapshot") return "First recorded opposing damage was after this sample.";
    if (tick === target && relation.relation === "at_snapshot") return "First recorded opposing damage shares this tick; event order is unknown.";
    return "";
  }

  function activePairedEvidence() {
    if (!currentRound || report?.mode !== "regulation" || resultPanel.hidden ||
        $("replay-panel").hidden || scoutMode.value !== "regulation" ||
        $("regulation-round").value !== currentRound.id || $("route-team").value !== focusSide ||
        $("route-player").value || focusPlayerId) return null;
    return {report, round:currentRound, generation:inputGeneration, mapKey:$("batch-map").value,
      teamKey:$("batch-team").value, side:focusSide, sideFilter:$("regulation-side").value, focusPlayerId};
  }

  function resetOpeningComparison() {
    openingComparison = null;
    const box = $("opening-comparison");
    box.hidden = true;
    box.replaceChildren();
    $("setup-snapshot-title").textContent = "Positions at +10 s";
    $("setup-snapshot-note").textContent = "Native demo labels at one time, not a hold or a called setup.";
  }

  function showOpeningComparison(round, side, pin) {
    const api = window.BobbyPairedEvidence;
    const pair = api?.opening(activePairedEvidence());
    if (!pair || pair.scope.round !== round || pair.scope.side !== side || pair.b !== pin) return false;
    const box = $("opening-comparison");
    const table = el("table", "opening-samples");
    table.append(el("caption", "sr-only", "Same " + side + " players at two exact samples"));
    const head = table.createTHead().insertRow();
    const group = el("th", "", "Same players");
    group.scope = "col";
    head.append(group);
    for (const [offset, exact] of [[5, pair.a], [10, pair.b]]) {
      const cell = el("th");
      cell.scope = "col";
      const button = el("button", "event-link", "See +" + offset + " s");
      button.type = "button";
      button.append(el("span", "", "tick " + exact.tick));
      button.dataset.openingSeconds = String(offset);
      button.dataset.momentId = exact.id;
      button.addEventListener("click", event => {
        const origin = event.currentTarget;
        if (openingComparison !== pair || !box.contains(origin) || !evidenceTargetVisible(origin) ||
            !$("setup-snapshot-details").open || $("setup-snapshot-details").dataset.snapshotState !== "observed") return;
        const latest = api.resolveOpening(pair, activePairedEvidence(), offset);
        if (latest === exact) jumpFromEvidence(round, latest, origin);
      });
      cell.append(button);
      head.append(cell);
    }
    const body = table.createTBody();
    for (const record of pair.groups) {
      const row = body.insertRow(), count = el("th", "", record.count + " players");
      count.scope = "row";
      row.append(count, el("td", "", record.from), el("td", "", record.to));
    }
    openingComparison = pair;
    box.replaceChildren(table);
    box.hidden = false;
    $("setup-snapshot-title").textContent = "Compare +5 s and +10 s";
    $("setup-snapshot-note").textContent = "Two recorded samples, not the path between them or a called play.";
    return true;
  }

  function setTenSecondSetup(round, side) {
    resetOpeningComparison();
    const details = $("setup-snapshot-details");
    const status = $("setup-snapshot-status");
    const readout = $("setup-snapshot-readout");
    const contact = $("setup-snapshot-contact");
    const jump = $("setup-snapshot-jump");
    const unavailable = $("pistol-snapshot-status");
    unavailable.textContent = "";
    unavailable.hidden = true;
    const observations = teamEvidence(round, side)?.setupSnapshots;
    const matching = report.real && ["CT", "T"].includes(side) && Array.isArray(observations)
      ? observations.filter(sample => sample?.offsetSeconds === 10) : [];
    details.hidden = !matching.length;
    jump.hidden = true;
    jump.onclick = null;
    delete jump.dataset.momentId;
    jump.textContent = "See +10 s sample";
    contact.hidden = true;
    contact.textContent = "";
    status.textContent = "";
    readout.textContent = "";
    delete details.dataset.snapshotState;
    if (!matching.length) {
      details.open = false;
      return;
    }
    const sample = matching.length === 1 ? matching[0] : null;
    const pin = sample && verifiedTenSecondPin(round, sample);
    const data = pin && tenSecondLabels(sample, pin, side);
    details.dataset.snapshotState = data?.observed ? "observed" : data && data.labels.length ? "partial" : "unknown";
    if (!data) {
      status.textContent = "Unknown at +10 s · " + side;
      readout.textContent = sample?.reason === "score_at_or_before_snapshot" &&
        Number.isSafeInteger(round.source?.roundEndTick) && round.source.roundEndTick <= sample.targetTick
        ? "No live sample; the round had reached its scoring tick."
        : "No verified exact +10 s player sample.";
      if (report.mode !== "regulation") {
        details.hidden = true;
        details.open = false;
        unavailable.textContent = status.textContent + ". " + readout.textContent;
        unavailable.hidden = false;
      }
      return;
    }
    const {counts, labels, observed} = data;
    $("setup-snapshot-title").textContent = "Positions at +10 s";
    status.textContent = (observed ? "Observed +10 s sample" : labels.length ?
      "Partial +10 s sample" : "Unknown positions at +10 s") + " · " + side;
    readout.textContent = [
      labels.length ? (observed ? "" : "Readable labels: ") + labels.join(" / ") + "." : "",
      counts.labeled + " of " + counts.alive + " observed living players labeled · " + counts.dead + " recorded dead" +
        (counts.unknown ? " · " + counts.unknown + " unreadable roster observations" : "") + ".",
    ].filter(Boolean).join(" ");
    contact.textContent = tenSecondContact(round, sample);
    contact.hidden = !contact.textContent;
    if (observed && showOpeningComparison(round, side, pin)) return;
    if (labels.length) {
      jump.hidden = false;
      jump.dataset.momentId = pin.id;
      jump.textContent = "See +10 s sample · tick " + pin.tick;
      jump.onclick = event => jumpFromEvidence(round, pin, event.currentTarget);
    }
  }

  function resetOpeningHit() {
    openingHit = null;
    const details = $("opening-hit");
    details.open = false;
    details.hidden = true;
    $("opening-hit-content").replaceChildren();
  }

  function setOpeningHit() {
    resetOpeningHit();
    const api = window.BobbyPairedEvidence;
    const pair = api?.openingHit?.(activePairedEvidence());
    if (!pair) return;  // Missing evidence is not evidence of no follow-up.
    const details = $("opening-hit"), box = $("opening-hit-content");
    const elapsed = (pair.elapsed / pair.scope.rate).toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
    box.append(el("p", "opening-hit-proof", "A " + pair.scope.side + " teammate dealt " + pair.damage +
      " damage " + elapsed + " s later. The killer had " + pair.remaining + " HP left after that hit."));
    const buttons = el("div", "trade-story-actions");
    for (const [which, label, exact] of [["initial", "Opening kill", pair.a], ["response", "Teammate hit", pair.b]]) {
      const button = el("button", "event-link story-action", label + " · tick " + exact.tick);
      button.type = "button";
      button.dataset.hitEndpoint = which;
      button.dataset.momentId = exact.id;
      button.addEventListener("click", event => {
        const origin = event.currentTarget;
        if (openingHit !== pair || !details.open || !box.contains(origin) || !evidenceTargetVisible(origin)) return;
        const latest = api.resolveHit(pair, activePairedEvidence(), which);
        if (latest === exact) jumpFromEvidence(pair.scope.round, latest, origin);
      });
      buttons.append(button);
    }
    openingHit = pair;
    box.append(buttons);
    details.hidden = false;
  }

  // Full-round timing can extend beyond the opening utility window.
  function resetFlashWindow() {
    flashWindowVersion = null;
    const details = $("flash-window");
    details.open = false;
    details.hidden = true;
    $("flash-window-content").replaceChildren();
  }

  function setFlashWindow() {
    resetFlashWindow();
    const api = window.BobbyFlashImpact;
    const records = api?.followups?.(activePairedEvidence());
    if (!records?.length) return;
    const version = {}, round = currentRound;
    flashWindowVersion = version;
    const details = $("flash-window"), box = $("flash-window-content");
    const card = el("div", "flash-window-example");
    const picker = records.length > 1 ? el("select") : null;
    if (picker) {
      card.setAttribute("aria-live", "polite");
      const label = el("label", "flash-window-picker", "Recorded example");
      records.forEach((item, i) => {
        const role = item.role === "thrower" ? "Thrower" : "Teammate";
        const option = el("option", "", (i + 1) + " · " + role + " · " + item.damage + " dmg · tick " + item.hitTick);
        option.value = String(i);
        picker.append(option);
      });
      picker.addEventListener("change", show);
      label.append(picker);
      box.append(label);
    }
    box.append(card);
    function show() {
      if (flashWindowVersion !== version) return;
      card.replaceChildren();
      const record = records[picker ? picker.selectedIndex : 0];
      if (!record) return;
      const actor = record.role === "thrower" ? "The thrower" : "A teammate";
      const seconds = value => value.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
      const gap = seconds(record.elapsedTicks / record.tickRate), duration = seconds(record.duration);
      // Do not display a rounded hit time equal to the exclusive window limit.
      const timing = gap === duration ? record.elapsedTicks + (record.elapsedTicks === 1 ? " tick" : " ticks") +
        " after detonation, before the reported window ended."
        : gap + " s after detonation · " + duration + " s recorded window.";
      card.append(el("p", "flash-window-fact", record.side + " · " + actor +
        " dealt " + record.damage + " damage to an opponent listed in this flash event."), el("p", "story-proof", timing));
      const actions = el("div", "trade-story-actions");
      for (const [key, label, tick] of [["flash", "Detonation", record.flashTick], ["hit", "Damage", record.hitTick]]) {
        const button = el("button", "event-link story-action", label + " · tick " + tick);
        button.type = "button";
        button.dataset.flashEndpoint = key;
        button.dataset.momentId = "tick-" + tick;
        button.addEventListener("click", event => {
          const origin = event.currentTarget;
          if (flashWindowVersion !== version || !details.open || !card.contains(origin) ||
              !evidenceTargetVisible(origin) || (picker && records[picker.selectedIndex] !== record)) return;
          const exact = api.resolveFollowup(record, activePairedEvidence(), key);
          if (exact) jumpFromEvidence(round, exact, origin);
        });
        actions.append(button);
      }
      card.append(actions, el("p", "story-proof", "Timing alone doesn’t show what the opponent could see."));
    }
    show();
    details.hidden = false;
  }

  function activeTradeStory() {
    return currentRound && !resultPanel.hidden ? {
      report, round: currentRound, side: focusSide || currentRound.side, generation: inputGeneration,
    } : null;
  }

  function resetTradeStory() {
    resetOpeningHit();
    resetFlashWindow();
    window.BobbyPrivateTradeStory?.reset($("trade-story"), $("trade-story-content"));
  }

  function tacticalContact(round, kind) {
    const {contacts,source:s} = round, field = kind === "damage" ? "firstDamage" : "firstKill";
    const stream = kind === "damage" ? "player_hurt" : "player_death";
    const events = contacts?.[field];
    if (s?.tickClock !== "demo" || contacts?.coverage?.[kind] !== "observed" ||
        contacts.coverageReason?.[kind] != null || events?.length !== 1) return null;
    const event = events[0];
    const roster = round.roster || [];
    if (event?.kind !== kind || event.source !== stream || event.tickClock !== "demo" ||
        !Number.isSafeInteger(event.sourceOrdinal) || event.sourceOrdinal < 0 ||
        event.id !== stream + ":" + event.sourceOrdinal || !Number.isSafeInteger(event.tick) ||
        !Number.isSafeInteger(s.freezeEndTick) || event.tick < s.freezeEndTick || !Number.isSafeInteger(s.roundEndTick) ||
        event.tick >= s.roundEndTick || !["CT","T"].includes(event.attackerSide) ||
        !["CT","T"].includes(event.victimSide) || event.attackerSide === event.victimSide ||
        roster.filter(p=>p.id === event.attackerId && p.side === event.attackerSide).length !== 1 ||
        roster.filter(p=>p.id === event.victimId && p.side === event.victimSide).length !== 1) return null;
    const pin = exactReplayPin(round,event.moment,event.tick), v = event.victimPosition;
    const location = v?.id === event.victimId && v.side === event.victimSide &&
      v.positionSource === "parse_ticks_exact" && v.positionSampleTick === event.tick
      ? tacticalText(v.callout,48) || tacticalText(v.nativeCallout,48) : "";
    const weapon = event.weaponStatus === "reported" && /^[a-z0-9_]{1,32}$/.test(event.weapon)
      ? event.weapon : "";
    return {kind,event,pin,location,weapon};
  }

  function tacticalPlant(round) {
    const {plant, plantEvidenceCoverage:coverage, source:s} = round;
    if (coverage?.status !== "observed" || coverage.source !== "bomb_planted" ||
        plant?.evidence?.source !== "bomb_planted" || s?.tickClock !== "demo" ||
        !Number.isSafeInteger(plant.tick) || !Number.isSafeInteger(s.freezeEndTick) ||
        !Number.isSafeInteger(s.roundEndTick) || plant.tick < s.freezeEndTick || plant.tick > s.roundEndTick) return null;
    const site = ["A","B"].includes(plant.site) && plant.nativeCallout === "Bombsite" + plant.site &&
      ["native_event_planter_callout","exact_tick_planter_callout"].includes(plant.evidence.sitePrecision) ? plant.site : null;
    const pin = plant.evidence.anchorCoverage === "exact_tick_retained" && plant.moment === "tick-" + plant.tick
      ? exactReplayPin(round,plant.moment,plant.tick) : null;
    return {tick:plant.tick,site,pin};
  }

  function renderTacticalRoundStory(round,side,tactic,row) {
    const linked = new Set();
    const batchTwo = window.BobbyScoutBrief?.roundSignals(round,side);
    function seek(detail,pin,kind,label,check,contact = null) {
      if (!pin || linked.has(pin.id)) return;
      linked.add(pin.id);
      const button = el("button","event-link story-action",label);
      button.type = "button";
      button.dataset.momentId = pin.id;
      button.dataset.tacticalEvidence = kind;
      if (kind === "damage" || kind === "kill") button.dataset.pistolContact = kind;
      button.addEventListener("click", click => {
        if (currentRound !== round || focusSide !== side || !check()) return;
        jumpFromEvidence(round,pin,click.currentTarget,contact);
      });
      detail.append(button);
    }
    const play = row(tactic.settledCT ? "Settled CT positions" : "Play / setup");
    if (tactic.pin) {
      play.append(el("strong","",tactic.primaryLabel),
        el("span","story-proof",tactic.detail),
        el("span","story-proof",tactic.lanes + " · " + storyTime(round,tactic.pin.tick)));
      seek(play,tactic.pin,"play",(tactic.settledCT?"See formation":"See tactic")+" · tick " + tactic.pin.tick,
        ()=>readTactic(round,side)?.pin === tactic.pin);
    } else {
      play.append(el("span","",tactic.confidence === "partial" ? "Partial movement evidence. No verified setup or play." : "Tactic not verified."));
      if (tactic.detail) play.append(el("span","story-proof",tactic.detail));
      const plant = tacticalPlant(round);
      if (plant) {
        play.append(el("span","story-proof",(plant.site ? "Bomb planted " + plant.site : "Bomb planted; site unverified") +
          " · " + storyTime(round,plant.tick) + ". A plant does not verify the approach."));
        const batchPost=batchTwo?.post;
        if (!(plant.pin && batchPost?.moment===plant.pin.id)) {
          seek(play,plant.pin,"plant","See recorded plant",()=>tacticalPlant(round)?.pin === plant.pin);
        }
      }
    }
    const aggression = tactic.aggression[0];
    if (aggression || tactic.tempo) {
      const pace = row(aggression ? "Early aggression" : "Tempo");
      if (aggression) {
        pace.append(el("strong","",aggression.label + " · " + storyTime(round,aggression.pin.tick)),
          el("span","story-proof",aggression.entrants.map(entry=>entry.player + " " + storyTime(round,entry.tick)).join(" · ")));
        seek(pace,aggression.pin,"aggression","See aggression · tick " + aggression.pin.tick,
          ()=>readTactic(round,side)?.aggression.some(item=>item.pin === aggression.pin && item.zone === aggression.zone));
      } else {
        pace.append(el("strong","",tactic.tempo),
          el("span","story-proof","Observed timing at " + storyTime(round,tactic.pin.tick) + "."));
      }
    }
    const damage = tacticalContact(round,"damage"), kill = tacticalContact(round,"kill");
    const first = damage && kill ? (damage.event.tick <= kill.event.tick ? damage : kill) : damage || kill;
    const same = damage && kill && damage.event.tick === kill.event.tick;
    function show(container, observed, label) {
      const {event,pin,location,weapon,kind} = observed;
      const actor = storyPerson(round,event.attackerId,event.attackerPosition);
      const target = storyPerson(round,event.victimId,event.victimPosition);
      container.append(el("strong","",label + " · " + storyTime(round,event.tick)),
        el("span","story-proof",actor + " → " + target +
          (weapon ? " · " + weapon : "") + (location ? " · " + location : "")));
      seek(container,pin,kind,kind === "kill" && first !== observed ? "See opening kill" : "See opening contact",
        ()=>tacticalContact(round,kind)?.event === event && tacticalContact(round,kind)?.pin === pin,
        {...event,uiKind:kind});
    }
    if (first) {
      const contact = row("First contact");
      show(contact,first,same ? "Damage and first kill at the same recorded tick" :
        first.kind === "damage" ? "First opposing damage" : "First opposing kill");
      if (same) {
        const {event,weapon,location} = kill;
        contact.append(el("span","story-proof","Opening kill: " + storyPerson(round,event.attackerId,event.attackerPosition) +
          " → " + storyPerson(round,event.victimId,event.victimPosition) +
          (weapon ? " · " + weapon : "") + (location ? " · " + location : "") + ". Order unverified."));
      } else if (!damage) contact.append(el("span","story-proof","Earlier opposing damage not verified."));
    } else row("First contact").textContent = "No verified opening contact in the available evidence.";
    if (kill && first !== kill && !same) show(row("Opening kill"),kill,"First opposing kill");
    renderBatchTwoRoundStory(round,side,batchTwo,row,seek);
    const openingUtility=window.BobbyScoutBrief?.roundOpeningUtility(round,side);
    if (openingUtility) {
      const detail=row("Opening utility");
      const howMany=(openingUtility.hasMoreLandings ? "At least " : "")+openingUtility.count+
        " early smoke landing"+(openingUtility.count===1?"":"s")+" recorded";
      const observed=openingUtility.verifiedWindow ? "Window smoke at "+storyTime(round,openingUtility.tick) :
        howMany+". Named landing zone not verified.";
      const planted=openingUtility.verifiedWindow && ["A","B"].includes(openingUtility.outcome) ?
        " · later "+openingUtility.outcome+" plant" : "";
      detail.append(el("span","",observed+planted));
      const proof=exactReplayPin(round,openingUtility.moment,openingUtility.tick);
      seek(detail,proof,"opening-utility","See detonation tick",()=>{
        const active=window.BobbyScoutBrief?.roundOpeningUtility(round,side);
        return active?.moment===proof.id && active.tick===proof.tick;
      });
    }
  }

  function renderBatchTwoRoundStory(round,side,evidence,row,seek) {
    const rotation=evidence?.rotation,post=evidence?.post;
    const fresh=()=>window.BobbyScoutBrief?.roundSignals(round,side);
    if (rotation) {
      const labels={fast:"Fast departure",standard:"Standard departure",held:"No opposite-site exit by 12 s"};
      const title=labels[rotation.classification] || "Response unverified", proof=exactReplayPin(round,rotation.moment,rotation.tick);
      const detail=row("CT rotation");
      const timing=rotation.classification!=="held" && rotation.observedLeave!=null ?
        " · first observed exit "+rotation.observedLeave.toFixed(1)+" s after pressure" : "";
      detail.append(el("span","",title+" · "+rotation.site+" "+rotation.kind+" at "+storyTime(round,rotation.tick)+timing));
      seek(detail,proof,"rotation-pressure","See pressure",()=>{
        const active=fresh()?.rotation;
        return active?.moment===proof.id && active.tick===proof.tick && active.classification===rotation.classification;
      });
    }
    if (post) {
      const detail=row("Post-plant");
      const posture={on_site:"on-site majority",off_site:"off-site majority",split:"on-site and off-site even"};
      const decision={retake:"retake signal",save:"save signal"};
      const pieces=[post.site+" plant at "+storyTime(round,post.tick)];
      if (post.counts) pieces.push(post.counts[0]+" CT vs "+post.counts[1]+" T at plant");
      const basis={site_contact:"site contact",site_entry:"observed entry",distance_approach:"closing distance",disengagement:"disengagement"};
      const label=side==="CT" ? decision[post.decision] : posture[post.posture];
      const elapsed=window.BobbyScoutBrief.postureElapsedLabel(post.postureSeconds);
      if (label) pieces.push(label+(post.basis ? " ("+basis[post.basis]+")" :
        elapsed ? " at "+elapsed+" after plant" : ""));
      else pieces.push(side==="CT"?"CT response unverified":"T posture unverified");
      detail.append(el("span","",pieces.join(" · ")));
      const proof=exactReplayPin(round,post.moment,post.tick);
      seek(detail,proof,"post-plant","See plant",()=>{
        const active=fresh()?.post;
        return active?.moment===proof.id && active.tick===proof.tick && active.site===post.site;
      });
    }
  }

  function setRoundStory(round) {
    const section = $("round-story"), list = $("round-story-list"), gaps = $("story-gaps");
    section.hidden = false;
    list.replaceChildren();
    const unknown = [], notRecorded = [];
    const pistol = report.mode !== "regulation";
    $("story-heading").textContent = pistol ? "Round setup" : "Round story";
    const context = $("utility-timing-note");
    context.textContent = "";
    context.hidden = true;
    function row(label) {
      const block = el("div", "story-row"), detail = el("dd", "");
      block.append(el("dt", "", label), detail);
      list.append(block);
      return detail;
    }
    const side = report.real ? (focusSide || round.side) : round.side || "CT";
    setTenSecondSetup(round, side);
    const setup = report.real ? teamEvidence(round, side) : round;
    const tactic = readTactic(round,side);
    const rawFive = $("raw-five-second-details"), rawList = $("raw-five-second-list");
    rawFive.hidden = true;
    rawFive.open = false;
    rawList.replaceChildren();
    if (tactic) {
      $("story-heading").textContent = "Selected round";
      renderTacticalRoundStory(round,side,tactic,row);
    }
    const listBeforeRaw = list.children.length;
    if (verifiedSetupLabel(setup)) {
      const tick = round.source?.snapshotTick;
      const start = round.source?.freezeEndTick, rate = round.source?.tickRate;
      const fiveSeconds = report.real && Number.isInteger(tick) && Number.isInteger(start) &&
        Number.isFinite(rate) && tick === start + 5 * rate;
      const paired = setup.openingSetupRule === "same_five_native_labels_at_5_10";
      const detail = row(paired ? "Opening setup" : fiveSeconds ? "Positions at +5 s" :
        report.real ? "Recorded positions" : "Sample setup");
      detail.append(el("strong", "", setup.setup),
        el("span", "story-proof", report.real ? side + (paired ?
          " · same player labels at +5 s and +10 s" : " · one observed sample") : "Synthetic example"));
    } else {
      const observation = report.real && openingPositionEvidence(round,side);
      const detail = pistol || observation ? row("Opening setup") : null;
      if (detail) detail.append(el("span","",tactic?.settledCT ?
        "Early opening setup not confirmed. The settled CT sample above is separate." : "Setup not confirmed."));
      else unknown.push("opening setup");
      if (observation) {
        const {sample,pin,spawns} = observation;
        const found = sample.labels.map(v=>v.count + " " + v.callout).join(" / ");
        detail.append(el("span","story-proof",(spawns ? "Starting positions at +5 s: " : "Positions at +5 s: ") +
          found + " · " + (sample.complete ? "" : sample.labeled + " of 5 labels readable · ") + "demo tick " + pin.tick));
        const seek = el("button","event-link story-action","See +5 s sample");
        seek.type = "button";
        seek.dataset.momentId = pin.id;
        seek.dataset.startingPosition = spawns ? "spawn" : "observed";
        seek.addEventListener("click", event => {
          if (round !== currentRound || focusSide !== side) return;
          const active = openingPositionEvidence(round,side);
          if (active?.pin === pin) jumpFromEvidence(round,pin,event.currentTarget);
        });
        detail.append(seek);
      }
    }

    if (tactic) {
      const rawRows = [...list.children].slice(listBeforeRaw);
      rawList.append(...rawRows);
      rawFive.hidden = rawRows.length === 0;
    }

    const damage = report.real ? storyContact(round, "damage", "firstDamage") : null;
    const kill = report.real ? storyContact(round, "kill", "firstKill") : null;
    const openingLocation = pistol ? pistolOpeningLocation(round) : null;
    if (openingLocation && !tactic) {
      const {kind,event,pin,location} = openingLocation;
      const detail = row("Opening contact");
      const label = kind === "damage" ? "First opposing damage" : "First opposing kill";
      detail.append(el("strong","",label + " · " + storyTime(round,event.tick)),
        el("span","story-proof",(kind === "damage" ? "Damaged player" : "Victim") + " at " + location + "."));
      const seek = el("button","event-link story-action","See opening contact");
      seek.type = "button";
      seek.dataset.momentId = pin.id;
      seek.dataset.pistolContact = kind;
      seek.addEventListener("click", click => {
        if (currentRound !== round) return;
        const active = pistolOpeningLocation(round);
        if (active?.pin === pin && active.event === event) {
          jumpFromEvidence(round,pin,click.currentTarget,{...event,uiKind:kind});
        }
      });
      detail.append(seek);
    }
    if (!tactic && !pistol && (damage || kill)) {
      const detail = row("First contact");
      const show = (event, label, primary) => {
        if (!event) return;
        detail.append(el("span", primary ? "" : "story-proof", label + ": " + event.label + " · " + storyTime(round, event.tick)));
      };
      show(damage, "Opposing damage", true);
      show(kill, "Enemy kill", !damage);
      if (damage && kill && damage.tick === kill.tick) {
        detail.append(el("span", "story-proof", "Same recorded tick; event order not verified."));
      }
    }
    if (!damage) (round.contacts?.coverage?.damage === "none_observed" ? notRecorded : unknown).push("first opposing damage");
    if (!kill) (round.contacts?.coverage?.kill === "none_observed" ? notRecorded : unknown).push("first enemy kill");

    const {release, effect} = storyUtility(round, side);
    if (release || effect) {
      const event = release || effect, stage = release ? "Release" : "Effect";
      const detail = pistol || tactic ? context : row("Opening utility");
      context.hidden = !pistol && !tactic;
      detail.append(el("span", "", stage + ": " + event.label + " · " + storyTime(round, event.tick)));
      if (damage && release && typeof round.source?.tickClock === "string") {
        const relation = release.tick < damage.tick ? "before" : release.tick > damage.tick ? "after" : "on the same tick as";
        detail.append(el("span", "story-proof", "Release " + relation + " first opposing damage" +
          (release.tick === damage.tick ? "; order unknown." : ".")));
      }
      if (release && effect) {
        detail.append(el("span", "story-proof", "First recorded effect: " + storyTime(round, effect.tick) + ". Not linked to that release."));
      }
      if (!pistol && round.source?.roundPhase !== "regulation_pistol" && Number.isInteger(round.source?.openingEndTick) && damage && damage.tick > round.source.openingEndTick) {
        detail.append(el("span", "story-proof", "Opening utility checked only through " + storyTime(round, round.source.openingEndTick) + "."));
      }
    } else unknown.push("opening utility release or effect");
    if (!list.children.length) row("Opening").textContent = "No verified opening facts to summarize.";
    gaps.textContent = [unknown.length ? "Not verified: " + unknown.join(", ") + "." : "",
      notRecorded.length ? "Not recorded in the checked window: " + notRecorded.join(", ") + "." : ""].filter(Boolean).join(" ");
    gaps.hidden = pistol || Boolean(tactic) || !gaps.textContent;
    setOpeningHit();
    setFlashWindow();
    window.BobbyPrivateTradeStory?.render({
      details: $("trade-story"), content: $("trade-story-content"),
      active: activeTradeStory, create: el, api: window.BobbyPrivateTradeReplay, jump: jumpFromEvidence,
    });
  }

  // A finding with several examples displays the selected example only.
  // This never lists generic replay samples or opens a different finding.
  function chooseEvidenceExample(box, title, items, caption, render) {
    const selected = el("div", "evidence-example");
    if (items.length === 1) {
      box.append(selected);
      render(selected, items[0]);
      return;
    }
    const label = el("label", "evidence-choice", title);
    const picker = el("select");
    items.forEach((item, index) => {
      const option = el("option", "", caption(item));
      option.value = String(index);
      picker.append(option);
    });
    label.append(picker);
    box.append(label, selected);
    function show() {
      const example = items[picker.selectedIndex];
      selected.replaceChildren();
      if (example) render(selected, example);
    }
    picker.addEventListener("change", () => {
      if (!picker.isConnected || !evidenceTargetVisible(picker)) return;
      if (selected.contains(evidenceAnchor?.origin)) clearEvidenceAnchor();
      show();
    });
    show();
  }

  function setContacts(round) {
    const panel = $("contact-panel");
    const box = $("contact-evidence");
    panel.hidden = !report.real;
    box.replaceChildren();
    if (!report.real) return;
    const contact = round.contacts;
    if (!contact || typeof contact !== "object") {
      box.append(el("p", "empty-utility", "Enemy contact evidence is unavailable for this recording."));
      return;
    }
    const promoted = pistolOpeningLocation(round);
    const sections = [
      ["damage", "firstDamage", "First enemy damage", "enemy damage"],
      ["kill", "firstKill", "First enemy kill", "enemy kill"],
      ["finalKill", "finalKills", "Enemy kills on scoring tick", "enemy kill on the scoring tick"],
    ];
    const notes = [];
    for (const [kind, key, label, description] of sections) {
      if (kind === "finalKill" && !Object.hasOwn(contact, key) && !Object.hasOwn(contact.coverage || {}, kind)) continue;
      const coverage = contact.coverage?.[kind];
      const events = Array.isArray(contact[key]) ? contact[key].filter(event =>
        Number.isSafeInteger(event?.tick) && event.tick >= 0) : [];
      if (coverage !== "observed" || !events.length) {
        notes.push(label + (coverage === "none_observed"
          ? ": none recorded in the checked window." : ": not verified."));
        continue;
      }
      const group = el("details", "workbench-details scoped-evidence");
      group.dataset.contactGroup = kind;
      group.setAttribute("name", "round-finding");
      group.append(el("summary", "", label));
      if (events.length > 1) {
        const oneTick = events.every(event => event.tick === events[0].tick);
        group.append(el("p", "story-proof", events.length + (oneTick
          ? " events share this recorded tick; their order is not inferred."
          : " recorded events; select one to review.")));
      }
      function contactText(event) {
        const attacker = storyPerson(round, event.attackerId, event.attackerPosition);
        const victim = storyPerson(round, event.victimId, event.victimPosition);
        const weapon = typeof event.weapon === "string" && event.weapon ? " · " + event.weapon : "";
        const healthDamage = event.damageHealth ?? event.healthDamage ?? event.damage;
        const amount = kind === "damage" && Number.isInteger(healthDamage)
          ? " · " + healthDamage + " HP" : "";
        return attacker + " → " + victim + weapon + amount + " · tick " + event.tick;
      }
      chooseEvidenceExample(group, "Recorded " + description, events, contactText, (body, event) => {
        const text = contactText(event);
        body.append(el("p", "story-proof", text));
        const moment = exactReplayPin(round, event.moment, event.tick);
        if (!moment) {
          body.append(el("p", "story-proof", "Exact replay sample unavailable."));
          return;
        }
        if (promoted?.event === event && promoted.pin === moment) {
          body.append(el("p","story-proof","Replay link in Opening contact."));
          return;
        }
        const button = proofJump(round, moment, "See " + label.toLowerCase(), {
          contactKind: kind, contactTick: String(event.tick),
        }, {...event, uiKind: kind});
        button.setAttribute("aria-label", "See " + label.toLowerCase() + " · " + text);
        body.append(button);
      });
      box.append(group);
    }
    if (notes.length) box.append(el("p", "story-proof missing-proof", notes.join(" ")));
  }

  function proofJump(round, pin, title, data = {}, contact = null) {
    const button = el("button", "event-link story-action", title);
    button.type = "button";
    Object.assign(button.dataset, {momentId: pin.id, ...data});
    button.addEventListener("click", click => jumpFromEvidence(round, pin, click.currentTarget, contact));
    return button;
  }

  function flashImpacts(utility, round) {
    if (!report.real || utility.item !== "Flashbang" ||
        !Array.isArray(utility.flashImpacts) || !utility.flashImpacts.length ||
        typeof window.BobbyFlashImpact?.displayImpact !== "function") return [];
    const counts = new Map();
    for (const effect of utility.flashImpacts) {
      const reference = effect?.effectRef;
      counts.set(reference, (counts.get(reference) || 0) + 1);
    }
    const nativeRows = new Map();
    if (Array.isArray(utility.evidence?.effect)) for (const effect of utility.evidence.effect) {
      if (effect?.source === "flashbang_detonate" && Number.isSafeInteger(effect.tick)) {
        nativeRows.set(effect.tick, (nativeRows.get(effect.tick) || 0) + 1);
      }
    }
    const unique = utility.flashImpacts.filter(effect => counts.get(effect?.effectRef) === 1);
    const perTick = new Map();
    for (const effect of unique) {
      const tick = effect?.detonationTick;
      perTick.set(tick, (perTick.get(tick) || 0) + 1);
    }
    return unique.filter(effect =>
      perTick.get(effect?.detonationTick) <= (nativeRows.get(effect?.detonationTick) || 0))
      .map(effect => window.BobbyFlashImpact.displayImpact(effect, round, utility)).filter(Boolean);
  }

  function setUtility(round) {
    const otherSide = report.real && focusSide && focusSide !== round.side;
    const focus = report.real ? teamEvidence(round, focusSide || round.side) : null;
    $("round-summary").textContent = focus?.summary || (otherSide
      ? "Showing recorded " + focusSide + " samples and any available utility. Unobserved stages stay unknown."
      : round.summary || "No reviewed summary for this round.");
    const box = $("utility-list");
    const utilityPanel = $("utility-panel");
    box.replaceChildren();
    const roster = getRoster(round);
    const provided = focus?.utility || round.utility;
    const utilities = Array.isArray(provided) ? provided.filter(utility => {
      if (!report.real || !focusSide) return true;
      const matched = roster.filter(p => p.id === (utility.player_id || utility.playerId) || p.label === utility.player);
      const side = utility.side || (matched.length === 1 ? matched[0].side : focus?.side || round.side);
      return side === focusSide;
    }) : [];
    utilityPanel.hidden = !utilities.length;
    if (!utilities.length) {
      utilityPanel.open = false;
      box.append(el("p", "empty-utility", "No utility evidence in this round. No evidence doesn’t mean no utility."));
      return;
    }

    const stages = [
      ["bought", "Bought", "purchaseTick"], ["carried", "Carried", "carryTick"],
      ["thrown", "Thrown", "throwTick"],
    ];
    if (report.real) stages.push(["detonated", "Detonated", "detonationTick"]);
    const caption = item => [item.item, item.player].filter(Boolean).join(" · ");
    chooseEvidenceExample(box, "Utility example", utilities, caption, (body, utility) => {
      const table = el("table", "utility-table" + (report.real ? " utility-table--recorded" : ""));
      table.setAttribute("aria-label", "Recorded utility stages");
      const labels = table.createTHead().insertRow();
      const row = table.createTBody().insertRow();
      const item = el("th", "utility-item", utility.item);
      item.scope = "row";
      item.append(el("span", "utility-actor", [utility.player, utility.position].filter(Boolean).join(" · ")));
      row.append(item);
      for (const label of ["Item / player", ...stages.map(stage => stage[1])]) {
        const th = el("th", "", label);
        th.scope = "col";
        labels.append(th);
      }
      for (const [key, label, field] of stages) {
        const cell = el("td");
        cell.append(signal(utility[key]));
        if (report.real && Number.isSafeInteger(utility[field])) {
          cell.append(el("span", "utility-actor", "Tick " + utility[field]));
        }
        row.append(cell);
      }
      body.append(table);
      if (!report.real) {
        const moment = round.moments?.find(m => m.id === utility.moment);
        if (moment) body.append(proofJump(round, moment, "See " + utility.item + " sample"));
        return;
      }

      const pin = field => exactReplayPin(round, utility.evidenceMoments?.[field], utility[field]);
      const release = pin("throwTick");
      const effect = pin("detonationTick");
      const observations = flashImpacts(utility, round);
      const actions = el("div", "trade-story-actions utility-example-actions");
      body.append(actions);
      if (release) actions.append(proofJump(round, release, "See throw"));
      if (observations.length) {
        const effects = el("div", "utility-flash-impact");
        body.append(effects);
        chooseEvidenceExample(effects, "Recorded flash effect", observations,
          impact => impact.label + " · tick " + impact.tick, (shown, result) => {
            shown.append(el("span", "utility-actor", result.label));
            if (result.duration) shown.append(el("span", "utility-actor", result.duration));
            const exact = result.known && exactReplayPin(round, result.momentId, result.tick);
            if (exact && exact !== release) {
              const button = proofJump(round, exact, "See detonation", {flashImpactTick: String(result.tick)});
              button.setAttribute("aria-label", result.label + "; see detonation at tick " + result.tick);
              shown.append(button);
            }
            else if (effect && effect !== release && effect.tick === result.tick) {
              shown.append(proofJump(round, effect, "See detonation"));
            }
          });
      } else if (effect && effect !== release) actions.append(proofJump(round, effect, "See detonation"));
      if (!release && !effect && !observations.length) {
        // The timing strip never duplicates purchase/carry/throw/detonation.
        // If there's no throw or effect, one verified inventory sample suffices.
        const carry = pin("carryTick"), buy = pin("purchaseTick");
        if (carry || buy) actions.append(proofJump(round, carry || buy, carry ? "See carry sample" : "See purchase"));
      }
      actions.hidden = !actions.children.length;
    });
  }

  function setReplayLabel(round, momentId) {
    const chosen = round.moments?.find((moment) => moment.id === momentId);
    const recording = report.real && report.multi ? "Recording " + round.sourceOrdinal : "";
    $("selected-round").textContent = [recording, round.match, "Round " + round.round, chosen?.label].filter(Boolean).join(" · ");
    $("replay-heading").textContent = window.BobbyViewer?.headerText?.(round,chosen) ||
      ["Round " + round.round,Number.isSafeInteger(chosen?.tick) ? "Tick " + chosen.tick : ""].filter(Boolean).join(" · ");
    $("replay-map").textContent = round.map || report.map;
    replayMomentId = momentId;
    if (chosen) {
      saveCurrentReplay(round,chosen);
      const entry = navigationEntries.get(navigationIndex);
      if (!navigationMoving && !restoringState && entry?.kind === "replay" && Number.isSafeInteger(chosen.tick))
        Object.assign(entry,{roundId:round.id,tick:chosen.tick,momentId:chosen.id});
    }
    if (report.real) {
      const profile = window.BobbyLibrary.projectionFor(round);
      $("replay-foot").textContent = profile !== "unavailable"
        ? "Recorded coordinates use the map overview. The drawing, alignment review and native callouts are separate evidence."
        : "No usable overview projection. Recorded ticks, native labels and exact event links remain available.";
      setRouteNote(round, chosen);
    }
  }

  function clearEvidenceAnchor() {
    evidenceAnchor = null;
    if (replayBack) replayBack.hidden = true;
  }

  function evidenceTargetVisible(node) {
    if (!node?.isConnected || node.disabled || node.closest("[hidden], [inert], details:not([open])") ||
        !node.getClientRects().length) return false;
    if (node.checkVisibility) return node.checkVisibility({visibilityProperty: true, opacityProperty: true});
    return window.getComputedStyle(node).visibility === "visible";
  }

  function sameEvidenceScope(anchor) {
    return Boolean(anchor && report && anchor.report === report && anchor.round === currentRound &&
      anchor.generation === inputGeneration && !resultPanel.hidden && !$("replay-panel").hidden);
  }

  function jumpFromEvidence(round, pin, origin, contact = null) {
    if (!report || currentRound !== round || !pin || !evidenceTargetVisible(origin)) return;
    // A duplicated ID would make renderViewer seek a different sample.
    const candidates = round.moments?.filter(moment => moment.id === pin.id);
    if (candidates?.length !== 1 || candidates[0] !== pin) return;
    clearEvidenceAnchor();
    if (replayBack && replayStacked.matches && evidenceTargetVisible(origin)) {
      // Capture the exact rendered source-round, not an ordinal, filename, or
      // tick that another capture in the same report could share.
      evidenceAnchor = {generation: inputGeneration, report, round, origin};
      replayBack.hidden = false;
    }
    renderViewer(round, pin.id, contact);
    $("replay-heading").focus();
  }

  function backToEvidence() {
    const anchor = evidenceAnchor;
    if (!replayStacked.matches || !sameEvidenceScope(anchor)) {
      clearEvidenceAnchor();
      return;
    }
    const pick = $("regulation-round");
    const fallback = report.mode === "regulation"
      ? pick?.value === currentRound.id ? pick : null
      : [...roundList.querySelectorAll('button[aria-pressed="true"]')]
        .find(button => button.dataset.roundId === String(currentRound.id));
    const target = evidenceTargetVisible(anchor.origin) ? anchor.origin
      : evidenceTargetVisible(fallback) ? fallback : null;
    clearEvidenceAnchor();
    if (!target) {
      // Do not scroll off-scope or strand keyboard focus on a hidden button.
      $("replay-heading").focus({preventScroll: true});
      return;
    }
    // Return focus and scroll only. Do not seek, rebuild the viewer, or reset
    // any player/side focus, even if the playhead moved after the evidence jump.
    target.focus({preventScroll: true});
    target.scrollIntoView({block: "center", inline: "nearest"});
  }

  function renderViewer(round, momentId, contact = null) {
    const selected = round.moments?.find((moment) => moment.id === momentId) || round.moments?.[0];
    setReplayLabel(round, selected?.id);
    radarPhase = "pending";
    setRadarDiagnostic(round, radarPhase);
    if (!window.BobbyViewer?.render) {
      viewer.replaceChildren(el("p", "empty-utility", "Viewer unavailable. Keep viewer.js beside index.html."));
      return;
    }
    window.BobbyViewer.render(viewer, round, selected?.id ?? null, (id) => {
      if (currentRound === round) {
        setReplayLabel(round, id);
        setRadarDiagnostic(round, radarPhase);
      }
    }, {
      focusPlayerId, focusSide, contact, externalHeader: true, header: false,
      onRadarStatus: phase => {
        if (currentRound === round) {
          radarPhase = phase;
          setRadarDiagnostic(round, radarPhase);
        }
      },
    });
  }

  function getRoster(round) {
    const valid = (p) => p && typeof p.id === "string" && ["CT", "T"].includes(p.side);
    const players = new Map();
    for (const p of round.roster || []) if (valid(p)) players.set(p.id, p);
    for (const moment of round.moments || []) {
      for (const p of moment.players || []) if (valid(p) && !players.has(p.id)) players.set(p.id, p);
    }
    return [...players.values()];
  }

  function resetPrepBrief() {
    ++prepBriefVersion;
    prepBriefText = "";
    $("prep-brief-controls").hidden = true;
    $("prep-brief-fallback").hidden = true;
    $("prep-brief-text").value = "";
    $("prep-brief-status").textContent = "";
    $("copy-prep-brief").disabled = true;
    clearTimeout(prepBriefCopyTimer);
    prepBriefCopyTimer = null;
    $("copy-prep-brief-label").textContent = "Copy Prep Brief";
    delete $("copy-prep-brief").dataset.copied;
  }

  function isBriefPistol(round) {
    return [1, 13].includes(round?.round) &&
      (!round.source?.roundPhase || round.source.roundPhase === "regulation_pistol");
  }

  function observedSetupForBrief(round, side, expected) {
    if (!isBriefPistol(round)) return null;
    const source = round.source;
    const tick = source?.snapshotTick;
    if (!Number.isSafeInteger(tick) || !Number.isSafeInteger(source.freezeEndTick) ||
        !Number.isSafeInteger(source.tickRate) || source.tickRate <= 0 ||
        tick !== source.freezeEndTick + 5 * source.tickRate) return null;
    const view = teamEvidence(round, side);
    if (!verifiedSetupLabel(view) || view.setup !== expected) return null;
    const exact = round.moments.find(moment => moment.tick === tick);
    const players = exact?.players?.filter(player => player.side === side && player.isAlive === true);
    if (players?.length !== 5 || new Set(players.map(player => player.id)).size !== 5 ||
        players.some(player => typeof player.id !== "string" || !player.id ||
          typeof player.nativeCallout !== "string" || !player.nativeCallout ||
          typeof player.callout !== "string" || !player.callout)) return null;
    const counts = new Map();
    for (const player of players) counts.set(player.callout, (counts.get(player.callout) || 0) + 1);
    const positions = [...counts.entries()].sort(([a, x], [b, y]) => y - x || (a < b ? -1 : a > b ? 1 : 0))
      .map(([place, players]) => ({place, players}));
    if (positions.map(({place, players}) => players + " " + place).join(", ") !== expected) return null;
    const support = source.tickClock === "demo" && Number.isSafeInteger(round.sourceOrdinal) && round.sourceOrdinal > 0
      ? {recording: round.sourceOrdinal, round: round.round, tick, clock: "demo"} : undefined;
    return {positions, support};
  }

  function knownRecordedTeam(name) {
    return typeof name === "string" && name.trim() && !/^(?:CT|T) team \(name unavailable\)$/.test(name);
  }

  function briefSample(rounds, verified) {
    const recordingOrdinals = [...new Set(rounds.map(round => round.sourceOrdinal))]
      .filter(n => Number.isSafeInteger(n) && n > 0).sort((a,b) => a - b);
    return recordingOrdinals.length ? {
      kind: "recorded", recordings: recordingOrdinals.length, recordingOrdinals,
      distinctMapMatches: verified || null, snapshotSeconds: 5,
    } : null;
  }

  function prepBriefInput() {
    if (!report?.real || !currentRound) return null;
    if (report.teamCohort) {
      const c = report.teamCohort, side = c.side;
      if (!knownRecordedTeam(report.focusTeam) || !c.eligible || !c.mapKey) return null;
      const sample = briefSample(c.rounds, c.verifiedEligible === c.eligible ? c.eligible : null);
      if (!sample) return null;
      const patterns = [];
      for (const [label, observations] of c.rankings) {
        const rows = c.rounds.filter(round => round.cohortKnown && round.cohortSetup === label);
        if (observations !== rows.length || rows.length === 0) return null;
        const proofs = rows.map(round => observedSetupForBrief(round,side,label));
        if (proofs.some(proof => !proof)) return null;
        const positions = proofs[0].positions;
        const signature = JSON.stringify(positions);
        if (proofs.some(proof => JSON.stringify(proof.positions) !== signature)) return null;
        patterns.push({observations, positions, support: proofs.find(proof => proof.support)?.support});
      }
      return {map: c.mapKey, team: report.focusTeam, side, phase: "regulation_pistol", sample,
        coverage: {eligible: c.eligible, classified: c.classified, unknown: c.unknown}, patterns};
    }
    // Without an actual scoped cohort, copy a single verified source pistol
    // rather than suggesting a side- or match-wide tendency.
    const round = currentRound;
    const side = focusSide || round.side;
    if (!isBriefPistol(round) || !["CT", "T"].includes(side)) return null;
    const view = teamEvidence(round, side);
    const proof = view?.known === true && knownRecordedTeam(view.team)
      ? observedSetupForBrief(round, side, view.setup) : null;
    const sample = briefSample([round], null);
    if (!proof?.support || !sample) return null;
    return {map: round.mapKey, team: view.team, side, phase: "regulation_pistol", sample,
      coverage: {eligible: 1, classified: 1, unknown: 0},
      patterns: [{observations: 1, positions: proof.positions, support: proof.support}]};
  }

  function prepTacticsInput() {
    if (!report?.real || !currentRound) return null;
    const row = currentRound, side = focusSide || row.side, tactic = readTactic(row,side);
    const team = teamFor(row,side);
    if (!knownRecordedTeam(team) || !tactic) return null;
    const model = tacticalModel();
    const cohorts = model?.scope?.team === team && model.scope.side === side && model.scope.mapKey === row.mapKey
      ? model.cohorts : [];
    const project = pin => pin ? {recording:row.sourceOrdinal,round:row.round,tick:pin.tick,clock:"demo",
      elapsedTenths:Math.round(10 * (pin.tick-row.source.freezeEndTick)/row.source.tickRate)} : null;
    const a = tactic.aggression[0];
    return {map:row.mapKey,team,side,
      phase:cohorts.length && report.mode === "regulation" ? "regulation" :
        isBriefPistol(row) ? "regulation_pistol" : "regulation_buy",
      cohorts,round:{label:tactic.primaryLabel,pin:project(tactic.pin),
        aggression:a ? {label:a.label,pin:project(a.pin)} : null}};
  }

  function refreshPrepBrief() {
    resetPrepBrief();
    if (!window.BobbyPrepBrief?.buildPrepBrief) return;
    const input = prepBriefInput(), tactics = prepTacticsInput();
    const safeTactics = window.BobbyPrepBrief.buildTacticalPrepBrief?.(tactics);
    const active = batchOne?.report === report && batchOne.generation === inputGeneration ? batchOne : null;
    const five = active ? window.BobbyPrepBrief.buildFiveMinuteScoutBrief?.(active.summary,active.ordinal) : "";
    $("prep-brief-scope").textContent = five ? "5-minute scout" : safeTactics ? "Verified tactical evidence" : "+5 s snapshot scope";
    if (!input && !safeTactics && !five) return;
    try {
      const same = input && input.map === tactics?.map && input.team === tactics?.team && input.side === tactics?.side;
      let legacy = same && safeTactics ? window.BobbyPrepBrief.buildPrepBrief({...input,tactics}) :
        safeTactics || (input ? window.BobbyPrepBrief.buildPrepBrief(input) : "");
      if (five) {
        // The right-hand replay may focus the opposing side or another lineup.
        // A copied selected-cohort brief must never append their evidence.
        legacy = "";
        const spec=active.summary.scope;
        const side=focusSide || currentRound?.side;
        if (currentRound && side === spec.side && teamFor(currentRound,side) === report.focusTeam) {
          const filter=verifiedVisibleIds();
          const scope=window.BobbyOpeningConversion?.scopedRoundCohorts(report.batch,{...spec,team:report.focusTeam},
            filter,{mergeBuilds:true});
          const cohort=scope?.cohorts.find(c=>c.ordinal===active.ordinal);
          if (cohort?.rows.some(r=>r.nativeRoundId===currentRound.nativeRoundId)) {
            const roundOnly=tactics ? {...tactics,cohorts:[]} : null;
            legacy = window.BobbyPrepBrief.buildTacticalPrepBrief(roundOnly);
            if (!legacy && isBriefPistol(currentRound)) {
              const view=teamEvidence(currentRound,side);
              const proof=observedSetupForBrief(currentRound,side,view?.setup);
              const sample=briefSample([currentRound],null);
              if (sample && proof?.support) legacy=window.BobbyPrepBrief.buildPrepBrief({
                map:spec.mapKey,team:report.focusTeam,side,phase:"regulation_pistol",sample,
                coverage:{eligible:1,classified:1,unknown:0},
                patterns:[{observations:1,positions:proof.positions,support:proof.support}],
              });
            }
          }
        }
      }
      const output = [five,legacy].filter(Boolean).join("\n\n");
      if (typeof output === "string" && output.length) {
        prepBriefText = output;
        $("copy-prep-brief").disabled = false;
        $("prep-brief-controls").hidden = false;
      }
    } catch {
      // Inconsistent or unsafe evidence stays in the workbench; no draft is copied.
    }
  }

  async function copyPrepBrief(event) {
    if (!event.isTrusted || !prepBriefText) return;
    const text = prepBriefText;
    const version = prepBriefVersion;
    const status = $("prep-brief-status");
    const fallback = $("prep-brief-fallback");
    const field = $("prep-brief-text");
    fallback.hidden = true;
    field.value = "";
    status.textContent = "";
    status.classList.add("sr-only");
    const button = $("copy-prep-brief");
    const label = $("copy-prep-brief-label");
    clearTimeout(prepBriefCopyTimer);
    delete button.dataset.copied;
    label.textContent = "Copy Prep Brief";
    try {
      if (typeof navigator.clipboard?.writeText !== "function") throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(text);
      if (prepBriefVersion !== version) return;
      label.textContent = "Copied ✓";
      button.dataset.copied = "true";
      status.textContent = "Prep Brief copied.";
      clearTimeout(prepBriefCopyTimer);
      prepBriefCopyTimer = setTimeout(() => {
        if (prepBriefVersion !== version) return;
        label.textContent = "Copy Prep Brief";
        delete button.dataset.copied;
      }, 1800);
    } catch {
      if (prepBriefVersion !== version) return;
      status.classList.remove("sr-only");
      status.textContent = "Clipboard unavailable. Copy the text below manually.";
      field.value = text;
      fallback.hidden = false;
      field.focus();
      field.select();
    }
  }

  function teamEvidence(round, side) {
    return (Array.isArray(round.teamOptions) && round.teamOptions.find(option => option.side === side))
      || (round.side === side ? round : null);
  }

  function teamFor(round, side) {
    if (!side) return "";
    const explicit = teamEvidence(round, side)?.team || round.teams?.[side];
    if (typeof explicit === "string" && explicit.trim()) return explicit;
    const names = [...new Set(getRoster(round).filter(p => p.side === side)
      .map(p => p.team || p.teamName).filter(name => typeof name === "string" && name.trim()))];
    if (names.length === 1) return names[0];
    return side === round.side && report.real ? report.team : "";
  }

  function setRouteNote(round, moment) {
    const note = $("route-note");
    const overlay = round.source?.localOverlay;
    if (!focusPlayerId) {
      note.textContent = "Choose a player to trace their recorded samples." +
        (overlay ? " Local callout comparisons are available." : "");
      return;
    }
    const player = getRoster(round).find(p => p.id === focusPlayerId);
    const places = [];
    let sampleCount = 0;
    for (const item of round.moments || []) {
      const point = item.players?.find(p => p.id === focusPlayerId);
      if (point) {
        sampleCount++;
        const label = (point.callout || point.nativeCallout)?.trim();
        if (label && places.at(-1) !== label) places.push(label);
      }
    }
    const point = moment?.players?.find(p => p.id === focusPlayerId);
    const currentPlace = point ? point.callout || point.nativeCallout || "callout unknown" : "position not recorded at this moment";
    const evidence = point?.calloutEvidence;
    let local = "";
    if (overlay && evidence) {
      const names = Array.isArray(evidence.local_candidates)
        ? [...new Set(evidence.local_candidates.map(c => c?.name).filter(name => typeof name === "string"))] : [];
      const states = {
        interior: "inside region", boundary: "on boundary", overlap: "overlapping regions",
        height_unknown: "height unknown", outside: "outside local regions", invalid: "unavailable",
      };
      const state = states[evidence.local_status] || "unavailable";
      local = ". Native: " + (evidence.native || point.nativeCallout || "unknown") +
        " · Local overlay: " + (names.length ? names.join(" / ") + " (" + state + ")" : state) +
        (evidence.vertical_verified === false && names.length ? " · height not verified" : "");
    }
    note.textContent = (player?.label || focusPlayerId) + " · " + sampleCount +
      " samples · " + currentPlace + local + (places.length ? ". Recorded callouts: " + places.join(" → ") : "");
  }

  function setRouteSegments(round) {
    const panel = $("route-segments");
    const list = $("route-segments-list");
    const route = report.real && focusPlayerId && Array.isArray(round.routes) &&
      round.routes.find(entry => entry.id === focusPlayerId);
    panel.hidden = !route?.segments?.length;
    panel.open = false;
    list.replaceChildren();
    const choices = $("route-segment-proof");
    choices.replaceChildren();
    if (panel.hidden) return;
    $("route-segments-title").textContent = (route.label || focusPlayerId) +
      " · " + route.segments.length + " recorded timeline segments";
    function segmentLabel(segment) {
      return segment.status === "recorded" ? segment.callout || segment.nativeCallout || "Callout unknown"
        : segment.status === "not_alive" ? "Not alive in sampled data" : "Unknown position";
    }
    const rows = route.segments.map(segment => ({
      segment, label: segmentLabel(segment),
      pin: segment.status === "recorded" ? exactReplayPin(round, "tick-" + segment.startTick, segment.startTick) : null,
    }));
    for (const {segment, label} of rows) {
      const line = el("li");
      line.append(el("strong", "", label), document.createTextNode(" · ticks " + segment.startTick +
        (segment.endTick === segment.startTick ? "" : "–" + segment.endTick) +
        (Number.isInteger(segment.samples) ? " · " + segment.samples + " samples" : "")));
      list.append(line);
    }
    const eligible = rows.filter(row => row.pin);
    if (eligible.length) {
      chooseEvidenceExample(choices, "Recorded route segment", eligible,
        row => row.label + " · tick " + row.pin.tick, (box, row) => {
          box.append(proofJump(round, row.pin, "See " + row.label + " segment start"));
        });
    }
  }

  function setPlayers(round, keep = false) {
    const list = $("route-player");
    const previous = keep ? focusPlayerId : null;
    list.replaceChildren();
    const none = el("option", "", "All players on this side");
    none.value = "";
    list.append(none);
    for (const player of getRoster(round).filter(p => !focusSide || p.side === focusSide)) {
      const option = el("option", "", player.label || player.id);
      option.value = player.id;
      list.append(option);
    }
    if ([...list.options].some(option => option.value === previous)) list.value = previous;
    focusPlayerId = list.value || null;
  }

  function setRouteControls(round) {
    $("route-controls").hidden = !report.real;
    if (!report.real) return;
    const picker = $("route-team");
    picker.replaceChildren();
    const sides = [...new Set([
      ...getRoster(round).map(p => p.side),
      ...(Array.isArray(round.teamOptions) ? round.teamOptions.map(o => o.side) : []),
    ].filter(side => ["CT", "T"].includes(side)))].sort();
    if (!sides.length && round.side) sides.push(round.side);
    for (const side of sides) {
      const team = teamFor(round, side);
      const option = el("option", "", team && team !== side ? team + " (" + side + ")" : side);
      option.value = side;
      picker.append(option);
    }
    const requested = report.mode === "regulation" ? round.regulationSide || round.side
      : round.cohortSide || pistolSide() || round.side;
    picker.value = sides.includes(requested) ? requested : sides[0] || "";
    focusSide = picker.value || null;
    setPlayers(round);
  }

  function selectRound(round) {
    requestWorkbench();
    clearEvidenceAnchor();
    currentRound = round;
    for (const id of ["round-evidence", "utility-panel", "setup-snapshot-details", "route-details", "route-segments"]) {
      $(id).open = false;
    }
    $("replay-panel").hidden = false;
    $("utility-panel").hidden = false;
    if (report.mode==="regulation") {
      const picker=$("regulation-round");
      picker.value=round.id;picker.title=picker.selectedOptions[0]?.title||"";
    }
    for (const button of $("scope-sidebar").querySelectorAll("button[data-round-id]")) {
      button.setAttribute("aria-pressed", String(button.dataset.roundId === String(round.id)));
    }
    renderToolbarRecordings();
    setRouteControls(round);
    if (report.real) setFinding();
    setRouteSegments(round);
    setRoundStory(round);
    updateEconomyNote(round);
    setFirstKillProof(round);
    suppressDuplicateOpeningLink();
    $("round-evidence").hidden = false;
    $("route-details").hidden = !report.real;
    setContacts(round);
    setUtility(round);
    const opening = report.real ? round.openingMoment : setupIsKnown(round) ?
      (round.openingMoment || round.moments?.find((moment) => moment.id.endsWith("-settled"))?.id) : null;
    renderViewer(round, opening);
    refreshPrepBrief();
    say(round.match + ", round " + round.round + " selected.");
  }

  function presentScout(data) {
    requestWorkbench();
    clearEvidenceAnchor();
    resetLoadoutSetups();
    report = data;
    workspaceCanvas.scrollTop = 0;
    currentRound = null;
    report.pistolSide = report.real && report.mode !== "regulation" && report.multi ? "CT" : "";
    $("replay-map").textContent = report.real && report.multi ? "" : report.map;
    $("scout-heading").textContent = report.real
      ? report.mode === "regulation" ? "Regulation round browser" : window.BobbyWorkbenchStates.pistolReportHeading(report.pistolSide)
      : "CT pistol openings";
    const pill = $("source-pill");
    pill.className = "workbench-status" + (report.real ? " is-ready" : "");
    pill.textContent = report.real ? report.multi ? "Real demos" : "Real demo" : "Synthetic";
    $("replay-foot").textContent = report.real
      ? "Recorded positions on a north-up grid, not Valve radar assets. Parser-reported callouts do not prove a hold or an intended play."
      : "Schematic view from synthetic snapshots. Not a recorded demo or a claim about a real team.";
    $("welcome-panel").hidden = true;
    resultPanel.hidden = false;
    document.body.classList.add("has-scout");
    $("library-note").textContent = !report.real ? "Viewing the bundled synthetic sample, not a real match."
      : report.mode === "regulation" ? "Choose a map and optional filters, then open one verified source round."
      : report.multi ? "Recorded demos parsed locally. Choose a map and team to rank historical pistol snapshots by side."
      : "Reviewing recorded pistol evidence from " + report.sourceName + ". Parsed locally; no external upload.";
    $("batch-team-controls").hidden = !report.real;
    $("pistol-rounds").hidden = report.mode === "regulation";
    $("regulation-pills").hidden = true;
    $("pistol-side-control").hidden = !report.real || report.mode === "regulation";
    $("pistol-side-recorded").hidden = Boolean(report.multi);
    $("pistol-side-recorded").disabled = Boolean(report.multi);
    $("pistol-side").value = report.pistolSide;
    $("regulation-browser").hidden = report.mode !== "regulation";
    $("regulation-side").value = $("regulation-economy").value = $("regulation-first-kill").value = "";
    setRegulationScopeControls(report.mode === "regulation");
    $("batch-team-controls").setAttribute("aria-describedby","batch-team-note");
    if (report.real) {
      const mapPicker = $("batch-map");
      mapPicker.replaceChildren();
      const prompt = el("option", "", "Choose map…");
      prompt.value = "";
      mapPicker.append(prompt);
      for (const map of report.batch.mapOptions) {
        const option = el("option", "", map.label);
        option.value = map.key;
        mapPicker.append(option);
      }
      report.focusMap = report.batch.mapOptions.length === 1 ? report.batch.mapOptions[0].key : "";
      mapPicker.value = report.focusMap;
      mapPicker.disabled = !report.batch.mapOptions.length;
      renderReportTeams();
    }
    if (report.mode === "regulation") recomputeRegulation();
    else refreshRoundList();
    setLibraryDisclosure();
    // Closing Folder Inventory reveals the report sidebar on the shell paint.
    // Focus it after that transition, never while its ancestor is hidden.
    queueMicrotask(() => {
      if (report === data) $("scout-heading").focus({preventScroll: !data.real});
    });
    say(report.mode === "regulation" ? "Verified regulation rounds ready to browse." : report.real ? report.multi ? "Demos ready. Choose a map, recorded team, and historical pistol side." : "Real demo ready. Recorded pistol evidence loaded."
      : "Synthetic scout ready. " + report.rounds.length + " CT pistol rounds loaded.");
  }

  function refreshRoundList() {
    requestWorkbench();
    clearEvidenceAnchor();
    currentRound = null;
    focusSide = null;
    focusPlayerId = null;
    replayMomentId = null;
    setRoundButtons();
    const first = report.real && !report.teamCohort ? report.rounds[0] : report.rounds.find(setupIsKnown) || report.rounds[0];
    if (!report.real || !first) setFinding();
    if (first) selectRound(first);
    else {
      $("selected-round").textContent = $("replay-map").textContent = "";
      $("utility-panel").hidden = true;
      $("contact-panel").hidden = true;
      resetPrepBrief();
      resetTradeStory();
      resetOpeningComparison();
      $("round-story").hidden = true;
      $("setup-snapshot-details").hidden = true;
      $("round-evidence").hidden = true;
      $("route-details").hidden = true;
      $("replay-panel").hidden = true;
      $("route-controls").hidden = true;
      $("route-segments").hidden = true;
      viewer.replaceChildren();
      roundList.append(el("p", "empty-utility", report.teamCohort ?
        "No source rounds to open for this team." : !report.focusMap ?
          "Select one map first." : "Select the team to show its source rounds."));
    }
    renderOpeningConversion();
  }

  const loadoutLabels = Object.freeze({
    full: "Rifle-heavy", strict_eco: "Minimal kit", mixed: "Mixed kit",
    unknown: "Unknown loadout", not_applicable: "Pistol round",
  });

  function gearLabel(round, side) {
    const classification = round.economy?.ruleset === "freeze-loadout-v1"
      ? round.economy.sides?.[side]?.classification : null;
    return Object.hasOwn(loadoutLabels, classification) ? classification :
      [1, 13].includes(round.round) ? "not_applicable" : "unknown";
  }

  function setLoadoutSetupText(id, value = "") {
    const element = $(id);
    if (!element) return;
    element.textContent = value;
    element.hidden = !value;
  }

  function resetLoadoutSetups() {
    loadoutSetupScope = null;
    resetLoadoutPrepBrief();
    const details = $("loadout-setups");
    if (!details) return;
    details.open = false;
    details.hidden = true;
    $("loadout-setups-summary").textContent = "+5 s setups by loadout";
    for (const field of ["gear-coverage", "coverage", "finding", "caveat", "example-note"]) {
      setLoadoutSetupText("loadout-setups-" + field);
    }
    const jump = $("loadout-setups-example");
    jump.hidden = true;
    jump.onclick = null;
    delete jump.dataset.momentId;
  }

  function sameLoadoutScope(a, b) {
    return Boolean(a && b && a.report === b.report && a.generation === b.generation &&
      a.mapKey === b.mapKey && a.team === b.team && a.side === b.side && a.gear === b.gear);
  }

  function resolveNativeLoadoutRound(scope, anchor) {
    if (!anchor || !Number.isInteger(anchor.captureIndex) || anchor.captureIndex < 0) return null;
    const group = scope.report.batch.groups.find(group => group.id === anchor.groupId && group.mapKey === scope.mapKey);
    if (group?.requiresReview !== false) return null;
    const capture = group.captures[anchor.captureIndex]?.report;
    const native = capture?.rounds.find(round => round.round === anchor.round);
    if (!native?.nativeRoundId || !capture.recording || capture.recording.mapKey !== scope.mapKey ||
        native.mapKey !== scope.mapKey || native.nativeRoundId !== capture.recording.sha256 + ":r" + native.round ||
        native.source?.tickClock !== "demo" || native.source?.roundPhase !== "regulation_buy") return null;
    const matching = native.teamOptions?.filter(option => option?.team === scope.team) || [];
    return matching.length === 1 && matching[0].side === scope.side ? native : null;
  }

  function resolveNativeLoadoutPin(scope, anchor) {
    const round = resolveNativeLoadoutRound(scope, anchor);
    if (!round || round.source.snapshotTick !== anchor.tick ||
        round.economy?.sampleTick !== anchor.freezeSampleTick || round.source.freezeEndTick !== anchor.freezeSampleTick ||
        gearLabel(round, scope.side) !== scope.gear || round.openingMoment !== anchor.momentId ||
        !Number.isSafeInteger(anchor.tick) || anchor.momentId !== "tick-" + anchor.tick) return null;
    const pins = round.moments.filter(moment => moment.id === anchor.momentId || moment.tick === anchor.tick);
    return pins.length === 1 && pins[0].id === anchor.momentId && pins[0].tick === anchor.tick
      ? {round, pin:pins[0]} : null;
  }

  function resolveLoadoutExample(scope, anchor, rounds) {
    if (!Array.isArray(rounds)) return null;
    const evidence = resolveNativeLoadoutPin(scope, anchor);
    if (!evidence) return null;
    const {round:native, pin} = evidence;
    // A logical round number is not a proof address. Keep the original
    // capture, native identity, source and exact sample together.
    const rows = rounds.filter(row => row.id === native.id && row.nativeRoundId === native.nativeRoundId &&
      row.source === native.source && row.moments === native.moments && row.regulationSide === scope.side);
    return rows.length === 1 ? {round:rows[0], pin} : null;
  }

  function resetLoadoutPrepBrief() {
    loadoutPrepBrief = null;
    const controls = $("loadout-prep-brief-controls");
    if (!controls) return;
    controls.hidden = true;
    $("copy-loadout-prep-brief").disabled = true;
    $("loadout-prep-brief-status").textContent = "";
    $("loadout-prep-brief-fallback").hidden = true;
    $("loadout-prep-brief-text").value = "";
  }

  function prepareLoadoutCopy(scope, model, bucket, unresolvedExcluded) {
    if (!$("loadout-prep-brief-controls")) return;
    const format = window.BobbyPrepBrief?.buildLoadoutPrepBrief;
    if (!format) {
      resetLoadoutPrepBrief();
      return;
    }
    try {
      const recordingOrdinals = new Set();
      for (const anchor of model.rows) {
        const round = resolveNativeLoadoutRound(scope, anchor);
        if (!round || !Number.isSafeInteger(round.sourceOrdinal)) throw new TypeError();
        recordingOrdinals.add(round.sourceOrdinal);
      }
      if (recordingOrdinals.size !== model.sources.included) throw new TypeError();
      const patterns = bucket.setups.map(pattern => ({
        observations:pattern.count, recordings:pattern.sourceGroups,
        positions:pattern.places.map(place => ({nativeCallout:place.nativeCallout, count:place.count})),
        proofs:pattern.examples.map(anchor => {
          const evidence = resolveNativeLoadoutPin(scope, anchor);
          if (!evidence) return null;
          const {round, pin} = evidence;
          const {freezeEndTick, scoreEndTick, tickRate, tickClock} = round.source;
          return {recording:round.sourceOrdinal, round:round.round, tick:pin.tick,
            freezeTick:freezeEndTick, scoreEndTick, tickRate, clock:tickClock};
        }).filter(Boolean),
      }));
      // The exact team stays in local scope only. No team name, actor data,
      // native ID, filename or raw source ever enters the copy formatter.
      const output = format({
        scope:{kind:"recorded", mapKey:scope.mapKey, side:scope.side, kit:scope.gear},
        sample:{recordingOrdinals:[...recordingOrdinals], partialRecordings:model.sources.partial,
          unresolvedExcluded},
        coverage:{gearEligible:model.eligible, gearReadable:model.eligible - model.loadoutUnknown,
          gearUnknown:model.loadoutUnknown, kitEligible:bucket.eligible,
          kitSetupVerified:bucket.setupVerified, kitSetupUnknown:bucket.setupUnknown},
        patterns,
      });
      if (output?.hasExactExample !== true || !output.text) {
        resetLoadoutPrepBrief();
        return;
      }
      if (sameLoadoutScope(loadoutPrepBrief?.scope, scope) && loadoutPrepBrief.text === output.text) return;
      resetLoadoutPrepBrief();
      loadoutPrepBrief = {scope, text:output.text, attempt:0};
      $("loadout-prep-brief-controls").hidden = false;
      $("copy-loadout-prep-brief").disabled = false;
    } catch {
      // A missing safe projection must not break the report or offer old copy.
      resetLoadoutPrepBrief();
    }
  }

  async function copyLoadoutPrepBrief(event) {
    const work = loadoutPrepBrief;
    if (!event.isTrusted || !work || !sameLoadoutScope(work.scope, loadoutSetupScope) ||
        work.scope.report !== report || work.scope.generation !== inputGeneration ||
        !$("loadout-setups")?.open) return;
    const attempt = ++work.attempt;
    const status = $("loadout-prep-brief-status");
    const fallback = $("loadout-prep-brief-fallback");
    const field = $("loadout-prep-brief-text");
    fallback.hidden = true;
    field.value = "";
    status.textContent = "";
    try {
      if (typeof navigator.clipboard?.writeText !== "function") throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(work.text);
      if (loadoutPrepBrief !== work || work.attempt !== attempt) return;
      status.textContent = "Loadout brief copied.";
    } catch {
      if (loadoutPrepBrief !== work || work.attempt !== attempt) return;
      status.textContent = "Clipboard unavailable. Copy the text below manually.";
      field.value = work.text;
      fallback.hidden = false;
      if ($("loadout-setups").open) {
        field.focus();
        field.select();
      }
    }
  }

  function renderLoadoutSetups(side, gear) {
    const details = $("loadout-setups");
    const calculate = window.BobbyOpeningLoadout?.openingSetupsByLoadout;
    const team = report.focusTeam, mapKey = report.focusMap;
    if (!details || !calculate || !team || !mapKey || !["CT", "T"].includes(side) ||
        !["full", "strict_eco", "mixed"].includes(gear)) {
      resetLoadoutSetups();
      return;
    }
    // Do not derive the denominator from the already loadout/kill-filtered
    // round picker. Analyze each original recording and its native proof.
    const {batch} = report;
    const model = calculate(batch, {team, mapKey, side});
    const bucket = model.buckets?.[gear];
    if (model.scopeValid !== true || !bucket?.eligible) {
      resetLoadoutSetups();
      return;
    }
    const scope = {report, generation:inputGeneration, team, mapKey, side, gear};
    const keepOpen = details.open && sameLoadoutScope(loadoutSetupScope, scope);
    loadoutSetupScope = scope;
    details.open = keepOpen;
    details.hidden = false;
    $("loadout-setups-summary").textContent = "+5 s setups · " + loadoutLabels[gear];
    const readable = model.eligible - model.loadoutUnknown;
    setLoadoutSetupText("loadout-setups-gear-coverage", "Freeze-end gear: " + readable + " of " +
      model.eligible + " source rounds readable · " + model.loadoutUnknown + " unknown.");
    setLoadoutSetupText("loadout-setups-coverage", loadoutLabels[gear] + ": " + bucket.setupVerified + " of " +
      bucket.eligible + " +5 s setups verified · " + bucket.setupUnknown + " unknown.");

    const leader = bucket.setups[0];
    const positions = leader?.places.map(place => place.count + " " + place.nativeCallout).join(" / ");
    const tied = bucket.leadingState === "tied_examples";
    const uncertain = bucket.unknownSetupCouldTieOrChangeTop === true;
    let finding = "No verified +5 s setup in this loadout.";
    if (tied) finding = "No single leading setup among the verified samples.";
    else if (leader?.count === 1) finding = "One verified example: " + positions + ". Not a tendency.";
    else if (leader && uncertain) finding = "One repeated observed setup: " + positions + " · " + leader.count +
      " of " + bucket.setupVerified + " verified samples.";
    else if (leader) finding = positions + " · observed in " + leader.count + " of " + bucket.setupVerified +
      " verified source rounds" + (bucket.leadingState === "repeated_within_recording" ? " from one recording." : ".");
    setLoadoutSetupText("loadout-setups-finding", finding);

    const exclusions = model.exclusions;
    const omitted = (exclusions.possible_overlap_group || 0) + (exclusions.unverified_alternate_group || 0) +
      (exclusions.verified_alternate_requires_primary || 0);
    const unreadableSource = (exclusions.unverified_recording || 0) + (exclusions.invalid_regulation_prefix || 0);
    const sources = model.sources.included;
    const caveats = [
      sources + " recording" + (sources === 1 ? "" : "s") +
        (model.sources.partial ? " · " + model.sources.partial + " partial." : "."),
      omitted ? omitted + " unresolved overlap or alternate source group" + (omitted === 1 ? " excluded." : "s excluded.") : "",
      unreadableSource ? "Some source data could not be verified and was excluded." : "",
      exclusions.historical_side_unverified ? "Rounds with unclear historical side are excluded." : "",
      uncertain ? "Unknown setups could tie or change the top result." : "",
      "Observed gear and native position labels, not buy intent or holds.",
    ];
    setLoadoutSetupText("loadout-setups-caveat", caveats.filter(Boolean).join(" "));
    prepareLoadoutCopy(scope, model, bucket, omitted);

    const jump = $("loadout-setups-example");
    jump.onclick = null;
    jump.hidden = true;
    delete jump.dataset.momentId;
    const candidates = tied ? bucket.setups.filter(pattern => pattern.count === leader?.count) : leader ? [leader] : [];
    const anchors = candidates.flatMap(pattern => pattern.examples);
    const anchor = anchors.find(example => resolveLoadoutExample(scope, example, report.rounds));
    const evidence = anchor && resolveLoadoutExample(scope, anchor, report.rounds);
    const filtered = !evidence && anchors.some(example => resolveLoadoutExample(scope, example, report.regulationScopeRounds));
    setLoadoutSetupText("loadout-setups-example-note", evidence ? "" : filtered
      ? "The current First kill filter hides the exact example."
      : anchors.length ? "No exact example is available in the current source-round list." : "");
    if (!evidence) return;
    jump.hidden = false;
    jump.dataset.momentId = evidence.pin.id;
    jump.textContent = "See example · R" + evidence.round.round + " · tick " + evidence.pin.tick;
    jump.onclick = event => {
      if (loadoutSetupScope !== scope || scope.report !== report || scope.generation !== inputGeneration || !details.open) return;
      const current = resolveLoadoutExample(scope, anchor, report.rounds);
      const picker = $("regulation-round");
      if (!current || picker.disabled || ![...picker.options].some(option => option.value === current.round.id)) return;
      picker.value = current.round.id;
      if (currentRound !== current.round || focusSide !== side || focusPlayerId) selectRound(current.round);
      jumpFromEvidence(current.round, current.pin, event.currentTarget);
    };
  }

  function updateEconomyNote(round) {
    const note = $("regulation-economy-note");
    if (report.mode !== "regulation" || !round) {
      note.textContent = "";
      return;
    }
    const side = focusSide || round.regulationSide || round.side;
    const tick = round.economy?.sampleTick;
    note.textContent = [side, loadoutLabels[gearLabel(round, side)],
      Number.isInteger(tick) ? "freeze-end tick " + tick : ""].filter(Boolean).join(" · ");
  }

  function listCoverage() {
    const rows = $("regulation-coverage-list");
    rows.replaceChildren();
    const sources = report.batch.captures.filter(capture => capture.mapKey === report.focusMap);
    let partial = 0;
    for (const {report: item} of sources) {
      const coverage = item.roundCoverage;
      const verified = item.rounds.map(round => round.round);
      const gaps = (Array.isArray(coverage?.unverifiedRoundNumbers) ? coverage.unverifiedRoundNumbers : []).filter(number =>
        Number.isInteger(number) && number >= 1 && number <= 24 && !verified.includes(number));
      if (coverage?.complete !== true) partial++;
      const text = item.sourceName + ": " + verified.length + " verified regulation round" +
        (verified.length === 1 ? "" : "s") + (coverage?.complete === true ? " · complete recording" : " · coverage incomplete or unverified") +
        (gaps.length ? " · candidate round numbers not verified: " + gaps.join(", ") : "");
      const line = el("li", "", text);
      const inScope = (report.regulationScopeRounds || report.rounds).some(round =>
        item.rounds.some(source => source.sourceOrdinal === round.sourceOrdinal));
      if (inScope && item.overtimeObserved === true) {
        const note = el("span", "overtime-observed", " · Overtime observed, not included.");
        note.setAttribute("data-overtime-observed", "");
        line.append(note);
      }
      rows.append(line);
    }
    $("regulation-coverage").hidden = !sources.length;
    $("regulation-coverage-summary").textContent = "Round verification" + (partial ? " · " + partial +
      (partial === 1 ? " partial source" : " partial sources") : "");
  }

  function firstKillAnswer(round, historicalSide) {
    return window.BobbyFirstKill?.classifyFirstKill(round, historicalSide) ||
      {kind: "unknown", reason: "kill_coverage_unavailable"};
  }

  function setFirstKillCoverage(entries, available) {
    const control = $("regulation-first-kill-control");
    const output = $("first-kill-coverage");
    const selector = $("regulation-first-kill");
    control.hidden = output.hidden = !available;
    if (!available) {
      selector.value = "";
      selector.disabled = true;
      output.textContent = "";
      return "";
    }
    selector.disabled = !entries.length;
    if (!entries.length) selector.value = "";
    let positive = 0, negative = 0, notObserved = 0, unverified = 0;
    for (const round of entries) {
      const kind = round.firstKillAnswer?.kind;
      if (kind === "for") positive++;
      else if (kind === "against") negative++;
      else if (kind === "not_observed") notObserved++;
      else unverified++;
    }
    const unresolved = notObserved + unverified;
    const numbers = {"": entries.length, for: positive, against: negative, unresolved};
    const labels = {"": "Any", for: "For", against: "Against", unresolved: "Unresolved"};
    for (const option of selector.options) option.textContent = labels[option.value] + " (" + numbers[option.value] + ")";
    output.textContent = entries.length + " source rounds in scope · " + positive + " for · " +
      negative + " against · " + unresolved + " unresolved." +
      (unresolved ? " Unresolved: " + notObserved + " no opposing kill recorded; " + unverified +
        " unverified or opposing kills at the same tick." : "");
    return selector.value;
  }

  function setFirstKillProof(round) {
    const panel = $("regulation-first-kill-proof");
    const output = $("regulation-first-kill-result");
    const jump = $("regulation-first-kill-jump");
    const proof = report.mode === "regulation" && report.focusTeam && round?.firstKillAnswer;
    panel.hidden = !proof;
    output.textContent = "";
    jump.hidden = true;
    jump.onclick = null;
    delete jump.dataset.momentId;
    if (!proof) return;
    const historical = round.firstKillHistoricalSide;
    const scope = historical ? " · historical " + historical : "";
    if (proof.kind === "for" || proof.kind === "against") {
      output.textContent = "First enemy kill: " + (proof.kind === "for" ? "For" : "Against") + " selected team" + scope +
        (proof.eventCount > 1 ? " · multiple same-tick kills; individual order unknown." : ".");
    } else {
      const reason = proof.kind === "not_observed" ? "no opposing kill recorded" :
        proof.reason === "historical_side_unverified" ? "historical side not verified" :
        proof.reason === "opposing_kills_same_tick" ? "opposing kills share one tick" :
        proof.reason === "source_conflict" ? "linked recordings disagree on direction or side" :
        "first opposing kill not verified";
      output.textContent = "Unresolved: " + reason + scope + ".";
    }
    const pin = exactReplayPin(round, proof.momentId, proof.tick);
    if (!pin || proof.kind === "not_observed") return;
    jump.hidden = false;
    jump.dataset.momentId = pin.id;
    jump.textContent = "See first opposing kill · tick " + pin.tick;
    const first = proof.eventCount === 1 && Array.isArray(round.contacts?.firstKill) && round.contacts.firstKill[0];
    const event = first && first.tick === pin.tick ? {...first, uiKind: "kill"} : null;
    jump.onclick = click => jumpFromEvidence(round, pin, click.currentTarget, event);
  }

  function updateRegulationFilterCount() {
    const label = $("regulation-filter-count");
    if (!label) return;
    const count = Number(Boolean($("regulation-economy").value));
    label.textContent = count ? count + " active" : "";
    label.hidden = !count;
  }

  function setRegulationScopeControls(show) {
    const source = $("regulation-round-control");
    if (source) source.hidden = !show;
    $("regulation-side-control").hidden = !show;
    const filters = $("regulation-filters");
    if (filters) {
      filters.open = false;
      filters.hidden = !show;
    }
    if (show) updateRegulationFilterCount();
  }

  function recomputeRegulation() {
    requestWorkbench();
    clearEvidenceAnchor();
    const side = $("regulation-side").value;
    const gear = $("regulation-economy").value;
    updateRegulationFilterCount();
    const team = report.focusTeam;
    const selected = currentRound?.id;
    const entries = [];
    const firstKillAvailable = Boolean(report.focusMap && team && window.BobbyFirstKill?.classifyFirstKill);
    for (const group of report.batch.groups.filter(group => group.mapKey === report.focusMap)) {
      const byNumber = new Map();
      const compared = new Map();
      for (const capture of group.captures) for (const round of capture.report.rounds) {
        // Resolve the recorded team's side before applying any side/loadout
        // filters, so a same-name ambiguity cannot be hidden by a filter.
        const teamSides = team ? ["CT", "T"].filter(candidate => teamEvidence(round, candidate)?.team === team) : ["CT", "T"];
        const historical = team && teamSides.length === 1 ? teamSides[0] : null;
        const proof = firstKillAvailable && teamSides.length ? firstKillAnswer(round, historical) : null;
        if (proof) {
          if (!compared.has(round.round)) compared.set(round.round, new Set());
          compared.get(round.round).add([historical || "", proof.kind].join(":"));
        }
        if (side && team && historical !== side) continue;
        const matches = teamSides.filter(candidate =>
          (!side || candidate === side) && (!gear || gearLabel(round, candidate) === gear));
        if (!matches.length) continue;
        if (!byNumber.has(round.round)) byNumber.set(round.round, {...round,
          regulationSide: matches.includes(round.side) ? round.side : matches[0],
          firstKillHistoricalSide: historical, firstKillAnswer: proof});
      }
      for (const round of byNumber.values()) {
        if ((compared.get(round.round)?.size || 0) > 1) {
          round.firstKillHistoricalSide = null;
          round.firstKillAnswer = {kind: "unknown", reason: "source_conflict"};
        }
        entries.push(round);
      }
    }
    // The first kill filter narrows the browser list only. Keep native
    // recording coverage and OT provenance on the original in-scope rows.
    report.regulationScopeRounds = entries;
    const direction = setFirstKillCoverage(entries, firstKillAvailable);
    const visible = !direction ? entries : entries.filter(round => direction === "unresolved"
      ? !["for", "against"].includes(round.firstKillAnswer?.kind) : round.firstKillAnswer?.kind === direction);
    report.rounds = visible;
    setRoundButtons();
    const picker = $("regulation-round");
    picker.replaceChildren();
    for (const round of visible) {
      const recording=recordingPickerLabel(round);
      const option = el("option", "", "R" + round.round + " · " + recording.text);
      option.title=recording.title;
      option.value = round.id;
      picker.append(option);
    }
    picker.disabled = !visible.length;
    renderLoadoutSetups(side, gear);
    listCoverage();
    setFinding();
    if (visible.length) {
      const next = visible.find(round => round.id === selected) || visible[0];
      picker.value = next.id;
      selectRound(next);
    } else {
      currentRound = null;
      replayMomentId = focusSide = focusPlayerId = null;
      $("selected-round").textContent = $("replay-map").textContent = "";
      $("route-controls").hidden = $("route-segments").hidden = $("route-details").hidden = true;
      $("utility-panel").hidden = $("contact-panel").hidden = true;
      resetPrepBrief();
      resetTradeStory();
      resetOpeningComparison();
      $("replay-panel").hidden = $("round-story").hidden = $("round-evidence").hidden = true;
      $("setup-snapshot-details").hidden = true;
      setFirstKillProof(null);
      viewer.replaceChildren();
      $("regulation-economy-note").textContent = !report.focusMap ? "Choose one map to see source rounds."
        : direction && entries.length ? "No rounds match this first-kill direction." : "No verified rounds fit these filters.";
    }
    renderOpeningConversion();
  }

  let openingConversionView = null;

  function suppressDuplicateOpeningLink() {
    const link = $("regulation-first-kill-jump");
    if (link.dataset.conversionOwnsLink) {
      link.hidden = !link.dataset.momentId;
      delete link.dataset.conversionOwnsLink;
    }
    const inStory = currentRound && Array.from($("round-story-list").querySelectorAll("[data-tactical-evidence]"))
      .some(button => button.dataset.momentId === link.dataset.momentId);
    if (inStory) {
      link.hidden = true;
      link.dataset.conversionOwnsLink = "true";
      return;
    }
    const state = openingConversionView;
    if (state?.anchor && state.report === report && state.display === currentRound &&
        !$("opening-conversion").hidden && $("opening-conversion").open &&
        link.dataset.momentId === state.anchor.opener.momentId) {
      link.hidden = true;
      link.dataset.conversionOwnsLink = "true";
    }
  }

  function resetOpeningConversion() {
    openingConversionView = null;
    const details = $("opening-conversion");
    if ($("opening-conversion-content").contains(evidenceAnchor?.origin)) clearEvidenceAnchor();
    details.open = false;
    details.hidden = true;
    $("opening-conversion-coverage").hidden = true;
    $("opening-conversion-coverage").textContent = "";
    $("opening-conversion-content").replaceChildren();
    suppressDuplicateOpeningLink();
  }

  function openingConversionScope() {
    if (!report?.real || !report.focusTeam || !report.focusMap) return null;
    const side = selectedReportSide();
    return {team:report.focusTeam,mapKey:report.focusMap,side,mode:report.mode};
  }

  function sameConversionScope(a,b) {
    return !!a && !!b && ["team","mapKey","side","mode"].every(k => a[k] === b[k]);
  }

  function visibleConversionRound(result, spec, visible = report.rounds) {
    const source = result?.round;
    if (!source || !Array.isArray(visible)) return null;
    const matches = visible.filter(row => row?.id === source.id && row.sourceOrdinal === source.sourceOrdinal &&
      row.nativeRoundId === source.nativeRoundId && row.mapKey === spec.mapKey && row.source === source.source &&
      row.moments === source.moments && row.contacts === source.contacts &&
      (report.mode !== "regulation" || row.regulationSide === spec.side));
    return matches.length === 1 ? matches[0] : null;
  }

  function renderOpeningConversion() {
    const spec = openingConversionScope();
    const api = window.BobbyOpeningConversion;
    const details = $("opening-conversion"), content = $("opening-conversion-content");
    const keepOpen = details.open && openingConversionView?.report === report &&
      openingConversionView.generation === inputGeneration && sameConversionScope(openingConversionView.spec,spec);
    resetOpeningConversion();
    if (!spec || !["CT","T"].includes(spec.side) || !api) return;
    const {batch} = report;
    const model = api.openingKillConversion(batch,spec);
    if (!model.scopeValid) return;
    const resolved = model.cohorts.filter(cohort => cohort.eligible > 0);
    const note = $("opening-conversion-coverage");
    if (resolved.length !== 1) {
      if (resolved.length > 1) {
        note.textContent = "Opening kill conversion not combined across different lineups or builds.";
        note.hidden = false;
      } else if ((model.sourceExclusions.possibleRecordingOverlap || 0) +
                 (model.sourceExclusions.alternateRecordingsUnresolved || 0)) {
        note.textContent = "Opening kill conversion unavailable for overlapping recordings.";
        note.hidden = false;
      }
      return;
    }
    const cohort = resolved[0];
    const state = {report,batch,spec,generation:inputGeneration,anchor:null,display:null};
    openingConversionView = state;
    const {tally} = cohort;
    $("opening-conversion-summary").textContent = "Opening kill conversion · " + tally.won +
      " of " + cohort.eligible + " won";
    const scopeNote = spec.side + (spec.mode === "pistols" ? " pistols" : " regulation") +
      " · " + tally.lost + " lost after first kill.";
    content.append(el("p", "story-proof", scopeNote));
    const excluded = [];
    if (tally.unverifiedOpener) excluded.push(tally.unverifiedOpener + " unverified opening" + (tally.unverifiedOpener === 1 ? "" : "s"));
    if (tally.noOpenerRecorded) excluded.push(tally.noOpenerRecorded + " with no opposing kill recorded");
    if (tally.ownOpenerUnknownWinner) excluded.push(tally.ownOpenerUnknownWinner + " without a verified result");
    if (model.splitByLineupOrBuild) excluded.push("other lineups or builds");
    if (excluded.length) content.append(el("p","story-proof", "Not counted: " + excluded.join(", ") + "."));
    if (cohort.partialRecordings) content.append(el("p","story-proof","Some recordings have incomplete round coverage."));
    if (Object.keys(model.sourceExclusions).length || model.roundExclusions.unverifiedRoundBuild ||
        model.roundExclusions.historicalRosterUnverified || model.roundExclusions.historicalSideUnverified) {
      content.append(el("p","story-proof","Unverified or overlapping source evidence was excluded."));
    }

    // A useful loss before any win. If known losses don't have an available
    // exact example, don't quietly replace them with a possibly misleading win.
    const candidates = cohort.examples.filter(anchor => anchor.outcome === (tally.lost > 0 ? "lost" : "won"));
    const visibleIds = new Set(report.rounds.map(row => row.id));
    const displayId = anchor => "recording-" + anchor.sourceOrdinal + "-r" + anchor.roundNumber;
    for (const anchor of candidates) {
      if (!visibleIds.has(displayId(anchor))) continue;
      const result = api.resolveConversionExample(batch,spec,anchor);
      const round = visibleConversionRound(result,spec);
      if (!round) continue;
      state.anchor = anchor;
      state.display = round;
      const title = (anchor.outcome === "lost" ? "Loss" : "Win") + " · R" + anchor.roundNumber +
        (report.multi ? " · recording " + anchor.sourceOrdinal : "");
      content.append(el("p", "story-proof", title));
      const actions = el("div", "trade-story-actions");
      for (const [key,label] of [["opener","First kill"],["result","Round result"]]) {
        const button = el("button","event-link story-action",label);
        button.type = "button";
        button.dataset.conversionEndpoint = key;
        button.dataset.momentId = anchor[key].momentId;
        button.addEventListener("click", event => {
          const origin = event.currentTarget;
          if (openingConversionView !== state || report !== state.report || report.batch !== batch ||
              inputGeneration !== state.generation || !sameConversionScope(spec,openingConversionScope()) ||
              !details.open || !evidenceTargetVisible(origin) || !actions.contains(origin)) return;
          const current = api.resolveConversionExample(batch,spec,anchor);
          const active = visibleConversionRound(current,spec);
          if (!active || active !== state.display) return;
          const exact = exactReplayPin(active,anchor[key].momentId,anchor[key].tick);
          if (!exact || exact !== current[key]) return;
          if (report.mode === "regulation") {
            const picker = $("regulation-round");
            if (picker.disabled || ![...picker.options].some(item => item.value === active.id)) return;
            picker.value = active.id;
          } else if (![...roundList.querySelectorAll("button")].some(item => item.dataset.roundId === active.id)) return;
          if (currentRound !== active || focusSide !== spec.side) selectRound(active);
          const first = key === "opener" && active.contacts.firstKill[0];
          jumpFromEvidence(active,exact,origin,first ? {...first,uiKind:"kill"} : null);
        });
        actions.append(button);
      }
      content.append(actions);
      break;
    }
    if (!state.anchor) {
      const inScope = new Set((report.regulationScopeRounds || []).map(row => row.id));
      const filtered = candidates.some(anchor => !visibleIds.has(displayId(anchor)) && inScope.has(displayId(anchor)) &&
        visibleConversionRound(api.resolveConversionExample(batch,spec,anchor),spec,report.regulationScopeRounds));
      content.append(el("p","story-proof",filtered ? "The current round filters hide the exact example." :
        "No exact " + (tally.lost > 0 ? "loss" : "win") + " example available."));
    }
    details.hidden = false;
    details.open = keepOpen;
    suppressDuplicateOpeningLink();
  }

  function reportTeamNames() {
    return report?.batch?.mapOptions.find(map => map.key === report.focusMap)?.teamNames || [];
  }

  function renderReportTeams() {
    const teamPicker = $("batch-team");
    const names = reportTeamNames();
    teamPicker.replaceChildren();
    const placeholder = el("option", "", !report.focusMap ? "Choose a map first" :
      report.mode === "regulation" ? "All recorded teams" : report.multi ? "Choose team…" : "Round-by-round view");
    placeholder.value = "";
    teamPicker.append(placeholder);
    for (const name of names) {
      const option = el("option", "", name);
      option.value = name;
      teamPicker.append(option);
    }
    teamPicker.value = "";
    teamPicker.disabled = !names.length;
  }

  function chooseReportMap(key) {
    if (!report?.real) return;
    report.focusMap = report.batch.mapOptions.some(map => map.key === key) ? key : "";
    if (!report.focusMap) {
      $("regulation-side").value = $("regulation-economy").value = "";
      if (report.mode !== "regulation") report.pistolSide = report.multi ? "CT" : "";
    }
    $("regulation-first-kill").value = "";
    renderReportTeams();
    chooseReportTeam("");
  }

  function chooseReportTeam(team) {
    requestWorkbench();
    if (!report?.real) return;
    if (team && !reportTeamNames().includes(team)) team = "";
    if (report.focusTeam !== team) $("regulation-first-kill").value = "";
    report.focusTeam = team;
    if (report.mode === "regulation") {
      recomputeRegulation();
      return;
    }
    if (team && !pistolSide()) report.pistolSide = "CT";
    const side = pistolSide() || "CT";
    $("pistol-side-recorded").hidden = $("pistol-side-recorded").disabled = Boolean(team || report.multi);
    $("pistol-side").value = pistolSide();
    report.teamCohort = team && report.focusMap
      ? window.BobbyLibrary.cohort(report.batch,team,report.includedOverlapGroups,report.focusMap,side) : null;
    $("scout-heading").textContent = window.BobbyWorkbenchStates.pistolReportHeading(pistolSide());
    report.rounds = report.teamCohort?.rounds || (!report.multi && report.focusMap ? report.defaultRounds : []);
    refreshRoundList();
    if (report.teamCohort) say(side + " pistol report for " + team + " on " +
      window.BobbyLibrary.mapMeta(report.focusMap).label + ". " + report.teamCohort.eligible + " eligible rounds.");
    else if (pistolSide()) say("Showing the " + side + " perspective. Choose a team to filter its historical pistols.");
  }

  function verifiedOvertime(payload, rounds, regulation) {
    if (!regulation || rounds.length !== 24 || rounds.some((round, i) => round.round !== i + 1)) return false;
    const coverage = payload.recording?.roundCoverage;
    const flag = payload.recording?.coverage?.overtimeCoverage;
    const evidence = flag?.evidence;
    const end = rounds.at(-1)?.source;
    return coverage?.complete === true && coverage.stopReason === "regulation_round_cap" &&
      flag?.state === "observed" && flag.reason === "native_overtime_freeze_observed" &&
      evidence?.event === "round_freeze_end" && evidence.tickClock === "demo" &&
      evidence.nativeProperty === "CCSGameRulesProxy.CCSGameRules.m_nOvertimePlaying" &&
      Number.isInteger(evidence.nativeValue) && evidence.nativeValue > 0 &&
      evidence.completedBeforeFreeze === 24 &&
      [evidence.regulationScoreEndTick, evidence.roundStartTick, evidence.freezeEndTick].every(Number.isSafeInteger) &&
      evidence.regulationScoreEndTick >= 0 && evidence.regulationScoreEndTick === end?.scoreEndTick &&
      evidence.regulationScoreEndTick === end?.roundEndTick && evidence.regulationScoreEndTick < evidence.roundStartTick &&
      evidence.roundStartTick < evidence.freezeEndTick;
  }

  function verifiedReport(payload, file, index, requestedMode = "pistols") {
    const mode = payload?.mode || "pistols";
    if (mode !== requestedMode) throw new Error("The local parser did not return the requested report scope.");
    const regulation = mode === "regulation";
    const claims = [payload?.mapKey, payload?.recording?.mapKey, payload?.map, payload?.recording?.map].filter(Boolean);
    const map = window.BobbyLibrary.mapMeta(claims[0]);
    if (!payload || !map || claims.some(value => window.BobbyLibrary.mapMeta(value)?.key !== map.key) ||
        !Array.isArray(payload.rounds) ||
        payload.rounds.length < 1 || payload.rounds.length > (regulation ? 24 : 2)) {
      throw new Error("Local parser did not return consistent pistol evidence for a supported map.");
    }
    // Preserve only the native identifiers this optional analysis needs.
    // Never construct a native ID from a file name, ordinal, or UI ID.
    const sha = typeof payload.demoSha256 === "string" && /^[a-f0-9]{64}$/.test(payload.demoSha256) &&
      payload.demoSha256 === payload.recording?.sha256 && payload.mapKey === map.key &&
      payload.recording?.mapKey === map.key ? payload.demoSha256 : null;
    const patchVersion = typeof payload.recording?.patchVersion === "string" &&
      /^[0-9]{4,9}$/.test(payload.recording.patchVersion) ? payload.recording.patchVersion : null;
    const recording = sha ? Object.freeze({sha256:sha, mapKey:map.key, patchVersion}) : null;
    const seen = new Set();
    const rounds = payload.rounds.map(round => {
      if (!round || !Number.isInteger(round.round) || round.round < 1 || round.round > 24 || seen.has(round.round) ||
          (!regulation && (![1, 13].includes(round.round) || !Array.isArray(round.moments) || !round.moments.length))) {
        throw new Error("Local parser did not return valid round evidence for this scope.");
      }
      const source = round.source || payload.source;
      const roundClaims = [round.mapKey, round.map, source?.mapKey, source?.mapName].filter(Boolean);
      if (roundClaims.some(value => window.BobbyLibrary.mapMeta(value)?.key !== map.key)) {
        throw new Error("The parser’s round map disagrees with the recording map.");
      }
      if (source?.regulationHalf && source.regulationHalf !== (round.round > 12 ? 2 : 1)) {
        throw new Error("The parser’s half label disagrees with the regulation round number.");
      }
      seen.add(round.round);
      const nativeRoundId = sha && round.id === sha + ":r" + round.round && source && round.source === source &&
        source.demoSha256 === sha && source.mapName === map.key && source.roundNumber === round.round ? round.id : null;
      return {...round, id: "recording-" + index + "-r" + round.round, nativeRoundId,
        // Cache identity comes from this verified payload, even for legacy pistol rows without per-round SHA.
        librarySha: !source?.demoSha256 || source.demoSha256 === sha ? sha : null,
        // Recording-level patch is display-only and never supplies projection eligibility.
        recordingPatchVersion:sha && source?.demoSha256 === sha && source?.mapName === map.key
          ? patchVersion || (Number.isSafeInteger(payload.recording?.patchVersion) &&
            /^[1-9][0-9]{3,8}$/.test(String(payload.recording.patchVersion)) ? String(payload.recording.patchVersion) : null) : null,
        moments:window.BobbyWorkbenchStates.replayMomentLabels(round, source, mode),
        match: file.name, recordingTeamNames:payload.recording?.team_names,
        sourceOrdinal: index, evidenceKind: "recorded", source, mapKey: map.key, map: map.label};
    }).sort((a, b) => a.round - b.round);
    return {
      team: typeof payload.team === "string" ? payload.team : "",
      real: true, mode, map: map.label, mapKey: map.key, sourceName: file.name,
      roundCoverage: regulation ? payload.recording?.roundCoverage : null,
      recording,
      overtimeObserved: verifiedOvertime(payload, rounds, regulation),
      demoSha256: payload.demoSha256 || payload.recording?.sha256,
      strongMatchKey: payload.recording?.strongMatchKey || payload.strongMatchKey,
      missingHalves: Array.isArray(payload.recording?.missingHalves) ? payload.recording.missingHalves : [],
      rounds,
    };
  }

  function showBatchProgress(jobs, total, nextName) {
    $("batch-results").hidden = false;
    $("batch-status").textContent = nextName
      ? (localLibrary && mode==="remembered" ? "Loading locally · " : "Parsing locally · ") + (jobs.length + 1) + " of " + total : "Recording import results";
    const list = $("batch-source-list");
    list.replaceChildren();
    const batch = window.BobbyLibrary.assemble(jobs);
    batch.sources.forEach((source, i) => {
      const line = el("li");
      line.append(el("strong", "", source.name));
      const file = jobs[i].report;
      let detail = source.state === "error" ? "Could not parse: " + source.error
        : source.state === "exact copy" ? "Exact copy of " + source.sameAs + "; counted once."
        : source.state === "verified same match" ? "Verified match also recorded by " + source.sameAs + "; same round counted once."
        : file.mode === "regulation" ? "Parsed · " + file.rounds.length + " verified regulation rounds · " + file.map
        : "Parsed · " + file.rounds.map(round => "R" + round.round).join(", ") + " · " + file.map;
      if (source.overlap) detail += " · Possible match overlap, kept separate.";
      if (file && source.state !== "exact copy" && window.BobbyLibrary.projectionFor(file.rounds[0]) === "overview") {
        detail += " · Overview alignment unverified for the recorded build.";
      }
      if (source.unverifiedBytes) detail += " · Byte identity unverified.";
      if (source.state !== "error" && source.state !== "exact copy") {
        for (const half of file.missingHalves) {
          detail += " · Half " + half.half + " unavailable" + (half.reason ? ": " + half.reason : ".");
        }
      }
      line.append(document.createTextNode(" · " + detail));
      const group = !nextName && batch.groups.find(candidate =>
        candidate.requiresReview && candidate.captures[0].source === source);
      if (group) {
        const label = el("label", "batch-review");
        const checkbox = el("input", "");
        checkbox.type = "checkbox";
        checkbox.dataset.sourceGroup = group.id;
        checkbox.setAttribute("aria-label", "Count " + source.name + " as a separate source");
        checkbox.addEventListener("change", () => {
          if (!report?.real) return;
          if (checkbox.checked) report.includedOverlapGroups.add(group.id);
          else report.includedOverlapGroups.delete(group.id);
          if (report.focusTeam) chooseReportTeam(report.focusTeam);
        });
        label.append(checkbox, document.createTextNode("Count as separate source"));
        line.append(label);
      }
      list.append(line);
    });
    if (nextName) list.append(el("li", "", "Parsing " + nextName + "…"));
    return batch;
  }

  async function parseRecording(file, request, index, scope) {
    const response = await fetch("/api/scout", {
      method: "POST", redirect: "error", credentials: "omit", signal: request.signal,
      headers: {"Content-Type": "application/octet-stream", "X-Bobby-Demo-Name": encodeURIComponent(file.name),
        ...(scope === "regulation" ? {"X-Bobby-Scout-Mode": scope} : {})},
      body: file,
    });
    let payload;
    try { payload = await response.json(); } catch {
      throw new Error("The local parser returned an unreadable response.");
    }
    if (!response.ok) {
      throw new Error(typeof payload?.error === "string" ? payload.error : "Local parsing failed.");
    }
    return verifiedReport(payload, file, index, scope);
  }

  // Save a real exact-tick pin only, bound to the opaque handle of this recording.
  // Coalesce quick scrub events and serialize writes so an older response cannot win.
  const writers = new Map();
  function flushState(id, writer) {
    if (writer.busy || !writer.next) return;
    const data = writer.next; writer.next=null; writer.busy=true; writer.inFlight=JSON.stringify(data);
    writer.pending = window.BobbyLibrary.rememberedRequest("state",{data,keepalive:true}).then(()=>{
      writer.sent=JSON.stringify(data);
    }).catch(()=>{
      const sha = currentRound?.librarySha;
      if (sha && openedFiles.get(sha)===id) showError("CS2.AI could not save your replay position. The saved analysis is unchanged.");
    }).finally(()=>{
      writer.busy=false; writer.inFlight=null;
      if (writer.next) {flushState(id,writer); return writer.pending;}
    });
  }
  function saveCurrentReplay(round,moment) {
    if (!localLibrary || restoringState || !report?.real || !moment || !Number.isSafeInteger(moment.tick)) return;
    const id = openedFiles.get(round.librarySha);
    if (!id) return;
    const selection = {map:report.focusMap || "",team:report.focusTeam || "",view:report.mode, momentId:moment.id,
      side:report.mode==="regulation" ? $("regulation-side").value : (pistolSide() || ""),
      firstKill:report.mode==="regulation" ? $("regulation-first-kill").value : "",
      economy:report.mode==="regulation" ? $("regulation-economy").value : ""};
    const data={id,mode:report.mode,roundNumber:round.round,tick:moment.tick,selection};
    const writer=writers.get(id) || {busy:false,sent:"",next:null};
    if (!writer.busy && !writer.next && JSON.stringify(data)===writer.sent) return;
    writers.set(id,writer);
    if (JSON.stringify(data) !== writer.inFlight || writer.next) writer.next=data;
    flushState(id,writer);
  }
  function navigationEnabled() {
    return localLibrary && rememberedAuthorized && location.protocol === "http:" && location.hostname === "127.0.0.1";
  }
  function navigationBlocked() {
    return Boolean(importRequest || rememberedControl || identifyBusy() || storeBusy || document.querySelector("dialog[open]"));
  }
  function syncNavigationControls() {
    const enabled=navigationEnabled();
    $("workbench-history").hidden=!enabled;
    for (const [id,direction] of [["workbench-back",-1],["workbench-forward",1]]) {
      $(id).disabled=!enabled || navigationMoving || navigationBlocked() || !navigationEntries.has(navigationIndex+direction);
    }
  }
  function snapshotWorkspace() {
    if (toolsActive) return {kind:"tools",tools:toolsController.snapshot?.() || null};
    if (report?.real) {
      const pin=currentRound?.moments?.find(m=>m.id===replayMomentId && Number.isSafeInteger(m.tick));
      return {kind:"replay",recording:{...report,includedOverlapGroups:new Set(report.includedOverlapGroups)},
        handles:new Map(openedFiles),review:reviewReplay,map:report.focusMap || "",team:report.focusTeam || "",
        side:report.mode==="regulation"?$("regulation-side").value:pistolSide(),
        economy:$("regulation-economy").value,firstKill:$("regulation-first-kill").value,
        roundId:currentRound?.id,tick:pin?.tick,momentId:pin?.id,focusSide,focusPlayerId,scroll:workspaceCanvas.scrollTop};
    }
    return {kind:"home",search:folderSearch.value,analysis:$("folder-analysis-filter").value,
      rootId:rememberedData?.rootId,limit:folderVisibleLimit,checked:new Set(folderChecked),scroll:inventoryScrollSurface().scrollTop};
  }
  function previousWorkspace() {
    if (!navigationEnabled() || navigationMoving) return null;
    const entry=snapshotWorkspace();
    if (!navigationSession) {
      navigationSession=crypto.randomUUID();
      try {
        history.replaceState({workbench:navigationSession,index:0},"");
        history.scrollRestoration="manual";
      } catch {navigationSession=null;return null;}
      navigationEntries.set(0,entry);
    }
    return entry;
  }
  function addWorkspace(previous) {
    if (!previous || !navigationSession || !navigationEnabled() || navigationMoving) return;
    const next=snapshotWorkspace(), index=navigationIndex+1;
    try {history.pushState({workbench:navigationSession,index},"");}
    catch {return;}
    navigationEntries.set(navigationIndex,previous);
    for (const key of navigationEntries.keys()) if (key>=index || key<=index-navigationLimit) navigationEntries.delete(key);
    navigationIndex=index;navigationEntries.set(index,next);
    syncNavigationControls();
  }
  function clearNavigationAfterCleanup() {
    navigationEntries.clear();
    if (navigationSession) navigationEntries.set(navigationIndex,snapshotWorkspace());
    syncNavigationControls();
  }
  function finishTraversal() {
    clearTimeout(navigationTimer);navigationTimer=null;
    navigationMoving=false;
    syncNavigationControls();
  }
  function traverseWorkspace(delta) {
    if (!navigationEnabled() || navigationMoving || navigationBlocked() || !navigationEntries.has(navigationIndex+delta)) return;
    navigationMoving=true;
    syncNavigationControls();
    navigationTimer=setTimeout(finishTraversal,700);
    history.go(delta); // popstate is the single authority for restoring a view.
  }
  function showHome(snapshot=null) {
    toolsActive=false;reviewReplay=false;nativeHome=true;
    toolsController.leave();
    if (currentRound) saveCurrentReplay(currentRound,currentRound.moments?.find(m=>m.id===replayMomentId));
    if (rememberedAuthorized && rememberedData?.status === "ready" && !rememberedNeedsRefresh) {
      openRememberedInventory(!snapshot);
      if (snapshot && rememberedData.rootId===snapshot.rootId) {
        folderSearch.value=snapshot.search;
        $("folder-analysis-filter").value=snapshot.analysis;
        folderVisibleLimit=snapshot.limit;
        folderChecked=new Set(folderEntries.filter(e=>snapshot.checked?.has(e.id) && !blocksBulkSelection(e.file)).map(e=>e.id));
        renderFolderEntries();refreshFolderChecks();
      }
    } else if (report) {
      closeReport();syncRememberedPanel();updateInventoryNote();
    }
    updateWorkbench();
    if (snapshot && rememberedData?.rootId===snapshot.rootId) inventoryScrollSurface().scrollTop=snapshot.scroll;
    else if (!snapshot) workspaceCanvas.scrollTop=0;
    const reachable=id=>!$(id).disabled&&!$(id).closest("[hidden]");
    const target = !folderSearch.closest("[hidden]") ? folderSearch
      : reachable("remembered-root") ? $("remembered-root")
      : reachable("remembered-pick") ? $("remembered-pick") : $("home-button");
    target.focus({preventScroll:true});
  }
  function goHome() {
    if (!localLibrary || navigationBlocked() || navigationMoving) return;
    const previous=previousWorkspace();
    if (previous?.kind==="home") {showHome(previous);return;}
    showHome();addWorkspace(previous);
  }
  function showToolsView(returning,snapshot,page="hub") {
    if (toolsActive) toolsController.leave();
    else {
      if (currentRound) saveCurrentReplay(currentRound,currentRound.moments?.find(m=>m.id===replayMomentId));
      closeReport();
    }
    toolsActive=true;
    updateWorkbench();
    toolsController.enter({returning,snapshot,page});
    syncToolsTrail();
  }
  function openToolPage(page) {
    if (!navigationEnabled() || navigationBlocked() || navigationMoving || !toolsActive ||
        !["hub","review","studio","inspector","diagnostics"].includes(page) || page===toolsController.currentPage()) return;
    const previous=previousWorkspace();
    showToolsView(false,null,page);
    addWorkspace(previous);
  }
  function showTools(returning=false) {
    if (!navigationEnabled() || navigationBlocked() || navigationMoving) return;
    if (toolsActive) {
      if (toolsController.currentPage()==="hub") $("tools-heading").focus({preventScroll:true});
      else openToolPage("hub");
      return;
    }
    if (returning && reviewReplay && navigationEntries.get(navigationIndex-1)?.kind==="tools") {
      traverseWorkspace(-1);return;
    }
    const previous=previousWorkspace();
    showToolsView(returning,null,returning?"review":"hub");
    addWorkspace(previous);
  }
  function showHistoryReplay(entry) {
    toolsController.leave();
    toolsActive=false;
    closeReport();
    const data={...entry.recording,includedOverlapGroups:new Set(entry.recording.includedOverlapGroups)};
    restoringState=true;
    try {
      openedFiles=new Map(entry.handles);
      presentScout(data);
      if (report.focusMap!==entry.map) {
        $("batch-map").value=entry.map;chooseReportMap(entry.map);
      }
      $("batch-team").value=entry.team;
      if (report.mode==="regulation") {
        chooseReportTeam(entry.team);
        $("regulation-side").value=entry.side;
        $("regulation-economy").value=entry.economy;
        $("regulation-first-kill").value=entry.firstKill;
        recomputeRegulation();
      } else {
        report.pistolSide=entry.side;
        chooseReportTeam(entry.team);
      }
      if (entry.roundId!==undefined) {
        const round=report.rounds.find(item=>item.id===entry.roundId);
        const pins=round?.moments?.filter(pin=>pin.id===entry.momentId && Number.isSafeInteger(pin.tick) && pin.tick===entry.tick);
        if (pins?.length!==1) {
          showHome();
          showError("The saved history tick is not available. No substitute replay was opened.");
          return;
        }
        if (report.mode==="regulation") $("regulation-round").value=round.id;
        selectRound(round);
        if ([...$("route-team").options].some(opt=>opt.value===entry.focusSide)) {
          $("route-team").value=entry.focusSide;
          focusSide=entry.focusSide;setPlayers(round);
          if ([...$("route-player").options].some(opt=>opt.value===entry.focusPlayerId)) {
            $("route-player").value=entry.focusPlayerId;focusPlayerId=entry.focusPlayerId;
          }
        }
        renderViewer(round,pins[0].id);
      }
      reviewReplay=entry.review;
      updateWorkbench();
      workspaceCanvas.scrollTop=entry.scroll || 0;
      if (currentRound) queueMicrotask(()=>{
        if (report===data && currentRound) $("replay-heading").focus({preventScroll:true});
      });
    } finally {restoringState=false;}
  }
  window.addEventListener("popstate",event=>{
    const state=event.state, index=state?.index;
    if (!event.isTrusted || !navigationEnabled() || state?.workbench!==navigationSession ||
        !Number.isSafeInteger(index) || index<0) return;
    if (index===navigationIndex) {finishTraversal();return;}
    if (navigationBlocked() || !navigationEntries.has(index)) {
      history.go(navigationIndex-index);return;
    }
    navigationMoving=true;
    navigationEntries.set(navigationIndex,snapshotWorkspace());
    navigationIndex=index;
    const entry=navigationEntries.get(index);
    try {
      if (entry.kind==="tools") showToolsView(true,entry.tools);
      else if (entry.kind==="replay") showHistoryReplay(entry);
      else showHome(entry);
    } finally {finishTraversal();}
  });
  $("workbench-back").addEventListener("click",()=>traverseWorkspace(-1));
  $("workbench-forward").addEventListener("click",()=>traverseWorkspace(1));
  // WebView can emit the DOM button or perform a default history traversal.
  // On Chromium, cancelling down/up may suppress auxclick. Treat release as
  // canonical and accept auxclick alone without treating the pair as two presses.
  let mouseReleaseButton=null,mouseReleaseAt=-Infinity;
  for (const type of ["mousedown","mouseup","auxclick"]) document.addEventListener(type,event=>{
    if (!navigationEnabled() || ![3,4].includes(event.button)) return;
    event.preventDefault();event.stopPropagation();
    const step=event.button===3?-1:1,now=performance.now();
    if (type==="mouseup") {
      mouseReleaseAt=now;mouseReleaseButton=event.button;
      traverseWorkspace(step);
    } else if (type==="auxclick" && (mouseReleaseButton!==event.button || now-mouseReleaseAt>350)) {
      traverseWorkspace(step);
    }
  },true);

  function openReviewReplay(result,item) {
    const payload=result?.report;
    const mode=payload?.mode || "pistols";
    if (!toolsActive || toolsController.currentPage()!=="review" || !["pistols","regulation"].includes(mode) || payload?.demoSha256 !== item.demo_sha256 ||
        result.round_number !== item.round_number || result.target_tick !== item.target_tick ||
        (item.moment_id && result.moment_id !== item.moment_id) || typeof result.moment_id!=="string") {
      throw new Error("That saved replay no longer matches the review finding.");
    }
    const file={name:displayLeaf(item.filename)||"Saved recording"};
    const saved=verifiedReport(payload,file,1,mode);
    const targetRound=saved.rounds.find(r=>r.round===item.round_number);
    const exact=r=>r?.moments?.filter(m=>m.id===result.moment_id&&Number.isSafeInteger(m.tick)&&m.tick===item.target_tick);
    if (exact(targetRound)?.length!==1 || targetRound.moments.filter(m=>m.id===result.moment_id).length!==1)
      throw new Error("This exact tick is not in the saved recording. No substitute was opened.");
    const batch=window.BobbyLibrary.assemble([{name:file.name,report:saved}]);
    const previous=previousWorkspace();
    restoringState=true;
    try {
      openedFiles.clear(); // Audit replay is read-only and has no live file handle.
      presentScout({...saved,multi:false,batch,includedOverlapGroups:new Set(),
        defaultRounds:saved.rounds,rounds:saved.rounds});
      const side=["CT","T"].includes(result.side)?result.side:null;
      const team=typeof result.team==="string" && reportTeamNames().includes(result.team)?result.team:"";
      if (team) $("batch-team").value=team;
      if (mode==="regulation" && side) $("regulation-side").value=side;
      else if (side) report.pistolSide=side;
      if (side || team) chooseReportTeam(team);
      let displayed=report.rounds.find(r=>r.id===targetRound.id);
      if (exact(displayed)?.length!==1) {
        // A missing/ambiguous team option must not obstruct the verified source round.
        $("batch-team").value="";
        if (mode==="regulation") $("regulation-side").value="";
        else report.pistolSide="";
        chooseReportTeam("");
        displayed=report.rounds.find(r=>r.id===targetRound.id);
      }
      if (exact(displayed)?.length!==1) {
        closeReport();
        throw new Error("The requested round is not available in the saved replay view.");
      }
      if (mode==="regulation") $("regulation-round").value=displayed.id;
      selectRound(displayed);
      renderViewer(displayed,result.moment_id);
      toolsActive=false;reviewReplay=true;
      updateWorkbench();
      addWorkspace(previous);
      queueMicrotask(()=>{
        if (reviewReplay && !toolsActive) $("replay-heading").focus({preventScroll:true});
      });
    } finally {restoringState=false;}
  }
  function restoreReplay(state) {
    const x=state?.selection || {};
    if ((state.mode || x.view) && (state.mode || x.view)!==report.mode) return; // Explicitly opening a different read scope.
    const pick=(id,value)=>{const sel=$(id); if ([...sel.options].some(opt=>opt.value===value)) sel.value=value;};
    if (x.map && x.map!==report.focusMap) {
      pick("batch-map",x.map); chooseReportMap($("batch-map").value);
    }
    if (x.team && reportTeamNames().includes(x.team)) {pick("batch-team",x.team); chooseReportTeam(x.team);}
    if (report.mode==="regulation") {
      pick("regulation-side",x.side || "");pick("regulation-economy",x.economy || "");
      pick("regulation-first-kill",x.firstKill || "");recomputeRegulation();
    } else if (["CT","T"].includes(x.side)) {
      report.pistolSide=x.side; pick("pistol-side",x.side); chooseReportTeam(report.focusTeam || "");
    }
    const round=report.rounds.find(r=>r.round===state.roundNumber);
    const pins=round?.moments?.filter(m=>Number.isSafeInteger(m.tick) && m.tick===state.tick && (!x.momentId || x.momentId===m.id)) || [];
    if (pins.length!==1) {showError("Your saved replay moment is not available in this view. No substitute tick was restored.");return;}
    if (report.mode==="regulation") pick("regulation-round",round.id);
    selectRound(round);renderViewer(round,pins[0].id);
  }

  async function parseRememberedRecording(file, request, index, scope, refreshTelemetry=false) {
    if (localLibrary) {
      const chosen = scope;
      const needsUpdate=file.status==="needs_rescout";
      // Navigating home never parses. Let any final save finish before reopening a cache entry.
      await writers.get(file.id)?.pending;
      if (refreshTelemetry || !hasCachedMode(file,chosen)) {
        if (!refreshTelemetry) { file.status = "analyzing"; renderFolderEntries(); }
        const task = await window.BobbyLibrary.rememberedRequest("start",{signal:request.signal,data:{
          id:file.id,mode:chosen,...(refreshTelemetry?{refreshTelemetry:true}:{})}});
        if (!task?.jobId) throw new Error("CS2.AI did not start an analysis job.");
        for (;;) {
          const result = await window.BobbyLibrary.rememberedRequest("job",{signal:request.signal,data:{jobId:task.jobId}});
          if (result.status === "complete") break;
          if (result.status !== "analyzing") throw new Error(result.error || "The recording could not be analyzed.");
          await new Promise(resolve => setTimeout(resolve,350));
        }
      }
      const payload = await window.BobbyLibrary.rememberedRequest("open",{signal:request.signal,data:{id:file.id,mode:chosen}});
      const checked = verifiedReport(payload,file,index,chosen);
      checked.savedReplay = payload.replayState || null;
      file.status=chosen===scoutMode.value || file.availableModes.includes(scoutMode.value) ? "analyzed" :
        needsUpdate ? "needs_rescout" : "not_analyzed";
      file.error=file.status==="needs_rescout"?"Updated evidence format required":"";
      file.lastViewedMode=chosen;
      if (!file.availableModes.includes(chosen)) file.availableModes.push(chosen);
      return checked;
    }
    const payload = await window.BobbyLibrary.rememberedRequest("scout", {signal: request.signal, id: file.id, mode: scope});
    return verifiedReport(payload, file, index, scope);
  }

  $("refresh-player-stats").addEventListener("click",()=>{
    const entry=telemetryRefreshTarget();
    if (!entry || importRequest || rememberedControl || navigationMoving || identifyBusy()) return;
    const mode=report.mode;
    saveCurrentReplay(currentRound,currentRound.moments?.find(moment=>moment.id===replayMomentId));
    folderChecked=new Set([entry.id]);
    refreshFolderChecks();
    scout(mode,true);
  });
  async function scout(explicitCachedMode = null,refreshTelemetry=false) {
    if (mode === "sample") {
      if (window.BOBBY_SAMPLE?.rounds?.length) presentScout(window.BOBBY_SAMPLE);
      return;
    }
    if (!usingRecordings() || !liveApi || !inventoryReady || importRequest || rememberedControl || identifyBusy() || navigationMoving || batchIssue()) return;
    const native = mode === "remembered";
    if (native && (!rememberedAuthorized || rememberedNeedsRefresh)) return;
    const files = [...selectedFiles];
    if (refreshTelemetry && (!native || files.length!==1 || files[0].id!==telemetryRefreshTarget()?.id)) return;
    const previous=previousWorkspace();
    let scope = !$("scout-mode-control").hidden && scoutMode.value === "regulation" ? "regulation" : "pistols";
    if (localLibrary && native) {
      scope=(["regulation","pistols"].includes(explicitCachedMode) && files.length===1 && hasCachedMode(files[0],explicitCachedMode))
        ? explicitCachedMode : librarySelectionMode(files);
      if ($("scout-mode-control").hidden) scope="pistols";
    }
    const generation = inputGeneration;
    const request = new AbortController();
    importRequest = request;
    syncRememberedPanel();
    showError();
    closeReport();
    scoutButton.disabled = true;
    scoutButton.setAttribute("aria-busy", "true");
    if (localLibrary && native) renderFolderEntries();
    scoutMode.disabled = true;
    const allCached = !refreshTelemetry && localLibrary && native && files.every(f=>hasCachedMode(f,scope));
    $("library-note").textContent = allCached ? "Opening saved analyses from the local database." : "Loading recordings locally, one at a time. New analyses can take a moment.";
    say(allCached ? "Opening saved analyses." : "Local recording review started.");
    try {
      const jobs = [];
      const verifiedUploads = new Map();
      const localHandles = new Map();
      for (const [index, file] of files.entries()) {
        if (generation !== inputGeneration || request.signal.aborted) return;
        if (native && !rememberedAuthorized) {
          jobs.push({name: file.name, error: "Reopen CS2.AI from the launcher to parse this recording."});
          continue;
        }
        const issue = fileIssue(file);
        if (issue) {
          jobs.push({name: file.name, error: issue});
          continue;
        }
        showBatchProgress(jobs, files.length, file.name);
        const rawDigest = native ? null : window.BobbyLibrary.cachedSha256(file);
        try {
          const known = rawDigest && verifiedUploads.get(rawDigest);
          const recording = known || await (native ? parseRememberedRecording(file, request, index + 1, scope,refreshTelemetry)
            : parseRecording(file, request, index + 1, scope));
          if (generation !== inputGeneration || request.signal.aborted) return;
          if (rawDigest && recording.demoSha256) verifiedUploads.set(rawDigest, recording);
          if (localLibrary && native && recording?.recording?.sha256)
            localHandles.set(recording.recording.sha256, file.id);
          jobs.push({name: file.name, report: recording});
        } catch (error) {
          if (generation !== inputGeneration || request.signal.aborted) return;
          if (native && error?.status === 409) {
            rememberedNeedsRefresh = true;
            folderChecked.delete(file.id);
            refreshFolderChecks();
          }
          if (native && (error?.status === 403 || error?.status === 404)) {
            rememberedAuthorized = false;
            rememberedError(localLibrary ? "This session expired. Reopen CS2.AI from its Windows launcher." : "This launcher session expired. Reopen CS2.AI or use the manual file picker.");
          }
          if (localLibrary && native && (!refreshTelemetry || error?.status===409)) {
            fStatus(file, error?.status===409 ? "changed" : "failed",error?.message || "Could not open this demo.");
          }
          jobs.push({name: file.name, error: error?.message || "Could not reach the local demo parser."});
        }
      }
      const batch = showBatchProgress(jobs, files.length);
      if (!batch.captures.length) {
        throw new Error(files.length === 1 ? (jobs[0]?.error || "No recording could be parsed.")
          : "No recording could be parsed. See the file-by-file results.");
      }
      const first = batch.captures[0].report;
      const multi = files.length > 1;
      restoringState = true;
      try {
        openedFiles=localHandles;
        presentScout({...first, multi, batch, includedOverlapGroups: new Set(),
          defaultRounds: first.rounds, rounds: multi ? [] : first.rounds});
        if (localLibrary && native && !multi && first.savedReplay) restoreReplay(first.savedReplay);
      } finally { restoringState=false; }
      if (localLibrary && native) renderFolderEntries();
      addWorkspace(previous);
    } catch (error) {
      if (generation !== inputGeneration || request.signal.aborted) return;
      const message=error?.message||"Could not reach the local demo parser.";
      if (refreshTelemetry && previous?.kind==="replay" && rememberedAuthorized && !rememberedNeedsRefresh) {
        showHistoryReplay(previous);
        say("Player stats not refreshed. The saved replay is unchanged. "+message);
      } else {
        closeReport();
        say("Could not study this recording.");
      }
      showError(message);
    } finally {
      if (importRequest === request) {
        importRequest = null;
        scoutButton.removeAttribute("aria-busy");
        scoutMode.disabled = false;
        if (localLibrary && native) { renderFolderEntries();refreshFolderChecks(); }
        syncRememberedPanel();
        updateInventoryNote();
      }
    }
  }

  scoutMode.addEventListener("change", () => {
    // Scope changes cancel a parse, not a foreground file/folder inventory.
    // Otherwise a local hash completing after a mode change is discarded.
    cancelImport();
    closeReport();
    showError();
    $("batch-results").hidden = true;
    if (localLibrary && rememberedAuthorized) {
      scopeExplicit=true;
      requestRemembered("inventory");
    }
    updateInventoryNote();
  });
  $("round-evidence").addEventListener("toggle", event => {
    const panel = event.currentTarget;
    if (panel.open) return;
    for (const finding of panel.querySelectorAll("details[open]")) finding.open = false;
  });
  replayBack?.addEventListener("click", backToEvidence);
  replayStacked.addEventListener("change", event => {
    if (!event.matches && evidenceAnchor) {
      const focused = document.activeElement === replayBack;
      clearEvidenceAnchor();
      if (focused) $("replay-heading").focus({preventScroll: true});
    }
  });
  $("scout-brief-cohort").addEventListener("change", event => {
    if (!batchOne || batchOne.report !== report || batchOne.generation !== inputGeneration) return;
    const ordinal=Number(event.target.value);
    if (!batchOne.summary.cohorts.some(c=>c.ordinal===ordinal && window.BobbyScoutBrief.hasData(c))) return;
    batchOne.ordinal=ordinal;
    drawBatchOne();
    refreshPrepBrief();
  });
  $("copy-prep-brief").addEventListener("click", copyPrepBrief);
  $("findings-method").addEventListener("keydown", event => {
    const details = event.currentTarget;
    if (event.key !== "Escape" || !details.open) return;
    event.stopPropagation();
    details.open = false;
    details.querySelector("summary").focus();
  });
  $("copy-loadout-prep-brief")?.addEventListener("click", copyLoadoutPrepBrief);
  $("opening-conversion").addEventListener("toggle", () => {
    const details = $("opening-conversion");
    if (!details.open && $("opening-conversion-content").contains(evidenceAnchor?.origin)) clearEvidenceAnchor();
    suppressDuplicateOpeningLink();
  });
  $("batch-map").addEventListener("change", event => chooseReportMap(event.target.value));
  $("batch-team").addEventListener("change", event => chooseReportTeam(event.target.value));
  $("pistol-side").addEventListener("change", event => {
    if (!report?.real || report.mode === "regulation") return;
    const side = event.target.value;
    if (!["CT","T"].includes(side) && (report.focusTeam || report.multi || side !== "")) return;
    report.pistolSide = side;
    chooseReportTeam(report.focusTeam || "");
  });
  for (const id of ["regulation-side", "regulation-economy", "regulation-first-kill"]) {
    $(id).addEventListener("change", () => { if (report?.mode === "regulation") recomputeRegulation(); });
  }
  $("regulation-round").addEventListener("change", event => {
    const round = report?.mode === "regulation" && report.rounds.find(item => item.id === event.target.value);
    if (round) selectRound(round);
  });
  $("report-recording").addEventListener("change", event => {
    if (!report?.real || !report.multi || event.currentTarget.closest("[hidden]")) return;
    const source=Number(event.currentTarget.value);
    const rounds=report.rounds.filter(round=>round.sourceOrdinal===source);
    const next=rounds.find(round=>round.round===currentRound?.round) || rounds[0];
    if (next) selectRound(next);
  });
  $("route-team").addEventListener("change", (event) => {
    if (!currentRound || !report?.real) return;
    clearEvidenceAnchor();
    focusSide = event.target.value || null;
    $("round-evidence").open = false;
    $("utility-panel").open = false;
    for (const details of $("contact-evidence").querySelectorAll("details")) details.open = false;
    setPlayers(currentRound);
    setFinding();
    setRoundStory(currentRound);
    suppressDuplicateOpeningLink();
    refreshPrepBrief();
    updateEconomyNote(currentRound);
    setUtility(currentRound);
    setRouteSegments(currentRound);
    renderViewer(currentRound, replayMomentId);
  });
  $("route-player").addEventListener("change", (event) => {
    if (!currentRound || !report?.real) return;
    clearEvidenceAnchor();
    focusPlayerId = event.target.value || null;
    setTenSecondSetup(currentRound, focusSide || currentRound.side);
    setOpeningHit();
    setFlashWindow();
    setRouteSegments(currentRound);
    renderViewer(currentRound, replayMomentId);
  });
  const toolsController=window.BobbyTools.create({
    request:(action,data,options)=>window.BobbyLibrary.rememberedRequest(action,{data,...options}),
    openReplay:openReviewReplay,
    openDatabase:()=>$("settings-open").click(),
    openPage:openToolPage,
  });
  $("workspace-crumb-home").addEventListener("click",goHome);
  $("tools-crumb").addEventListener("click",()=>openToolPage("hub"));
  $("tools-open").addEventListener("click",()=>showTools());
  $("replay-back-tools").addEventListener("click",()=>showTools(true));
  const settingsDialog=$("settings-dialog"),storeNotice=$("storage-notice");
  const storeReq=(action,data)=>window.BobbyLibrary.rememberedRequest(action,{data});
  let pruneProposal=null, storeBusy=false;
  function clearProposal({restoreFocus=false}={}) {
    const trigger=pruneProposal?.trigger;
    pruneProposal=null;
    $("prune-confirm").hidden=true;
    $("prune-export-verdicts").hidden=true;
    if (restoreFocus && trigger?.isConnected && settingsDialog.open) trigger.focus();
  }
  function storageMB(bytes) {
    if (bytes > 0 && bytes < 100000) return "<0.1 MB";
    return (bytes / 1000000).toFixed(1)+" MB";
  }
  function applyStorageSummary(s) {
    if (!s || ![s.dbBytes,s.analyzedCount,s.missingCount].every(n=>Number.isSafeInteger(n)&&n>=0))
      throw new Error("CS2.AI returned an incomplete storage summary.");
    $("storage-summary").textContent=storageMB(s.dbBytes)+" on disk · "+s.analyzedCount+" saved · "+s.missingCount+" confirmed missing";
  }
  async function storageTask(action) {
    if (storeBusy) return;
    storeBusy=true;$("settings-db-panel").setAttribute("aria-busy","true");syncNavigationControls();
    const controls=[...$("settings-db-panel").querySelectorAll("button, select")];
    controls.forEach(el=>el.disabled=true);
    try { await action(); } catch(e) {storeNotice.textContent=e.message || "Database action failed.";}
    finally {controls.forEach(el=>el.disabled=false);storeBusy=false;$("settings-db-panel").removeAttribute("aria-busy");syncNavigationControls();}
  }
  async function requestPrune(data,label,trigger) {
    if (storeBusy) return;
    clearProposal();
    const reset=data.kind === "reset";
    await storageTask(async()=>{
      const res=await storeReq("cleanup-preview",data);
      if (!settingsDialog.open) return;
      if (!Number.isSafeInteger(res.count)||res.count<0 || (reset || res.count>0) && !res.token)
        throw new Error("Cleanup preview was incomplete. Nothing was removed.");
      const orphanVerdicts=data.kind==="missing" && Number.isSafeInteger(res.review_labels_count) && res.review_labels_count>0 ? res.review_labels_count : 0;
      if (!reset && !res.count && !orphanVerdicts) {storeNotice.textContent="No matching saved analyses. Nothing to remove.";return;}
      if (!res.token) throw new Error("Cleanup preview was incomplete. Nothing was removed.");
      pruneProposal={token:res.token,reset,trigger};
      $("prune-prompt").textContent=reset ? "Reset the local database?" :
        orphanVerdicts && !res.count ? "Remove confirmed missing demo records?" :
          "Remove "+res.count+" saved "+(res.count===1?"analysis":"analyses")+"? Selection: "+label+".";
      const notes=Number.isSafeInteger(res.review_notes_count) && res.review_notes_count>0 ? " ("+res.review_notes_count+" with notes)" : "";
      $("prune-impact").textContent=reset ?
        "This clears all saved analyses, findings, and replay positions. Your review verdicts, notes, remembered folder, and original demo files are kept." :
        orphanVerdicts ? "This also removes "+orphanVerdicts+" saved review "+(orphanVerdicts===1?"verdict":"verdicts")+notes+" for the confirmed missing demo records. Export them first if you want to keep them. Your remembered folder and original demo files are kept." :
          "Only saved analysis is removed. Your review verdicts, notes, demo files, and remembered folder are kept.";
      $("prune-export-verdicts").hidden=!orphanVerdicts;
      $("prune-apply").textContent=reset?"Reset Database":"Remove saved analyses";
      $("prune-confirm").hidden=false;storeNotice.textContent="";
    });
    if (pruneProposal && settingsDialog.open) $("prune-cancel").focus();
    else if (settingsDialog.open) trigger.focus();
  }
  $("home-button").addEventListener("click",goHome);
  let settingsTab="db";
  const settingsTabs=[$("settings-db-tab"),$("settings-folders-tab"),$("settings-training-tab")];
  const trainingReq=(action,data,options)=>window.BobbyLibrary.rememberedRequest(action,{data,...options});
  const trainingPanel=$("settings-training-panel"), trainingStatus=$("settings-training-status");
  const trainingBody=$("settings-training-sets"), trainingSet=$("settings-training-export-set");
  const trainingInspect=$("settings-training-inspect");
  let trainingLoading=0,trainingBusy=false;
  function trainingControls(busy) {
    for(const input of trainingPanel.querySelectorAll("button,select,input"))input.disabled=busy;
    trainingPanel.toggleAttribute("aria-busy",busy);
  }
  async function refreshTrainingSets() {
    if(!settingsDialog.open || trainingPanel.hidden)return;
    const seq=++trainingLoading;
    const chosen=trainingSet.value;
    try {
      const result=await trainingReq("dataset-sets");
      if(seq!==trainingLoading || !settingsDialog.open || trainingPanel.hidden)return;
      if(!Array.isArray(result?.sets))throw new Error("The local dataset list is incomplete.");
      trainingSet.replaceChildren(new Option("All compatible sets",""));
      const rows=[];
      for(const set of result.sets) {
        if(typeof set?.set_id!=="string" || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(set.set_id))continue;
        trainingSet.append(new Option(set.name||set.set_id,set.set_id));
        const row=el("tr"), name=el("th","",set.name||set.set_id), actions=el("td");
        name.scope="row";name.title=set.set_id;
        const exp=el("button","quiet","Export JSON"), del=el("button","quiet","Delete Set"), inspect=el("button","quiet","Inspect Set");
        exp.type=del.type=inspect.type="button";
        exp.setAttribute("aria-label","Export JSON for "+set.set_id);
        del.setAttribute("aria-label","Delete set "+set.set_id);
        inspect.setAttribute("aria-label","Inspect set "+set.set_id);
        inspect.onclick=()=>trainingTask(async()=>{
          const result=await trainingReq("dataset-inspect-set",{set_id:set.set_id});
          if(result?.set_id!==set.set_id || !result.counts)throw new Error("The local set inspection was incomplete.");
          $("settings-training-inspect-title").textContent="Set counts: "+set.set_id;
          $("settings-training-inspect-data").textContent=JSON.stringify(result,null,2);
          trainingInspect.hidden=false;trainingInspect.open=true;
          return "Set inspected. Nothing was changed.";
        });
        exp.title="Download the full imported set, including quarantined rounds.";
        exp.onclick=()=>downloadTraining({set_id:set.set_id,profile:"archive"});
        del.onclick=()=>{
          if(!window.confirm("Delete imported set "+set.set_id+"? Studio’s original labels and saved demos are not deleted."))return;
          trainingTask(async()=>{
            const result=await trainingReq("dataset-delete",{set_id:set.set_id});
            if(result?.deleted!==true)throw new Error("Set deletion was not confirmed.");
            document.dispatchEvent(new Event("cs2ai-datasets-changed"));
            return "Deleted imported set "+set.set_id+".";
          });
        };
        const dupes=el("td","",String(set.duplicate_quarantine_count??0));
        dupes.title="Pending duplicate conflicts. Clearing these markers does not delete labels.";
        const unlinked=el("td","",String(set.unresolved_identity_count??0));
        unlinked.title="Demo-1 / Player-1 labels are saved, but replay overlays and evaluations need a verified demo_sha256 or unambiguous filename_prefix.";
        const needsReview=el("td","",String(set.needs_review_count??0));
        needsReview.title="Rounds waiting on human sign-off or another production gate. Duplicate cleanup does not change this status.";
        actions.append(exp,inspect,del);row.append(name,el("td","",set.origin),
          el("td","",String(set.round_count??0)+" total · "+String(set.usable_rounds??set.round_count??0)+" linked"),el("td","",String(set.annotation_count??0)),
          dupes,unlinked,el("td","",String(set.alias_conflict_count??0)),needsReview,actions);
        rows.push(row);
      }
      if(!rows.length) {
        const empty=el("tr"), cell=el("td","","No imported training sets.");cell.colSpan=9;empty.append(cell);rows.push(empty);
      }
      trainingBody.replaceChildren(...rows);
      if([...trainingSet.options].some(option=>option.value===chosen))trainingSet.value=chosen;
    } catch(error) {
      if(seq===trainingLoading && settingsDialog.open && !trainingPanel.hidden)
        trainingStatus.textContent=error?.message||"Could not read imported training sets.";
    } finally {if(seq===trainingLoading)trainingControls(trainingBusy);}
  }
  async function trainingTask(task) {
    if(trainingBusy)return;
    trainingBusy=true;trainingControls(true);trainingStatus.textContent="Working with local training data…";
    try {trainingStatus.textContent=await task();}
    catch(error){trainingStatus.textContent=error?.message||"The training data action did not finish.";}
    finally {trainingBusy=false;trainingControls(false);}
  }
  function downloadTraining(args) {
    trainingTask(async()=>{
      const blob=await trainingReq("dataset-export",args);
      if(!(blob instanceof Blob) || !blob.size)throw new Error("The local export was empty.");
      const url=URL.createObjectURL(blob), anchor=el("a");
      anchor.href=url;anchor.download=(args.set_id?"CS2AI-"+args.set_id:"CS2AI-clean-training-pack")+".json";
      trainingPanel.append(anchor);anchor.click();anchor.remove();
      window.setTimeout(()=>URL.revokeObjectURL(url),60_000);
      return "JSON download prepared. Review imported text before sharing.";
    });
  }
  $("settings-training-import").onclick=()=>{
    if(!trainingBusy)window.BobbyStudio.openDatasetImporter(trainingReq,$("settings-training-import"));
  };
  $("settings-training-export").onclick=()=>downloadTraining({
    set_id:trainingSet.value,split:$("settings-training-export-split").value,source_origin:$("settings-training-source-origin").value.trim()
  });
  $("settings-training-clear").onclick=()=>{
    if(trainingBusy || !window.confirm("Dismiss duplicate conflict markers across imported training sets? No rounds or labels are deleted. Unlinked rounds and their markers are unaffected."))return;
    trainingTask(async()=>{
      const result=await trainingReq("dataset-clear-quarantine",{confirm:"CLEAR_QUARANTINE"});
      if(!Number.isSafeInteger(result?.markers_cleared))throw new Error("Quarantine marker clearance was not confirmed.");
      document.dispatchEvent(new Event("cs2ai-datasets-changed"));
      return "Dismissed "+result.markers_cleared+" duplicate markers. All rounds and labels were kept. Unlinked rounds were not changed.";
    });
  };
  $("settings-training-reset").onclick=()=>{
    if(trainingBusy || !window.confirm("Back up and reset imported training data? This removes all imported sets and splits from the active datasets database. The replay library and original Studio labels are kept."))return;
    trainingTask(async()=>{
      const result=await trainingReq("dataset-reset",{confirm:"RESET_TRAINING_DATA",backup:true});
      if(result?.reset===false)return "No training data to reset.";
      if(result?.reset!==true || typeof result.backup_path!=="string")throw new Error("Training data reset or backup was not confirmed.");
      document.dispatchEvent(new Event("cs2ai-datasets-changed"));
      return "Training data reset. Backup saved to:\n"+result.backup_path;
    });
  };
  document.addEventListener("cs2ai-datasets-changed",()=>{
    trainingInspect.hidden=true;trainingInspect.open=false;
    refreshTrainingSets();
  });
  function syncSettingsFolders() {
    const list=$("settings-folder-list"),status=$("settings-folder-status");
    if (!localLibrary || !rememberedAuthorized || !$("settings-dialog").open || $("settings-folders-panel").hidden) {
      list.replaceChildren();status.textContent="";return;
    }
    const roots=rememberedData?.roots || [], busy=Boolean(rememberedControl || importRequest || identifyBusy());
    $("settings-folder-add").disabled=busy || roots.length>=8;
    $("settings-folder-add").title=roots.length>=8 ? "Maximum of eight saved folders." : "";
    const focused=document.activeElement?.dataset?.folderId;
    const rows=roots.map(root=>{
      const row=el("li","settings-folder-row"),copy=el("div","settings-folder-copy");
      const badge=el("span","pill",root.status==="ready"?"Available":root.status==="stale"?"Unavailable":"Not checked");
      copy.append(el("strong","",root.name),badge,el("code","settings-folder-path",root.folderPath||"Path unavailable"));
      const remove=el("button","quiet","Remove");remove.type="button";remove.dataset.folderId=root.id;
      remove.setAttribute("aria-label","Remove "+root.name+" from the library");
      remove.disabled=busy;
      remove.onclick=async()=>{
        await requestRemembered("disconnect",{rootId:root.id});
        if ($("settings-dialog").open && !$("settings-folders-panel").hidden &&
            document.activeElement===document.body && !$("settings-folder-add").disabled) $("settings-folder-add").focus();
      };
      row.append(copy,remove);return row;
    });
    list.replaceChildren(...rows);
    if (focused && !busy) [...list.querySelectorAll("button")].find(button=>button.dataset.folderId===focused)?.focus();
    status.textContent=rememberedControl==="pick"?"Finish or cancel the Windows folder chooser." :
      rememberedControl==="disconnect"?"Removing the selected folder. Original demos and saved analyses are kept." :
      $("remembered-error").textContent || (rememberedNotice || (!roots.length ? "No folders saved." :
        roots.length+" of 8 folder slots used."));
  }
  function selectSettingsTab(name) {
    settingsTab=name;
    for(const tab of settingsTabs) {
      const chosen=tab.id==="settings-"+name+"-tab";
      tab.setAttribute("aria-selected",String(chosen));tab.tabIndex=chosen?0:-1;
      $(tab.getAttribute("aria-controls")).hidden=!chosen;
      if (chosen) tab.focus();
    }
    syncSettingsFolders();
    if(name==="training")refreshTrainingSets();
    if (name==="db" && !$("storage-summary").textContent && !storeBusy) {
      storeNotice.textContent="Reading local storage…";
      storageTask(async()=>{applyStorageSummary(await storeReq("storage"));storeNotice.textContent="";});
    }
  }
  function openSettings(name="db") {
    if (!localLibrary || !rememberedAuthorized || settingsDialog.open || storeBusy || importRequest || rememberedControl || identifyBusy()) return;
    clearProposal();$("storage-advanced").open=false;$("storage-summary").textContent="";storeNotice.textContent="";
    settingsDialog.showModal();selectSettingsTab(name);syncNavigationControls();
  }
  $("settings-open").onclick=()=>openSettings();
  $("db-training").onclick=()=>selectSettingsTab("training");
  $("remembered-manage").onclick=()=>openSettings("folders");
  $("settings-folder-add").onclick=async()=>{
    await requestRemembered("pick");
    if (settingsDialog.open && !$("settings-folders-panel").hidden && !$("settings-folder-add").disabled)
      $("settings-folder-add").focus();
  };
  const settingsTabNames=["db","folders","training"];
  for(const [index,tab] of settingsTabs.entries()) {
    tab.onclick=()=>selectSettingsTab(settingsTabNames[index]);
    tab.onkeydown=event=>{
      if (!["ArrowDown","ArrowUp","ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
      event.preventDefault();
      const direction=["ArrowLeft","ArrowUp"].includes(event.key)?-1:1;
      const next=event.key==="Home"?0:event.key==="End"?settingsTabs.length-1:
        (index+direction+settingsTabs.length)%settingsTabs.length;
      selectSettingsTab(settingsTabNames[next]);
    };
  }
  $("settings-close").onclick=()=>settingsDialog.close();
  settingsDialog.addEventListener("close",()=>{
    if (settingsDialog.open) return;
    clearProposal();syncSettingsFolders();syncNavigationControls();
    // The browser normally restores the opener itself. This queued event
    // must not pull focus back from Home or another control selected since.
    const focused = document.activeElement;
    if (focused === document.body || settingsDialog.contains(focused)) $("settings-open").focus();
  });
  $("db-reset").onclick=event=>requestPrune({kind:"reset"},"",event.currentTarget);
  $("prune-missing").onclick=event=>requestPrune({kind:"missing"},"confirmed missing demos",event.currentTarget);
  $("prune-old").onclick=event=>{const days=Number($("prune-age").value);requestPrune({kind:"old",days},"older than "+days+" days",event.currentTarget);};
  $("prune-age").onchange=()=>clearProposal();
  $("prune-export-verdicts").onclick=async()=>storageTask(async()=>{
    await toolsController.exportVerdicts();
    storeNotice.textContent="Review verdicts JSON ready. Nothing was removed.";
  });
  $("prune-cancel").onclick=()=>{clearProposal({restoreFocus:true});storeNotice.textContent="Nothing was removed.";};
  $("prune-apply").onclick=async()=>{
    if (!pruneProposal || storeBusy) return;
    const {token,reset,trigger}=pruneProposal;clearProposal();
    await storageTask(async()=>{
      const res=await storeReq("cleanup",{token});
      if (reset) {
        writers.clear();
        if (report) closeReport();
      }
      applyStorageSummary(await storeReq("storage"));
      clearNavigationAfterCleanup();
      if (mode==="remembered") await requestRemembered("inventory");
      if (toolsActive) toolsController.refresh();
      storeNotice.textContent=reset ? "Database reset. Your remembered folder and demo files were kept. Review verdicts and notes were kept." :
        "Removed "+res.removed+" saved "+(res.removed===1?"analysis":"analyses")+". No demo files changed." +
        (res.review_labels_count>0 ? " Removed "+res.review_labels_count+" saved review "+(res.review_labels_count===1?"verdict.":"verdicts.") : "");
    });
    if (settingsDialog.open) trigger.focus();
  };
  $("db-optimize").onclick=async event=>{
    if (storeBusy) return;
    const trigger=event.currentTarget;
    clearProposal();storeNotice.textContent="Optimizing local database…";
    await storageTask(async()=>{const s=await storeReq("optimize");applyStorageSummary(s);if (toolsActive) toolsController.diagnose();storeNotice.textContent="Optimization complete. The disk size above is current.";});
    if (settingsDialog.open) trigger.focus();
  };

  if (testFixtures) sampleButton.addEventListener("click", chooseSample);
  $("folder-analysis-filter").addEventListener("change",()=>{folderVisibleLimit=folderPageSize;renderFolderEntries();refreshFolderChecks()});
  $("library-edit").addEventListener("click", event => {
    setLibraryDisclosure(event.currentTarget.getAttribute("aria-expanded") !== "true");
  });
  fileInput.addEventListener("change", inventory);
  $("remembered-pick").addEventListener("click", () => requestRemembered("pick"));
  $("remembered-use").addEventListener("click", () => {
    if (!rememberedControl && !importRequest) openRememberedInventory();
  });
  $("identify-all-teams").addEventListener("click",identifyAllTeams);
  $("identify-batch-stop").addEventListener("click",()=>{
    if (!identifyBatch?.active || identifyBatch.stopRequested) return;
    identifyBatch.stopRequested=true;
    syncIdentifyBatchPanel();
  });
  $("remembered-refresh").addEventListener("click", () => requestRemembered("inventory"));
  $("remembered-subfolders").addEventListener("change", event=>{
    const checkbox=event.currentTarget;
    if (localLibrary && rememberedAuthorized && !rememberedControl && !importRequest)
      requestRemembered("inventory",{includeSubfolders:checkbox.checked});
    else syncRememberedPanel();
  });
  $("folder-location-view").onclick=()=>showInventoryPath(rememberedData?.folderPath,"Selected folder path");
  $("inventory-path-close").onclick=()=>$("inventory-path-dialog").close();
  $("inventory-path-dialog").addEventListener("close",()=>{
    if ($("inventory-path-dialog").open) return;
    $("inventory-path-value").value="";
    $("inventory-path-status").textContent="";
  });
  $("inventory-path-copy").onclick=async()=>{
    const field=$("inventory-path-value");
    if (!$("inventory-path-dialog").open || !field.value) return;
    try {
      await navigator.clipboard.writeText(field.value);
      if ($("inventory-path-dialog").open) $("inventory-path-status").textContent="Path copied.";
    } catch {
      if (!$("inventory-path-dialog").open) return;
      field.focus();field.select();
      $("inventory-path-status").textContent="Path selected. Press Ctrl+C to copy.";
    }
  };
  $("remembered-root").addEventListener("change",event=>{
    if (localLibrary && rememberedAuthorized && !rememberedControl && !importRequest)
      requestRemembered("inventory",{rootId:event.currentTarget.value});
    else syncRememberedPanel();
  });
  $("remembered-disconnect").addEventListener("click", () => {
    const rootId=localLibrary?rememberedData?.rootId:null;
    if (rootId!=="all") requestRemembered("disconnect",{rootId});
  });
  folderInput.addEventListener("change", chooseNativeFolder);
  $("folder-inventory").addEventListener("focusin", event => keepInventoryFocusVisible(event.target));
  $("folder-picker-button").addEventListener("click", chooseFolderHandle);
  $("folder-clear").addEventListener("click", () => changeFolderSelection(() => folderChecked.clear()));
  folderSearch.addEventListener("input", () => {
    inventoryScrollSurface().scrollTop = 0;
    folderVisibleLimit = folderPageSize;
    renderFolderEntries();
    refreshFolderChecks();
  });
  $("folder-more").addEventListener("click", () => {
    folderVisibleLimit += folderPageSize;
    renderFolderEntries();
    refreshFolderChecks();
  });
  if (testFixtures && !("webkitdirectory" in folderInput)) {
    $("folder-picker-label").hidden = true;
    $("folder-picker-button").hidden = typeof window.showDirectoryPicker !== "function";
  }
  scoutButton.addEventListener("click", scout);
  detectLocalParser();
})();
