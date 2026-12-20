/* The local audit desk does not have access to a parser or live file paths. */
(function (root) {
  "use strict";

  const verdicts = [["correct","Correct"],["false_positive","False Positive"],["missed_call","Missed Call"],["ignore","Ignore"]];
  const rules = {lurk:"Lurk call",lurk_coverage:"Lurk coverage",primary_tactic:"Primary tactic",opening_duel:"Opening duel",
    opening_contact:"Opening contact",opening_kill:"Opening kill",round_coverage:"Round coverage"};
  const filters = ["unsure","lurk","reviewed"];
  const sha = /^[0-9a-f]{64}$/;
  const pageSize = 30;
  const defaultMaps = [
    {map_name:"de_mirage",label:"Mirage",audited:true},
    {map_name:"de_ancient",label:"Ancient",audited:true},
    {map_name:"de_dust2",label:"Dust II",audited:true},
    {map_name:"de_anubis",label:"Anubis",audited:false},
    {map_name:"de_cache",label:"Cache",audited:false},
  ];
  const knownMaps = new Set(defaultMaps.map(m=>m.map_name));
  const hideDefault = {unsure:true,lurk:true,reviewed:false};
  const toolTitles={hub:"Tools",review:"Review Queue",studio:"Tactical Studio",
    inspector:"Evidence & Findings Inspector",diagnostics:"Session Diagnostics"};
  const count = n => Number.isSafeInteger(n) && n >= 0;
  const noteLength = 500;
  const string = (s, limit=400) => typeof s === "string" ? s.slice(0,limit) : "";
  function leaf(name) {
    return typeof name === "string" && name && !/[\\/:\x00-\x1f\x7f]/.test(name)
      ? name.slice(0,255) : "Saved recording";
  }
  function valueLabel(value) {
    if (value === true) return "Present";
    if (value === false) return "Not recorded";
    if (value === null || value === undefined) return "Unavailable";
    if (typeof value === "number" && Number.isFinite(value)) return String(value);
    if (typeof value === "string") return string(value,110);
    if (Array.isArray(value)) return value.slice(0,8).map(v=>string(v,28)).filter(Boolean).join(", ") || "None listed";
    return "Unavailable";
  }
  function coverageEntries(value, prefix="", depth=0) {
    if (depth > 2 || !value || Array.isArray(value) || typeof value !== "object") return [];
    const rows=[];
    for (const [key,detail] of Object.entries(value).slice(0,22)) {
      if (!/^[a-z][a-z0-9_ ]{0,44}$/i.test(key)) continue;
      const title=key.replaceAll("_"," ").replace(/^[a-z]/,c=>c.toUpperCase());
      const label=prefix ? prefix+" · "+title : title;
      if (detail && typeof detail==="object" && !Array.isArray(detail)) rows.push(...coverageEntries(detail,label,depth+1));
      else rows.push([label,valueLabel(detail)]);
      if (rows.length>=22) break;
    }
    return rows.slice(0,22);
  }
  function keyFor(item) {
    return JSON.stringify([item.demo_sha256,item.coverage_key,item.round_number,item.rule_key,item.target_tick]);
  }
  function groupItems(items) {
    const byPin=new Map(), groups=[];
    for (const item of items) {
      if (!count(item.target_tick) || !count(item.round_number) || item.round_number===0) {
        // With no exact tick, no two flags share a verified replay point.
        groups.push([item]);
        continue;
      }
      const pin=JSON.stringify([item.demo_sha256,item.round_number,item.target_tick]);
      if (!byPin.has(pin)) {
        byPin.set(pin,[]);
        groups.push(byPin.get(pin));
      }
      byPin.get(pin).push(item);
    }
    return groups;
  }
  function targetOf(item) {
    return {demo_sha256:item.demo_sha256,coverage_key:item.coverage_key,
      round_number:item.round_number,rule_key:item.rule_key,target_tick:item.target_tick};
  }
  function filename(kind,item) {
    const suffix = item ? leaf(item.filename).replace(/\.dem(?:\.zst)?$/i,"").replace(/[^a-z0-9. _-]/gi,"_").slice(0,74).trim()
      +" - "+item.demo_sha256.slice(0,8)+" - "+string(item.coverage_key,32).replace(/[^a-z0-9_-]/gi,"_") : "";
    return "CS2.AI - "+kind+(suffix?" - "+suffix:"")+".json";
  }
  function create({request,openReplay,openDatabase,openPage}) {
    const $=id=>document.getElementById(id);
    const view=$("tools-view"), queue=$("review-list"), auditDemo=$("audit-demo");
    // History follows the one shared workspace scrollport. The Tools page
    // itself no longer clips or independently scrolls its children.
    const scrollNode=$("workbench-canvas")||view;
    const pageNodes=[...view.querySelectorAll("[data-tools-page]")];
    const statuses={queue:$("review-status"),audit:$("audit-status"),diagnostics:$("tool-diagnostics-status"),verdict:$("audit-verdict-status")};
    const chips=[...view.querySelectorAll("[data-review-filter]")];
    const prev=$("review-prev"),next=$("review-next"),mapSelect=$("review-map"),hideToggle=$("review-hide-unaudited");
    const evidenceButton=$("audit-download-evidence"),findingsButton=$("audit-download-findings");
    const versions=$("audit-versions"),coverage=$("audit-coverage"),coverageHeading=$("audit-coverage-heading");
    let active=false, filter="unsure", mapName="", hideByTab={...hideDefault};
    let offset=0, nextOffset=null, queueVersion=0, auditVersion=0, diagVersion=0;
    let loadQueueAbort=null, replayAbort=null, activeJump=null, replayOrigin=null, loadedPage=null;
    let demos=[], metaReady=false, downloading=false, noteSerial=0;
    let page="hub", studio=null, catalogAbort=null;
    const on=name=>active&&page===name;
    const heading=()=>{const section=pageNodes.find(node=>node.dataset.toolsPage===page);
      return section?.querySelector("h2[tabindex]")||section||$("tools-heading");};
    // Drafts belong to an individual finding, never a visual group or a
    // history entry. Moving Back/Forward doesn't copy or rewind them.
    const notes=new Map(), expandedNotes=new Set(), saves=new Set();
    const createEl=(tag,cls="",label="")=>{
      const node=document.createElement(tag); if(cls)node.className=cls;if(label)node.textContent=label;return node;
    };
    const button=(label,cls="quiet")=>{const el=createEl("button",cls,label);el.type="button";return el;};
    const msg=(section,s)=>{statuses[section].textContent=s;};
    const errorText=(err,fallback)=>string(err?.message,420)||fallback;
    function displayDetails(dl,entries) {
      dl.replaceChildren(...entries.flatMap(([key,value])=>[createEl("dt","",key),createEl("dd","",value)]));
      dl.hidden=!entries.length;
    }
    function download(value,name) {
      const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+"\n"],{type:"application/json"}));
      const link=createEl("a");link.download=name;link.href=url;link.hidden=true;document.body.append(link);
      link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),2500);
    }
    async function exportVerdicts() {
      const data=await request("export-audit",{mode:"verdicts"});
      if (!Array.isArray(data?.review_labels)) throw new Error("No review export was returned.");
      download(data,filename("Review Verdicts"));
    }
    async function diagnose() {
      if(!on("diagnostics"))return;
      const version=++diagVersion;
      msg("diagnostics","Reading local counters…");
      try {
        const d=await request("diagnostics");
        if (!on("diagnostics") || version!==diagVersion) return;
        const rows=[["Parser calls this session",d.parser_calls_this_session],["Cache hits",d.cache_hits_this_session],
          ["Re-scouts",d.rescouts_this_session],["Team identifications this session",d.team_identifications_this_session],
          ["Database schema",d.schema_version]];
        const fmt=n=>n>0&&n<100000?"<0.1 MB":(n/1000000).toFixed(1)+" MB";
        displayDetails($("tool-diagnostics"),[...rows.map(([key,n])=>[key,count(n)?String(n):"Unavailable"]),
          ["Database size (including WAL)",count(d.total_db_bytes)?fmt(d.total_db_bytes):"Unavailable"]]);
        msg("diagnostics","");
      } catch(error) {if (active&&version===diagVersion) msg("diagnostics",errorText(error,"Could not read the local counters."));}
    }
    function setAuditActions() {
      for(const button of [evidenceButton,findingsButton]) button.disabled=downloading || !metaReady || !auditDemo.value;
    }
    function chooseDemos(nextDemos,truncated,inspect=undefined) {
      const prior=inspect===undefined ? demos[Number(auditDemo.value)-1] : inspect;
      demos=Array.isArray(nextDemos) ? nextDemos.filter(d=>d && sha.test(d.demo_sha256) && string(d.coverage_key,70)).slice(0,240) : [];
      const options=[createEl("option","","Choose saved analysis…")];options[0].value="";
      const labels=demos.map(demo=>root.BobbyLibrary.savedDemoLabel(demo));
      const resolve=demos.map((demo,index)=>{
        const label=labels[index].text;
        // Same demo may have a Pistols and Regulation analysis. Keep them
        // distinguishable without displaying raw coverage keys or a hash.
        if(labels.filter(other=>other.text===label).length<2)return label;
        const [mode,,overlay]=demo.coverage_key.split(":");
        const scope=mode==="pistols"?"Pistols":mode==="regulation"?"Regulation":"Saved scope";
        return label+" · "+scope+(overlay?" + callout overlay":"");
      });
      for(const [index,label] of resolve.entries()){
        const text=resolve.filter(other=>other===label).length>1?label+" · Analysis "+(index+1):label;
        const option=createEl("option","",text);
        option.value=String(index+1);option.title=labels[index].title;options.push(option);
      }
      auditDemo.replaceChildren(...options);
      auditDemo.disabled=!demos.length;
      if(prior){const position=demos.findIndex(d=>d.demo_sha256===prior.demo_sha256&&d.coverage_key===prior.coverage_key);if(position>=0)auditDemo.value=String(position+1);}
      auditDemo.title=auditDemo.selectedOptions[0]?.title||"";
      if(auditDemo.value) showMetadata();
      else {
        ++auditVersion;metaReady=false;setAuditActions();
        displayDetails(versions,[]);displayDetails(coverage,[]);coverageHeading.hidden=true;
        msg("audit",!demos.length ? "No saved analyses are available. Scout a demo from Home first." :
          truncated ? "Showing a limited list of saved analyses." : "");
      }
    }
    async function showMetadata() {
      auditDemo.title=auditDemo.selectedOptions[0]?.title||"";
      if(!on("inspector"))return;
      const entry=demos[Number(auditDemo.value)-1], seq=++auditVersion;
      metaReady=false;setAuditActions();
      displayDetails(versions,[]);displayDetails(coverage,[]);coverageHeading.hidden=true;
      if(!entry){msg("audit","");return;}
      msg("audit","Reading stored coverage…");
      try {
        const audit=await request("export-audit",{mode:"demo_payload",demo_sha256:entry.demo_sha256,coverage_key:entry.coverage_key,metadata_only:true});
        if(!on("inspector") || seq!==auditVersion) return;
        displayDetails(versions,[["Parser version",audit.parser_version],["Evidence version",audit.evidence_version],
          ["Rules version",audit.rules_version],["Coverage key",audit.coverage_key]].map(([k,v])=>[k,valueLabel(v)]));
        const detail=coverageEntries(audit.coverage_summary);
        displayDetails(coverage,detail);coverageHeading.hidden=!detail.length;
        msg("audit",detail.length?"":"Field coverage was not returned.");
        metaReady=true;setAuditActions();
      }catch(error){if(on("inspector")&&seq===auditVersion)msg("audit",errorText(error,"Could not inspect this saved analysis."));}
    }
    async function exportPart(part) {
      const entry=demos[Number(auditDemo.value)-1];
      if(!on("inspector") || !entry || !metaReady || downloading) return;
      downloading=true;setAuditActions();msg("audit","Preparing saved JSON…");
      try{
        const data=await request("export-audit",{mode:"demo_payload",demo_sha256:entry.demo_sha256,coverage_key:entry.coverage_key});
        const payload=data?.[part==="Evidence"?"parsed_evidence":"rule_findings"];
        if (!payload || typeof payload!=="object") throw new Error("This saved JSON payload is unavailable.");
        download(payload,filename(part,entry));msg("audit",part+" JSON ready.");
      }catch(error){msg("audit",errorText(error,"Could not export the saved JSON."));}
      finally {downloading=false;setAuditActions();}
    }
    function makeGroup(items) {
      const [first]=items,group=createEl("li","review-group");
      const head=createEl("div","review-group-head"), map=root.BobbyLibrary.mapMeta(first.map_name)?.label||"Unknown map";
      const details=[leaf(first.filename),
        count(first.round_number)&&first.round_number>0 ? "Round "+first.round_number : "Not recorded",
        count(first.target_tick) ? "Tick "+first.target_tick : "No recorded tick"];
      head.append(createEl("h4","",map),createEl("span","review-context",details.join(" · ")));
      const flags=createEl("ol","review-flags");
      flags.setAttribute("aria-label",map+" · "+details.join(" · "));
      flags.replaceChildren(...items.map(makeRow));
      group.append(head,flags);
      return group;
    }

    function makeRow(item) {
      const row=createEl("li","review-row"),key=keyFor(item);
      row.dataset.reviewKey=key;
      const rule=string(item.rule_key,60).split(":")[0];
      const side=["CT","T"].includes(item.side)?item.side:"";
      const flag=[rules[rule]||string(rule,32)||"Coverage review",side].filter(Boolean).join(" · ");
      const observedLabel=string(item.bobby_label,420)||"No recorded label";
      const flagLine=createEl("div","review-flag-line");
      flagLine.append(createEl("span","review-flag",flag),createEl("span","review-label",observedLabel));
      row.append(flagLine);
      const names=Array.isArray(item.flagged_players)?item.flagged_players.map(n=>string(n,80)).filter(Boolean).slice(0,10):[];
      if (rule==="lurk" && names.some(name=>!observedLabel.includes(name))) row.append(createEl("p","evidence-note","Flagged: "+names.join(", ")));
      row.append(createEl("p","evidence-note",string(item.reason,450)||""));
      const actions=createEl("div","tool-actions review-actions");
      row.append(actions);
      if(item.can_jump===true && count(item.target_tick)) {
        const jump=button("Jump to Replay","quiet review-jump");
        jump.addEventListener("click",async()=>{
          if(!on("review") || replayAbort) return;
          jump.disabled=true;
          const open=new AbortController();
          replayAbort=open;
          try {
            const replay=await request("review-queue",{action:"open",...targetOf(item)},{signal:open.signal});
            if (on("review") && !open.signal.aborted) {
              activeJump=key;
              replayOrigin=snapshot();
              openReplay(replay,item);
              leave({forReplay:true});
            }
          }catch(error){if(on("review")&&!open.signal.aborted){msg("queue",errorText(error,"That exact replay point is unavailable."));}}
          finally{
            if(replayAbort===open)replayAbort=null;
            jump.disabled=false;
            if(on("review")&&!open.signal.aborted&&jump.isConnected)jump.focus({preventScroll:true});
          }
        });
        actions.append(jump);
      } else actions.append(createEl("span","evidence-note","Exact replay point unavailable"));
      const selected=verdicts.find(([v])=>v===item.existing_verdict);
      if(item.reviewable!==true || !count(item.target_tick)) {
        if (selected) row.append(createEl("p","evidence-note","Saved verdict: "+selected[1]+(item.note?" · "+string(item.note,noteLength):"")));
        return row;
      }
      const status=createEl("span","tool-status");status.setAttribute("role","status");
      const wrap=createEl("div","review-note"),input=createEl("textarea","review-note-input");
      input.id="review-note-"+String(++noteSerial);wrap.id=input.id+"-wrap";
      const label=createEl("label","","Optional review note");label.htmlFor=input.id;
      input.maxLength=noteLength;input.rows=1;input.spellcheck=true;
      input.value=notes.get(key)??string(item.note,noteLength);
      const saveNote=button("Save note");
      saveNote.disabled=!selected || !notes.has(key);
      wrap.append(label,input,saveNote);
      const toggle=button("Add note","quiet review-note-toggle");
      toggle.setAttribute("aria-controls",wrap.id);
      function showNote(show,{remember=true,focus=false}={}) {
        wrap.hidden=!show;
        toggle.textContent=show ? "Hide note" : item.note ? "Show note" : "Add note";
        toggle.setAttribute("aria-expanded",String(show));
        if(remember) {
          if(show) expandedNotes.add(key);else expandedNotes.delete(key);
        }
        if(show&&focus)input.focus({preventScroll:true});
      }
      showNote(Boolean(item.note)||notes.has(key)||expandedNotes.has(key),{remember:false});
      toggle.onclick=()=>showNote(wrap.hidden,{focus:wrap.hidden});
      const buttons=[];
      async function save(verdict,trigger) {
        if(saves.has(key) || !on("review"))return;
        showNote(true);
        const note=input.value;
        saves.add(key);buttons.forEach(b=>b.disabled=true);saveNote.disabled=true;input.disabled=true;
        status.textContent="Saving verdict…";
        try{
          const payload=await request("review-save",{...targetOf(item),verdict,note});
          if(payload?.label?.verdict!==verdict) throw new Error("The local library did not confirm this verdict.");
          item.existing_verdict=verdict;
          item.note=string(payload.label.note ?? note,noteLength);
          if(!notes.has(key)||notes.get(key)===note)notes.delete(key);
          input.value=notes.get(key)??item.note;
          status.textContent="Saved: "+verdicts.find(([v])=>v===verdict)[1]+".";
        }catch(error){status.textContent=errorText(error,"Could not save the verdict.");}
        finally{
          saves.delete(key);input.disabled=false;
          saveNote.disabled=!item.existing_verdict || !notes.has(key);
          for(const b of buttons){b.disabled=false;b.setAttribute("aria-pressed",String(b.dataset.verdict===item.existing_verdict));}
          if(on("review")&&trigger.isConnected) (trigger.disabled ? input : trigger).focus({preventScroll:true});
        }
      }
      for(const [value,label] of verdicts){
        const verdictButton=button(label);verdictButton.dataset.verdict=value;
        verdictButton.setAttribute("aria-pressed",String(value===item.existing_verdict));
        verdictButton.onclick=()=>save(value,verdictButton);buttons.push(verdictButton);actions.append(verdictButton);
      }
      actions.append(toggle);
      input.oninput=()=>{
        if(input.value===string(item.note,noteLength))notes.delete(key);else notes.set(key,input.value);
        saveNote.disabled=!item.existing_verdict || !notes.has(key);
      };
      saveNote.onclick=()=>{if(item.existing_verdict)save(item.existing_verdict,saveNote);};
      row.append(wrap,status);
      return row;
    }

    function putMaps(maps=[]) {
      const found=new Map(Array.isArray(maps) ? maps.filter(m=>knownMaps.has(m?.map_name)).map(m=>[m.map_name,m]) : []);
      const options=[createEl("option","","All maps")];
      options[0].value="";
      for(const base of defaultMaps) {
        const audited=found.get(base.map_name)?.audited??base.audited;
        const option=createEl("option","",base.label+(audited ? "" : " · Unaudited"));
        option.value=base.map_name;options.push(option);
      }
      mapSelect.replaceChildren(...options);
      mapSelect.value=mapName;
    }
    function syncFilters() {
      for(const b of chips)b.setAttribute("aria-pressed",String(b.dataset.reviewFilter===filter));
      mapSelect.value=mapName;
      hideToggle.checked=hideByTab[filter];
    }
    function pageKey(at=offset) {
      return JSON.stringify([filter,mapName,hideByTab[filter],at]);
    }
    function snapshot() {
      const selected=demos[Number(auditDemo.value)-1];
      const focused=document.activeElement;
      const flag=focused?.closest(".review-row")?.dataset.reviewKey;
      const hubCard=focused?.closest("[data-open-tool]")?.id;
      return {page,filter,mapName,hideByTab:{...hideByTab},offset,scrollTop:scrollNode.scrollTop,
        cardKey:(replayAbort&&activeJump)||flag||activeJump,hubCard,
        auditChoice:selected ? {demo_sha256:selected.demo_sha256,coverage_key:selected.coverage_key}:null};
    }
    function restoreSpot(state) {
      if(!state||!active)return;
      const previous=on("review") ? [...queue.querySelectorAll(".review-row")].find(row=>row.dataset.reviewKey===state.cardKey) : null;
      const hub=on("hub") && state.hubCard && $(state.hubCard);
      if(!document.querySelector("dialog[open]"))
        (previous?.querySelector(".review-jump")||hub||heading()).focus({preventScroll:true});
      if(Number.isFinite(state.scrollTop)&&state.scrollTop>=0)scrollNode.scrollTop=state.scrollTop;
    }
    async function loadCatalog(state=null) {
      catalogAbort?.abort();
      const run=new AbortController();
      catalogAbort=run;
      metaReady=false;
      auditDemo.disabled=true;
      setAuditActions();
      msg("audit","Reading saved analyses…");
      try {
        // The existing audit catalog includes v1 and v2 saved payloads. It
        // is not subject to the Review Queue's per-map and unaudited filters.
        const result=await request("review-queue",{filter:"reviewed",offset:0,limit:1},{signal:run.signal});
        if(!on("inspector")||run.signal.aborted)return;
        if(!Array.isArray(result?.demos))throw new Error("The local library did not return saved analyses.");
        chooseDemos(result.demos,result.demos_truncated===true,state?.auditChoice);
        restoreSpot(state);
      } catch(error) {
        if(on("inspector")&&!run.signal.aborted){
          ++auditVersion;
          demos=[];auditDemo.replaceChildren(createEl("option","","Saved analyses unavailable"));
          displayDetails(versions,[]);displayDetails(coverage,[]);coverageHeading.hidden=true;
          msg("audit",errorText(error,"Could not read the saved analyses."));
          restoreSpot(state);
        }
      } finally {if(catalogAbort===run)catalogAbort=null;}
    }
    async function loadQueue(where=0, restore=null) {
      if (!on("review")) return;
      loadQueueAbort?.abort();
      const run=new AbortController(),seq=++queueVersion, pendingKey=pageKey(where);
      loadQueueAbort=run;
      prev.hidden=next.hidden=true;
      queue.setAttribute("aria-busy","true");msg("queue","Reading saved findings…");
      try{
        const result=await request("review-queue",{filter,offset:where,limit:pageSize,
          hide_unaudited:hideByTab[filter],...(mapName?{map_name:mapName}:{})},{signal:run.signal});
        if(!on("review") || seq!==queueVersion || run.signal.aborted)return;
        if(!Array.isArray(result?.items))throw new Error("The local library did not return review rows.");
        const items=result.items.filter(d=>d&&sha.test(d.demo_sha256)&&typeof d.rule_key==="string").slice(0,pageSize);
        loadedPage=pendingKey;offset=where;nextOffset=count(result.next_offset)&&result.next_offset>offset?result.next_offset:null;
        queue.replaceChildren(...groupItems(items).map(makeGroup));
        prev.hidden=!offset;next.hidden=nextOffset===null;
        putMaps(result.maps);
        const total=count(result.total_count)?result.total_count:null;
        const any=items.length+" "+(items.length===1?"finding":"findings")+" on this page";
        const empty=mapName||(!items.length&&total>0) ? "No findings match on this page." :
          filter==="reviewed"?"No verdicts match these filters.":filter==="lurk"?"No lurk calls match these filters.":"No unsure or partial findings match these filters.";
        const message=items.length ? any+(total===null?".":" · "+total+" matching.") : empty;
        const unreadable=count(result.unreadable_count)&&result.unreadable_count>0
          ? " "+result.unreadable_count+" saved "+(result.unreadable_count===1?"analysis could":"analyses could")+" not be read." : "";
        msg("queue",message+unreadable+(result.truncated===true?" This queue is limited to the newest saved analyses.":""));
        restoreSpot(restore);
      }catch(error){
        if(on("review")&&seq===queueVersion&&!run.signal.aborted){loadedPage=null;queue.replaceChildren();
          msg("queue",errorText(error,"The review queue is unavailable."));restoreSpot(restore);}
      }finally{if(seq===queueVersion){queue.removeAttribute("aria-busy");loadQueueAbort=null;}}
    }
    function enter({returning=false,snapshot:provided=null,page:destination="hub"}={}) {
      const state=provided||(returning?replayOrigin:null);
      const nextPage=state?.page||destination;
      page=Object.hasOwn(toolTitles,nextPage)?nextPage:"hub";
      active=true;
      for(const section of pageNodes)section.hidden=section.dataset.toolsPage!==page;
      scrollNode.scrollTop=0;
      if(page==="studio") {
        const mount=$("tactical-studio");
        if(!studio&&root.BobbyStudio?.attach) studio=root.BobbyStudio.attach(mount,{request});
        if(studio) studio.activate();
        else if(!mount.childElementCount) mount.append(createEl("p","evidence-note","Tactical Studio is unavailable in this preview."));
      }
      heading().focus({preventScroll:true});
      if(page==="review") {
        if(state) {
          filter=filters.includes(state.filter)?state.filter:"unsure";
          mapName=knownMaps.has(state.mapName)?state.mapName:"";
          hideByTab=Object.fromEntries(filters.map(f=>[f,typeof state.hideByTab?.[f]==="boolean"?state.hideByTab[f]:hideDefault[f]]));
          offset=count(state.offset)?state.offset:0;activeJump=state.cardKey||null;
        }
        syncFilters();
        if(state&&loadedPage===pageKey()) {
          prev.hidden=!offset;next.hidden=nextOffset===null;
          restoreSpot(state);
        } else loadQueue(offset,state);
      } else if(page==="inspector") {
        loadCatalog(state);
      } else {
        if(page==="diagnostics")diagnose();
        restoreSpot(state);
      }
    }
    function leave({forReplay=false}={}) {
      active=false;
      loadQueueAbort?.abort();
      catalogAbort?.abort();
      ++auditVersion;
      ++diagVersion;
      if (!forReplay) replayAbort?.abort();
      if(page==="studio")studio?.deactivate();
    }
    function refresh() {
      // Settings maintenance changes the cache but does not navigate or
      // modify the current history entry.
      loadedPage=null;
      if(on("review"))loadQueue(0,snapshot());
      else if(on("inspector"))loadCatalog(snapshot());
      else if(on("diagnostics"))diagnose();
      else if(on("studio") && studio) {studio.deactivate();studio.activate();}
    }
    function changedFilters() {
      replayAbort?.abort();
      offset=0;activeJump=null;loadedPage=null;queue.replaceChildren();
      syncFilters();loadQueue(0);
    }
    putMaps();
    for(const card of view.querySelectorAll("[data-open-tool]"))card.onclick=()=>openPage(card.dataset.openTool);
    for(const chip of chips)chip.onclick=()=>{
      const chosen=chip.dataset.reviewFilter;
      if(!filters.includes(chosen)||chosen===filter) return;
      filter=chosen;changedFilters();
    };
    mapSelect.onchange=()=>{mapName=knownMaps.has(mapSelect.value)?mapSelect.value:"";changedFilters();};
    hideToggle.onchange=()=>{hideByTab[filter]=hideToggle.checked;changedFilters();};
    prev.onclick=()=>{replayAbort?.abort();activeJump=null;loadQueue(Math.max(0,offset-pageSize));};
    next.onclick=()=>{if(nextOffset!==null){replayAbort?.abort();activeJump=null;loadQueue(nextOffset);}};
    $("review-refresh").onclick=()=>loadQueue(offset);
    auditDemo.onchange=showMetadata;
    evidenceButton.onclick=()=>exportPart("Evidence");
    findingsButton.onclick=()=>exportPart("Findings");
    $("tool-diagnostics-refresh").onclick=diagnose;
    $("tools-database").onclick=openDatabase;
    $("audit-download-verdicts").onclick=async()=>{
      const btn=$("audit-download-verdicts");
      btn.disabled=true;msg("verdict","Preparing review verdicts…");
      try{await exportVerdicts();msg("verdict","Review verdicts JSON ready.");}
      catch(error){msg("verdict",errorText(error,"Could not export review verdicts."));}
      finally{btn.disabled=false;if(on("diagnostics")&&document.activeElement===document.body)btn.focus();}
    };
    return {enter,leave,snapshot,refresh,exportVerdicts,diagnose,currentPage:()=>page,title:()=>toolTitles[page]};
  }
  root.BobbyTools=Object.freeze({create});
})(typeof window==="object" ? window : globalThis);
