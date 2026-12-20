/* Private, display-only radar diagnostics. No extra requests or paths. */
(function(root, make) {
  if (typeof module === "object" && module.exports) module.exports = make();
  else root.BobbyRadarDiagnostics = make();
})(globalThis, function() {
  "use strict";
  // Match the one exact server release. Older health IDs do not confirm a
  // desktop package, even if the parser remains compatible for local imports.
  const EDITION = "bobby-desktop-w1";
  const OPEN = "Extract the entire CS2.AI ZIP and open Start CS2.AI.exe from that new folder.";
  const MAPS = {
    de_dust2:{label:"Dust II", fallback:"14199"}, de_anubis:{label:"Anubis", fallback:"14191"},
    de_mirage:{label:"Mirage"}, de_ancient:{label:"Ancient"}, de_cache:{label:"Cache"},
  };

  function isDesktop(api) {
    return api?.ok === true && api.api === "bobby-scout" && api.desktopPackage?.edition === EDITION;
  }

  function session(api, location) {
    if (location?.protocol === "file:") return {
      code:"offline-html",
      text:"Offline sample only. To open real demos and minimaps, close this HTML preview. " + OPEN,
    };
    if (!api) return {code:"not-connected", text:"Local desktop package not connected. " + OPEN};
    if (!isDesktop(api)) return {
      code:"edition-unconfirmed",
      text:"Local parser connected, but this tab could not verify the desktop edition. " + OPEN,
    };
    return {
      code:"edition-confirmed",
      text:"Local desktop package: CS2.AI Desktop Preview (desktop-w1).",
    };
  }

  function buildString(value) {
    if (typeof value === "string" && /^[1-9][0-9]{0,8}$/.test(value)) return value;
    if (Number.isSafeInteger(value) && value > 0 && value <= 999999999) return String(value);
    return null;
  }

  function replay({api, round, canAlign, phase, positionPhase, artMode, surface, reviewedBuilds}) {
    if (round?.evidenceKind !== "recorded" || !Object.hasOwn(MAPS, round.mapKey)) return null;
    const map=MAPS[round.mapKey];
    // Display-only header fallback attached to the matching recording. Never lend
    // that build number to a projection or an analysis rule.
    const builds=[...new Set([round.source?.patchVersion,round.patchVersion,round.recordingPatchVersion]
      .map(buildString).filter(Boolean))];
    const conflict=builds.length>1, build=builds.length===1 ? builds[0] : null;
    const reviewed = Array.isArray(reviewedBuilds) ? [...new Set(reviewedBuilds.map(buildString).filter(Boolean))] :
      map.fallback ? [map.fallback] : [];
    const prefix=map.label+" · recording build "+(conflict ? "unverified (conflicting metadata: "+builds.join(" / ")+")" : build||"unknown")+".";
    const state = api?.desktopPackage?.radarAssets?.[round.mapKey];
    let artwork;
    if ((surface==="art" || (surface==null && phase==="shown" && artMode!=="none"))) artwork = ["art-shown",artMode === "reference-only"
      ? "Background: authored illustration shown for reference." : "Background: authored minimap shown."];
    else if (!isDesktop(api)) artwork = ["edition-unconfirmed",
      "Background: desktop edition not verified in this tab. " + OPEN];
    else if (state === "missing") artwork = ["art-missing",
      "Background: the installed map image is missing. " + OPEN];
    else if (state === "invalid") artwork = ["art-invalid",
      "Background: the installed map image failed its package check. " + OPEN];
    else if (phase === "failed") artwork = ["art-load-failed",
      "Background: the browser could not load the local map image. Reopen CS2.AI from Start CS2.AI.exe."];
    else if (phase === "loading") artwork = ["art-loading","Background: loading bundled map image…"];
    else if (phase === "ineligible") artwork = ["art-unavailable","Background: no authored image is showing."];
    else if (state === "ready") artwork = ["art-pending","Background: bundled map image available; not displayed yet."];
    else artwork = ["asset-unconfirmed","Background: this session did not verify the installed image."];

    if(surface==="grid") artwork[1]+=" Coordinate grid shown.";
    if(surface==="none") artwork[1]+=" No spatial view rendered.";
    const present=positionPhase==="present" && surface!=="none";
    const positionNote=phase==="pending" ? "Replay display pending." : present ?
      (surface==="grid" ? "Recorded positions shown on the coordinate grid." : "Recorded positions shown using the map overview.") :
      positionPhase==="markers" ? "Only recorded event markers shown; no player dots." :
      positionPhase==="outside" ? "No player positions inside the map overview at this tick." :
      "No usable player positions shown at this tick.";
    let dots;
    const overviewUnverified=artMode==="overview-unverified" || round.source?.projectionAlignment==="unverified" ||
      (Boolean(build) && reviewed.length>0 && !reviewed.includes(build));
    if(conflict) dots=["build-conflict","Dots: overview alignment unverified (conflicting build evidence). "+positionNote];
    else if(!build) dots=["build-unknown","Dots: overview alignment unverified (build unavailable). "+positionNote];
    else if(overviewUnverified) dots=["build-unverified","Dots: overview alignment unverified for this patch. "+positionNote];
    else if(!canAlign || artMode==="reference-only" || round.source?.mapName!==round.mapKey ||
            !reviewed.includes(build) || buildString(round.source?.patchVersion)!==build)
      dots=["alignment-unverified","Dots: alignment metadata is not verified for this replay. "+positionNote];
    else if(phase==="pending") dots=["positions-pending","Dots: "+positionNote];
    else if(present) dots=["positions-present","Dots: build has reviewed alignment. "+positionNote];
    else if(positionPhase==="outside") dots=["positions-outside","Dots: "+positionNote];
    else if(positionPhase==="markers") dots=["events-only","Dots: "+positionNote];
    else if(positionPhase==="unavailable" || surface==="none") dots=["positions-unavailable","Dots: "+positionNote];
    else dots=["alignment-checked","Dots: build has reviewed overview alignment; display not yet confirmed."];

    return {artCode:artwork[0], dotCode:dots[0], text:[prefix,artwork[1],dots[1]].join(" ")};
  }

  return Object.freeze({session,replay});
});
