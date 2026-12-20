/* Read-only 5-Minute Scout: one verified native round per compatible source group.
 * Discard all content identifiers and raw snapshots before presenting counts. */
(function(root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) module.exports = factory(require("./opening-conversion.js"));
  else root.BobbyScoutBrief = factory(root.BobbyOpeningConversion);
})(globalThis,function(sourceModel) {
  "use strict";
  const TIERS = ["pistol","full","mixed","strict_eco"];
  const TIER_LABELS = Object.freeze({pistol:"Pistol",full:"Full",mixed:"Mixed",strict_eco:"Eco"});
  const BUCKETS = ["fast","mid","late"];
  const LANE_LABELS = Object.freeze({
    MID:"Mid",A_LONG:"A Long",A_SHORT:"A Short",A_SITE:"A Site",B_SITE:"B Site",
    TUNS:"Tunnels",B_MID:"B via Mid",A_MAIN:"A Main",B_MAIN:"B Main",A_RAMP:"A Ramp",
    PALACE:"Palace",CONNECTOR:"Connector",APPS:"Apartments",UNDERPASS:"Underpass",
    B_APPS:"B Apartments",B_SHORT:"B Short",DONUT:"Donut",CAVE:"Cave",B_RAMP:"B Ramp",
  });
  const lexical = (a,b) => a < b ? -1 : a > b ? 1 : 0;
  function safeLabel(v,max=72) {
    if (typeof v !== "string" || v.trim() !== v || v.length > max || !v ||
        !/^[\p{L}\p{N}][\p{L}\p{N}\p{M} ._&'’():→–-]*$/u.test(v) ||
        /(?:[\p{L}\p{N}]{21,}|[0-9]{7,}|\.(?:dem|zst)\b|(?:token|apikey|password)\b)/iu.test(v)) return "";
    return v;
  }
  function lane(v) {
    if (typeof v !== "string" || !/^[A-Z][A-Z0-9_]{0,23}$/.test(v) || /SPAWN|UNKNOWN/.test(v)) return "";
    return LANE_LABELS[v] || v.toLowerCase().replace(/(?:^|_)([a-z])/g,(_,x)=>" "+x.toUpperCase()).trim();
  }
  const positive = n => Number.isSafeInteger(n) && n > 0 && n <= 0x7fffffff;
  const inc = (m,key) => m.set(key,(m.get(key)||0)+1);
  const rank = m => [...m].sort(([a,x],[b,y])=>y-x || lexical(a,b)).map(([label,count])=>({label,count}));
  const hasArray = (x,n) => Array.isArray(x) && x.length <= n;
  function pin(row,id,tick) {
    if (id !== "tick-" + tick || !positive(tick) || !Array.isArray(row.moments)) return false;
    const matches = row.moments.filter(m=>m?.tick === tick || m?.id === id);
    return matches.length === 1 && matches[0].tick === tick && matches[0].id === id;
  }
  function inRound(row,tick,endInclusive=false) {
    return positive(tick) && tick >= row.source.freezeEndTick &&
      (endInclusive ? tick <= row.source.roundEndTick : tick < row.source.roundEndTick);
  }
  function teamState(row,side) {
    const t = row.teamOptions?.find(option=>option?.side === side)?.tactics;
    return t?.ruleset === "bobby-tactics-v1" && t.side === side && t.batch1Ruleset === "bobby-scout-batch1-v1" ? t : null;
  }
  function pistol(row,mode) {
    return row.source.roundPhase === "regulation_pistol" || (mode === "pistols" && [1,13].includes(row.round));
  }
  function selectedTier(row,t,side,mode) {
    if (pistol(row,mode)) return t.loadoutTier === "pistol" ? "pistol" : "";
    return TIERS.slice(1).includes(t.loadoutTier) &&
      row.economy?.sides?.[side]?.coverage === "complete" &&
      row.economy.sides[side].classification === t.loadoutTier ? t.loadoutTier : "";
  }
  function observedPlay(row,t) {
    if (t.confidence !== "observed" || !inRound(row,t.anchorTick) || !pin(row,t.anchorMoment,t.anchorTick) ||
        !hasArray(t.evidence,72) || !t.evidence.some(p=>p?.tick === t.anchorTick && p?.moment === t.anchorMoment)) return "";
    return safeLabel(t.primaryLabel,64);
  }
  function observedPushes(row,t,actors) {
    const rate = row.source.tickRate, start = row.source.freezeEndTick;
    return new Set((hasArray(t.earlyAggression,12) ? t.earlyAggression : []).flatMap(p => {
      if (!p || !inRound(row,p.startTick) || p.startTick <= start || p.startTick > start+18*rate ||
          !pin(row,p.moment,p.startTick) || !hasArray(p.entries,5) || p.entries.length < 1 ||
          new Set(p.entries.map(e=>e?.playerId)).size !== p.entries.length ||
          p.entries.some(e=>!actors.has(e?.playerId) || !inRound(row,e.tick) || e.tick<p.startTick || e.tick>p.startTick+2*rate) ||
          !p.entries.some(e=>e.tick === p.startTick)) return [];
      const label = safeLabel(p.label,64);
      return label ? [label] : [];
    }));
  }
  function openingEvent(row, kind) {
    const field = kind === "damage" ? "firstDamage" : "firstKill";
    const n = kind === "damage" ? "player_hurt" : "player_death";
    const c=row.contacts, events=c?.[field];
    if (c?.coverage?.[kind] !== "observed" || c.coverageReason?.[kind] != null ||
        !Array.isArray(events) || events.length !== 1) return null;
    const e=events[0];
    if (!e || !inRound(row,e.tick) || e.source!==n || e.tickClock!=="demo" || e.kind!==kind ||
        !Number.isSafeInteger(e.sourceOrdinal) || e.sourceOrdinal<0 ||
        e.id!==n+":"+e.sourceOrdinal || !["CT","T"].includes(e.attackerSide) ||
        !["CT","T"].includes(e.victimSide) || e.attackerSide===e.victimSide ||
        row.roster?.filter(p=>p.id===e.attackerId && p.side===e.attackerSide).length!==1 ||
        row.roster?.filter(p=>p.id===e.victimId && p.side===e.victimSide).length!==1) return null;
    return e;
  }
  function commitSignal(row,t) {
    if (!inRound(row,t.commitTick,true) || !["plant","site"].includes(t.commitBasis)) return null;
    if (t.commitBasis === "plant" && (row.plantEvidenceCoverage?.status !== "observed" ||
        row.plant?.tick !== t.commitTick || row.plant?.evidence?.source !== "bomb_planted")) return null;
    const seconds = (t.commitTick-row.source.freezeEndTick)/row.source.tickRate;
    if (t.commitSeconds != null && (!Number.isFinite(t.commitSeconds) || Math.abs(t.commitSeconds-seconds)>.011)) return null;
    const bucket = seconds<35 ? "fast" : seconds<=75 ? "mid" : "late";
    return t.tempoBucket === bucket ? bucket : null;
  }
  const playerName = actors => p => safeLabel(actors.get(p)?.label || actors.get(p)?.name,48) || "Unnamed player";
  function byPlayer(map,id,name) {
    if (!map.has(id)) map.set(id,{names:new Set(),entries:0,contacts:0,wins:0,losses:0,preDeath:0,lanes:new Map()});
    const row=map.get(id); row.names.add(name);return row;
  }
  function publishPlayers(rows, score, convert) {
    const named=[...rows.values()].map(item=>({...item,player:item.names.size===1 ? [...item.names][0] : "Player with changing names"}));
    const duplicates=new Map();
    for (const item of named) inc(duplicates,item.player);
    return named.filter(item=>duplicates.get(item.player)===1)
      .sort((a,b)=>score(b)-score(a) || lexical(a.player,b.player)).slice(0,5).map(convert);
  }
  const SITES = ["A","B"];
  const ROTATION_NAMES = Object.freeze({fast:"Fast departure",standard:"Standard departure",held:"Stayed 12 s"});
  const POSTURE_NAMES = Object.freeze({on_site:"On-site majority",off_site:"Off-site majority",split:"Split"});
  function batchTwo(row,side) {
    const src=row?.source;
    if (row?.evidenceKind !== "recorded" || !["CT","T"].includes(side) || src?.tickClock !== "demo" ||
        ![64,128].includes(src.tickRate) || !positive(src.freezeEndTick) || !positive(src.roundEndTick) ||
        src.freezeEndTick >= src.roundEndTick || !hasArray(row.teamOptions,2)) return null;
    const options=row.teamOptions.filter(o=>o?.side===side);
    const t=options.length===1 ? options[0].tactics : null;
    return t?.ruleset==="bobby-tactics-v1" && t.side===side && t.batch2?.ruleset==="bobby-scout-batch2-v1" ? t.batch2 : null;
  }
  function soloSignals(row,value,actors) {
    const anchors=value.soloAnchors;
    if (!["observed","partial"].includes(value.soloCoverage) || !hasArray(anchors,2) ||
        new Set(anchors.map(a=>a?.site)).size!==anchors.length ||
        new Set(anchors.map(a=>a?.playerId)).size!==anchors.length ||
        anchors.some(a=>!SITES.includes(a?.site) || !actors.has(a.playerId))) return null;
    const bySite=value.soloSiteCoverage;
    const sites=SITES.filter(site=>bySite==null ? value.soloCoverage==="observed" : bySite[site]==="observed");
    if (anchors.length && anchors.some(a=>a.settleTick!==anchors[0].settleTick ||
        !inRound(row,a.settleTick) || a.settleTick<row.source.freezeEndTick+8*row.source.tickRate ||
        a.settleTick>row.source.freezeEndTick+15*row.source.tickRate)) return null;
    return {sites,anchors:anchors.filter(a=>sites.includes(a.site)).map(a=>{
      const death = a.deathCoverage==="observed" && inRound(row,a.deathTick) && a.deathTick>a.settleTick;
      const unsupported = a.diedBeforeSupport === true && death ? true :
        a.diedBeforeSupport === false && (death || a.deathCoverage==="none_observed") ? false : null;
      return {site:a.site,playerId:a.playerId,unsupported,
        untraded:death && a.tradeCoverage==="observed" && typeof a.untraded==="boolean" ? a.untraded : null};
    })};
  }
  function rotationSignal(row,r) {
    const src=row.source;
    const upper=Math.min(src.roundEndTick,inRound(row,row.plant?.tick) ? row.plant.tick : Infinity);
    if (r?.triggerCoverage!=="observed" || !SITES.includes(r.triggerSite) || !["combat","utility"].includes(r.triggerKind) ||
        !inRound(row,r.triggerTick) || r.triggerTick < src.freezeEndTick+8*src.tickRate || r.triggerTick>=upper) return null;
    const n=r.fastestLeaveSeconds, observed=r.fastestObservedLeaveSeconds;
    let classification = Object.hasOwn(ROTATION_NAMES,r.classification) ? r.classification : null;
    if (classification) {
      const members=new Set((Array.isArray(row.roster) ? row.roster : []).filter(p=>p?.side==="CT").map(p=>p.id));
      const track=r.rotators, leave=[];
      const valid = hasArray(track,5) && track.length>=1 && new Set(track.map(p=>p?.playerId)).size===track.length &&
        track.every(p=>{
          if (!members.has(p?.playerId)) return false;
          if (p.leftSite!==true) return [null,false].includes(p.leftSite) && p.leaveTick==null &&
            p.leaveDelaySeconds==null && (classification!=="held" || p.leftSite===false);
          if (!inRound(row,p.leaveTick) || p.leaveTick<=r.triggerTick || p.leaveTick>=upper) return false;
          const d=(p.leaveTick-r.triggerTick)/src.tickRate;
          if (d>15 || !Number.isFinite(p.leaveDelaySeconds) || Math.abs(p.leaveDelaySeconds-d)>.051) return false;
          leave.push(d);return true;
        });
      const fastest=leave.length ? Math.min(...leave) : null;
      const matches=fastest===null ? n==null && observed==null :
        Number.isFinite(observed) && Math.abs(observed-fastest)<=.051 &&
        (r.timingCoverage==="observed" ? Number.isFinite(n) && Math.abs(n-fastest)<=.051 : n==null);
      const expected=fastest!==null && fastest<=5 ? "fast" : fastest!==null && fastest<=12 ? "standard" : "held";
      if (!valid || !matches || classification!==expected ||
          (classification!=="held" && r.timingCoverage!=="observed") ||
          (classification==="held" && upper<=r.triggerTick+12*src.tickRate)) classification=null;
    }
    return {site:r.triggerSite,kind:r.triggerKind,tick:r.triggerTick,
      moment:pin(row,r.triggerMoment,r.triggerTick)?r.triggerMoment:null,
      classification,leave:classification && r.timingCoverage==="observed" && Number.isFinite(n) ? n : null,
      observedLeave:classification && Number.isFinite(observed) ? observed : null};
  }
  function verifiedPlant(row,p) {
    const record=row.plant, cover=row.plantEvidenceCoverage;
    return SITES.includes(p?.site) && inRound(row,p.plantTick) &&
      cover?.status==="observed" && cover.source==="bomb_planted" &&
      record?.evidence?.source==="bomb_planted" && record.tick===p.plantTick &&
      record.site===p.site && record.nativeCallout==="Bombsite"+p.site &&
      ["native_event_planter_callout","exact_tick_planter_callout"].includes(record.evidence.sitePrecision);
  }
  const postureMethod = "Posture uses the first usable recorded frame from +8 to +9 seconds after planting, strictly before a verified defuse, explosion, or round end.";
  function postureElapsedLabel(seconds) {
    if (!Number.isFinite(seconds) || seconds<8 || seconds>9) return "";
    return "+"+(Number.isInteger(seconds)?seconds.toFixed(1):String(seconds))+" s";
  }
  function postSignal(row,p,side) {
    if (!verifiedPlant(row,p)) return null;
    const moment=row.plant.evidence.anchorCoverage==="exact_tick_retained" &&
      row.plant.moment===p.plantMoment && pin(row,p.plantMoment,p.plantTick) ? p.plantMoment:null;
    const population=n=>Number.isInteger(n) && n>=0 && n<=5;
    const live=population(p.ctAliveAtPlant) && population(p.tAliveAtPlant) &&
      p.ctDownPlayers===(p.ctAliveAtPlant<p.tAliveAtPlant);
    const impossiblePopulation=(p.ctAliveAtPlant!=null && !population(p.ctAliveAtPlant)) ||
      (p.tAliveAtPlant!=null && !population(p.tAliveAtPlant)) ||
      (p.ctAliveAtPlant!=null && p.tAliveAtPlant!=null && !live) ||
      (typeof p.ctDownPlayers==="boolean" && !live);
    const out={site:p.site,tick:p.plantTick,moment,counts:live ? [p.ctAliveAtPlant,p.tAliveAtPlant] : null,
      manDown:live ? p.ctDownPlayers : null,posture:null,postureSeconds:null,decision:null,basis:null,lanes:[]};
    if (side==="CT") {
      if (p.ctDecisionCoverage==="observed" && !impossiblePopulation && p.ctAliveAtPlant!==0 &&
          ((p.ctDecision==="save" && p.ctDecisionBasis==="disengagement" && p.postPlantCombat==="none_observed") ||
           (p.ctDecision==="retake" && ["site_contact","site_entry","distance_approach"].includes(p.ctDecisionBasis)))) {
        out.decision=p.ctDecision;out.basis=p.ctDecisionBasis;
      }
    } else {
      const {onSiteCount:on,offSiteCount:off}=p;
      const elapsed=inRound(row,p.postureTick) ? (p.postureTick-p.plantTick)/row.source.tickRate : null;
      if (!impossiblePopulation && elapsed!==null && elapsed>=8 && elapsed<=9 &&
          population(on) && population(off) && on+off>0 && on+off<=(population(p.tAliveAtPlant) ? p.tAliveAtPlant : 5)) {
        const expected=on>off ? "on_site" : off>on ? "off_site" : "split";
        if (p.tPosture===expected) {out.posture=expected;out.postureSeconds=elapsed;}
      }
      if (out.posture && p.offSiteCount && hasArray(p.topOffSiteLanes,8))
        out.lanes=[...new Set(p.topOffSiteLanes.map(lane).filter(Boolean))].slice(0,p.offSiteCount);
    }
    return out;
  }
  function roundSignals(row,side) {
    const value=batchTwo(row,side);
    if (!value) return null;
    return {rotation:side==="CT" ? rotationSignal(row,value.rotationResponse) : null,
      post:postSignal(row,value.postPlant,side)};
  }
  function countBatchTwo(rows,side) {
    let provider=0,soloChecked=0,triggers=0,rotKnown=0,leaveTotal=0,leaveSamples=0;
    const solo=new Map(SITES.map(site=>[site,new Map()])), soloSiteChecked={A:0,B:0};
    const rotations={fast:0,standard:0,held:0};
    const decision=()=>({eligible:0,observed:0,retake:0,save:0});
    const plants=new Map(SITES.map(site=>[site,{site,eligible:0,manCountChecked:0,
      overall:decision(),manDown:decision(),postures:{on_site:0,off_site:0,split:0},positioned:0,lanes:new Map()}]));
    for (const row of rows) {
      const b=batchTwo(row,side);
      if (!b) continue;
      provider++;
      if (side==="CT") {
        const actors=new Map(row.roster.filter(p=>p.side===side).map(p=>[p.id,p]));
        const solos=soloSignals(row,b,actors);
        if (solos) {
          if (solos.sites.length===2) soloChecked++;
          for (const site of solos.sites) soloSiteChecked[site]++;
          for (const a of solos.anchors) {
            const player=byPlayer(solo.get(a.site),a.playerId,playerName(actors)(a.playerId));
            player.entries++;
            if (a.unsupported !== null) player.supportChecked=(player.supportChecked||0)+1;
            if (a.unsupported === true) player.unsupported=(player.unsupported||0)+1;
            if (a.untraded !== null) player.tradeChecked=(player.tradeChecked||0)+1;
            if (a.untraded === true) player.untraded=(player.untraded||0)+1;
          }
        }
        const rt=rotationSignal(row,b.rotationResponse);
        if (rt) {
          triggers++;
          if (rt.classification) {rotKnown++;rotations[rt.classification]++;}
          if (rt.leave !== null) {leaveTotal+=rt.leave;leaveSamples++;}
        }
      }
      const post=postSignal(row,b.postPlant,side);
      if (!post) continue;
      const group=plants.get(post.site);
      group.eligible++;
      if (post.counts) group.manCountChecked++;
      if (side==="CT") {
        for (const bucket of (post.manDown ? [group.overall,group.manDown] : [group.overall])) {
          bucket.eligible++;
          if (post.decision) {bucket.observed++;bucket[post.decision]++;}
        }
      } else if (post.posture) {
        group.postures[post.posture]++;
        group.positioned++;
        for (const where of post.lanes) inc(group.lanes,where);
      }
    }
    const ctSoloAnchors=[...solo].flatMap(([site,values])=>{
      const players=publishPlayers(values,p=>p.entries,p=>({player:p.player,rounds:p.entries,
        supportChecked:p.supportChecked||0,unsupported:p.unsupported||0,
        tradeChecked:p.tradeChecked||0,untraded:p.untraded||0}));
      return players.length ? [{site,eligible:soloSiteChecked[site],players}] : [];
    });
    const ctRotations = rotKnown ? {triggers,classified:rotKnown,...rotations,leaveSamples,
      avgFastestLeaveSeconds:leaveSamples ? Math.round(leaveTotal*10/leaveSamples)/10 : null} : null;
    const postPlantSummary=[...plants.values()].flatMap(({lanes,...rest})=>
      (side==="CT" ? rest.overall.observed : rest.positioned) ? [{...rest,lanes:rank(lanes).slice(0,3)}] : []);
    return {ctSoloAnchors,ctRotations,postPlantSummary,
      batch2Coverage:{provider,soloChecked,soloSiteChecked,triggers,rotKnown,plants:[...plants.values()].map(p=>({
        site:p.site,eligible:p.eligible,manCountChecked:p.manCountChecked,observed:side==="CT"?p.overall.observed:p.positioned}))}};
  }

  const UTILITY_WINDOW=25, UTILITY_TIERS=["full","mixed"];
  const UTILITY_RULESET="bobby-scout-batch3-v1";
  function utilityBounds(row,tick) {
    const s=row?.source;
    return row?.evidenceKind==="recorded" && row.mapKey==="de_mirage" && s?.mapName==="de_mirage" &&
      s.roundPhase==="regulation_buy" && s.reportMode==="regulation" && s.tickClock==="demo" &&
      [64,128].includes(s.tickRate) && positive(s.freezeEndTick) && positive(s.roundEndTick) &&
      s.scoreEndTick===s.roundEndTick && inRound(row,tick) && tick<=s.freezeEndTick+UTILITY_WINDOW*s.tickRate &&
      (!inRound(row,row.plant?.tick,true) || tick<row.plant.tick);
  }
  function openingUtilityScope(row,side) {
    if (side!=="T" || !utilityBounds(row,row?.source?.freezeEndTick) || !hasArray(row.teamOptions,2)) return null;
    const o=row.teamOptions.filter(x=>x?.side===side);
    const t=o.length===1 ? o[0].tactics : null, tier=t && selectedTier(row,t,side,"regulation");
    return t?.ruleset==="bobby-tactics-v1" && t.side===side && UTILITY_TIERS.includes(tier) ? {t,tier}:null;
  }
  function openingUtilityFacts(row,scope) {
    const {t,tier}=scope, b=t.batch3;
    if (b?.ruleset!==UTILITY_RULESET || b.eligible!==true ||
        b.windowSeconds!==UTILITY_WINDOW || b.loadoutTier!==tier) return null;
    const profile=typeof b.landingProfile==="string" && /^[a-zA-Z0-9_.:-]{1,80}$/.test(b.landingProfile) ?
      b.landingProfile : null;
    const actors=new Set((Array.isArray(row.roster)?row.roster:[]).filter(p=>p?.side==="T").map(p=>p.id));
    const hasLandingRows=hasArray(b.observedLandings,64);
    const pool=hasLandingRows?b.observedLandings:[];
    const landingIds=new Map(), ordinals=new Map();
    for (const v of pool) {inc(landingIds,v?.id);inc(ordinals,v?.sourceOrdinal);}
    const coordinates=v=>[v?.x,v?.y,v?.z].every(x=>Number.isFinite(x) && Math.abs(x)<65536) && [v.x,v.y,v.z].some(x=>x!==0);
    const landings=pool.filter(v=>v?.kind==="smoke" && v.source==="smokegrenade_detonate" &&
      typeof v.id==="string" && /^[A-Za-z0-9_.:-]{1,96}$/.test(v.id) && landingIds.get(v.id)===1 &&
      Number.isSafeInteger(v.sourceOrdinal) && v.sourceOrdinal>=0 && ordinals.get(v.sourceOrdinal)===1 &&
      v.side==="T" && actors.has(v.actorId) && utilityBounds(row,v.tick) && coordinates(v.world) &&
      v.coordinateSource==="native_effect_xyz");
    const tokens=hasArray(b.tokens,1)? b.tokens : null;
    const event=tokens?.[0], backed=landings.find(v=>v.id===event?.landingId && v.tick===event?.tick &&
      v.zoneStatus==="verified" && v.zone==="WINDOW");
    const token=profile && ["observed","partial"].includes(b.smokeCoverage) && backed &&
      event.kind==="smoke" && event.zone==="WINDOW" &&
      landings.every(v=>v.zoneStatus!=="verified" || v.zone!=="WINDOW" || v.tick>=event.tick) ?
      {tick:event.tick,moment:backed.moment===event.moment && pin(row,event.moment,event.tick)?event.moment:null} : null;
    const s=row.source, windowEnd=s.freezeEndTick+UTILITY_WINDOW*s.tickRate;
    const complete=Boolean(profile && b.smokeCoverage==="observed" && tokens && hasLandingRows && landings.length===pool.length &&
      windowEnd<s.roundEndTick && (!inRound(row,row.plant?.tick,true) || windowEnd<row.plant.tick) &&
      (!tokens.length || token) && landings.every(v=>v.zoneStatus==="outside_profile" && v.zone==null ||
        (v.zoneStatus==="verified" && v.zone==="WINDOW" && token)));
    const planted=verifiedPlant(row,{site:b.plantOutcome,plantTick:row.plant?.tick});
    const noPlant=b.plantOutcome==="no_plant" && row.plant==null && row.plantEvidenceCoverage?.source==="bomb_planted" &&
      row.plantEvidenceCoverage.status==="none_observed" &&
      row.plantEvidenceCoverage.reason==="no_live_plant_in_verified_window";
    return {tier,profile,complete,token,landings,
      hasMoreLandings:Number.isSafeInteger(b.observedLandingCount) && b.observedLandingCount>landings.length,
      outcome:planted ? b.plantOutcome : noPlant ? "noPlant" : "unknown"};
  }
  function indexedVerifiedMatches(batch) {
    const found=new Map();
    for (const group of batch.groups) {
      if (group?.requiresReview || group?.verifiedMatch!==true || group.captures?.length!==1) continue;
      const c=group.captures[0], proof=c.report?.strongMatchKey, digest=c.report?.demoSha256;
      if (proof?.verified!==true || proof.scope!=="match-map" || typeof proof.authority!=="string" || !proof.authority.trim() ||
          typeof proof.id!=="string" || !proof.id.trim() ||
          c.matchKey!==JSON.stringify([c.mapKey,proof.authority,proof.id]) || !/^[a-f0-9]{64}$/.test(digest)) continue;
      // The shared cohort traversal separately rejects duplicate/overlapping groups.
      found.set(digest,c.matchKey);
    }
    return found;
  }
  function countOpeningUtility(rows,side,verifiedMatches) {
    const buckets=new Map(), eligible=new Map(UTILITY_TIERS.map(t=>[t,0]));
    let rawSamples=0;
    const rawRecordings=new Set(), rawMatches=new Set();
    const outcome=()=>({A:0,B:0,noPlant:0,unknown:0});
    for (const row of rows) {
      const scope=openingUtilityScope(row,side);
      if (!scope) continue;
      eligible.set(scope.tier,eligible.get(scope.tier)+1);
      const f=openingUtilityFacts(row,scope);
      if (f?.landings.length) {
        rawSamples++;
        const digest=row.source.demoSha256, match=verifiedMatches.get(digest);
        rawRecordings.add(digest);
        if (match) rawMatches.add(match);
      }
      if (!f?.profile) continue;
      const key=f.tier+":"+f.profile;
      if (!buckets.has(key)) buckets.set(key,{tier:f.tier,checked:0,smokeRounds:0,partialSmoke:0,baseline:outcome(),
        afterSmoke:outcome(),smokeRecordings:new Set(),resolvedSmokeRecordings:new Set(),verifiedSmokeMatches:new Set()});
      const g=buckets.get(key);
      if (!f.complete) {if (f.token) g.partialSmoke++;continue;}
      g.checked++;
      g.baseline[f.outcome]++;
      if (!f.token) continue;
      g.smokeRounds++;
      g.afterSmoke[f.outcome]++;
      g.smokeRecordings.add(row.source.demoSha256);
      if (SITES.includes(f.outcome)) {
        const digest=row.source.demoSha256;
        g.resolvedSmokeRecordings.add(digest);
        const proved=verifiedMatches.get(digest);
        if (proved) g.verifiedSmokeMatches.add(proved);
      }
    }
    const openingUtility=[...buckets.values()].filter(g=>g.smokeRounds).map(g=>{
      const {tier,checked,smokeRounds,partialSmoke,baseline,afterSmoke}=g;
      const n=afterSmoke.A+afterSmoke.B, base=baseline.A+baseline.B;
      const site=afterSmoke.A===afterSmoke.B ? null : afterSmoke.A>afterSmoke.B ? "A" : "B";
      const sampleReady=n>=4 && base-n>=4;
      const matchCount=g.verifiedSmokeMatches.size, recordingCount=g.resolvedSmokeRecordings.size;
      const enough=sampleReady && matchCount>=2;
      const smoothed=site ? (afterSmoke[site]+1)/(n+2) : null;
      const baselineSmoothed=site ? (baseline[site]+1)/(base+2) : null;
      const lift=site ? smoothed/baselineSmoothed : null;
      const separation=Boolean(site && smoothed>=.7 && lift>=1.3);
      const elevated=enough && separation;
      // Different decoded recordings can still show the same played match.
      // Only verified match keys are eligible for the site-level status.
      const recordingFallback=recordingCount>=2 && matchCount<2 ?
        {count:recordingCount,support:!sampleReady ? "limited_sample" : separation ? "descriptive" : "below_threshold"} : null;
      return {tier,eligible:eligible.get(tier),checked,smokeRounds,partialSmoke,baseline,afterSmoke,
        smokeRecordingCount:g.smokeRecordings.size,resolvedSmokeRecordingCount:recordingCount,
        verifiedSmokeMatchCount:matchCount,recordingFallback,
        splitProfile:[...buckets.values()].filter(x=>x.tier===tier && x.checked).length>1,
        dominantSite:elevated ? site : null,status:elevated ? "descriptive_candidate" : enough ? "below_threshold" : "limited_sample"};
    }).sort((a,b)=>Number(b.status==="descriptive_candidate")-Number(a.status==="descriptive_candidate") ||
      Number(b.recordingFallback?.support==="descriptive")-Number(a.recordingFallback?.support==="descriptive") ||
      b.smokeRounds-a.smokeRounds || UTILITY_TIERS.indexOf(a.tier)-UTILITY_TIERS.indexOf(b.tier)).slice(0,2);
    return {openingUtility,openingUtilityRaw:rawSamples ? {samples:rawSamples,
      eligible:[...eligible.values()].reduce((n,x)=>n+x,0),
      ...(rawRecordings.size>=2 && rawMatches.size<2 ? {unverifiedRecordingCount:rawRecordings.size} : {})} : null};
  }
  function roundOpeningUtility(row,side) {
    const scope=openingUtilityScope(row,side);
    const f=scope && openingUtilityFacts(row,scope);
    if (!f?.landings.length) return null;
    const first=f.landings.slice().sort((a,b)=>a.tick-b.tick || lexical(a.id,b.id))[0];
    const evidence=f.token || {tick:first.tick,moment:pin(row,first.moment,first.tick)?first.moment:null};
    return {...evidence,outcome:f.outcome,verifiedWindow:Boolean(f.token),count:f.landings.length,
      hasMoreLandings:f.hasMoreLandings};
  }

  function countCohort(base, side,mode,verifiedMatches) {
    let eligible=0,providerRounds=0,tierObserved=0,awpInventoryCovered=0,awpRounds=0,contactCovered=0,killCovered=0,
      verifiedCommits=0,uncommittedChecked=0,lurkChecked=0,laneOnlyLurk=0;
    const tiers=new Map(), awps=new Map(), openers=new Map(), lurks=new Map(), tempo=new Map(), pushes=new Map();
    for (const tier of TIERS) tiers.set(tier,{tier,label:TIER_LABELS[tier],eligible:0,classified:0,labels:new Map(),pushes:new Map()});
    for (const row of base.rows) {
      eligible++;
      const t=teamState(row,side);
      if (!t) continue;
      providerRounds++;
      const actors=new Map(row.roster.filter(p=>p.side===side).map(p=>[p.id,p]));
      const name=playerName(actors);
      const tier=tiers.get(selectedTier(row,t,side,mode));
      const play=observedPlay(row,t);
      const roundPushes=observedPushes(row,t,actors);
      if (tier) {
        tierObserved++;tier.eligible++;
        if (play) {tier.classified++;inc(tier.labels,play);}
        for (const label of roundPushes) inc(tier.pushes,label);
      }
      for (const label of roundPushes) inc(pushes,label);

      const weapons=t.awpPositions;
      if (t.awpCoverage === "observed" && hasArray(weapons,5) &&
          new Set(weapons.map(p=>p?.playerId)).size === weapons.length &&
          weapons.every(p=>actors.has(p.playerId)) &&
          (!pistol(row,mode) || weapons.length === 0)) {
        awpInventoryCovered++; if (weapons.length) awpRounds++;
        for (const p of weapons) {
          const a=byPlayer(awps,p.playerId,name(p.playerId)); a.entries++;
          const twelve=row.source.freezeEndTick+12*row.source.tickRate;
          const sampled=inRound(row,p.earlyTick) && ((p.earlyBasis==="exact" && p.earlyTick===twelve) ||
            (p.earlyBasis==="pre_death" && p.earlyTick<twelve));
          const where=sampled && lane(p.earlyLane);
          if (where) {inc(a.lanes,where);if (p.earlyBasis==="pre_death") a.preDeath++;}
        }
      }

      const opening=t.openingDuel, damage=openingEvent(row,"damage"), kill=openingEvent(row,"kill");
      // The native field is first opposing damage. Do not use a kill as a
      // substitute for missing damage or change its timing when the kill came first.
      const contact=damage;
      if (contact && opening?.contactCoverage==="observed" && opening.contactTick===contact.tick) {
        const player=contact.attackerSide===side ? contact.attackerId : contact.victimId;
        const role=contact.attackerSide===side ? "attacker" : "victim";
        if (opening.firstContactPlayerId===player && opening.firstContactRole===role && actors.has(player)) {
          contactCovered++;
          const p=byPlayer(openers,player,name(player));p.contacts++;
          const where=lane(opening.firstContactLane); if (where) inc(p.lanes,where);
        }
      }
      if (kill && opening?.killCoverage==="observed" && opening.killTick===kill.tick &&
          opening.firstKillAttackerId===kill.attackerId && opening.firstKillVictimId===kill.victimId &&
          opening.teamGotFirstKill === (kill.attackerSide===side)) {
        const got=opening.teamGotFirstKill, player=got ? kill.attackerId : kill.victimId;
        if (actors.has(player)) {
          killCovered++;
          const p=byPlayer(openers,player,name(player));
          if (got) p.wins++;else p.losses++;
        }
      }

      if (side !== "T") continue;
      const timing=commitSignal(row,t);
      if (timing) {verifiedCommits++;inc(tempo,timing);}
      if (t.tempoBucket==="uncommitted" && t.commitTick==null && t.commitBasis==null) uncommittedChecked++;
      if (!timing) continue;
      const l=t.lurk;
      if (l?.distanceVerified === false && l.tick===t.commitTick) {laneOnlyLurk++;continue;}
      if (t.lurkCoverage !== "observed") continue;
      if (Array.isArray(t.lurkCandidates) && t.lurkCandidates.length>1) continue;
      if (l==null) {lurkChecked++;continue;}
      const where=lane(l.lane);
      if (l.distanceVerified !== true || l.tick!==t.commitTick || !actors.has(l.playerId) ||
          !where || !["A","B"].includes(l.targetSite) ||
          (!Number.isFinite(l.distanceUnits) || l.distanceUnits<1500)) continue;
      lurkChecked++;
      const p=byPlayer(lurks,l.playerId,name(l.playerId));p.entries++;inc(p.lanes,where);
    }
    const playbook=[...tiers.values()].filter(t=>t.eligible && (t.labels.size||t.pushes.size))
      .map(({labels,pushes:early,...rest})=>({...rest,calls:rank(labels).slice(0,3),pushes:rank(early).slice(0,2)}));
    const awp=publishPlayers(awps,p=>p.entries,p=>({player:p.player,rounds:p.entries,lanes:rank(p.lanes).slice(0,3),
      positioned:[...p.lanes.values()].reduce((n,x)=>n+x,0),preDeath:p.preDeath}));
    const opening=publishPlayers(openers,p=>p.contacts+p.wins+p.losses,p=>({player:p.player,contacts:p.contacts,wins:p.wins,
      losses:p.losses,lane:rank(p.lanes)[0]?.label || ""}));
    const lurk=publishPlayers(lurks,p=>p.entries,p=>({player:p.player,rounds:p.entries,lanes:rank(p.lanes).slice(0,2)}));
    const aggression=rank(pushes).slice(0,3);
    return {ordinal:base.ordinal,patchVersion:base.patchVersion,buildCoverage:base.buildCoverage,eligible,sourceGroups:base.sourceGroups,
      partialSourceGroups:base.partialSourceGroups,providerRounds,tierObserved,awpInventoryCovered,awpRounds,contactCovered,
      killCovered, verifiedCommits,uncommittedChecked,lurkChecked,laneOnlyLurk,playbook,awp,opening,lurk,aggression,
      ...countBatchTwo(base.rows,side),...countOpeningUtility(base.rows,side,verifiedMatches),tempo:verifiedCommits ? BUCKETS.map(key=>({key,count:tempo.get(key)||0})) : []};
  }
  function hasData(c) {
    return Boolean(c?.playbook?.length || c?.awp?.length || c?.opening?.length || c?.tempo?.length || c?.uncommittedChecked || c?.lurk?.length || c?.aggression?.length ||
      c?.ctSoloAnchors?.length || c?.ctRotations || c?.postPlantSummary?.length || c?.openingUtility?.length || c?.openingUtilityRaw);
  }
  function summarize(batch,spec,eligibleRounds) {
    const source=sourceModel?.scopedRoundCohorts?.(batch,spec,eligibleRounds,{mergeBuilds:true});
    if (!source?.scopeValid || !source.scope) return null;
    const verifiedMatches=spec.side==="T" ? indexedVerifiedMatches(batch) : new Map();
    const cohorts=source.cohorts.map(c=>countCohort(c,spec.side,spec.mode,verifiedMatches));
    if (!cohorts.some(hasData)) return null;
    const {side,mapKey,mode,team}=source.scope;
    return {scope:{side,mapKey,mode,team:safeLabel(team,56)||"Selected team"},cohorts,
      splitByLineupOrBuild:source.splitByLineupOrBuild,
      excludedSources:Object.values(source.sourceExclusions).reduce((n,x)=>n+x,0)};
  }
  function textSections(summary,ordinal) {
    const c=summary?.cohorts?.find(item=>item.ordinal===ordinal);
    if (!hasData(c)) return null;
    const ratio=(a,b)=>a+"/"+b;
    const countText=(values,eligible,length=2)=>values.slice(0,length).map(item=>item.label+" "+ratio(item.count,eligible)).join(", ");
    const sections=[];
    for (const t of c.playbook) {
      const lines=[];
      if (t.calls.length) lines.push(countText(t.calls,t.eligible) + " (" + ratio(t.classified,t.eligible) + " classified)");
      if (t.pushes.length) lines.push("early pushes observed: " + countText(t.pushes,t.eligible));
      sections.push({group:"Playbook by Buy",label:t.label,body:lines.join(" · ")});
    }
    for (const p of c.awp.slice(0,2)) {
      const where=p.lanes.length ? countText(p.lanes,p.rounds)+" · "+ratio(p.positioned,p.rounds)+" lanes readable"+
        (p.preDeath ? " (incl. "+p.preDeath+" last-alive)" : "") : "starting lanes unverified";
      sections.push({group:"AWP Tendencies",label:p.player,body:p.rounds+" AWP-held "+(p.rounds===1?"round":"rounds")+" · "+where});
    }
    for (const p of c.opening.slice(0,2)) {
      const notes=[];
      if (p.contacts) notes.push(ratio(p.contacts,c.contactCovered)+" attributable first damage"+
        (p.lane?" · top lane "+p.lane:""));
      if (p.wins||p.losses) notes.push(p.wins+"–"+p.losses+" opening-duel W–L ("+
        ratio(p.wins+p.losses,c.killCovered)+" verified round openers)");
      sections.push({group:"Opening Duels",label:p.player,body:notes.join(" · ")});
    }
    if (summary.scope.side==="T") {
      if (c.tempo.length) {
        const names={fast:"Fast (<35s)",mid:"Mid-round (35–75s)",late:"Late (>75s)"};
        const clocks=c.tempo.map(row=>names[row.key]+" "+ratio(row.count,c.verifiedCommits)+
          " ("+Math.round(100*row.count/c.verifiedCommits)+"%)");
        sections.push({group:"Tempo & Lurk",label:"Verified commits",body:clocks.join(" · ")});
      }
      if (c.uncommittedChecked) sections.push({group:"Tempo & Lurk",label:"No commit recorded",
        body:ratio(c.uncommittedChecked,c.verifiedCommits+c.uncommittedChecked)+" verified windows"});
      for (const p of c.lurk.slice(0,2)) sections.push({group:"Tempo & Lurk",label:p.player,
        body:ratio(p.rounds,c.lurkChecked)+" distance-checked executes · "+p.lanes.map(l=>l.label).join(" / ")});
    } else if (c.aggression.length) {
      sections.push({group:"Early Aggression",label:"Verified examples",
        body:countText(c.aggression,c.eligible,2)+" eligible rounds"});
    }
    if (summary.scope.side==="CT") {
      for (const entry of c.ctSoloAnchors || []) {
        const players=entry.players.slice(0,2).map(p=>{
          const facts=[p.player+" "+ratio(p.rounds,entry.eligible)];
          if (p.tradeChecked) facts.push(ratio(p.untraded,p.tradeChecked)+" untraded of checked deaths");
          if (p.unsupported) facts.push(ratio(p.unsupported,p.supportChecked)+" died before support");
          return facts.join(" · ");
        });
        sections.push({group:"Solo Anchors & Rotations",label:entry.site+" solo",body:players.join("; ")});
      }
      const r=c.ctRotations;
      if (r) {
        const speeds=[["Fast "+ratio(r.fast,r.classified), "standard "+ratio(r.standard,r.classified),
          "held "+ratio(r.held,r.classified)].join(", ")];
        speeds.push(ratio(r.classified,r.triggers)+" pressure triggers classified");
        if (r.leaveSamples) speeds.push(r.avgFastestLeaveSeconds.toFixed(1)+" s mean earliest observed departure ("+
          ratio(r.leaveSamples,r.classified)+" with verified timing)");
        sections.push({group:"Solo Anchors & Rotations",label:"Opposite-site response",body:speeds.join(" · ")});
      }
      for (const p of c.postPlantSummary || []) {
        const wellSampled=p.manDown.observed>=2, v=wellSampled?p.manDown:p.overall;
        const coverage=ratio(v.observed,v.eligible)+" verified";
        const body=ratio(v.retake,v.observed)+" retake, "+ratio(v.save,v.observed)+" save · "+coverage +
          (!wellSampled && p.manDown.eligible ? " · "+ratio(p.manDown.observed,p.manDown.eligible)+" man-down verified (small sample)" : "");
        sections.push({group:"Retake & Save Signals",
          label:p.site+(wellSampled?" man-down":" overall"),body});
      }
    } else {
      for (const p of c.postPlantSummary || []) {
        const count=Object.entries(POSTURE_NAMES).map(([key,title])=>title+" "+ratio(p.postures[key],p.positioned));
        count.push(ratio(p.positioned,p.eligible)+" plants with verified posture");
        if (p.lanes.length) count.push("top off-site lanes: "+p.lanes.map(l=>l.label).join(", "));
        sections.push({group:"Post-Plant Habits",label:p.site+" plant",body:count.join(" · ")});
      }
    }
    for (const u of c.openingUtility || []) {
      const after=u.afterSmoke.A+u.afterSmoke.B, base=u.baseline.A+u.baseline.B;
      const groups=(v,n)=>n ? "A "+ratio(v.A,n)+", B "+ratio(v.B,n) : "no site-resolved plants";
      const local=u.recordingFallback;
      const detail=local ? (
        local.support==="descriptive" ? "descriptive pattern only" :
          local.support==="below_threshold" ? "no clear separation in this sample" : "limited comparable evidence"
        )+"; unverified match uniqueness across "+local.count+" recordings" :
        u.status==="descriptive_candidate" ? u.dominantSite+" elevated in this sample" :
          u.status==="limited_sample" ? "limited comparable evidence" : "below tell threshold";
      const text=[
        ratio(u.smokeRounds,u.checked)+" checked rounds with a Window smoke",
        "after smoke: "+groups(u.afterSmoke,after),
        "same-buy baseline: "+groups(u.baseline,base),
        detail,
      ];
      sections.push({group:"Opening Utility",label:TIER_LABELS[u.tier]+" buy"+(u.splitProfile?" (one reviewed geometry)":""),
        body:text.join(" · ")});
    }
    if (!c.openingUtility?.length && c.openingUtilityRaw) {
      const u=c.openingUtilityRaw;
      sections.push({group:"Opening Utility",label:"Recorded early smokes",
        body:ratio(u.samples,u.eligible)+" eligible gun rounds with a verified landing. No verified landing-zone comparison."+
          (u.unverifiedRecordingCount ? " Raw coverage only; unverified match uniqueness across "+
            u.unverifiedRecordingCount+" recordings." : "")});
    }
    const b=c.batch2Coverage;
    const batch2Visible=Boolean(c.ctSoloAnchors?.length || c.ctRotations || c.postPlantSummary?.length);
    const coverage=[
      ratio(c.providerRounds,c.eligible)+" rounds with Batch 1 data",
      c.tierObserved ? ratio(c.tierObserved,c.eligible)+" known buy tiers" : "",
      c.awpInventoryCovered && c.awp.length ? ratio(c.awpInventoryCovered,c.eligible)+" complete AWP inventory checks" : "",
      c.opening.length ? ratio(c.contactCovered,c.eligible)+" attributable first-damage rounds; "+
        ratio(c.killCovered,c.eligible)+" verified first kills" : "",
      c.tempo.length || c.uncommittedChecked ? ratio(c.verifiedCommits,c.eligible)+" verified commits"+
        (c.uncommittedChecked ? "; "+c.uncommittedChecked+" with no commit recorded" : "") : "",
      summary.scope.side === "T" && c.lurkChecked ? ratio(c.lurkChecked,c.verifiedCommits)+" commits with exact lurk coverage" : "",
      c.laneOnlyLurk ? c.laneOnlyLurk+" opposite-lane-only cases excluded from verified lurks" : "",
      batch2Visible&&b?.provider ? ratio(b.provider,c.eligible)+" rounds with Batch 2 data" : "",
      c.ctSoloAnchors?.length ? ratio(b.soloChecked,c.eligible)+" settled formations checked for solo anchors on both sites"+
        (b.soloSiteChecked.A!==b.soloChecked || b.soloSiteChecked.B!==b.soloChecked ?
          "; A "+ratio(b.soloSiteChecked.A,c.eligible)+" checked, B "+ratio(b.soloSiteChecked.B,c.eligible)+" checked" : "") : "",
      c.ctRotations ? ratio(b.triggers,c.eligible)+" rounds with a verified pressure trigger; "+
        ratio(b.rotKnown,b.triggers)+" measurable opposite-site responses" : "",
      c.postPlantSummary?.length ? "Planted sites: "+b.plants.filter(p=>p.eligible).map(p=>
        p.site+" ("+ratio(p.observed,p.eligible)+" verified"+(summary.scope.side==="CT" ?
          "; "+ratio(p.manCountChecked,p.eligible)+" man counts known" : "")+")").join(", ") : "",
      ...(c.openingUtility || []).map(u=>TIER_LABELS[u.tier]+" buy utils: "+ratio(u.checked,u.eligible)+
        " smoke windows checked; "+u.smokeRecordingCount+" recording"+(u.smokeRecordingCount===1?"":"s")+" with smoke ("+u.verifiedSmokeMatchCount+" verified distinct matches with resolved plants)"+
        "; after smoke "+u.afterSmoke.noPlant+" no plant and "+u.afterSmoke.unknown+" unknown; baseline "+
        u.baseline.noPlant+" no plant and "+u.baseline.unknown+" unknown"+
        (u.partialSmoke ? "; "+u.partialSmoke+" partial smoke windows not counted" : "")),
      c.partialSourceGroups ? ratio(c.partialSourceGroups,c.sourceGroups)+" incomplete source groups" : "",
      c.buildCoverage?.length ? "Builds: "+c.buildCoverage.map(b=>b.build+" ("+b.eligible+" eligible)").join(", ") : "",
      summary.excludedSources ? summary.excludedSources+" unresolved or incompatible source groups excluded" : "",
    ].filter(Boolean);
    return {scope:summary.scope,ordinal,eligible:c.eligible,
      splitByLineupOrBuild:summary.splitByLineupOrBuild,sections,coverage};
  }

  return Object.freeze({summarize,hasData,textSections,roundSignals,roundOpeningUtility,postureMethod,postureElapsedLabel});
});
