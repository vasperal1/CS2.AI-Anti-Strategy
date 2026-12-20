/* Local Tactical Studio. It never asks the library to open a demo file. */
(function (win) {
  "use strict";
  const mounted = new WeakMap();
  let sharedImporter=null;
  const beats=new Map([["opening","Opening"],["mid_round","Mid-Round"],["commit_execute","Commit / Execute"],
    ["post_plant","Post-Plant"],["retake","Retake"]]);
  const catalogCategories=new Set(["t","ct","post_plant","exclusion"]);
  const postBeats=new Set(["post_plant","retake"]);
  const prettyKey=key=>String(key).split("_").filter(Boolean).map(word=>word[0].toUpperCase()+word.slice(1)).join(" ");
  function codebookEntries(raw) {
    if(!raw || typeof raw!=="object" || Array.isArray(raw))return [];
    const values=Object.entries(raw);
    return values.length<=128?values.filter(([key,item])=>/^[a-z][a-z0-9_]{0,47}$/.test(key) &&
      item && catalogCategories.has(item.category) && typeof item.label==="string" && item.label.trim().length>0 &&
      item.label.length<=64 && typeof item.definition==="string" && item.definition.trim().length>0 && item.definition.length<=420):[];
  }
  const sides=new Set(["T","CT","BOTH"]);
  const recentKey="cs2ai.studio.recentTags.v1";
  const tagKey=text=>text.toLowerCase();
  function tagText(value) {
    if(typeof value!=="string")return "";
    const text=value.trim().normalize("NFC");
    return text.length<=40 && /^[\p{L}\p{M}\p{N} ._’'()+#&-]+$/u.test(text) ? text : "";
  }
  function tagsUnique(values) {
    const known=new Set();
    return values.map(tagText).filter(tag=>{
      const key=tagKey(tag);
      if(!key || known.has(key))return false;
      known.add(key);return true;
    });
  }
  function recentTags() {
    try {
      const raw=win.localStorage.getItem(recentKey);
      if(!raw || raw.length>1800)return [];
      const parsed=JSON.parse(raw);
      return Array.isArray(parsed)?tagsUnique(parsed.slice(0,12)):[];
    } catch {return [];}
  }
  const markerNames = {gold:"Gold marker (T)",blue:"Blue marker (CT)"};
  const inkTools=new Set(["freehand","arrow","circle"]);
  const validHash = value => typeof value==="string" && /^[a-f0-9]{64}$/.test(value);
  const integer = value => Number.isSafeInteger(value) && value>=0;
  const isRound = value => integer(value) && value>=1 && value<=24;
  const copy = value => JSON.parse(JSON.stringify(value));
  const cmp = (a,b) => a.tick-b.tick || a.id-b.id;
  function node(tag, text="", attrs={}) {
    const item=document.createElement(tag);
    item.textContent=text;
    for(const [key,value] of Object.entries(attrs)) item.setAttribute(key,String(value));
    return item;
  }
  function button(id,text,cb,attrs={}) {
    const item=node("button",text,{...(id?{id}:{}),type:"button",...attrs});
    item.addEventListener("click",cb);
    return item;
  }
  function choice(select,value,text,title=null) {
    select.append(node("option",text,{value,...(title?{title}:{})}));
  }
  function field(text,input) {const label=node("label",text,{"class":"studio-field"});label.append(input);return label;}
  function errorText(error,fallback) {return typeof error?.message==="string" && error.message ? error.message : fallback;}
  function tlabel(seconds) {return "+ " + seconds.toFixed(2).replace(/0$/,"").replace(/\.0$/,"") + " s";}
  function annotationPlayers(row) {
    // An explicit empty list is a cleared selection, not a legacy pin.
    const candidates=Array.isArray(row.players)?row.players:(row.player_id?[row]:[]);
    const known=new Set();
    return candidates.filter(p=>{
      if(typeof p?.player_id!=="string" || !p.player_id || known.has(p.player_id))return false;
      known.add(p.player_id);return true;
    });
  }
  function fresh() {return {tick:null,id:null,side:"T",beat:null,labels:new Set(),exclusions:new Set(),customTags:new Set(),
    players:new Set(),note:"",radius:5,strokes:[]};}

  function attach(root,{request} = {}) {
    if (!root || typeof request!=="function") throw new TypeError("Tactical Studio requires its local library.");
    if (mounted.has(root)) return mounted.get(root);
    const demoSelect=node("select","",{id:"studio-demo"});
    const roundSelect=node("select","",{id:"studio-round"});
    const mapFilter=node("select","",{id:"studio-demo-map-filter"});
    const selectedMatch=node("span","",{id:"studio-selected-match",class:"studio-selected-match",role:"status",hidden:""});
    const matchText=node("span","",{class:"studio-selected-match-name"});
    const mapBadge=node("span","",{id:"studio-selected-map",class:"studio-map-badge"});
    selectedMatch.append(matchText,mapBadge);
    const nextRound=button("studio-next-round","Next Round →",()=>{
      const candidate=nextEligibleRound();
      if(candidate!=null)changeRound(candidate);
    });
    const sprintButton=button("studio-next-unlabeled-pistol","Next Unlabeled Pistol →",nextPistol);
    const sprintProgress=node("span","",{id:"studio-pistol-progress",role:"status"});
    const sprintFeedback=node("p","",{id:"studio-sprint-status",class:"studio-muted",role:"status"});
    const sideSelect=node("select","",{id:"studio-side","aria-label":"Annotation side"});
    const verdictSide=node("select","",{id:"studio-verdict-side","aria-label":"Round call side"});
    const tactic=node("select","",{id:"studio-primary-tactic"});
    const roundSummary=node("input","",{id:"studio-round-summary",type:"text",maxlength:240,placeholder:"e.g. 3 A, 2 Mid → A Split",title:"Write the formation first, then the tactic (optional)."});
    const roundCallFeedback=node("p","",{id:"studio-verdict-state",role:"status",class:"studio-muted"});
    const datasetSet=node("select","",{id:"studio-dataset-set"});
    const humanSet=node("select","",{id:"studio-dataset-human"});
    const humanField=field("Human baseline",humanSet);
    const datasetScope=node("div","",{class:"studio-dataset-scope",hidden:""});
    const datasetInfo=node("p","",{id:"studio-dataset-status",class:"studio-muted",role:"status"});
    const reviewStatus=node("span","",{id:"studio-dataset-review-status",class:"studio-timeline-pill",role:"status",hidden:""});
    const reviewButton=button("studio-dataset-sign-off","Sign off on verdict…",signOffOnVerdict,{class:"quiet",hidden:""});
    const reviewFeedback=node("p","",{id:"studio-dataset-review-feedback",class:"studio-muted",role:"status"});
    const refreshFeedback=node("p","",{id:"studio-refresh-feedback",class:"studio-muted",role:"status"});
    const datasetCall=node("p","",{id:"studio-dataset-round-call",class:"studio-muted",hidden:""});
    const datasetDiff=node("span","",{id:"studio-dataset-diff",class:"studio-timeline-pill",role:"status",hidden:""});
    const roundCall=node("section","",{class:"studio-round-call","aria-labelledby":"studio-verdict-title"});
    const customInput=node("input","",{id:"studio-custom-tag",type:"text",maxlength:40,placeholder:"+ Add tag","aria-label":"Custom tag"});
    const customFeedback=node("p","",{id:"studio-custom-status",role:"status",class:"studio-muted"});
    const customPills=node("div","",{class:"studio-structure-pills","aria-label":"Recent custom tags"});
    const playersPanel=node("div","",{id:"studio-players",class:"studio-player-picker",role:"group","aria-labelledby":"studio-players-label"});
    const playersLabel=node("span","Players (optional)",{id:"studio-players-label"});
    const playersCount=node("span","",{id:"studio-player-count",class:"studio-muted",role:"status"});
    const playerGroups=node("div","",{class:"studio-player-groups"});
    const visibility=node("input","",{id:"studio-window",type:"number",min:0,max:15,step:1,value:5});
    const note=node("input","",{id:"studio-note",type:"text",maxlength:240,placeholder:"Why did you make this call?"});
    const exportScope=node("select","",{id:"studio-export-scope"});
    const omitNotes=node("input","",{id:"studio-export-omit-notes",type:"checkbox"});
    const status=node("p","",{id:"studio-status",role:"status","aria-live":"polite"});
    const scopeNote=node("p","",{id:"studio-scope-status",class:"studio-muted",role:"status"});
    const selectionInfo=node("p","",{id:"studio-anchor",class:"studio-muted"});
    const timeline=node("ul","",{id:"studio-timeline",class:"studio-timeline"});
    const replay=node("div","",{id:"studio-viewer"});
    const canvas=node("canvas","",{id:"studio-canvas",class:"studio-canvas","aria-hidden":"true",hidden:""});
    const grid=node("div","",{class:"studio-grid"});
    const board=node("div","",{class:"studio-board"});
    const form=node("div","",{class:"studio-inspector"});
    const markerStrip=node("div","",{class:"studio-controls studio-marker-controls",role:"group","aria-label":"Replay markers"});
    const tagButtons=[],beatButtons=[],exclusionButtons=[];
    let verdicts=[],verdictEdits=new Map(),recent=recentTags(),customSignature="",tacticSignature="";
    let codebookLoaded=false;
    const labelSet=new Map(), exclusionSet=new Map();
    const scopedTag=(key,side)=>!codebookLoaded || labelSet.get(key)?.category==="post_plant" ||
      (labelSet.has(key) && (side==="BOTH" || labelSet.get(key).category===side.toLowerCase()));
    const matchesBuilt=name=>[...labelSet,...exclusionSet].some(([id,item])=>
      tagKey(id)===tagKey(name)||tagKey(item.label)===tagKey(name));
    const codebookFeedback=node("p","",{class:"studio-muted",id:"studio-codebook-status",role:"status"});
    let datasetsEnabled=false, datasetRows=[], selectedSet="", baselineSet="", overlay=null, overlaySeq=0;
    let overlayLoading=false, datasetLoad=0, refreshBusy=false, reviewBusy=false, demoMapFilter="";
    let active=false,catalog=[],selected="",entry=null,rounds=[],round=null,lastNumber=null,records=[],reportKey="";
    let annotationCounts=null,sprintBusy=false,sprintRequest=0,sprintOperation=0;
    let viewHandle=null,frame=null,tick=null,pen=null,inkColor="gold",tool="freehand",gesture=null,draft=fresh(),volume=0;
    let stateVersion=0,loadToken=0,pending=false,exporting=false,reading=false,blobUrl=null;
    let ctrl=null;
    const noRoster=[];
    let chipRoster=null,chipNumbers=null,playerById=new Map(),playerChips=[];
    const setStatus = text => {status.textContent=text;};
    let visibleTip=null,tipTimer=0,tipFrame=0;
    const tooltipNodes=[];
    function hideDefinition() {
      win.clearTimeout(tipTimer);tipTimer=0;
      if(visibleTip)visibleTip.tip.hidden=true;
      visibleTip=null;
    }
    function placeDefinition() {
      tipFrame=0;
      if(!visibleTip)return;
      const {owner,tip}=visibleTip, button=owner.getBoundingClientRect();
      const width=document.documentElement.clientWidth,height=document.documentElement.clientHeight;
      if(!active || !owner.isConnected || !button.width || !button.height ||
          button.bottom<0 || button.top>height || button.right<0 || button.left>width) {
        hideDefinition();return;
      }
      const edge=8,pad=6;
      tip.style.maxWidth=Math.max(0,Math.min(344,width-edge*2))+"px";
      const measured=tip.getBoundingClientRect();
      const left=Math.max(edge,Math.min(width-measured.width-edge,button.left+(button.width-measured.width)/2));
      const above=button.top-pad-measured.height;
      const desired=above>=edge?above:button.bottom+pad;
      const top=Math.max(edge,Math.min(height-measured.height-edge,desired));
      tip.style.left=left+"px";tip.style.top=top+"px";
      tip.style.visibility="";
    }
    function scheduleDefinition() {if(visibleTip && !tipFrame)tipFrame=win.requestAnimationFrame(placeDefinition);}
    function wireDefinition(owner,key,value) {
      const tip=node("span",value,{id:"studio-tag-definition-"+key,role:"tooltip",class:"studio-tag-tooltip",hidden:""});
      tooltipNodes.push(tip);document.body.append(tip);
      owner.setAttribute("aria-describedby",tip.id);
      const target={owner,tip};
      const show=(keyboard=false)=>{
        if(!active)return;
        // Focusing a tag can scroll another pill under a stationary pointer.
        // A pointer-enter from that scroll must not steal keyboard focus help.
        const focused=document.activeElement;
        if(!keyboard && focused!==owner && focused?.matches("[data-studio-tag]:focus-visible,[data-studio-exclusion]:focus-visible"))return;
        if(visibleTip!==target){hideDefinition();visibleTip=target;}
        win.clearTimeout(tipTimer);tipTimer=0;
        // Measure the tooltip without exposing its pre-positioned (0, 0)
        // box while keyboard focus finishes scrolling the tag into view.
        tip.style.visibility=keyboard?"hidden":"";
        tip.hidden=false;
        if(keyboard)scheduleDefinition();else placeDefinition();
      };
      const close=()=>{
        if(visibleTip!==target)return;
        win.clearTimeout(tipTimer);
        tipTimer=win.setTimeout(()=>{
          if(visibleTip===target && document.activeElement!==owner && !owner.matches(":hover") && !tip.matches(":hover"))
            hideDefinition();
        },125);
      };
      owner.addEventListener("focus",()=>show(true));owner.addEventListener("blur",close);
      owner.addEventListener("pointerenter",event=>{if(event.pointerType!=="touch")show();});
      owner.addEventListener("pointerleave",close);
      tip.addEventListener("pointerenter",()=>show());tip.addEventListener("pointerleave",close);
    }
    win.addEventListener("scroll",scheduleDefinition,true);
    win.addEventListener("resize",scheduleDefinition);
    document.addEventListener("keydown",event=>{
      if(active && visibleTip && event.key==="Escape") {
        event.preventDefault();hideDefinition();
      }
    });

    const undo=button("studio-undo","Undo stroke",()=>{
      if(draft.strokes.length){cancelGesture();draft.strokes.pop();if(!dirty())draft.tick=null;update();}
    },{"aria-keyshortcuts":"Control+Z"});
    const clear=button("studio-clear","Clear strokes",()=>{
      draft.strokes=[];cancelGesture();if(!dirty())draft.tick=null;update();
    });
    const move=button("studio-aim","Select players",()=>{pen=null;cancelGesture();update();},
      {"aria-pressed":"true","aria-keyshortcuts":"5"});
    const clearPlayers=button("studio-clear-players","Clear",()=>{
      if(pending)return;
      draft.players.clear();if(!dirty())draft.tick=null;
      update();
    },{"aria-label":"Clear selected players"});
    const playersBar=node("div","",{class:"studio-player-bar"});
    playersBar.append(playersLabel,playersCount,clearPlayers);
    playersPanel.append(playersBar,playerGroups);
    const pens=Object.entries(markerNames).map(([color,name])=>button("",name,event=>{
      chooseInk("freehand",color,event,pen===color && tool==="freehand");
    },{"data-studio-marker":color,"aria-pressed":"false","aria-keyshortcuts":color==="gold"?"1":"2"}));
    const shapeButtons=[["arrow","Arrow","3"],["circle","Circle / Zone","4"]].map(([shape,label,key])=>
      button("studio-"+shape,label,event=>chooseInk(shape,inkColor,event),
        {"data-studio-tool":shape,"aria-pressed":"false","aria-keyshortcuts":key}));
    markerStrip.append(...pens,...shapeButtons,undo,clear,move);
    function chooseInk(kind,color,event,toggle=false) {
      cancelGesture();tool=kind;inkColor=color;pen=toggle?null:color;update();
      if(pen && event.detail>0)frame?.slot.focus({preventScroll:true});
    }

    const save=button("studio-save","Save annotation",saveAnnotation,{"aria-keyshortcuts":"Control+Enter"});
    const reset=button("studio-cancel-edit","Reset draft",()=>{
      draft=fresh();cancelGesture();syncForm();setStatus("");update();
    });
    const exportBtn=button("studio-export","Export Training Pack (JSON)",exportPack);
    const nativeSave=button("studio-save-folder","Save JSON to folder",saveNative,{hidden:""});
    const download=node("a","Download JSON",{id:"studio-download",hidden:"",download:"CS2.AI - Tactical Studio Training Pack.json"});
    const copied=node("textarea","",{id:"studio-json",readonly:"",rows:6,spellcheck:"false","aria-label":"Training pack JSON"});
    const selectJson=button("studio-select-json","Select JSON",()=>{copied.focus();copied.select();});
    const exportPreview=node("details","",{id:"studio-export-preview",hidden:""});
    exportPreview.append(node("summary","Export JSON preview"),node("p","If your desktop window blocks the download, select the JSON and copy it manually.",{class:"studio-muted"}),selectJson,copied);
    choice(exportScope,"demo","Current demo");choice(exportScope,"all","All annotated rounds");
    choice(sideSelect,"T","T side");choice(sideSelect,"CT","CT side");choice(sideSelect,"BOTH","Both sides");

    const scope=node("div","",{class:"studio-scope",role:"group","aria-label":"Tactical Studio replay scope"});
    const sprintBar=node("div","",{class:"studio-sprint-nav"});
    sprintBar.append(sprintButton,sprintProgress);
    const demoField=field("Saved demo",demoSelect);
    demoField.classList.add("studio-demo-field");
    const mapField=field("Map",mapFilter);
    mapField.classList.add("studio-map-filter-field");
    scope.append(demoField,field("Round",roundSelect),nextRound,sprintBar,mapField,selectedMatch);
    const importDialog=document.getElementById("studio-import-dialog");
    const importOpen=button("studio-import-open","Import JSON",()=>openDatasetImporter(request,importOpen),{class:"quiet"});
    importOpen.hidden=!importDialog;
    document.addEventListener("cs2ai-datasets-changed",loadDatasetSets);
    const toolbar=node("div","",{class:"studio-toolbar"});
    toolbar.append(node("h2","Tactical Studio"),scope,importOpen);
    datasetScope.append(field("Annotation set",datasetSet),humanField,datasetInfo,reviewStatus,reviewButton,reviewFeedback);
    const tags=node("div","",{class:"studio-palette"});
    const postTags=node("div","",{class:"studio-tag-group","data-studio-palette":"post_plant",hidden:""});
    const beatRow=node("div","",{class:"studio-structure-pills",role:"group","aria-label":"Beat / phase"});
    for (const [id,label] of beats) {
      const item=button("",label,()=>{
        if(draft.beat===id)draft.beat=null;
        else if(anchor())draft.beat=id;
        if(!dirty())draft.tick=null;
        update();
      },{"data-studio-beat":id,"aria-pressed":"false"});
      beatButtons.push(item);beatRow.append(item);
    }
    const notRow=node("div","",{class:"studio-structure-pills",role:"group","aria-label":"Exclusions (NOT)"});
    const addTag=button("studio-add-tag","+",addCustomTag,{"aria-label":"Add custom tag"});
    const customEntry=node("div","",{class:"studio-custom-entry"});
    customEntry.append(customInput,addTag);
    const saveCall=button("studio-save-round-call","Save Round Call",saveVerdict);
    choice(verdictSide,"T","T side");choice(verdictSide,"CT","CT side");choice(verdictSide,"BOTH","Both sides");
    const callFields=node("div","",{class:"studio-round-call-fields"});
    callFields.append(field("Side",verdictSide),field("Primary Tactic",tactic));
    const summaryField=field("Round Summary",roundSummary);
    roundCall.append(node("h3","Overall Round Call",{id:"studio-verdict-title"}),datasetDiff,callFields,
      summaryField,saveCall,datasetCall,roundCallFeedback);
    const controls=node("div","",{class:"studio-controls"});
    controls.append(save,reset);
    form.append(roundCall,node("h3","Annotation inspector"),selectionInfo,
      node("p","Beat / phase",{class:"studio-section-label"}),beatRow,field("Side",sideSelect),tags,codebookFeedback,
      node("p","Exclusions (NOT)",{class:"studio-section-label"}),notRow,
      node("p","Custom tags",{class:"studio-section-label"}),customEntry,customPills,customFeedback,
      playersPanel,field("Short note (optional)",note),field("Marker visibility ± seconds",visibility),controls);
    const timelineTitle=node("h3","Round annotations");
    board.append(markerStrip,replay,timelineTitle,timeline);
    grid.append(board,form);
    const exportBar=node("div","",{class:"studio-export"});
    const omitField=node("label","Exclude notes",{class:"studio-export-notes"});omitField.prepend(omitNotes);
    exportBar.append(field("Export scope",exportScope),omitField,exportBtn,nativeSave,download);
    root.replaceChildren(toolbar,sprintFeedback,scopeNote,datasetScope,refreshFeedback,grid,exportBar,
      node("p","Export uses aliases and removes known names, paths, and IDs. Free-text notes can still identify people. Nothing is uploaded.",{class:"studio-muted"}),exportPreview,status);

    function populateCodebook(known) {
      hideDefinition();for(const old of tooltipNodes.splice(0))old.remove();
      labelSet.clear();exclusionSet.clear();tagButtons.length=0;exclusionButtons.length=0;
      tags.replaceChildren();postTags.replaceChildren();notRow.replaceChildren();
      const sections=new Map([
        ["t",node("div","",{class:"studio-tag-group","data-studio-palette":"T"})],
        ["ct",node("div","",{class:"studio-tag-group","data-studio-palette":"CT"})],
        ["post_plant",postTags],["exclusion",notRow]
      ]);
      for(const [category,title] of [["t","T-side tags"],["ct","CT-side tags"],["post_plant","Post-Plant tags"]])
        sections.get(category).append(node("span",title,{class:"studio-muted"}));
      tags.append(sections.get("t"),sections.get("ct"),postTags);
      for(const [key,item] of known) {
        const isExclusion=item.category==="exclusion";
        const store=isExclusion?exclusionSet:labelSet;
        store.set(key,item);
        const pill=button("",(isExclusion?"✕ ":"")+item.label,()=>{
          if(pill.getAttribute("aria-disabled")==="true")return;
          const selected=isExclusion?draft.exclusions:draft.labels;
          if(selected.has(key))selected.delete(key);
          else if(anchor())selected.add(key);
          if(!dirty())draft.tick=null;
          update();
        },{[isExclusion?"data-studio-exclusion":"data-studio-tag"]:key,
          ...(item.category==="t"||item.category==="ct"?{"data-side":item.category.toUpperCase()}:{}),
          "aria-pressed":"false"});
        wireDefinition(pill,key,item.definition);
        (isExclusion?exclusionButtons:tagButtons).push(pill);
        sections.get(item.category).append(pill);
      }
      tacticSignature="";
      codebookLoaded=true;codebookFeedback.textContent="";
      showTimeline();update();
    }
    async function loadCodebook(guard) {
      if(codebookLoaded)return;
      codebookFeedback.textContent="Reading the local tactical codebook…";
      try {
        const res=await request("studio-codebook",{}), known=codebookEntries(res?.codebook);
        if(!active || guard!==stateVersion)return;
        if(!known.length)throw new Error("The tactical codebook was not returned.");
        populateCodebook(known);
      }catch(error){
        if(active && guard===stateVersion)codebookFeedback.textContent=
          errorText(error,"Built-in tag definitions are unavailable. Saved annotations can still be read.");
      }
    }

    function dirty() {return draft.id!=null || !!(draft.beat || draft.labels.size || draft.exclusions.size ||
      draft.customTags.size || draft.players.size || draft.note.trim() || draft.strokes.length);}
    function rememberTag(tag) {
      recent=tagsUnique([tag,...recent]).slice(0,12);
      try {win.localStorage.setItem(recentKey,JSON.stringify(recent));} catch {}
    }
    function addCustomTag() {
      if(addTag.disabled)return;
      const tag=tagsUnique([customInput.value])[0];
      if(!tag){customFeedback.textContent="Use a short label without paths or markup.";return;}
      if(matchesBuilt(tag) && !recent.some(value=>tagKey(value)===tagKey(tag))){
        customFeedback.textContent="That tag is built in. Select it from the codebook pills.";return;
      }
      const exists=[...draft.customTags].find(value=>tagKey(value)===tagKey(tag));
      if(exists){customInput.value="";customFeedback.textContent="This tag is already selected.";update();return;}
      if(draft.customTags.size>=8){customFeedback.textContent="Select up to eight custom tags per annotation.";return;}
      if(!anchor())return;
      draft.customTags.add(tag);rememberTag(tag);
      customInput.value="";customFeedback.textContent="";update();
      customInput.focus({preventScroll:true});
    }
    function showCustomTags(editable) {
      const shown=tagsUnique([...recent,...draft.customTags]), signature=JSON.stringify(shown);
      if(signature!==customSignature) {
        const priorFocus=customPills.contains(document.activeElement)?document.activeElement.dataset.studioCustomTag:null;
        customSignature=signature;customPills.replaceChildren();
        for(const name of shown)customPills.append(button("",name,()=>{
          const existing=[...draft.customTags].find(value=>tagKey(value)===tagKey(name));
          if(existing)draft.customTags.delete(existing);
          else if(draft.customTags.size<8 && anchor()){draft.customTags.add(name);rememberTag(name);}
          if(!dirty())draft.tick=null;
          customFeedback.textContent="";update();
        },{"data-studio-custom-tag":name,"aria-pressed":"false"}));
        if(priorFocus) [...customPills.children].find(item=>item.dataset.studioCustomTag===priorFocus)?.focus({preventScroll:true});
      }
      for(const item of customPills.children) {
        const pressed=[...draft.customTags].some(v=>tagKey(v)===tagKey(item.dataset.studioCustomTag));
        item.disabled=!editable||(!pressed && draft.customTags.size>=8);
        item.setAttribute("aria-pressed",String(pressed));
      }
      customInput.disabled=!editable;
      addTag.disabled=!editable || !customInput.value.trim();
    }
    const isDataset=id=>typeof id==="string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(id);
    const datasetOrigin=()=>datasetRows.find(item=>item.set_id===selectedSet)?.origin;
    const activeRecords=()=>selectedSet?overlay?.annotations||[]:records;

    async function loadDatasetSets() {
      if(!datasetsEnabled || !active)return;
      const seq=++datasetLoad, guard=stateVersion;
      try {
        const listed=await request("dataset-sets");
        if(!active || seq!==datasetLoad || guard!==stateVersion)return;
        datasetRows=(Array.isArray(listed?.sets)?listed.sets:[]).filter(r=>isDataset(r?.set_id) &&
          ["human","agent","corrected"].includes(r.origin));
        if(!datasetRows.some(r=>r.set_id===selectedSet))selectedSet="";
        if(!datasetRows.some(r=>r.set_id===baselineSet && r.origin==="human"))baselineSet="";
        datasetSet.replaceChildren();choice(datasetSet,"","Studio (editable)");
        humanSet.replaceChildren();choice(humanSet,"","Automatic");
        for(const row of datasetRows) {
          choice(datasetSet,row.set_id,(row.name||row.set_id)+" · "+row.origin);
          if(row.origin==="human")choice(humanSet,row.set_id,row.name||row.set_id);
        }
        datasetSet.value=selectedSet;humanSet.value=baselineSet;
        datasetScope.hidden=false;humanField.hidden=datasetOrigin()!=="agent" || datasetRows.every(r=>r.origin!=="human");
        refreshDatasetOverlay();
      } catch {
        if(active && guard===stateVersion && seq===datasetLoad) {
          datasetScope.hidden=false;
          datasetInfo.textContent="Dataset sets could not be read. Studio labels are unchanged.";
        }
      }
    }

    function resetOverlay() {
      ++overlaySeq;overlay=null;overlayLoading=false;
      datasetInfo.textContent=reviewFeedback.textContent="";
    }
    const reviewMode=()=>/^(pistols|regulation)(?::|$)/.test(reportKey)?reportKey.split(":")[0]:null;
    const reviewReasons={
      human_signoff_required:"Human sign-off required", verdict_not_verified:"Verdict not verified",
      confidence_missing:"Confidence missing", confidence_below_threshold:"Confidence below 0.85",
      identity_unresolved:"Recording identity unlinked", identity_unverified:"Recording identity unverified",
      rubric_mismatch:"Rubric not verified", rubric_unverified:"Rubric not verified",
      map_geometry_unverified:"Reviewed map polygons not pinned",
      polygon_revision_unverified:"Reviewed map polygons not pinned", map_unmapped:"Map zones unavailable",
      evidence_ticks_unverified:"Evidence ticks not verified", taxonomy_unverified:"Some tags are not verified",
    };
    const reviewRevision=()=>typeof overlay?.review_revision==="string" && overlay.review_revision.length>0 && overlay.review_revision.length<=128?overlay.review_revision:null;
    const roundVerdictCalls=()=>["CT","T","BOTH"].flatMap(side=>{
      const key=overlay?.round_verdict?.[side]?.primary_tactic;
      return typeof key==="string" && key.trim()?[side+": "+(labelSet.get(key)?.label||prettyKey(key))]:[];
    });
    function showReviewStatus() {
      const status=overlay?.review_status;
      const known=overlay?.has_round && (status==="needs_review" || status==="eligible");
      reviewStatus.hidden=!known;
      reviewButton.hidden=!known || status!=="needs_review" || overlay.can_sign_off!==true ||
        overlay.human_signed_off===true || !reviewMode() || !reviewRevision() || !roundVerdictCalls().length;
      reviewButton.disabled=reviewBusy || overlayLoading || pending || reading || refreshBusy;
      if(!known)return;
      const reasons=Array.isArray(overlay.review_reasons)?overlay.review_reasons:[overlay.quarantine_reason];
      const readable=reasons.filter(reason=>typeof reason==="string" && /^[a-z_0-9]{1,70}$/.test(reason))
        .map(reason=>reviewReasons[reason]||reason.replaceAll("_"," "));
      reviewStatus.textContent=(status==="eligible"?"Eligible for production":"Needs review")+
        (overlay.human_signed_off===true?" · Human signed off":"")+(readable.length?" · "+[...new Set(readable)].join("; "):"");
    }
    async function signOffOnVerdict() {
      const mode=reviewMode(), revision=reviewRevision(), digest=entry?.demo_hash, number=lastNumber, source=selectedSet, token=overlaySeq;
      if(reviewButton.hidden || reviewButton.disabled || !mode || !validHash(digest) || !isRound(number) || !isDataset(source))return;
      if(!win.confirm("Sign off on round "+number+" in "+source+"?\n"+roundVerdictCalls().join("\n")+
          "\nThis records human review only. Other production checks still apply."))return;
      reviewBusy=true;reviewFeedback.textContent="Recording human review…";update();
      const same=()=>active && token===overlaySeq && source===selectedSet && entry?.demo_hash===digest && lastNumber===number;
      try {
        const result=await request("dataset-review",{set_id:source,demo_sha256:digest,round_number:number,replay_mode:mode,review_revision:revision,confirm:"VERIFY_ROUND"});
        if(!same())return;
        if(result?.set_id!==source || result.demo_sha256!==digest || result.round_number!==number ||
            result.replay_mode!==mode || result.human_signed_off!==true ||
            !["needs_review","eligible"].includes(result.review_status))throw new Error("Studio did not receive a matching review receipt.");
        const refreshNotice=result.review_status==="eligible"?"Human review recorded.":"Human review recorded. Other production gates still apply.";
        await refreshDatasetOverlay();
        if(active && source===selectedSet && entry?.demo_hash===digest && lastNumber===number && reviewMode()===mode)
          reviewFeedback.textContent=refreshNotice;
      } catch(error) {
        if(same())reviewFeedback.textContent=errorText(error,"Could not record human review.");
      } finally {
        reviewBusy=false;if(active)update();
      }
    }
    async function refreshDatasetOverlay() {
      resetOverlay();
      const source=selectedSet, baseline=baselineSet, digest=entry?.demo_hash, number=lastNumber;
      const refresh=()=>{if(active){showTimeline();update();}};
      humanField.hidden=datasetOrigin()!=="agent" || datasetRows.every(r=>r.origin!=="human");
      datasetInfo.textContent="";
      if(!source){refresh();return;}
      if(!validHash(digest)||!isRound(number)) {
        datasetInfo.textContent="Choose a saved round to inspect this read-only dataset.";
        refresh();return;
      }
      const seq=overlaySeq, guard=stateVersion;
      const same=()=>active && guard===stateVersion && seq===overlaySeq && selectedSet===source &&
        entry?.demo_hash===digest && lastNumber===number;
      overlayLoading=true;datasetInfo.textContent="Reading dataset labels…";refresh();
      try {
        const result=await request("dataset-round",{demo_sha256:digest,round_number:number,set_id:source,
          ...(baseline && datasetOrigin()==="agent"?{human_set_id:baseline}:{}),
          ...(/^(pistols|regulation)(?::|$)/.test(reportKey)?{replay_mode:reportKey.split(":")[0]}:{})});
        if(!same())return;
        if(result?.demo_sha256!==digest || result.round_number!==number || result.set_id!==source ||
            result.origin!==datasetOrigin() || typeof result.has_round!=="boolean" ||
            (result.has_round && result.map_name!==entry.map_name))
          throw new Error("The local dataset returned a different round.");
        const stringList=list=>Array.isArray(list)?list.filter(value=>typeof value==="string"):[];
        overlay={...result,annotations:(result.has_round && Array.isArray(result.annotations)?result.annotations:[])
          .filter(row=>row && typeof row==="object" && sides.has(row.side))
          .map((row,index)=>({...row,id:index+1,tick:integer(row.tick)?row.tick:null,
            labels:stringList(row.labels),exclusions:stringList(row.exclusions),custom_tags:stringList(row.custom_tags),
            players:(Array.isArray(row.players)?row.players:row.player?[row.player]:[]).map(value=>{
              const alias=typeof value==="string"?value:value?.player_id||value?.player_name;
              const match=typeof alias==="string"&&/^(?:Player-|P)(10|[1-9])$/i.exec(alias.trim());
              if(!match)return null;
              const name="Player-"+match[1];
              return {player_id:name,player_name:name};
            }).filter(Boolean)}))};
        datasetInfo.textContent=result.has_round?"Imported labels are read-only.":"No matching round in this set. Studio labels are unchanged.";
        if(result.origin==="agent" && !baseline && result.human_match_count>1)
          datasetInfo.textContent+=" Select a human baseline to compare round calls.";
      } catch(error) {
        if(same())datasetInfo.textContent=errorText(error,"Dataset labels could not be read.");
      } finally {
        if(same()){overlayLoading=false;refresh();}
      }
    }

    datasetSet.addEventListener("change",()=>{
      selectedSet=datasetSet.value;
      pen=null;cancelGesture();hideDefinition();
      refreshDatasetOverlay();
    });
    humanSet.addEventListener("change",()=>{baselineSet=humanSet.value;refreshDatasetOverlay();});

    function verdictKey(side=verdictSide.value) {
      return entry && lastNumber!=null ? entry.demo_hash+":"+lastNumber+":"+side : "";
    }
    function baselineVerdict(side=verdictSide.value) {
      return verdicts.find(v=>v.round_number===lastNumber && v.side===side);
    }
    function showRoundCall() {
      const side=verdictSide.value, key=verdictKey(side), saved=baselineVerdict(side);
      datasetDiff.hidden=datasetCall.hidden=true;
      tactic.parentElement.hidden=summaryField.hidden=saveCall.hidden=roundCallFeedback.hidden=!!selectedSet;
      if(selectedSet) {
        verdictSide.disabled=!key || overlayLoading;
        tactic.disabled=roundSummary.disabled=saveCall.disabled=true;
        const contact=overlay?.round_verdict?.[side];
        const label=key=>labelSet.get(key)?.label||prettyKey(key);
        datasetCall.hidden=false;
        datasetCall.textContent=overlayLoading?"Loading round call…":typeof contact?.primary_tactic==="string"?
          [label(contact.primary_tactic),contact.summary_note].filter(Boolean).join(" · "):"No saved round call for this side.";
        let diff=overlay?.verdict_diffs?.[side];
        if(!diff && datasetOrigin()==="agent" && !baselineSet && overlay?.human_match_count===0 &&
            typeof contact?.primary_tactic==="string" && saved?.primary_tactic &&
            contact.primary_tactic!==saved.primary_tactic)
          diff={human:saved.primary_tactic,agent:contact.primary_tactic};
        if(datasetOrigin()==="agent" && typeof diff?.human==="string" && typeof diff?.agent==="string" && diff.human!==diff.agent) {
          datasetDiff.textContent="Differs from human: "+label(diff.human);
          datasetDiff.hidden=false;
        }
        return;
      }
      const draftCall=verdictEdits.get(key)||{primary_tactic:saved?.primary_tactic||"",summary_note:saved?.summary_note||""};
      const built=[...labelSet].filter(([id,item])=>item.category!=="post_plant" && item.kind!=="role" && scopedTag(id,side));
      const legacyRole=labelSet.get(draftCall.primary_tactic)?.kind==="role"?draftCall.primary_tactic:"";
      const available=tagsUnique([...recent,...draft.customTags,...(!labelSet.has(draftCall.primary_tactic)?[draftCall.primary_tactic]:[])])
        .filter(tag=>labelSet.get(tag)?.kind!=="role");
      const signature=JSON.stringify([side,available,legacyRole,codebookLoaded]);
      if(signature!==tacticSignature) {
        tacticSignature=signature;tactic.replaceChildren();choice(tactic,"","Choose a tactic…");
        for(const [id,tag] of built)choice(tactic,id,tag.label);
        if(legacyRole)choice(tactic,legacyRole,labelSet.get(legacyRole).label+" (legacy)");
        for(const name of available)choice(tactic,name,matchesBuilt(name)?name+" (custom)":name);
      }
      if(tactic.value!==draftCall.primary_tactic)tactic.value=draftCall.primary_tactic;
      if(roundSummary.value!==draftCall.summary_note)roundSummary.value=draftCall.summary_note;
      verdictSide.disabled=!key||pending;
      const editable=!!(key && reportKey && round && !pending && !reading && !refreshBusy);
      tactic.disabled=roundSummary.disabled=!editable;
      saveCall.disabled=!editable || !tactic.value ||
        (tactic.value===saved?.primary_tactic && roundSummary.value.trim()===(saved?.summary_note||""));
    }
    function changeRoundCall() {
      const key=verdictKey();if(!key || selectedSet)return;
      verdictEdits.set(key,{primary_tactic:tactic.value,summary_note:roundSummary.value});
      if(verdictEdits.size>128)verdictEdits.delete(verdictEdits.keys().next().value);
      roundCallFeedback.textContent="";showRoundCall();
    }
    async function saveVerdict() {
      if(saveCall.disabled)return;
      const guard=stateVersion,token=loadToken,key=verdictKey(),data={
        demo_hash:entry.demo_hash,coverage_key:reportKey,round_number:lastNumber,side:verdictSide.value,
        primary_tactic:tactic.value,summary_note:roundSummary.value.trim()};
      pending=true;update();roundCallFeedback.textContent="Saving round call…";
      try {
        const x=await request("studio-verdict-save",data), verdict=x?.verdict;
        if(!verdict || verdict.demo_hash!==data.demo_hash || verdict.round_number!==data.round_number ||
            verdict.side!==data.side || verdict.primary_tactic!==data.primary_tactic)
          throw new Error("The local store did not confirm this round call.");
        if(guard===stateVersion && token===loadToken) {
          verdicts=[...verdicts.filter(v=>v.round_number!==verdict.round_number || v.side!==verdict.side),verdict];
          verdictEdits.delete(key);roundCallFeedback.textContent="Round Call saved.";
          refreshSprint();
        }
      } catch(error) {
        if(guard===stateVersion && token===loadToken)
          roundCallFeedback.textContent=errorText(error,"Could not save this round call.");
      } finally {pending=false;if(active)update();}
    }
    function moments() {return round?.moments || [];}
    function at(t) {
      const found=moments().filter(item=>item.tick===t);
      return found.length===1?found[0]:null;
    }
    function anchor() {
      if(!at(tick))return false;
      viewHandle?.pausePlayback?.();
      if(draft.tick==null)draft.tick=tick;
      return !!at(draft.tick);
    }
    function playerOptions() {
      const roster=Array.isArray(round?.roster)?round.roster:noRoster;
      const numbers=round?.playerNumbers;
      if(roster===chipRoster && numbers===chipNumbers)return;
      chipRoster=roster;chipNumbers=numbers;playerById=new Map();playerChips=[];playerGroups.replaceChildren();
      const freq=new Map();
      for(const p of roster)if(p && typeof p.id==="string")freq.set(p.id,(freq.get(p.id)||0)+1);
      for(const p of roster) if (p && freq.get(p.id)===1 && (p.side==="CT"||p.side==="T")) {
        playerById.set(p.id,p);
      }
      for(const side of ["T","CT"]) {
        const players=[...playerById.values()].filter(p=>p.side===side);
        if(!players.length)continue;
        const group=node("div","",{class:"studio-players-team","data-studio-players-side":side});
        group.append(node("span",side,{class:"studio-player-side"}));
        for(const player of players) {
          const name=player.label || "Player";
          const item=button("","",()=>togglePlayer(player.id),{"data-studio-player":player.id,
            "data-side":side,"aria-pressed":"false",title:name+" · "+side});
          const number=win.BobbyViewer.playerNumberBadge(numbers,player.id,side);
          if(number)item.append(number," ");
          item.append(node("span",name,{class:"studio-player-chip-name"}));
          playerChips.push(item);group.append(item);
        }
        playerGroups.append(group);
      }
      if(!playerById.size)playerGroups.append(node("p","No verified players in this round.",{class:"studio-muted"}));
    }
    function playerEligible(id) {
      const side=playerById.get(id)?.side;
      return Boolean(side && (draft.side==="BOTH" || draft.side===side));
    }
    function togglePlayer(id) {
      if(pending || selectedSet || !playerById.has(id) || !at(tick))return;
      if(draft.players.has(id))draft.players.delete(id);
      else if(playerEligible(id) && anchor())draft.players.add(id);
      if(!dirty())draft.tick=null;
      update();
    }
    function showPlayerSelection(editable) {
      const chosen=selectedSet?new Set():draft.players;
      const count=chosen.size+" selected";
      if(playersCount.textContent!==count)playersCount.textContent=count;
      clearPlayers.disabled=!editable || !chosen.size;
      for(const item of playerChips) {
        const id=item.dataset.studioPlayer, selected=chosen.has(id);
        item.setAttribute("aria-pressed",String(selected));
        item.disabled=!editable || (!selected && !playerEligible(id));
      }
      for(const row of replay.querySelectorAll("button[data-bobby-hud-player]")) {
        const id=row.dataset.bobbyHudPlayer, selected=chosen.has(id);
        row.setAttribute("aria-pressed",String(selected));
        row.disabled=!editable || (!selected && !playerEligible(id));
      }
      for(const dot of replay.querySelectorAll("[data-bobby-player-id]")) {
        const id=dot.dataset.bobbyPlayerId;
        dot.setAttribute("data-studio-selected",String(chosen.has(id)));
        if(pen || !editable || !playerById.has(id)) {
          dot.removeAttribute("role");dot.removeAttribute("aria-pressed");dot.removeAttribute("aria-disabled");
        } else {
          dot.setAttribute("role","button");
          dot.setAttribute("aria-pressed",String(chosen.has(id)));
          dot.setAttribute("aria-disabled",String(!chosen.has(id) && !playerEligible(id)));
        }
      }
    }
    function syncForm() {
      sideSelect.value=draft.side;visibility.value=String(draft.radius);note.value=draft.note;
      customInput.value="";customFeedback.textContent="";playerOptions();
    }
    function update() {
      root.toggleAttribute("data-studio-dataset-view",!!selectedSet);
      playerOptions();
      const anchorTick=draft.tick==null?tick:draft.tick;
      const available=!!at(anchorTick), editable=available&&!pending&&!reading&&!selectedSet&&!refreshBusy;
      const hasContent=draft.labels.size || draft.exclusions.size || draft.customTags.size ||
        draft.note.trim() || draft.strokes.length;
      const playerValid=[...draft.players].every(playerEligible);
      const postValid=postBeats.has(draft.beat) || ![...draft.labels].some(key=>labelSet.get(key)?.category==="post_plant");
      postTags.hidden=!postBeats.has(draft.beat);
      const totalPoints=draft.strokes.reduce((sum,s)=>sum+s.points.length,0);
      volume=totalPoints;
      const ok = editable && hasContent && playerValid && postValid && [...draft.labels].every(key=>scopedTag(key,draft.side))
        && integer(draft.radius) && draft.radius<=15;
      save.disabled=!ok;save.textContent=draft.id==null?"Save annotation":"Save changes";
      reset.disabled=!dirty() || pending || !!selectedSet || refreshBusy;
      sideSelect.disabled=note.disabled=visibility.disabled=!editable;
      showPlayerSelection(editable);
      if(selectedSet) selectionInfo.textContent="Imported annotations are read-only.";
      else if(available) {
        const sec=(anchorTick-round.source.freezeEndTick)/round.source.tickRate;
        selectionInfo.textContent=(draft.id==null?"Anchor: ":"Editing annotation at ") + tlabel(sec) + " · Tick " + anchorTick
          + (anchorTick!==tick?" · Replay is at a different tick":"")
          + (!playerValid || ![...draft.labels].every(key=>scopedTag(key,draft.side))
            ?" · Use Both sides or remove tags or players from the other side":"")
          + (!postValid?" · Choose Post-Plant or Retake to review the selected Post-Plant tags.":"");
      } else selectionInfo.textContent="Select an eligible recorded moment to annotate.";
      for(const btn of tagButtons) {
        const key=btn.dataset.studioTag;
        btn.setAttribute("aria-pressed",String(draft.labels.has(key)));
        btn.setAttribute("aria-disabled",String(!editable || (!draft.labels.has(key) && !scopedTag(key,draft.side))));
      }
      for(const item of beatButtons) {
        item.setAttribute("aria-pressed",String(draft.beat===item.dataset.studioBeat));
        item.disabled=!editable;
      }
      for(const item of exclusionButtons) {
        item.setAttribute("aria-pressed",String(draft.exclusions.has(item.dataset.studioExclusion)));
        item.setAttribute("aria-disabled",String(!editable));
      }
      showCustomTags(editable);showRoundCall();
      const drawing=!!frame?.drawable && !!at(tick) && !pending && !reading && !selectedSet && !refreshBusy && (draft.tick==null || draft.tick===tick) &&
        draft.strokes.length<32 && totalPoints<1023;
      for(const item of pens) {
        item.disabled=!drawing;item.setAttribute("aria-pressed",String(tool==="freehand" && pen===item.dataset.studioMarker));
      }
      for(const item of shapeButtons) {
        item.disabled=!drawing;item.setAttribute("aria-pressed",String(Boolean(pen) && tool===item.dataset.studioTool));
        item.dataset.side=inkColor==="blue"?"CT":"T";
      }
      move.setAttribute("aria-pressed",String(!pen));move.disabled=!pen;
      undo.disabled=clear.disabled=!draft.strokes.length || pending || !!selectedSet || refreshBusy;
      canvas.toggleAttribute("data-drawing",Boolean(pen && drawing));
      demoSelect.disabled=(!catalog.length && !entry) || pending || refreshBusy;
      datasetSet.disabled=pending || refreshBusy;
      mapFilter.disabled=!catalog.length || pending || refreshBusy || sprintBusy;
      showReviewStatus();
      roundSelect.disabled=!rounds.length || pending || reading || refreshBusy;
      nextRound.disabled=pending || reading || refreshBusy || nextEligibleRound()==null;
      sprintButton.disabled=!active || pending || reading || sprintBusy || !!selectedSet || refreshBusy;
      exportBtn.disabled=exporting || !!selectedSet || (exportScope.value==="demo" && !entry);
      nativeSave.disabled=exportBtn.disabled;
      download.hidden=!!selectedSet || !blobUrl;
      exportPreview.hidden=!!selectedSet || !blobUrl;
      for(const action of replay.querySelectorAll("[data-bobby-hud-refresh]"))
        action.disabled=refreshBusy || pending;
      paint();
    }
    function seek(t) {
      const moment=at(t);
      if(moment) {
        viewHandle?.pausePlayback?.();
        return !!viewHandle?.seek(moment.id);
      }
      return false;
    }
    function showTimeline() {
      viewHandle?.setAnnotations?.(activeRecords().filter(item=>integer(item.tick)));
      timeline.replaceChildren();
      const rows=[...activeRecords()].sort(cmp);
      if(!rows.length) {
        timeline.append(node("li",overlayLoading?"Reading imported annotations…":"No saved annotations for this round.",{class:"studio-muted"}));
        return;
      }
      const groups=new Map([...beats.keys(),"unmarked"].map(key=>[key,[]]));
      for(const row of rows)groups.get(beats.has(row.beat)?row.beat:"unmarked").push(row);
      for(const [beat,group] of groups) if(group.length) {
        const name=beats.get(beat)||"No beat selected";
        const section=node("li","",{class:"studio-timeline-group","data-studio-annotation-group":beat});
        const heading=node("h4",name+" ("+group.length+")",{class:"studio-timeline-heading"});
        const cards=node("ul","",{class:"studio-timeline-cards"});
        section.append(heading,cards);timeline.append(section);
        for(const row of group)cards.append(annotationCard(row,name));
      }
    }
    function annotationCard(row,beatLabel) {
      const card=node("li","",{"data-studio-annotation":row.id});
      const time=typeof row.round_time_sec==="number" && Number.isFinite(row.round_time_sec)?tlabel(row.round_time_sec):"Time unavailable";
      const heading=node("div","",{class:"studio-timeline-card-head"});
      heading.append(node("strong",[time,integer(row.tick)?"Tick "+row.tick:"Tick unavailable",row.side].join(" · ")),
        node("span",beatLabel,{class:"studio-timeline-pill","data-studio-annotation-beat":row.beat||"unmarked"}));
      card.append(heading);
      const built=(Array.isArray(row.labels)?row.labels:[]).map(key=>labelSet.get(key)?.label||prettyKey(key));
      const custom=tagsUnique(Array.isArray(row.custom_tags)?row.custom_tags:[]);
      const not=(Array.isArray(row.exclusions)?row.exclusions:[])
        .map(key=>"NOT "+(exclusionSet.get(key)?.label||prettyKey(key)).replace(/^Not (?:a )?/,""));
      for(const [id,title,pills] of [["tags","Tags",[...built,...custom]],["exclusions","Exclusions",not]]) if(pills.length) {
        const line=node("div","",{class:"studio-timeline-field","data-studio-annotation-field":id});
        line.append(node("span",title,{class:"studio-timeline-label"}));
        for(const label of pills)line.append(node("span",label,{class:"studio-timeline-pill"}));
        card.append(line);
      }
      const playerNames=annotationPlayers(row).map(p=>p.player_name ||
        (playerById.get(p.player_id)?.label) || "Player").join(", ")
        || (!Array.isArray(row.players) && row.player_name ? row.player_name : "");
      for(const [id,title,value] of [["players","Players",playerNames],["note","Note",typeof row.note==="string"?row.note:null],["scope_note","Scope",typeof row.scope_note==="string"?row.scope_note:null]]) if(value) {
        const line=node("p","",{class:"studio-timeline-field","data-studio-annotation-field":id});
        line.append(node("span",title,{class:"studio-timeline-label"}),node("span",value));
        card.append(line);
      }
      const jump=button("","Jump",()=>{if(seek(row.tick))setStatus("Showing saved annotation at tick "+row.tick+".");});
      if(selectedSet) {
        jump.disabled=!at(row.tick);
        if(jump.disabled)jump.title="This exact tick is not available in the saved replay.";
        const actions=node("div","",{class:"studio-controls"});
        actions.append(jump);card.append(actions);
        return card;
      }
      const edit=button("","Edit",()=>{
        if(dirty() && (draft.id!==row.id || draftWasEdited(row))
            && !win.confirm("Discard the open draft and edit this saved annotation?"))return;
        seek(row.tick);
        draft={tick:row.tick,id:row.id,side:row.side,labels:new Set(row.labels||[]),players:new Set(annotationPlayers(row).map(p=>p.player_id)),
          note:row.note || "",radius:row.visibility_radius_sec,strokes:copy(row.strokes || []),
          beat:beats.has(row.beat)?row.beat:null,
          exclusions:new Set(Array.isArray(row.exclusions)?row.exclusions:[]),
          customTags:new Set(custom)};
        pen=null;cancelGesture();syncForm();update();note.focus();
      });
      const remove=button("","Delete",()=>removeAnnotation(row));
      jump.disabled=edit.disabled=pending || !at(row.tick);
      if(!at(row.tick))jump.title=edit.title="Exact replay tick is no longer available in the saved analysis.";
      remove.disabled=pending;
      const actions=node("div","",{class:"studio-controls"});
      actions.append(jump,edit,remove);card.append(actions);
      return card;
    }
    function draftWasEdited(row) {
      const ids=annotationPlayers(row).map(p=>p.player_id);
      return draft.note!==(row.note||"") || draft.side!==row.side || draft.beat!==(row.beat||null)
        || JSON.stringify([...draft.exclusions])!==JSON.stringify(row.exclusions||[])
        || JSON.stringify([...draft.customTags])!==JSON.stringify(row.custom_tags||[])
        || ids.length!==draft.players.size || ids.some(id=>!draft.players.has(id))
        || draft.radius!==row.visibility_radius_sec || JSON.stringify([...draft.labels])!==JSON.stringify(row.labels)
        || JSON.stringify(draft.strokes)!==JSON.stringify(row.strokes);
    }

    function drawingBox(detail) {
      if(!active || !detail?.drawable) return null;
      const {svg,scene,rectangle:r,zoom}=detail, matrix=svg.getScreenCTM();
      if(!matrix || !r || !scene || !(zoom>0)) return null;
      const a=new DOMPoint(r.x,r.y).matrixTransform(matrix);
      const b=new DOMPoint(r.x+r.width,r.y+r.height).matrixTransform(matrix);
      const box=scene.getBoundingClientRect(), width=(b.x-a.x)/zoom,height=(b.y-a.y)/zoom;
      if(!(width>0 && height>0))return null;
      return {x:(a.x-box.left)/zoom,y:(a.y-box.top)/zoom,width,height};
    }
    function paint() {
      const box=drawingBox(frame);
      if(!box){canvas.hidden=true;return;}
      // The canvas and the replay SVG live in the same transformed scene.
      // Its layout dimensions stay unzoomed so it shares one camera, not two.
      if(canvas.parentElement!==frame.scene)frame.scene.append(canvas);
      canvas.hidden=false;
      for(const [prop,val] of [["left",box.x],["top",box.y],["width",box.width],["height",box.height]])
        canvas.style[prop]=val+"px";
      const dpr=Math.max(1,Math.min(2,Number(win.devicePixelRatio)||1));
      const width=Math.max(1,Math.round(box.width*dpr)),height=Math.max(1,Math.round(box.height*dpr));
      if(canvas.width!==width)canvas.width=width;
      if(canvas.height!==height)canvas.height=height;
      const ctx=canvas.getContext("2d");if(!ctx)return;
      ctx.clearRect(0,0,width,height);ctx.lineWidth=3*dpr;ctx.lineCap="round";ctx.lineJoin="round";
      const draw=strokes=>win.BobbyViewer.drawStudioStrokes(ctx,strokes,width,height);
      const radius=round?.source?.tickRate || 0;
      if(selectedSet)return; // Imported packs carry no drawing coordinates.
      for(const annotation of records)
        if(annotation.id!==draft.id && at(annotation.tick) && Math.abs(annotation.tick-tick)<=annotation.visibility_radius_sec*radius)
          draw(annotation.strokes || []);
      if(draft.tick!=null && Math.abs(draft.tick-tick)<=draft.radius*radius)draw(draft.strokes);
      if(gesture?.tick===tick)draw([gesture.stroke]);
    }
    function point(event) {
      const r=frame?.rectangle, matrix=frame?.svg.getScreenCTM();
      if(!r || !matrix || !r.width || !r.height)return null;
      const world=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
      if (!Number.isFinite(world.x) || !Number.isFinite(world.y))return null;
      const norm=n=>Math.round(Math.max(0,Math.min(1,n))*1000000)/1000000;
      return {x:norm((world.x-r.x)/r.width),y:norm((world.y-r.y)/r.height)};
    }
    function cancelGesture() {
      if(gesture && canvas.hasPointerCapture?.(gesture.pointer))canvas.releasePointerCapture(gesture.pointer);
      gesture=null;
    }
    function sampleStroke(stroke,p) {
      if(!p)return;
      const points=stroke.points,last=points.at(-1);
      if(stroke.tool!=="freehand")points[1]=p;
      else if(volume+points.length<1024 && (p.x!==last.x || p.y!==last.y))points.push(p);
    }
    function completeStroke(stroke) {
      const points=stroke.points;
      if(!inkTools.has(stroke.tool) || points.length<2)return false;
      if(stroke.tool==="freehand")return true;
      const [a,b]=points, dx=a.x!==b.x,dy=a.y!==b.y;
      return points.length===2 && (stroke.tool==="circle"?dx&&dy:dx||dy);
    }
    canvas.addEventListener("pointerdown",event=>{
      if(gesture || !pen || event.button!==0 || !canvas.hasAttribute("data-drawing"))return;
      const p=point(event);if(!p)return;
      viewHandle?.pausePlayback?.();
      gesture={pointer:event.pointerId,tick,stroke:{color:pen,tool,points:[p]}};
      canvas.setPointerCapture?.(event.pointerId);event.preventDefault();paint();
    });
    canvas.addEventListener("pointermove",event=>{
      if(!gesture || gesture.pointer!==event.pointerId)return;
      sampleStroke(gesture.stroke,point(event));paint();
    });
    canvas.addEventListener("pointerup",event=>{
      if(!gesture || gesture.pointer!==event.pointerId)return;
      const g=gesture;sampleStroke(g.stroke,point(event));
      cancelGesture();
      if(g.tick===tick && at(tick) && (draft.tick==null || draft.tick===tick) && completeStroke(g.stroke)) {
        draft.tick=tick;draft.strokes.push(g.stroke);
      }
      update();
    });
    canvas.addEventListener("pointercancel",()=>{cancelGesture();paint();});
    canvas.addEventListener("lostpointercapture",()=>{gesture=null;paint();});
    replay.addEventListener("click",event=>{
      const player=event.target.closest?.("button[data-bobby-hud-player]");
      if(player && !player.disabled){togglePlayer(player.dataset.bobbyHudPlayer);return;}
      const actor=event.target.closest?.("[data-bobby-player-id]")?.dataset.bobbyPlayerId;
      if(actor && !pen)togglePlayer(actor);
    });
    replay.addEventListener("keydown",event=>{
      const actor=event.target.closest?.("[data-bobby-player-id]")?.dataset.bobbyPlayerId;
      if(actor && !pen && (event.key==="Enter" || event.key===" ") && !event.repeat) {
        event.preventDefault();togglePlayer(actor);
      }
    });
    document.addEventListener("keydown",event=>{
      if(!active || root.hidden || event.defaultPrevented || event.isComposing || event.repeat ||
          event.altKey || event.shiftKey || (!root.contains(event.target) && event.target!==document.body &&
            event.target!==document.documentElement) || event.target?.closest?.("input,textarea,select,[contenteditable]:not([contenteditable=false])"))
        return;
      const key=event.key;
      let item=null;
      if(event.ctrlKey || event.metaKey) item=key.toLowerCase()==="z"?undo:key==="Enter"?save:null;
      else if(/^[1-4]$/.test(key)) {
        const marker=[...pens,...shapeButtons][Number(key)-1];
        if(marker.getAttribute("aria-pressed")!=="true")item=marker;
      } else if(key==="5")item=move;
      if(item && !item.disabled){event.preventDefault();item.click();}
    });
    sideSelect.addEventListener("change",()=>{
      draft.side=sideSelect.value;update();
    });
    note.addEventListener("input",()=>{
      if(anchor())draft.note=note.value; if(!dirty())draft.tick=null;update();
    });
    visibility.addEventListener("input",()=>{draft.radius=visibility.valueAsNumber;update();});
    exportScope.addEventListener("change",update);
    verdictSide.addEventListener("change",()=>{roundCallFeedback.textContent="";showRoundCall();});
    tactic.addEventListener("change",changeRoundCall);
    roundSummary.addEventListener("input",changeRoundCall);
    customInput.addEventListener("input",()=>{customFeedback.textContent="";update();});
    customInput.addEventListener("keydown",event=>{
      if(event.key==="Enter"&&!event.isComposing){event.preventDefault();addCustomTag();}
    });

    function clearReplay(message) {
      if(!refreshBusy)refreshFeedback.textContent="";
      viewHandle?.pausePlayback?.();
      cancelGesture();frame=null;tick=null;viewHandle=null;round=null;
      canvas.remove();replay.replaceChildren(node("p",message,{class:"studio-muted"}));
    }
    function openRound(number) {
      clearReplay("No exact saved replay is available for this round.");
      lastNumber=number;
      const chosen=rounds.find(r=>r.round===number);
      if(!chosen) {update();showTimeline();return;}
      round=chosen.replay;
      if(!round?.moments.length){playerOptions();update();showTimeline();return;}
      viewHandle=win.BobbyViewer.render(replay,round,null,null,{studioHud:true,studioTransport:true,
        onRefreshPlayerStates:datasetsEnabled?refreshPlayerStates:null,onMapFrame(detail){
        if(!active)return;
        const current=detail.moment?.tick ?? null;
        if(current!==tick)cancelGesture();
        tick=current;frame=detail;
        volume=draft.strokes.reduce((sum,s)=>sum+s.points.length,0);
        update();
      }});
      playerOptions();showTimeline();update();
    }
    function demoChoices() {
      return catalog.map(d=>({demo:d,label:win.BobbyLibrary.savedDemoLabel(d)}));
    }
    function showSelectedDemo(options=demoChoices()) {
      const shown=options.find(({demo})=>demo.demo_hash===selected)?.label;
      demoSelect.title=shown?.title||"";
      selectedMatch.title=shown?.title||"";
      selectedMatch.hidden=!shown;
      matchText.textContent=shown?.match||"";
      matchText.hidden=!shown?.match;
      mapBadge.textContent=shown?.mapLabel||"";
      mapBadge.setAttribute("aria-label","Map: "+(shown?.mapLabel||"Map unavailable"));
    }
    function renderDemoChoices() {
      const options=demoChoices();
      const maps=new Map(options.map(({label})=>[label.mapKey,label.mapLabel]));
      if(!maps.has(demoMapFilter) || selected && options.find(({demo})=>demo.demo_hash===selected)?.label.mapKey!==demoMapFilter)
        demoMapFilter="";
      mapFilter.replaceChildren();choice(mapFilter,"","All maps");
      for(const [key,label] of [...maps].sort((a,b)=>a[1].localeCompare(b[1])))choice(mapFilter,key,label);
      mapFilter.value=demoMapFilter;
      demoSelect.replaceChildren();choice(demoSelect,"","Choose a saved demo…");
      for(const {demo,label} of options){
        if(!demoMapFilter || label.mapKey===demoMapFilter)
          choice(demoSelect,demo.demo_hash,label.text+(demo.coverage_key?"":" · cache missing"),label.title);
      }
      demoSelect.value=selected;
      showSelectedDemo(options);
      update();
    }
    function nextEligibleRound() {
      return rounds.find(r=>lastNumber!=null && r.round>lastNumber && r.replay?.moments.length)?.round??null;
    }
    function roundOptionLabel(r) {
      const count=annotationCounts==null?"":" ("+(annotationCounts[r.round]||0)+")";
      return "R"+r.round+count+(r.replay?.moments.length?"":" · cache missing");
    }
    function updateRoundCountLabels() {
      for(const option of roundSelect.options) {
        const row=rounds.find(r=>String(r.round)===option.value);
        if(row) {const label=roundOptionLabel(row);if(option.textContent!==label)option.textContent=label;}
      }
    }
    function renderRoundChoices() {
      roundSelect.replaceChildren();choice(roundSelect,"","Choose a round…");
      for(const r of rounds)choice(roundSelect,r.round,roundOptionLabel(r));
      roundSelect.value=lastNumber==null?"":String(lastNumber);
      if(roundSelect.value==="")lastNumber=null;
      update();
    }
    function bumpCount(number, by) {
      if(annotationCounts==null)return;
      annotationCounts[number]=Math.max(0,(annotationCounts[number]||0)+by);
      updateRoundCountLabels();
    }
    function qualify(report,expected=entry) {
      if(!Array.isArray(report?.rounds) || report.rounds.length>24)return [];
      const count=new Map();
      for(const r of report.rounds)if(isRound(r?.round))count.set(r.round,(count.get(r.round)||0)+1);
      return report.rounds.filter(r=>r?.source && count.get(r.round)===1).map(r=>{
        const s=r.source, freq=new Map(), raw=Array.isArray(r.moments)?r.moments:[];
        for(const m of raw)if(integer(m?.tick))freq.set(m.tick,(freq.get(m.tick)||0)+1);
        if(s.demoSha256!==expected?.demo_hash || s.mapName!==expected?.map_name || s.roundNumber!==r.round
            || s.tickClock!=="demo" || ![64,128].includes(s.tickRate) || !integer(s.freezeEndTick)
            || !integer(s.roundEndTick) || s.roundEndTick<=s.freezeEndTick) return {round:r.round,replay:null};
        const exact=raw.filter(m=>freq.get(m?.tick)===1 && m.id==="tick-"+m.tick && m.tick>=s.freezeEndTick && m.tick<=s.roundEndTick);
        return {round:r.round,replay:{...r,evidenceKind:"recorded",mapKey:s.mapName,moments:exact}};
      });
    }
    async function list(number, token, guard=stateVersion) {
      const blank={annotations:[],verdicts:[],counts:null};
      try {
        const x=await request("studio-list",{demo_hash:entry.demo_hash,...(number==null?{}:{round_number:number})});
        if(!active || token!==loadToken || guard!==stateVersion)return blank;
        const match=row=>row?.demo_hash===entry.demo_hash && isRound(row.round_number) &&
          (number==null || row.round_number===number);
        const counts=x?.annotation_counts;
        return {
          counts:counts && typeof counts==="object" && !Array.isArray(counts)?
            Object.fromEntries(Object.entries(counts).filter(([key,value])=>String(Number(key))===key &&
              isRound(Number(key)) && integer(value))):null,
          annotations:Array.isArray(x?.annotations)?x.annotations.filter(a=>match(a) && integer(a.id) && integer(a.tick)):[],
          verdicts:Array.isArray(x?.verdicts)?x.verdicts.filter(v=>match(v) && sides.has(v.side) &&
            typeof v.primary_tactic==="string" && v.primary_tactic.length<=40 &&
            (v.summary_note==null || typeof v.summary_note==="string")):[]
        };
      } catch(error) {
        if(active && token===loadToken && guard===stateVersion)setStatus(errorText(error,"Could not read saved annotations or round calls."));
        return blank;
      }
    }
    function pistolCursor() {
      return entry && isRound(lastNumber)?{demo_hash:entry.demo_hash,round_number:lastNumber}:{};
    }
    function pistolProgress(data) {
      const {labeled,total}=data?.progress||{};
      if(!integer(labeled) || !integer(total) || labeled>total)return false;
      sprintProgress.textContent=total?labeled+" / "+total+" pistol rounds labeled":"No eligible saved pistol rounds";
      return true;
    }
    async function refreshSprint() {
      if(!active || sprintBusy)return;
      const guard=stateVersion,token=loadToken,seq=++sprintRequest;
      try {
        const result=await request("studio-sprint",pistolCursor());
        if(active && guard===stateVersion && token===loadToken && seq===sprintRequest)pistolProgress(result);
      } catch {
        if(active && guard===stateVersion && token===loadToken && seq===sprintRequest)
          sprintProgress.textContent="Pistol progress unavailable";
      }
    }
    async function nextPistol() {
      if(sprintButton.disabled)return;
      const guard=stateVersion,token=loadToken,operation=++sprintOperation;
      const sameContext=()=>active && guard===stateVersion && token===loadToken && operation===sprintOperation;
      ++sprintRequest;sprintBusy=true;update();sprintFeedback.textContent="";
      try {
        const result=await request("studio-sprint",pistolCursor());
        if(!sameContext())return;
        if(!pistolProgress(result))throw new Error("The local library did not confirm pistol progress.");
        const target=result?.next;
        if(!target) {
          sprintFeedback.textContent=result.complete===true?"All saved pistol rounds labeled":
            "No eligible saved pistol rounds.";
          return;
        }
        if(!validHash(target.demo_hash) || !isRound(target.round_number) || !integer(target.tick) ||
            !/^de_[a-z0-9_]{1,28}$/.test(target.map_name||"") ||
            !/^(pistols|regulation)(?::overlay:[a-f0-9]{64})?$/.test(target.coverage_key||""))
          throw new Error("The local library returned an unverifiable pistol round.");
        const matchesScope=entry?.demo_hash===target.demo_hash && reportKey===target.coverage_key;
        const exact=scope=>scope.find(r=>r.round===target.round_number)?.replay?.moments.some(m=>m.tick===target.tick);
        if(matchesScope) {
          if(!exact(rounds))throw new Error("This exact pistol tick is not available in the current replay.");
          if(lastNumber===target.round_number) {
            if(!seek(target.tick))throw new Error("The exact pistol tick could not be opened.");
          } else if(!await changeRound(target.round_number,{targetTick:target.tick}))return;
        } else {
          // Keep the current replay and any draft until the replacement has proven the exact tick.
          const selectedEntry={demo_hash:target.demo_hash,coverage_key:target.coverage_key,map_name:target.map_name,
            mode:target.coverage_key.split(":")[0],filename:typeof target.filename==="string"?target.filename:null,
            team_names:target.team_names};
          const x=await request("studio-open",{demo_hash:selectedEntry.demo_hash,coverage_key:selectedEntry.coverage_key});
          if(!sameContext())return;
          const staged=qualify(x?.report,selectedEntry).sort((a,b)=>a.round-b.round);
          if(!exact(staged))throw new Error("The cached pistol replay did not contain the exact saved tick.");
          if(!okayToMove())return;
          selected=selectedEntry.demo_hash;entry=selectedEntry;reportKey=selectedEntry.coverage_key;
          if(!catalog.some(d=>d.demo_hash===selected))catalog=[...catalog,selectedEntry];
          rounds=staged;annotationCounts=null;
          renderDemoChoices();renderRoundChoices();
          if(!await changeRound(target.round_number,{approved:true,targetTick:target.tick}))return;
          scopeNote.textContent="";
        }
        if(active && guard===stateVersion)sprintFeedback.textContent="Opened unlabeled pistol round R"+target.round_number+".";
      } catch (error) {
        if(sameContext())sprintFeedback.textContent=errorText(error,"Could not open the next saved pistol round.");
      } finally {
        if(operation===sprintOperation) {
          sprintBusy=false;
          if(active){update();if(token!==loadToken)refreshSprint();}
        }
      }
    }
    async function loadDemo({restore=false}={}) {
      const seq=++loadToken,guard=stateVersion, oldNumber=restore?lastNumber:null, oldTick=restore?tick:null;
      const previouslyOpened=restore&&entry?.demo_hash===selected?entry:null;
      if(!restore){draft=fresh();pen=null;}
      resetOverlay();
      entry=previouslyOpened || catalog.find(x=>x.demo_hash===selected) || null;
      reportKey=entry?.coverage_key||"";
      rounds=[];records=[];verdicts=[];lastNumber=null;annotationCounts=null;reading=!!entry;roundCallFeedback.textContent="";
      clearReplay(entry?"Reading saved analysis…":"Choose a saved demo to begin.");
      renderRoundChoices();syncForm();showTimeline();
      if(!entry){scopeNote.textContent="";refreshSprint();return;}
      const still=()=>active && seq===loadToken && guard===stateVersion;
      reading=true;update();scopeNote.textContent="Reading the local cache. No demo is parsed.";
      try {
        if(reportKey) {
          const x=await request("studio-open",{demo_hash:entry.demo_hash,coverage_key:reportKey});
          if(!still())return;
          rounds=qualify(x?.report);
        }
      } catch(error) {
        if(still())setStatus(errorText(error,"Saved replay is unavailable. Annotations can still be inspected."));
      }
      if(!still())return;
      if(!rounds.length) {
        const orphaned=await list(null,seq,guard);
        if(!still())return;
        annotationCounts=orphaned.counts;
        rounds=[...new Set([...orphaned.annotations,...orphaned.verdicts].map(r=>r.round_number))].map(n=>({round:n,replay:null}));
        scopeNote.textContent="Replay cache unavailable. Saved annotations and round calls remain, but exact jumps and edits are disabled.";
      } else scopeNote.textContent="";
      rounds.sort((a,b)=>a.round-b.round);
      lastNumber=rounds.some(r=>r.round===oldNumber)?oldNumber:(rounds[0]?.round??null);
      renderRoundChoices();
      if(lastNumber!=null) {
        openRound(lastNumber);
        if(oldTick!=null)seek(oldTick);
        const next=await list(lastNumber,seq,guard);
        if(!still())return;
        records=next.annotations;verdicts=next.verdicts;
        annotationCounts=next.counts??annotationCounts;updateRoundCountLabels();
      } else clearReplay("No verified rounds were saved for this demo.");
      reading=false;refreshDatasetOverlay();refreshSprint();
    }
    function okayToMove() {
      if(!dirty())return true;
      const saved=draft.id!=null?records.find(r=>r.id===draft.id):null;
      return (saved && !draftWasEdited(saved)) || win.confirm("Discard this unsaved annotation draft?");
    }
    demoSelect.addEventListener("change",()=>{
      if(!okayToMove()){demoSelect.value=selected;return;}
      selected=demoSelect.value;showSelectedDemo();loadDemo();
    });
    mapFilter.addEventListener("change",()=>{
      const next=mapFilter.value;
      const chosen=demoChoices().find(({demo})=>demo.demo_hash===selected);
      const reset=next && chosen && chosen.label.mapKey!==next;
      if(reset && !okayToMove()){mapFilter.value=demoMapFilter;return;}
      demoMapFilter=next;
      if(reset)selected="";
      renderDemoChoices();
      if(reset)loadDemo();
    });
    roundSelect.addEventListener("change",()=>changeRound(roundSelect.value?Number(roundSelect.value):null));
    async function changeRound(num,{approved=false,targetTick=null}={}) {
      if(pending || refreshBusy || !approved && !okayToMove()) {
        roundSelect.value=lastNumber==null?"":String(lastNumber);return false;
      }
      const seq=++loadToken;
      resetOverlay();
      draft=fresh();pen=null;records=[];verdicts=[];reading=num!=null;setStatus("");roundCallFeedback.textContent="";
      roundSelect.value=num==null?"":String(num);
      openRound(num);syncForm();
      const exact=targetTick==null || seek(targetTick);
      if(!exact)setStatus("The exact pistol tick could not be opened.");
      if(num!=null) {
        const next=await list(num,seq);
        if(!active || seq!==loadToken)return false;
        records=next.annotations;verdicts=next.verdicts;
        annotationCounts=next.counts??annotationCounts;updateRoundCountLabels();
      }
      reading=false;refreshDatasetOverlay();refreshSprint();return exact;
    }

    async function refreshPlayerStates() {
      if(!datasetsEnabled || refreshBusy || pending || reading || !entry || !round || !reportKey)return;
      const currentDraft=draft.id==null?null:records.find(record=>record.id===draft.id);
      if(dirty() && (!currentDraft || draftWasEdited(currentDraft))) {
        refreshFeedback.textContent="Save or reset your annotation draft before refreshing player stats.";
        return;
      }
      if(!win.confirm("Re-scout this demo on this PC for player stats? Saved annotations and verdicts will be kept."))return;
      viewHandle?.pausePlayback?.();
      const guard=stateVersion, token=loadToken;
      const same=()=>active && guard===stateVersion && token===loadToken;
      refreshBusy=true;update();refreshFeedback.textContent="Refreshing player stats for this demo…";
      try {
        const task=await request("studio-refresh-player-states",{demo_hash:entry.demo_hash,coverage_key:reportKey,round_number:lastNumber});
        if(!same())return;
        if(!/^[a-f0-9]{32}$/.test(task?.jobId||""))throw new Error("No local refresh job was started.");
        for(let poll=0;poll<1500;poll++) {
          const state=await request("job",{jobId:task.jobId});
          if(!same())return;
          if(state?.status==="complete") {
            await loadDemo({restore:true});
            if(active && stateVersion===guard)refreshFeedback.textContent="Player stats refreshed. Saved labels were kept.";
            return;
          }
          if(state?.status!=="analyzing")throw new Error(state?.error||"The refresh did not complete.");
          await new Promise(resolve=>win.setTimeout(resolve,350));
          if(!same())return;
        }
        throw new Error("The local refresh is still running. Reopen this saved round to check its result.");
      } catch(error) {
        if(same())refreshFeedback.textContent=errorText(error,"Player stats could not be refreshed. Saved labels were kept.");
      } finally {refreshBusy=false;if(active)update();}
    }

    async function saveAnnotation() {
      if(save.disabled || !entry || !round || !at(draft.tick))return;
      viewHandle?.pausePlayback?.();
      const guard=stateVersion, token=loadToken, submitted=draft;
      const data={demo_hash:entry.demo_hash,coverage_key:reportKey,round_number:round.round,tick:draft.tick,
        side:draft.side,labels:[...draft.labels],beat:draft.beat,exclusions:[...draft.exclusions],custom_tags:[...draft.customTags],players:[...draft.players].map(player_id=>({player_id})),note:draft.note.trim(),
        strokes:copy(draft.strokes),visibility_radius_sec:draft.radius,...(draft.id==null?{}:{id:draft.id})};
      pending=true;update();showTimeline();setStatus("Saving annotation on this PC…");
      try {
        const x=await request("studio-save",data), a=x?.annotation;
        if(!a || a.demo_hash!==data.demo_hash || a.round_number!==data.round_number || a.tick!==data.tick || !integer(a.id))
          throw new Error("The local store did not confirm this annotation.");
        if(entry?.demo_hash===data.demo_hash && lastNumber===data.round_number && submitted===draft) {
          if(data.id==null)bumpCount(a.round_number,1);
          records=[...records.filter(item=>item.id!==a.id),a];draft=fresh();syncForm();setStatus("Annotation saved.");
          if(active)refreshSprint();
        }
      } catch(error){if(guard===stateVersion && token===loadToken)setStatus(errorText(error,"Could not save this annotation."));}
      finally {pending=false;if(active){showTimeline();update();}}
    }
    async function removeAnnotation(record) {
      if(pending || !win.confirm("Delete this saved annotation?"))return;
      const guard=stateVersion,token=loadToken;
      pending=true;showTimeline();update();
      try {
        const x=await request("studio-delete",{id:record.id});
        if(x?.deleted!==true)throw new Error("The local store did not confirm deletion.");
        if(guard===stateVersion && token===loadToken){
          records=records.filter(r=>r.id!==record.id);bumpCount(record.round_number,-1);
          if(draft.id===record.id){draft=fresh();syncForm();}
          setStatus("Annotation deleted.");refreshSprint();
        }
      } catch(error){if(guard===stateVersion && token===loadToken)setStatus(errorText(error,"Could not delete this annotation."));}
      finally {pending=false;if(active){showTimeline();update();}}
    }
    function exportArgs() {
      const scope=exportScope.value;
      return {scope,omit_notes:omitNotes.checked,
        ...(scope==="demo"?{demo_hash:entry.demo_hash}:{})};
    }
    async function saveNative() {
      if(nativeSave.hidden || nativeSave.disabled)return;
      const guard=stateVersion, args=exportArgs();
      exporting=true;update();
      setStatus("Choose where to save the JSON. This won’t change your demo folder.");
      try {
        const res=await request("studio-export",{...args,save_to_folder:true});
        if(!active || guard!==stateVersion)return;
        if(res?.status==="saved" && typeof res.filename==="string")
          setStatus("Saved "+res.filename+" in your selected folder.");
        else if(res?.status==="cancelled")setStatus("Save cancelled. Nothing was written.");
        else throw new Error("The local store did not confirm the file was saved.");
      } catch(error){if(active&&guard===stateVersion)setStatus(errorText(error,"Could not save the local file."));}
      finally {exporting=false;if(active)update();}
    }
    async function exportPack() {
      if(exportBtn.disabled)return;
      const args=exportArgs(), guard=stateVersion;
      exporting=true;update();setStatus("Preparing local Training Pack…");
      try {
        const x=await request("studio-export",args);
        if(!active || guard!==stateVersion)return;
        if(!x || !Array.isArray(x.rounds))throw new Error("No Training Pack was returned.");
        const text=JSON.stringify(x,null,2)+"\n";
        if(blobUrl)URL.revokeObjectURL(blobUrl);
        blobUrl=URL.createObjectURL(new Blob([text],{type:"application/json"}));download.href=blobUrl;download.hidden=false;
        copied.value=text;exportPreview.hidden=false;exportPreview.open=true;
        download.click();
        setStatus("Training Pack ready. Use Download JSON or copy the local preview.");
      } catch(error){if(active&&guard===stateVersion)setStatus(errorText(error,"Could not prepare the Training Pack."));}
      finally {exporting=false;if(active)update();}
    }

    async function activate() {
      if(active)return;
      active=true;
      const guard=++stateVersion;
      loadCodebook(guard);refreshSprint();
      if(frame)update();
      setStatus("Reading saved demos…");
      fetch("/api/health",{cache:"no-store",credentials:"same-origin"}).then(r=>r.ok?r.json():null).then(info=>{
        if(active && guard===stateVersion) {
          nativeSave.hidden=info?.studioNativeSaveAvailable!==true;
          const wasEnabled=datasetsEnabled;
          datasetsEnabled=info?.datasetOverlaysAvailable===true;
          if(datasetsEnabled && !wasEnabled && round) {
            const oldTick=tick;
            openRound(lastNumber);
            if(oldTick!=null)seek(oldTick);
          }
          if(datasetsEnabled)loadDatasetSets();
        }
      }).catch(()=>{});
      try {
        const x=await request("studio-catalog",{});
        if(!active || guard!==stateVersion)return;
        const seen=new Map();
        for(const d of Array.isArray(x?.demos)?x.demos:[]) {
          if(!validHash(d?.demo_hash) || typeof d.map_name!=="string")continue;
          const previous=seen.get(d.demo_hash);
          if(!previous || (!previous.coverage_key && d.coverage_key) ||
              (d.mode==="regulation" && previous.mode!=="regulation"))seen.set(d.demo_hash,d);
        }
        catalog=[...seen.values()];
        if(!catalog.some(d=>d.demo_hash===selected)) {
          if(entry?.demo_hash===selected && reportKey)catalog.push(entry);else selected="";
        }
        if(!selected && catalog.length===1)selected=catalog[0].demo_hash;
        renderDemoChoices();
        setStatus(!catalog.length?"No saved demos yet. Scout a demo from Home first.":x?.truncated?"Showing a limited list of saved demos.":"");
        if(selected)await loadDemo({restore:true});
        else clearReplay("Choose a saved demo to begin.");
      } catch(error){
        if(active&&guard===stateVersion)setStatus(errorText(error,"Could not read the local demo catalog."));
      }
      if(active&&guard===stateVersion)update();
    }
    function deactivate() {
      if(!active)return;
      sharedImporter?.closeFor(importOpen);resetOverlay();
      viewHandle?.pausePlayback?.();
      active=false;++stateVersion;++loadToken;++sprintRequest;++sprintOperation;sprintBusy=false;hideDefinition();cancelGesture();canvas.hidden=true;
    }
    ctrl=Object.freeze({activate,deactivate});mounted.set(root,ctrl);syncForm();renderDemoChoices();
    renderRoundChoices();showTimeline();clearReplay("Choose a saved demo to begin.");
    update();
    return ctrl;
  }

  function openDatasetImporter(request,trigger) {
    const dialog=document.getElementById("studio-import-dialog");
    if(dialog && !dialog.open) {
      sharedImporter ??= wireImporter(dialog);
      sharedImporter.open(request,trigger);
    }
  }

  function wireImporter(dialog) {
    let trigger=null, request=null;
    const get=id=>dialog.querySelector("#studio-import-"+id);
    const file=get("file"),set=get("set"),origin=get("origin"),conflict=get("conflict"),hint=get("origin-hint"),preview=get("preview"),commit=get("commit"),close=get("close");
    const status=get("status"),summary=get("summary"),counts=get("counts"),issues=get("issues");
    let planned=null,busy=false;
    const id=()=>set.value.trim();
    const ready=()=>file.files.length===1 && /^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(id());
    function controls() {
      for(const input of [file,set,origin,conflict,close])input.disabled=busy;
      const replacement=conflict.querySelector('[value="replace_set_rounds"]');
      replacement.disabled=origin.value==="human";
      if(replacement.disabled && conflict.value==="replace_set_rounds")conflict.value="quarantine_dupes";
      const source=id().match(/^(human|agent|corrected)(?:[._-]|$)/i)?.[1]?.toLowerCase();
      hint.hidden=!source || source===origin.value;
      hint.textContent=hint.hidden?"":"This set ID starts with "+source.toUpperCase()+" but the origin is "+origin.selectedOptions[0].textContent+". Check that this is intentional.";
      preview.disabled=busy||!ready();commit.disabled=busy||!planned;
      if(busy)dialog.setAttribute("aria-busy","true");else dialog.removeAttribute("aria-busy");
    }
    function invalidate() {
      planned=null;status.textContent="";summary.hidden=true;issues.open=false;
      if(set.value && !/^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$/.test(id()))
        status.textContent="Use a set ID starting with a letter or number, followed by letters, numbers, dots, hyphens, or underscores.";
      controls();
    }
    function show(result, committed) {
      if(!result || ![result.rounds_processed,result.annotations_written,result.verdicts_written]
            .every(n=>Number.isSafeInteger(n)&&n>=0))throw new Error("The local store returned an incomplete import summary.");
      const warnings=[["Unknown tags",result.unknown_tags],["Quarantined rows (all reasons)",result.quarantined_rounds],["Duplicate details",result.duplicate_keys],["Alias conflicts",result.alias_conflicts],["Validation warnings",result.validation_warnings]];
      const has=v=>v!=null && (Array.isArray(v)?v.length>0:typeof v==="object"?Object.keys(v).length>0:Boolean(v));
      counts.textContent=[
        "Rounds processed: "+result.rounds_processed,
        ...(Number.isSafeInteger(result.rounds_imported)?[(committed?"Rounds imported: ":"Rounds to import: ")+result.rounds_imported]:[]),
        ...(Number.isSafeInteger(result.rounds_repeated)?["Exact repeats skipped: "+result.rounds_repeated]:[]),
        ...(Number.isSafeInteger(result.rounds_quarantined)?["Duplicate rounds quarantined: "+result.rounds_quarantined]:[]),
        ...(Number.isSafeInteger(result.identity_quarantined_rounds)?["Unlinked rounds: "+result.identity_quarantined_rounds]:[]),
        ...(Array.isArray(result.validation_warnings) && result.validation_warnings.some(w=>w?.code==="anonymized_demo_unlinked")?
          ["Demo-1 / Player-1 labels are retained. Replay overlays and evaluations require a verified demo_sha256 or an unambiguous filename_prefix."]:[]),
        ...(committed?["Annotations saved: "+result.annotations_written,"Verdicts saved: "+result.verdicts_written]:[]),
        ...warnings.map(([label,value])=>label+": "+(!has(value)?0:Array.isArray(value)?value.length:typeof value==="object"?Object.keys(value).length:value))
      ].join("\n");
      const shown=warnings.filter(([,value])=>has(value));
      issues.hidden=!shown.length;
      issues.open=Boolean(shown.length)&&(!committed || has(result.duplicate_keys));
      issues.querySelector("pre").textContent=shown.map(([label,value])=>label+": "+JSON.stringify(value,null,2)).join("\n");
      summary.hidden=false;
    }
    async function run(dry) {
      if(busy || (dry?!ready():!planned))return;
      const original=planned;
      planned=null;busy=true;controls();
      status.textContent=dry?"Checking this import locally…":"Saving this dataset…";
      if(dry)summary.hidden=true;
      try {
        let snapshot=original;
        if(dry) {
          const selected=file.files[0];
          if(!selected.size || selected.size>32*1024*1024)throw new Error("Choose a nonempty JSON or ZIP up to 32 MiB.");
          snapshot={set_id:id(),origin:origin.value,conflict_mode:conflict.value};
          if(/\.zip$/i.test(selected.name))snapshot.archiveBlob=selected;
          else {
            const source=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer());
            // Prove the file is one complete JSON value before embedding it in
            // an envelope, but forward the original string for server validation.
            let shape;
            try {shape=JSON.parse(source);} catch {throw new Error("Choose a valid JSON file.");}
            if(shape===null || typeof shape!=="object")throw new Error("Select a JSON object or array.");
            snapshot.rawJson=source;
          }
        }
        const result=await request("dataset-import",{set_id:snapshot.set_id,origin:snapshot.origin,dry_run:dry,
          conflict_mode:snapshot.conflict_mode},{rawJson:snapshot.rawJson,archiveBlob:snapshot.archiveBlob});
        show(result,!dry);
        if(dry)planned=snapshot;else document.dispatchEvent(new Event("cs2ai-datasets-changed"));
        status.textContent=dry?"Preview ready. Nothing was saved.":"Import saved to "+snapshot.set_id+". Studio annotations were not changed.";
      } catch(error) {
        status.textContent=errorText(error,dry?"The file could not be previewed.":"The import could not be confirmed. Preview again before retrying.");
      } finally {busy=false;controls();}
    }
    file.addEventListener("change",invalidate);set.addEventListener("input",invalidate);origin.addEventListener("change",invalidate);conflict.addEventListener("change",invalidate);
    preview.addEventListener("click",()=>run(true));commit.addEventListener("click",()=>run(false));
    close.addEventListener("click",()=>dialog.close());
    dialog.addEventListener("cancel",event=>{if(busy)event.preventDefault();});
    dialog.addEventListener("close",()=>{
      file.value="";set.value="";origin.value="agent";conflict.value="quarantine_dupes";invalidate();
      if(trigger?.isConnected && trigger.getClientRects().length)trigger.focus({preventScroll:true});
    });
    return {
      open(call,opener){request=call;trigger=opener;dialog.showModal();},
      closeFor(opener){if(dialog.open && !busy && trigger===opener)dialog.close();}
    };
  }

  win.BobbyStudio=Object.freeze({attach,openDatasetImporter});
}(window));
