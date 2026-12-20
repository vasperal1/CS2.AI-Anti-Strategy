(function () {
  "use strict";

  // The synthetic board and recording-specific projections use different bases.
  // Real snapshots use the parser's documented north-up grid, never fake sites.
  const NS = "http://www.w3.org/2000/svg";
  const DX = 22, DY = 22, WIDTH = 596, HEIGHT = 298;
  const BASE_FRAME = {x:DX,y:DY,width:WIDTH,height:HEIGHT,viewBox:"0 0 640 342"};
  const RADAR_FRAME = {x:DX,y:DY,width:WIDTH,height:WIDTH,viewBox:"0 0 640 640"};
  const viewerLayouts = new WeakMap();
  const viewerCameras = new WeakMap();
  const viewerPresentation = new WeakMap();
  const layerOptions = [["vision","Vision Cones",true],["scope","Scope Lines",true],
    ["flash","Flash Timers",true],["movement","Walk / Crouch",false],["spotted","Spotted",false]];
  let hoveredViewport = null, spaceViewport = null, studioKeys = null, spacePlayback = null, spacePanned = false;
  const isSpace = event => event.code==="Space" || event.key===" ";
  const visible = node => node?.isConnected && node.getClientRects().length>0;
  const editing = node => node?.closest?.("textarea,input,select,[contenteditable]:not([contenteditable=false])");
  document.addEventListener("keydown",event=>{
    if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented || editing(event.target)) return;
    const studio=visible(studioKeys?.root)?studioKeys:null;
    if (studio && (event.key==="ArrowLeft" || event.key==="ArrowRight")) {
      event.preventDefault();studio.step(event.key==="ArrowLeft"?-1:1);return;
    }
    if (!isSpace(event)) return;
    if (event.target?.closest?.("button,a,summary,[role=button]")) return;
    if (spaceViewport || spacePlayback) {event.preventDefault();return;}
    const target=event.target?.closest?.(".bobby-viewer__map");
    const map=target || (hoveredViewport?.matches(":hover") ? hoveredViewport : null);
    if (!visible(map) && !studio) return;
    spaceViewport=visible(map)?map:null;
    spacePlayback=studio;spacePanned=false;event.preventDefault();
  },true);
  document.addEventListener("keyup",event=>{
    if (!isSpace(event) || (!spaceViewport && !spacePlayback)) return;
    event.preventDefault();
    const studio=spacePlayback, tap=!spacePanned;
    spaceViewport=spacePlayback=null;spacePanned=false;
    if (tap && studio===studioKeys && visible(studio?.root) && !editing(event.target)) studio.togglePlayback();
  },true);
  window.addEventListener("blur",()=>{spaceViewport=spacePlayback=null;spacePanned=false;});
  const style = `
.bobby-viewer { color:#fafafa; min-width:0; }
.bobby-viewer__sr {
  position:absolute !important; width:1px !important; height:1px !important; padding:0 !important;
  margin:-1px !important; overflow:hidden !important; clip-path:inset(50%) !important; white-space:nowrap !important;
}
.bobby-viewer__header,.bobby-viewer__foot {
  display:flex; align-items:center; gap:.4rem; min-width:0;
}
.bobby-viewer__header {
  min-height:1.6rem; margin:0 0 .3rem; font-size:.87rem; line-height:1.25;
  font-variant-numeric:tabular-nums; font-weight:680;
}
.bobby-viewer__header > [data-bobby-header] { margin:0; font:inherit; overflow-wrap:anywhere; }
.bobby-viewer__schematic { display:block; width:100%; height:auto; max-height:420px;
  border:0; border-radius:.32rem; box-sizing:border-box; background:#0f1115; }
.bobby-viewer__map { position:relative; overflow:clip; min-width:0; }
.bobby-viewer__scene { position:relative; flex:0 0 100%; width:100%; min-width:0; min-height:0;
  transform-origin:0 0; }
#viewer .bobby-viewer__scene { height:100%; }
.bobby-viewer__map:focus-visible { outline:2px solid #89b7ec; outline-offset:-2px; }
.bobby-viewer__map[data-bobby-panning],.bobby-viewer__map[data-bobby-panning] * {
  cursor:grabbing !important; user-select:none;
}
.bobby-viewer__map-tools { position:absolute; z-index:3; right:.3rem; top:.3rem;
  display:flex; align-items:center; gap:.16rem; background:#13141bea; color:#e6e6ec;
  padding:.17rem; border:1px solid #3e4552; border-radius:.35rem; }
.bobby-viewer__map-tools[hidden] { display:none; }
.bobby-viewer__map-tools button { min-height:1.55rem; min-width:1.55rem; padding:.12rem .32rem;
  border-radius:.24rem; color:inherit; background:#252936; border:1px solid #4b5362; font:inherit; font-size:.72rem; }
.bobby-viewer__map-tools button:not(:disabled) { cursor:pointer; }
.bobby-viewer__map-tools button:disabled { opacity:.52; }
.bobby-viewer__map-tools button:focus-visible { outline:2px solid #89b7ec; outline-offset:1px; }
.bobby-viewer__map-tools output { min-width:2.2rem; text-align:center; font-size:.7rem; font-variant-numeric:tabular-nums; }
.bobby-viewer__stage { display:grid; grid-template-columns:minmax(0,1fr); min-width:0; min-height:0; align-items:start; }
.bobby-viewer__stage .bobby-viewer__map { align-self:start; }
.bobby-viewer__zone-note { font-size:.78rem; color:#a9aab0; margin:.2rem 0 .35rem; }
.bobby-hud__legacy [data-bobby-hud-refresh] { font-size:.76rem; padding:.2rem .45rem; }
.bobby-viewer__stage[data-bobby-hud-visible] { grid-template-columns:var(--bobby-hud-width,clamp(152px,17vw,208px)) minmax(0,1fr); gap:.45rem; }
.bobby-viewer__stage[data-bobby-hud-visible] .bobby-viewer__map {margin-inline-end:var(--bobby-map-gutter,0px)}
#viewer .bobby-viewer>.bobby-viewer__stage { flex:0 0 auto; }
#viewer .bobby-viewer__stage .bobby-viewer__map { min-width:0; align-self:stretch; }
.bobby-viewer__hud { --bobby-hud-icon:16px; --bobby-hud-gap:4px; padding:0 .25rem 0 0; min-width:0; min-height:0; overflow:visible;
  border:0; border-radius:0; background:transparent; }
.bobby-viewer__hud[data-bobby-hud-borrowed] {
  inline-size:calc(100% + var(--bobby-hud-borrowed));position:relative;z-index:1;
}
.bobby-viewer__hud[hidden] { display:none; }
.bobby-viewer__hud { container:bobby-player-hud / inline-size; display:flow-root; }
.bobby-viewer__layers { position:relative; font-size:.72rem; }
.bobby-viewer__layers summary { cursor:pointer; color:#ecedf4; }
.bobby-viewer__layer-menu { position:absolute; right:0; top:calc(100% + .44rem); width:max-content; max-width:12rem;
  background:#161823; border:1px solid #4b5367; border-radius:.30rem; padding:.35rem; box-shadow:0 4px 12px #0009; }
.bobby-viewer__layer-menu label { display:flex; align-items:center; gap:.28rem; margin:.13rem 0; font:inherit; }
.bobby-viewer__layer-menu input { accent-color:#8ac6ff; }
.bobby-viewer__hud-toggle[aria-pressed=true] { color:#a9d8ff; border-color:#658aac; }
.bobby-viewer__hud-toggle,.bobby-viewer__layers summary { white-space:nowrap; }
.bobby-viewer__hud-toggle svg,.bobby-viewer__layers summary svg { width:14px;height:14px;vertical-align:middle;margin-right:.15rem; }
.bobby-viewer [data-bobby-layer=defuse] { animation:bobby-defuse-pulse 1.35s ease-in-out infinite alternate; }
@keyframes bobby-defuse-pulse { from { opacity:.42; } to { opacity:1; } }
@media(prefers-reduced-motion:reduce) { .bobby-viewer [data-bobby-layer=defuse] { animation:none; } }
@media(max-width:710px) {
 .bobby-viewer__stage[data-bobby-hud-visible] { grid-template-columns:minmax(0,1fr); }
 .bobby-viewer__stage .bobby-viewer__map { grid-row:1; }
 .bobby-viewer__stage .bobby-viewer__hud { grid-row:2; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.25rem; padding:0; }
 .bobby-viewer__stage .bobby-viewer__hud[hidden] { display:none; }
 .bobby-viewer__hud > .bobby-hud__legacy { grid-column:1 / -1; }
}
@media(min-width:1000px) and (min-height:680px) {
 :is(#viewer,#studio-viewer) .bobby-viewer__stage .bobby-viewer__map {
   height:auto;min-height:var(--roomy-replay-height);align-self:stretch;
 }
 :is(#viewer,#studio-viewer) .bobby-viewer__stage .bobby-viewer__scene {position:absolute;inset:0;height:100%}
 :is(#viewer,#studio-viewer) .bobby-viewer .bobby-viewer__schematic {width:100%;height:100%;max-height:none;background:transparent}
}
/* Use equal letterbox margins only where there is enough room for the square. */
@media(680px <= height <= 792px) {
 @container bobby-replay (min-width:802px) {
   .bobby-viewer__stage {--bobby-hud-width:232px;--bobby-map-gutter:23px}
   .bobby-viewer__hud {--bobby-hud-gap:6px}
 }
}
@container bobby-replay (min-width:1140px) {
 .bobby-viewer__stage {--bobby-hud-width:240px;--bobby-map-gutter:32px}
 .bobby-viewer__hud {--bobby-hud-icon:18px;--bobby-hud-gap:7px}
}
.bobby-viewer__rail { margin-top:.3rem; display:block; color:#a1a1aa; font-size:.68rem; }
.bobby-viewer__rail input { display:block; width:100%; margin:0; min-height:1.65rem;
  accent-color:#10b981; cursor:pointer; }
.bobby-viewer__rail input:focus-visible { outline:2px solid #10b981; outline-offset:3px; }
.bobby-viewer__transport {display:flex;align-items:center;flex-wrap:wrap;gap:.24rem;margin-top:.42rem}
#tactical-studio .bobby-viewer__transport button {padding:.15rem .4rem;min-height:1.65rem;font-size:.72rem}
#tactical-studio .bobby-viewer__transport [aria-pressed=true] {color:#dbeaff;background:#33405b;border-color:#779de1}
.bobby-viewer__track {position:relative}
.bobby-viewer__track input {display:block;margin:0}
.bobby-viewer__pips {position:relative;margin-inline:8px;min-height:14px}
.bobby-viewer__pips:empty {display:none}
.bobby-viewer__pip-group {position:absolute;top:0;transform:translateX(-50%);display:flex;gap:1px}
#tactical-studio .bobby-viewer__pips button[data-bobby-pip] {display:grid;place-items:center;min-height:0;min-width:12px;
  height:13px;padding:0;background:none;border:0;cursor:pointer;color:var(--pip)}
.bobby-viewer__pips button[data-bobby-pip]::before {content:"";width:7px;height:7px;background:currentColor;border-radius:50%;box-shadow:0 0 0 1px #15181e}
.bobby-viewer__pips button[data-bobby-pip]:is(:hover,:focus-visible)::before {box-shadow:0 0 0 1px #fff}
[data-bobby-pip=damage] {--pip:#fb923c}
[data-bobby-pip=kill] {--pip:#f87171}
[data-bobby-pip=plant] {--pip:#facc15}
[data-bobby-pip=annotation] {--pip:#4ade80}
.bobby-viewer__foot { color:#a1a1aa; margin-top:.15rem; font-size:.69rem; justify-content:flex-end; }
.bobby-viewer__info { position:relative; }
.bobby-viewer__info summary { cursor:pointer; display:grid;place-items:center;list-style:none;
  padding:.15rem; min-width:1.25rem; min-height:1.25rem; border-radius:50%;font-size:.79rem; }
.bobby-viewer__info summary::-webkit-details-marker { display:none; }
.bobby-viewer__info summary:is(:focus-visible,:hover),.bobby-viewer__info[open] summary { outline:1px solid #82b6ed;color:#cde7ff; }
.bobby-viewer__info-body { position:absolute;z-index:5; right:0;bottom:calc(100% + .25rem);width:min(16rem,70vw);
  box-sizing:border-box;padding:.45rem .55rem;background:#15181e;border:1px solid #414955;border-radius:.32rem;
  line-height:1.35;overflow-wrap:anywhere;box-shadow:0 4px 15px #0007; }
.bobby-viewer__info-body p { margin:.16rem 0; }
.bobby-viewer__info-body [hidden] {display:none;}
.bobby-viewer__presence { color:#e4e4e7; }
.bobby-viewer [data-bobby-player-id]:is(:hover,:focus-visible) { opacity:1; }
`;

  function html(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text != null) element.textContent = text;
    return element;
  }

  function svg(tag, props, parent, label) {
    const element = document.createElementNS(NS, tag);
    Object.entries(props).forEach(([key, value]) => element.setAttribute(key, value));
    if (label != null) element.textContent = label;
    if (parent) parent.append(element);
    return element;
  }

  function mapX(x, f=BASE_FRAME) { return f.x + x * f.width / 100; }
  function mapY(y, f=BASE_FRAME) { return f.y + y * f.height / 100; }

  function zone(canvas, label, x, y, w, h) {
    svg("rect", {
      x: mapX(x), y: mapY(y), width: w * WIDTH / 100, height: h * HEIGHT / 100,
      rx: 10, fill: "#202024", stroke: "#4c4c53", "stroke-width": 1.15,
    }, canvas);
    svg("text", {
      x: mapX(x + 2), y: mapY(y + 6),
      fill: "#b4b4bc", "font-size": 13, "font-weight": 750, "letter-spacing": 1.5,
    }, canvas, label);
  }

  function marker(canvas, player, focusPlayerId, real, frame, focusSide, remaining) {
    const x = mapX(player.x,frame), y = mapY(player.y,frame);
    const focus = !real || !focusSide ? "neutral" : player.side === focusSide ? "selected" : "opponent";
    const opacity = remaining>0 || focusPlayerId === player.id ? 1 : focusPlayerId ? .50 : focus === "opponent" ? .73 : 1;
    const g = svg("g", {"data-bobby-player-id": player.id, "data-bobby-side": player.side, "data-bobby-focus":focus, tabindex:0, opacity}, canvas);
    const label = (typeof player.label === "string" && player.label.trim()) || player.side;
    const place = real && typeof player.nativeCallout === "string" && player.nativeCallout.trim()
      ? " · " + player.nativeCallout : "";
    const color = player.side === "T" ? {fill: "#fbbd70", outline: "#ffdaa8"} : {fill: "#72deff", outline: "#c7f2ff"};
    const title = label + " (" + player.side + ")" + place + (remaining ? " · flash remaining " + badgeText(remaining) : "");
    svg("title", {}, g, title);
    g.setAttribute("aria-label", title);
    svg("circle", {cx: x, cy: y, r: 14, fill: color.fill, opacity: 0.17}, g);
    const dot = {fill:color.fill, stroke:color.outline, "stroke-width":focusPlayerId === player.id ? 3 : 1.5};
    if (real && player.side === "T")
      svg("path", {...dot, d:`M ${x} ${y-8} l 8 8 -8 8 -8 -8 z`}, g);
    else svg("circle", {...dot, cx:x, cy:y, r:7}, g);
    return {id:player.id, x, y, opacity, label, remaining, left:player.x > 68};
  }

  // Only text and badge boxes are laid out. Player and effect coordinates never move.
  const LABEL_HEIGHT = 16, LABEL_PADDING = 5;
  const clamp = (n, lo, hi) => Math.max(lo, Math.min(n, Math.max(lo, hi)));

  const touches = (a,b) => a.x < b.x+b.width+1 && b.x < a.x+a.width+1 &&
    a.y < b.y+b.height+1 && b.y < a.y+a.height+1;
  function placedBox(row, width, height, obstacles, onlyAbove) {
    const xMax=width-row.width-2, yMax=height-row.height-2;
    if (xMax<2 || yMax<2) return null;
    const xs=new Set([clamp(row.x,2,xMax),clamp(row.dotX+row.offset,2,xMax),
      clamp(row.dotX-row.offset-row.width,2,xMax),2,xMax]);
    const ys=new Set([clamp(row.y,2,yMax),2,yMax]);
    for(const b of obstacles){
      xs.add(clamp(b.x-row.width-2,2,xMax));xs.add(clamp(b.x+b.width+2,2,xMax));
      ys.add(clamp(b.y-row.height-2,2,yMax));ys.add(clamp(b.y+b.height+2,2,yMax));
    }
    let best=null, cost=Infinity;
    for(const y of ys) for(const x of xs){
      if(onlyAbove && y+row.height>=row.dotY-1) continue;
      const score=(x-row.x)**2+(y-row.y)**2;
      if(score>=cost) continue;
      const box={x,y,width:row.width,height:row.height};
      if(!obstacles.some(b=>touches(box,b))){best=box;cost=score;}
    }
    return best;
  }
  // Stable screen-space layout. A player dot never moves. Reserve all dots first,
  // then flash timers, then nameplates. Hide a label rather than cover evidence.
  function separateLabels(rows, width, height, obstacles) {
    const ordered=[...rows].sort((a,b)=>a.start-b.start || a.x-b.x || a.id.localeCompare(b.id));
    for(const row of ordered){
      const box=placedBox({...row,height:LABEL_HEIGHT},width,height,obstacles,false);
      if(!box) { row.hidden=true;continue; }
      obstacles.push(box);Object.assign(row,box);
    }
    return ordered;
  }

  const badgeText = seconds => seconds < .1 ? "<0.1s" : seconds.toFixed(1)+"s";
  function glyph(key,size=14) {
    const icon=window.BobbyIcons?.glyph?.(key,{size});
    return icon?.namespaceURI===NS && icon.localName==="svg"?icon:null;
  }
  function paintGlyph(icon,x,y,g,color) {
    icon.setAttribute("x",String(x));icon.setAttribute("y",String(y));
    if(color)icon.setAttribute("color",color);
    g.append(icon);
  }
  function drawTimers(markers, leaders, badges, width, height, scale, obstacles) {
    for(const mark of markers.filter(m=>m.remaining>0).sort((a,b)=>a.id.localeCompare(b.id))) {
      const dotX=mark.x*scale, dotY=mark.y*scale, offset=8*scale+3;
      const icon=mark.blind?glyph("blind"):null, extra=icon?14:0;
      const text=badgeText(mark.remaining), w=8+text.length*6.8+extra, h=icon?17:16;
      const row={dotX,dotY,offset,x:dotX-w/2,y:dotY-offset-h,width:w,height:h};
      // At the very top edge the closest unoccupied slot can be beside the dot.
      const box=placedBox(row,width,height,obstacles,true)||placedBox(row,width,height,obstacles,false);
      if(!box) continue; // At unusably small sizes each marker still has its timer in its title.
      obstacles.push(box);
      const x=box.x/scale, y=box.y/scale;
      if(Math.abs(box.x-row.x)>2 || Math.abs(box.y-row.y)>2)
        svg("line",{x1:mark.x,y1:mark.y,x2:clamp(dotX,box.x,box.x+w)/scale,
          y2:clamp(dotY,box.y,box.y+h)/scale,stroke:"#f4edba","stroke-width":.8/scale},leaders);
      const g=svg("g",{"data-bobby-flash-timer":mark.id,"data-remaining-seconds":mark.remaining,
        "aria-label":"Flash remaining "+text},badges);
      svg("rect",{x,y,width:w/scale,height:h/scale,rx:h/(2*scale),fill:"#fff2c4",stroke:"#292113","stroke-width":1/scale},g);
      if(icon) {
        const sub=svg("g",{"data-bobby-layer":"blind","data-bobby-actor":mark.id,
          transform:`translate(${x+3/scale} ${y+1.5/scale}) scale(${1/scale})`},g);
        paintGlyph(icon,0,0,sub,"#171612");
      }
      svg("text",{x:x+(w+extra)/(2*scale),y:y+(icon?12:11.5)/scale,"text-anchor":"middle","font-size":10.5/scale,
        "font-weight":750,fill:"#171612"},g,text);
    }
  }

  function drawStateBadges(markers, badges, width, height, scale, obstacles) {
    for(const marker of markers) for(const [kind,enabled,key,w,h] of [
      ["defuse",marker.defuse,"defuse-kit",32,17],["blind",marker.blind && !marker.remaining,"blind",18,17],
      ["crouch",marker.duck,"crouch",18,17],["walk-badge",marker.walk,"walk",18,17],
      ["spotted",marker.spotted,"spotted",18,17]]) {
      if(!enabled)continue;
      const dotX=marker.x*scale,dotY=marker.y*scale,offset=12*scale+3;
      const anchor={dotX,dotY,offset,width:w,height:h,x:dotX+offset,y:dotY+h/3};
      const box=placedBox(anchor,width,height,obstacles,false);
      if(!box)continue; // Prefer a missing optional badge over hiding a dot or timer.
      obstacles.push(box);
      const g=svg("g",{"data-bobby-layer":kind==="defuse"?"defuse-badge":kind,
        "data-bobby-actor":marker.id,transform:`translate(${box.x/scale} ${box.y/scale}) scale(${1/scale})`},badges);
      svg("title",{},g,{defuse:"Defusing",blind:"Blind",crouch:"Crouching","walk-badge":"Walking",spotted:"Spotted"}[kind]);
      const color={defuse:"#6bf0ff",blind:"#ffffff",crouch:"#d4d9df","walk-badge":"#d4d9df",spotted:"#ffb968"}[kind];
      svg("rect",{x:0,y:0,width:w,height:h,rx:3,fill:"#171821",stroke:color,"stroke-width":.9},g);
      const icon=glyph(key);
      if(icon)paintGlyph(icon,2,1.5,g,color);
      if(kind==="defuse")svg("text",{x:icon?23.5:16,y:11.7,"text-anchor":"middle",
        "font-size":8.5,"font-weight":750,fill:color},g,"DEF");
      else if(!icon && kind==="crouch")svg("path",{d:"M 4 6 L 9 11 L 14 6",fill:"none",stroke:color,"stroke-width":1.7},g);
      else if(!icon && kind==="spotted") {
        svg("path",{d:"M 3 8.5 Q 9 2 15 8.5 Q 9 15 3 8.5 Z",fill:"none",stroke:color,"stroke-width":1.2},g);
        svg("circle",{cx:9,cy:8.5,r:1.45,fill:color},g);
      } else if(!icon) {
        svg("text",{x:9,y:11.3,"text-anchor":"middle","font-size":9,
          "font-weight":750,fill:color},g,kind==="blind"?"!":"W");
      }
    }
  }

  function renderPlayerLabels(canvas, leaders, labels, badges, markers, frame, zoom) {
    const scale = Math.abs(canvas.getScreenCTM?.()?.a || 0) / zoom;
    labels.replaceChildren(); leaders.replaceChildren(); badges.replaceChildren();
    if (!Number.isFinite(scale) || scale < 0.04 || !markers.length) return;
    const width = 640 * scale, height = (frame.height + 44) * scale;
    const maximum = Math.min(133, Math.max(22, width * .44)) - LABEL_PADDING * 2;
    const r=8.5*scale;
    const obstacles=markers.map(m=>({x:m.x*scale-r,y:m.y*scale-r,width:2*r,height:2*r}));
    drawTimers(markers, leaders, badges, width, height, scale, obstacles);
    drawStateBadges(markers,badges,width,height,scale,obstacles);
    const ordered = separateLabels(markers.map(mark => {
      const g = svg("g", {"data-bobby-player-label":mark.id, opacity:mark.opacity}, labels);
      const box = svg("rect", {"height":LABEL_HEIGHT / scale, rx:3 / scale,
        fill:"#09090b", "fill-opacity":.85, stroke:"rgba(255,255,255,0.12)", "stroke-width":1 / scale}, g);
      const points = Array.from(mark.label.normalize("NFC")).slice(0,44);
      const text = svg("text", {"font-size":11 / scale, "font-weight":600, fill:"#f2f9ff"}, g, points.join(""));
      let cut = points.join("") !== mark.label;
      while (points.length > 1 && text.getComputedTextLength() * scale > maximum) {
        points.pop(); cut = true; text.textContent = points.join("") + "…";
      }
      if (cut) text.textContent = points.join("") + "…";
      const boxWidth = Math.min(maximum, text.getComputedTextLength() * scale) + LABEL_PADDING * 2;
      if (text.getComputedTextLength() * scale > maximum) {
        text.setAttribute("textLength",maximum / scale);
        text.setAttribute("lengthAdjust","spacingAndGlyphs");
      }
      const dotX = mark.x * scale, dotY = mark.y * scale, offset = 7 * scale + 4;
      const start = clamp(dotY - LABEL_HEIGHT * .5,3,height - LABEL_HEIGHT - 3);
      const x = clamp(mark.left ? dotX - offset - boxWidth : dotX + offset,3,width - boxWidth - 3);
      return {...mark, dotX, dotY, start, offset, g, box, text, width:boxWidth, x, desiredX:x, y:start};
    }), width, height, obstacles);
    for (const row of ordered) {
      if (row.hidden) {row.g.remove(); continue;}
      row.g.setAttribute("transform", "translate(" + row.x / scale + " " + row.y / scale + ")");
      row.box.setAttribute("width", row.width / scale);
      row.text.setAttribute("x", LABEL_PADDING / scale);
      row.text.setAttribute("y", 11.75 / scale);
      if (Math.abs(row.y - row.start) < 1 && Math.abs(row.x - row.desiredX) < 1 &&
          Math.abs(row.start + LABEL_HEIGHT * .5 - row.dotY) < 1) continue;
      svg("line", {"data-bobby-label-leader":row.id, x1:row.dotX / scale,y1:row.dotY / scale,
        x2:clamp(row.dotX,row.x,row.x + row.width) / scale,
        y2:clamp(row.dotY,row.y,row.y + LABEL_HEIGHT) / scale,
        stroke:"rgba(255,255,255,0.35)", "stroke-width":1 / scale}, leaders);
    }
  }

  function validCoordinate(value) {
    return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100;
  }

  function plotPoint(point, profile) {
    return point && (profile !== "candidate" || point.projectionStatus === "candidate_projected")
      && !["invalid_world", "outside_overview", "patch_not_verified"].includes(point.projectionStatus)
      && validCoordinate(point.x) && validCoordinate(point.y);
  }

  function observedPlayers(moment, real, focusSide, profile) {
    const records = moment && Array.isArray(moment.players) ? moment.players : [];
    const idCounts = new Map();
    records.forEach(p => {
      if (p && typeof p.id === "string") idCounts.set(p.id, (idCounts.get(p.id) || 0) + 1);
    });
    const sides = real ? ["CT", "T"] : ["CT"];
    return records.filter(p => p && sides.includes(p.side) && typeof p.id === "string"
      && p.id.trim() && p.isAlive !== false && idCounts.get(p.id) === 1 && plotPoint(p, profile));
  }

  // Only the exact, round-bound native overlay can supply timers/markers. Never
  // infer an effect from an actor position or extend an unbounded smoke by age.
  function emptyOverlay(){return {effects:[],remaining:new Map()};}
  const tickInt = n => Number.isSafeInteger(n) && n>=0;
  function replayOverlay(round,moment,players,profile) {
    const out=emptyOverlay(), proof=moment?.replayOverlay, source=round?.source;
    if (!proof || !source || round.evidenceKind!=="recorded" || source.tickClock!=="demo" || source.parser!=="demoparser2" ||
        proof.ruleset!=="bobby-replay-overlay-v1" || proof.tick!==moment.tick || !tickInt(moment.tick) ||
        moment.id!=="tick-"+moment.tick || !/^[a-f0-9]{64}$/.test(proof.demoSha256) ||
        proof.demoSha256!==source.demoSha256 || proof.roundNumber!==source.roundNumber ||
        source.roundNumber!==round.round || !tickInt(round.round) || !tickInt(source.freezeEndTick) ||
        (!tickInt(source.roundEndTick) || (source.scoreEndTick!=null && source.roundEndTick!==source.scoreEndTick)) || moment.tick<source.freezeEndTick || moment.tick>=source.roundEndTick ||
        ![64,128].includes(source.tickRate)) return out;
    const effects=Array.isArray(proof.effects) && proof.effects.length<=64 ? proof.effects : [];
    const flashes=Array.isArray(proof.flashes) && proof.flashes.length<=10 ? proof.flashes : [];
    const freq=(items,key)=>{const counts=new Map();
      for(const x of items) counts.set(x?.[key],(counts.get(x?.[key])||0)+1);return counts;};
    const roster=Array.isArray(round.roster) && round.roster.length<=16 ? round.roster : [];
    const rosterIds=freq(roster,"id"),sideById=new Map(roster.filter(p=>p && rosterIds.get(p.id)===1).map(p=>[p.id,p.side]));
    const ids=freq(effects,"id"), victims=freq(flashes,"playerId"), blindReceipts=freq(flashes,"sourceOrdinal");
    for(const e of effects){
      const name=e?.kind==="smoke" ? "smokegrenade_detonate" : e?.kind==="flash" ? "flashbang_detonate" : null;
      if(!name || e.source!==name || !tickInt(e.sourceOrdinal) || e.id!==name+":"+e.sourceOrdinal ||
          ids.get(e.id)!==1 || !tickInt(e.entityId) || e.entityId<1 || e.entityId>65535 ||
          !["T","CT"].includes(e.side) || sideById.get(e.throwerId)!==e.side || e.coordinateSource!=="native_effect_xyz" ||
          !tickInt(e.tick) || e.tick<source.freezeEndTick || e.tick>moment.tick || !plotPoint(e,profile)) continue;
      const world=e.world,c=source.projectionConfig;
      if (!c || ![c.originX,c.originY,c.scale,c.referencePixels].every(Number.isFinite) ||
          c.scale<=0 || c.referencePixels!==1024 || !world ||
          ![world.x,world.y,world.z].every(n=>Number.isFinite(n)&&Math.abs(n)<=1000000) ||
          ![world.x,world.y,world.z].some(n=>n!==0)) continue;
      const span=c.scale*c.referencePixels;
      if(Math.abs((world.x-c.originX)*100/span-e.x)>.001 || Math.abs((c.originY-world.y)*100/span-e.y)>.001) continue;
      const expired=e.expireTick!=null || e.expirySource!=null;
      if(expired && (e.kind!=="smoke" || e.expirySource!=="smokegrenade_expired" || !tickInt(e.expirySourceOrdinal) || !tickInt(e.expireTick) || e.expireTick>=source.roundEndTick ||
          e.expireTick<=e.tick || moment.tick>=e.expireTick)) continue;
      if(!expired && moment.tick!==e.tick) continue;
      out.effects.push(e);
    }
    const living=new Set(players.filter(p=>p.isAlive===true && sideById.get(p.id)===p.side).map(p=>p.id));
    for(const f of flashes) {
      if(!f || victims.get(f.playerId)!==1 || !living.has(f.playerId) || f.source!=="player_blind" ||
         !tickInt(f.sourceOrdinal) || blindReceipts.get(f.sourceOrdinal)!==1 ||
         typeof f.effectId!=="string" || !/^flashbang_detonate:(0|[1-9][0-9]{0,8})$/.test(f.effectId) ||
         !tickInt(f.startTick) || f.startTick<source.freezeEndTick || f.startTick>moment.tick ||
         !Number.isFinite(f.durationSeconds) || f.durationSeconds<=0 || f.durationSeconds>60 ||
         !Number.isFinite(f.remainingSeconds) || f.remainingSeconds<=0 || f.remainingSeconds>f.durationSeconds) continue;
      const expected=f.durationSeconds-(moment.tick-f.startTick)/source.tickRate;
      if(expected>0 && Math.abs(expected-f.remainingSeconds)<=.001) out.remaining.set(f.playerId,f.remainingSeconds);
    }
    return out;
  }

  function drawEffect(canvas,e,tick,frame,clock) {
    const x=mapX(e.x,frame),y=mapY(e.y,frame);
    const g=svg("g",{"data-bobby-effect":e.kind,"data-effect-tick":e.tick,
      "data-effect-id":e.id,tabindex:0},canvas);
    const status=e.kind==="flash" ? "Flashbang detonation" :
      tick===e.tick ? "Smoke detonation" : "Active smoke (recorded expiry)";
    const sinceFreeze=(e.tick-clock.freezeEndTick)/clock.tickRate;
    const title=status+" · "+e.side+" · tick "+e.tick+" (+"+sinceFreeze.toFixed(1)+" s)"+
      (e.expireTick!=null ? " · expires at tick "+e.expireTick : "");
    g.setAttribute("aria-label",title);svg("title",{},g,title);
    if (e.kind==="smoke") {
      // A diagram glyph, not a claimed radius or volume.
      svg("circle",{cx:x,cy:y,r:13,fill:"#cbd3d9","fill-opacity":.23,
        stroke:"#dae1e5","stroke-width":1,"stroke-opacity":.72},g);
      svg("circle",{cx:x,cy:y,r:2.8,fill:"#f1f4f7",stroke:"#36404a","stroke-width":1},g);
    } else {
      svg("path",{d:`M${x},${y-9} l2.4,5.6 5.9,-2.1 -3.3,5.3 4.9,3.9 -6.3,.2 -.5,6.1 -3.6,-5.1 -5.6,2.9 2.3,-5.7 -5.3,-3.6 6.2,-.8 z`,
        fill:"#ffeb9f",stroke:"#322a15","stroke-width":1.4},g);
    }
  }

  function contactPoint(contact, tick, role, profile) {
    if (!contact || contact.tick !== tick) return null;
    const point = role === "effect" ? contact.effect : contact[role + "Position"];
    if (!plotPoint(point, profile)) return null;
    if (role === "effect") return point.tick === tick ? point : null;
    return point.positionSampleTick === tick && point.positionSource === "parse_ticks_exact" ? point : null;
  }

  function drawContact(canvas, contact, tick, profile, frame) {
    if (!contact || contact.tick !== tick) return 0;
    let count = 0;
    const fatal = contact.uiKind === "kill" || contact.uiKind === "finalKill";
    for (const role of ["attacker", "victim"]) {
      const point = contactPoint(contact, tick, role, profile);
      if (!point) continue;
      const x = mapX(point.x,frame), y = mapY(point.y,frame);
      const g = svg("g", {"data-contact-marker": role, "data-contact-tick": tick}, canvas);
      svg("title", {}, g, "Exact " + (fatal && role === "victim" ? "death" : role) + " position · tick " + tick);
      const color = role === "attacker" ? "#f5d67d" : "#fca8ae";
      svg("circle", {cx: x, cy: y, r: 13, fill: "none", stroke: color, "stroke-width": 2.5}, g);
      if (fatal && role === "victim") {
        svg("path", {d: "M" + (x - 5) + "," + (y - 5) + " L" + (x + 5) + "," + (y + 5) +
          " M" + (x - 5) + "," + (y + 5) + " L" + (x + 5) + "," + (y - 5),
        stroke: color, "stroke-width": 2.5}, g);
      }
      count++;
    }
    const effect = contactPoint(contact, tick, "effect", profile);
    if (effect) {
      const g = svg("g", {"data-contact-marker": "effect", "data-contact-tick": tick}, canvas);
      svg("title", {}, g, "Recorded effect position · tick " + tick);
      svg("circle", {cx: mapX(effect.x,frame), cy: mapY(effect.y,frame), r: 18, fill: "none",
        stroke: "#f5d67d", "stroke-width": 2, "stroke-dasharray": "3 3"}, g);
      count++;
    }
    return count;
  }

  const object = value=>value!==null && typeof value==="object" && !Array.isArray(value);
  const bounded = (value,lo,hi)=>typeof value==="number" && Number.isFinite(value) && value>=lo && value<=hi;
  const stateText = value=>typeof value==="string" && value.trim() ? value.trim().slice(0,96) : null;
  const itemKey = value=>window.BobbyIcons?.key?.(value) ||
    stateText(value)?.toLowerCase().replace(/^weapon_/,"").replace(/[-\s]+/g,"_") || "";
  // A recorded held item does not need a complete inventory and is not evidence of a slot.
  const activeFirearms=new Set(("ak47 aug awp famas g3sg1 galilar m249 m4a1 m4a1_silencer mac10 mag7 mp5sd mp7 mp9 negev nova p90 sawedoff scar20 sg556 ssg08 ump45 xm1014 bizon " +
    "glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver").split(" ").map(itemKey));
  const firearmNames={ak47:"AK-47",usp:"USP-S",usp_silencer:"USP-S",glock:"Glock-18",m4a1s:"M4A1-S",m4a1_silencer:"M4A1-S",dualies:"Dual Berettas",revolver:"R8 Revolver"};
  const money = value=>bounded(value,0,1000000) ? "$"+value.toLocaleString("en-US") : "—";
  const buys = {pistol:"Pistol",eco:"Eco",force:"Force",full:"Full"};
  const gearLabels = {armor:"Armor","armor-helmet":"Armor and helmet","defuse-kit":"Defuse kit",c4:"C4",smoke:"Smoke",
    flashbang:"Flash",hegrenade:"HE",molotov:"Molotov",incendiary:"Incendiary",decoy:"Decoy"};
  const utilityTypes=["smoke","flashbang","hegrenade","molotov","incendiary","decoy"];
  const heldItems=new Set([...activeFirearms,...utilityTypes,"knife","taser","zeus"]);
  const statusKeys={BLIND:"blind",SCOPE:"scope",DEFUSE:"defuse-kit"};
  const liveFields = {BLIND:s=>bounded(s?.flash_duration,.8,60) ||
    bounded(s?.flash_remaining_seconds,.8,60), SCOPE:s=>s?.is_scoped===true,
    DEFUSE:s=>s?.is_defusing===true};
  function uniquePlayers(list) {
    const rows=Array.isArray(list)?list.filter(p=>object(p)&&typeof p.id==="string"&&p.id):[];
    const count=new Map();
    for(const p of rows) count.set(p.id,(count.get(p.id)||0)+1);
    return new Map(rows.filter(p=>count.get(p.id)===1 && ["T","CT"].includes(p.side)).map(p=>[p.id,p]));
  }
  function playerNumberBadge(numbers, id, side) {
    // Only show the round's server-provided assignment, shared with JSON export.
    if(!object(numbers) || typeof id!=="string" || !Object.hasOwn(numbers,id))return null;
    const value=numbers[id], first=side==="CT"?1:side==="T"?6:0;
    if(!first || !Number.isInteger(value) || value<first || value>first+4 ||
        Object.values(numbers).filter(other=>other===value).length!==1)return null;
    const badge=html("span","bobby-player-number",String(value));
    badge.dataset.bobbyPlayerNumber=String(value);
    badge.title="Player-"+value;
    return badge;
  }
  function hudEvidence(round, moment) {
    const block=object(round?.player_states)?round.player_states:null, roster=uniquePlayers(round?.roster);
    const exact=tickInt(moment?.tick) && moment.id==="tick-"+moment.tick && round?.source?.tickClock==="demo";
    const sample=exact && object(block?.samples) && Object.hasOwn(block.samples,String(moment.tick))
      ? block.samples[String(moment.tick)] : null;
    const states=new Map();
    if(object(sample)) for(const [id,p] of roster) {
      if(Object.hasOwn(sample,id) && object(sample[id]) &&
        (sample[id].side==null || sample[id].side===p.side)) states.set(id,sample[id]);
    }
    return {block,roster,states,playerNumbers:round?.playerNumbers,legacy:exact?uniquePlayers(moment?.players):new Map()};
  }
  function equipmentIcon(key,label,{active=false,weapon=false,muted=false}={}) {
    const icon=html("span","bobby-hud__icon");
    icon.setAttribute("title",label);
    icon.setAttribute("data-bobby-hud-icon",key);
    if(active)icon.setAttribute("data-bobby-hud-active","true");
    if(weapon)icon.dataset.bobbyHudWeapon="";
    if(muted)icon.dataset.bobbyHudMuted="";
    const custom=window.BobbyIcons?.render?.(key,{label});
    if(custom instanceof Element)icon.append(custom);
    else icon.textContent=label;
    return icon;
  }
  function hpRing(health, armor, alive, state, side) {
    const dial=html("span","bobby-hud__hp");
    dial.dataset.bobbyHudHp="";
    if(alive===false) {
      dial.title="Eliminated";
      dial.append(equipmentIcon("skull","Eliminated"));
      return dial;
    }
    const ring=svg("svg",{viewBox:"0 0 44 44","aria-hidden":"true",focusable:"false"},dial);
    const track={cx:22,cy:22,r:16,fill:"none","stroke-width":3};
    svg("circle",{...track,class:"bobby-hud__hp-track"},ring);
    const arc=(props,value,key)=>svg("circle",{...props,pathLength:100,transform:"rotate(-90 22 22)",
      "stroke-dasharray":value+" "+(100-value),"data-bobby-hud-arc":key},ring);
    if(health!==null)arc(track,health,"hp");
    if(armor>0)arc({...track,r:20,"stroke-width":1.5},armor,"armor");
    const value=html("span","bobby-hud__hp-value",health===null?"—":String(health));
    dial.title=health===null?"HP unavailable":health+" HP";
    dial.append(value);
    const badge=(corner,key,label)=>{
      const icon=equipmentIcon(key,label);
      icon.dataset.bobbyHudRingBadge=corner;
      dial.append(icon);
    };
    if(armor>0) {
      const helmet=state?.has_helmet===true;
      const label=armor+(helmet?" armor and helmet":" armor");
      const shield=html("span","bobby-hud__icon");shield.dataset.bobbyHudRingBadge="armor";
      shield.dataset.bobbyHudIcon=helmet?"armor-helmet":"armor";
      shield.title=label;shield.setAttribute("role","img");shield.setAttribute("aria-label",label);
      const outline=svg("svg",{viewBox:"0 0 16 16",fill:"none",stroke:"currentColor","stroke-width":1.5,
        "stroke-linejoin":"round","stroke-linecap":"round","aria-hidden":"true"},shield);
      svg("path",{d:"M8 1.4 13.8 3v4.7c0 3.1-2 5.3-5.8 6.9-3.8-1.6-5.8-3.8-5.8-6.9V3L8 1.4z"},outline);
      if(helmet)svg("path",{d:"M5.1 8.5a2.9 2.9 0 0 1 5.8 0H5.1zm3.5 0v1.2h2.3"},outline);
      dial.append(shield);
    }
    if(side==="T" && state?.has_c4===true) badge("c4","c4","C4 carrier");
    return dial;
  }
  function utilityCount(utility,key) {
    if(!object(utility))return 0;
    // Current evidence uses canonical keys and counts; tolerate an explicit
    // boolean/alias in older evidence without adding contradictory quantities.
    if(Object.hasOwn(utility,key)) {
      const value=utility[key];
      return value===true?1:Number.isSafeInteger(value)&&bounded(value,0,8)?value:0;
    }
    const aliases=Object.entries(utility).filter(([name])=>itemKey(name)===key);
    const value=aliases.length===1?aliases[0][1]:null;
    return value===true?1:Number.isSafeInteger(value)&&bounded(value,0,8)?value:0;
  }
  function renderHud(hud, evidence, flash, interactive, refresh) {
    const {block,roster,states,playerNumbers,legacy}=evidence;
    const previous=hud.contains(document.activeElement)?document.activeElement.getAttribute("data-bobby-hud-player"):null;
    hud.replaceChildren();
    for(const side of ["CT","T"]) {
      const group=html("section","bobby-hud__team");group.dataset.bobbyHudTeam=side;
      group.setAttribute("aria-label",side+" player status");
      const header=html("div","bobby-hud__header");
      const eco=block?.team_economy?.[side], buy=Object.hasOwn(buys,eco?.buy_type||"")?buys[eco.buy_type]:"";
      const economy=html("span",null,[bounded(eco?.team_equip_value,0,1000000)?money(eco.team_equip_value):"",buy].filter(Boolean).join(" · "));
      economy.dataset.bobbyHudEconomy=side;
      header.append(html("strong",null,side),economy);
      group.append(header);
      for(const [id,p] of roster) if(p.side===side) {
        const state=states.get(id);
        const old=legacy.get(id)?.side===side?legacy.get(id):null;
        const health=bounded(state?.health,0,100)?state.health:null;
        const armor=bounded(state?.armor_value,0,100)?state.armor_value:null;
        const alive=health===0?false:typeof state?.is_alive==="boolean"?state.is_alive:
          typeof old?.isAlive==="boolean"?old.isAlive:health!==null?health>0:null;
        const row=html(interactive?"button":"div","bobby-hud__row");
        row.dataset.bobbyHudPlayer=id;
        row.dataset.bobbyHudAlive=alive===null?"unknown":String(alive);
        if(interactive)row.type="button";
        const hp=hpRing(health,armor,alive,state,side);
        const identity=html("span","bobby-hud__identity");
        const name=stateText(p.label)||"Unknown player";
        const place=stateText(state?.last_place_name)||stateText(old?.nativeCallout);
        const title=html("span","bobby-hud__name");title.title=place?name+" · "+place:name;
        const number=playerNumberBadge(playerNumbers,id,side);
        if(number)title.append(number," ");
        title.append(html("span","bobby-hud__name-text",name));
        const cash=html("span","bobby-hud__cash",bounded(state?.balance,0,1000000)?money(state.balance):"");
        const status=html("span","bobby-hud__status");
        const inventory=html("span","bobby-hud__inventory");
        inventory.dataset.bobbyHudHolstered="";
        const held=html("span","bobby-hud__held");held.dataset.bobbyHudHeld="";
        if(alive!==false) {
          const activeKey=itemKey(state?.active_weapon_name);
          // A live exact-tick observation, not remaining slots or an old inferred knife.
          const active=alive===true && (state?.is_alive===true || old?.isAlive===true) &&
            heldItems.has(activeKey)?activeKey:"";
          if(side==="CT" && state?.has_defuser===true)
            inventory.append(equipmentIcon("defuse-kit",gearLabels["defuse-kit"]));
          for(const key of utilityTypes) if(active!==key) {
            for(let i=0;i<utilityCount(state?.utility,key);i++)inventory.append(equipmentIcon(key,gearLabels[key]));
          }
          const firearms=new Set([itemKey(state?.primary),itemKey(state?.secondary)]);
          for(const key of firearms) if(activeFirearms.has(key) && key!==active) {
            inventory.append(equipmentIcon(key,firearmNames[key]||key.toUpperCase(),{weapon:true}));
          }
          if(active) {
            const label=firearmNames[active]||gearLabels[active]||(active==="knife"?"Knife":active.toUpperCase());
            held.append(equipmentIcon(active,label,{active:true,weapon:active==="knife"||activeFirearms.has(active)}));
          }
          for(const [key,test] of Object.entries(liveFields)) if(test(state) || (key==="BLIND" && (flash.get(id)||0)>=.8)){
            const pill=html("span","bobby-hud__pill");pill.dataset.bobbyHudStatus=key;
            const label={BLIND:"Blinded",SCOPE:"Scoped",DEFUSE:"Defusing"}[key];
            pill.title=label;pill.setAttribute("aria-label",label);pill.setAttribute("role","img");
            const icon=glyph(statusKeys[key]);if(icon)pill.append(icon);else pill.textContent=key.charAt(0);
            status.append(pill);
          }
        }
        identity.append(title,cash,status);
        row.append(hp,identity,inventory,held);
        group.append(row);
      }
      if(group.childElementCount===1)group.append(html("p","bobby-hud__legacy","Roster unavailable"));
      hud.append(group);
    }
    const missing=!block || !states.size;
    const partial=block?.status==="partial" || states.size<roster.size || [...states.values()].some(s=>s.is_alive===true && !bounded(s.health,0,100));
    if(missing || partial && typeof refresh==="function") {
      const tip=html("p","bobby-hud__legacy",typeof refresh==="function"?"":block?"No player state recorded at this tick.":"Re-scout for HP/loadout");
      if(typeof refresh==="function") {
        const action=html("button","quiet","Refresh player stats");
        action.type="button";action.dataset.bobbyHudRefresh="";
        action.title=missing?"No player stats are saved at this tick.":"Some player stats are missing at this tick.";
        action.addEventListener("click",refresh);
        tip.append(action);
      }
      tip.dataset.bobbyHudLegacy="";
      hud.append(tip);
    }
    if(previous) [...hud.querySelectorAll("[data-bobby-hud-player]")].find(row=>row.dataset.bobbyHudPlayer===previous)?.focus({preventScroll:true});
  }
  function flashAt(states, overlay) {
    const remaining=new Map(overlay.remaining);
    for(const [id,s] of states) if(!remaining.has(id) && bounded(s.flash_remaining_seconds,0,60) && s.flash_remaining_seconds>.5)
      remaining.set(id,s.flash_remaining_seconds);
    return remaining;
  }
  function layerShape(parent, player, state, frame, layers, remaining, telemetry) {
    if(player.isAlive!==true || state?.is_alive===false) return;
    const x=mapX(player.x,frame), y=mapY(player.y,frame);
    const show=(name,tag,props)=>svg(tag,{...props,"data-bobby-layer":name,"data-bobby-actor":player.id},parent);
    const tint=player.side==="CT"?"#81d1ff":"#fbc178";
    if(bounded(state?.yaw,-360,360)) {
      // Native yaw is CCW in world XY. All supported overview transforms
      // are north-up, with screen Y inverted relative to world Y.
      const angle=state.yaw*Math.PI/180;
      const axis=(a,n)=>[x+Math.cos(a)*n,y-Math.sin(a)*n];
      if(layers.vision){
        const a=axis(angle+.34,35), b=axis(angle-.34,35);
        show("vision","path",{d:`M ${x} ${y} L ${a.join(" ")} Q ${axis(angle,40).join(" ")} ${b.join(" ")} Z`,
          fill:tint,opacity:.24,stroke:tint,"stroke-width":1});
      }
      if(layers.scope && state?.is_scoped===true) {
        const [x2,y2]=axis(angle,105);
        show("scope","line",{x1:x,y1:y,x2,y2,stroke:tint,"stroke-width":1.5,opacity:.8});
      }
    }
    if(telemetry && layers.flash && remaining>.5)
      show("flash","circle",{cx:x,cy:y,r:12,fill:"none",stroke:"#fff","stroke-width":2.5});
    if(layers.movement && state?.is_walking===true)
      show("walk","circle",{cx:x,cy:y,r:17,fill:"none",stroke:tint,"stroke-width":1.4,"stroke-dasharray":"3 3",opacity:.82});
    if(state?.is_defusing===true)
      show("defuse","circle",{cx:x,cy:y,r:20,fill:"none",stroke:"#55ebff","stroke-width":2.5});
  }
  function draw(canvas, players, {real, side, focusPlayerId, route, label, canPlot, contact, tick, profile, radar, frame, overlays, clock, camera,
    evidence, presentation, flashes}) {
    const sideLabel = !real && side ? side + " " : "";
    const status = players.length === 1 ? "1 supplied " + sideLabel + "position."
      : players.length ? players.length + " supplied " + sideLabel + "positions." : "No " + sideLabel + "positions supplied.";
    canvas.setAttribute("aria-label", (real ? label + (radar ? (canPlot ? " authored north-up radar. " : " authored map reference; replay alignment unverified. ") :
      (canPlot ? (profile === "candidate" ? " candidate coordinate grid. " : " north-up coordinate grid. ") : " spatial alignment unavailable. "))
      : "Dust II schematic showing A, Mid and B. ") + status);
    canvas.replaceChildren();
    svg("rect", {x:0,y:0,width:640,height:frame.height+44,fill:"#0c0c0e"}, canvas);
    if (radar) svg("image", {href:radar.objectUrl,x:frame.x,y:frame.y,width:frame.width,height:frame.height,
      preserveAspectRatio:"xMidYMid meet","pointer-events":"none","data-bobby-local-radar":""}, canvas);
    else for (let i = 0; i <= 10; ++i) {
      svg("path", {
        d: `M${mapX(i * 10)},${DY} V${DY + HEIGHT} M${DX},${mapY(i * 10)} H${DX + WIDTH}`,
        stroke: "#242427", "stroke-width": 0.65,
      }, canvas);
    }
    if (real && (canPlot || radar)) {
      svg("text", {x: 39, y: 48, fill: "#b4b4bc", "font-size": 12, "font-weight": 750}, canvas, "N ↑");
      for (let i = 0; i < route.length; i++) {
        const p = route[i];
        if (!p) continue;
        const prev = route[i - 1];
        const x = mapX(p.x,frame), y = mapY(p.y,frame);
        if (prev) svg("path", {
          d: "M" + mapX(prev.x,frame) + "," + mapY(prev.y,frame) + " L" + x + "," + y,
          stroke: "#f5d67d", "stroke-width": 2, "stroke-dasharray": "4 5", opacity: .77, fill: "none",
        }, canvas);
        svg("circle", {cx: x, cy: y, r: 3.5, fill: "#f5d67d"}, canvas);
      }
    } else if (!real) {
      svg("path", {
      d: "M165,96 L165,140 L320,151 L367,223 L467,96 M320,151 L467,96 L520,171 L367,223",
      fill: "none", stroke: "#303035", "stroke-width": 24, "stroke-linecap": "round",
      "stroke-linejoin": "round",
      }, canvas);
      zone(canvas, "B SITE", 12, 11, 24, 25);
      zone(canvas, "A SITE", 62, 11, 26, 26);
      zone(canvas, "MID", 40, 37, 20, 22);
      zone(canvas, "LONG A", 75, 42, 22, 20);
      zone(canvas, "CT SPAWN", 43, 63, 27, 21);
    }
    const leaders = players.length ? svg("g", {"aria-hidden":"true", "pointer-events":"none"}, canvas) : null;
    for(const effect of overlays.effects) drawEffect(canvas,effect,tick,frame,clock);
    const rosters=svg("g",{"data-bobby-state-layers":"","aria-hidden":"true","pointer-events":"none"},canvas);
    const {layers}=presentation;
    const displayFlash=p=>{
      const seconds=flashes.get(p.id)||0;
      return layers.flash && (!evidence.block || seconds>.5)?seconds:0;
    };
    for(const player of players)
      layerShape(rosters,player,evidence.states.get(player.id),frame,layers,displayFlash(player),Boolean(evidence.block));
    const markers = players.map(p => {
      const row=marker(canvas,p,focusPlayerId,real,frame,side,displayFlash(p));
      const exact=evidence.states.get(p.id);
      const state=p.isAlive===true && exact?.is_alive!==false?exact:null;
      return {...row, duck:layers.movement && state?.is_ducking===true, walk:layers.movement && state?.is_walking===true,
        blind:layers.flash && Boolean(state) && (liveFields.BLIND(state) || (flashes.get(p.id)||0)>=.8),
        defuse:state?.is_defusing===true, spotted:layers.spotted && state?.spotted===true};
    });
    const exactMarkers = canPlot && real ? drawContact(canvas, contact, tick, profile, frame) : 0;
    const labels = leaders ? svg("g", {"aria-hidden":"true", "pointer-events":"none"}, canvas) : null;
    const badges = leaders ? svg("g", {"pointer-events":"none"}, canvas) : null;
    if (!players.length && !exactMarkers && !overlays.effects.length && !(radar && !canPlot)) {
      const offset=(frame.height-HEIGHT)/2;
      svg("rect", {
        x: 158, y: 121+offset, width: 324, height: 93, rx: 12, fill: "#18181b",
        "fill-opacity": .97, stroke: "#56565d", "stroke-dasharray": "4 3",
      }, canvas);
      svg("text", {
        x: 320, y: 158+offset, "text-anchor": "middle", fill: "#fafafa",
        "font-size": 17, "font-weight": 750,
      }, canvas, canPlot ? "No " + sideLabel + "positions available" : "Spatial alignment unavailable");
      svg("text", {
        x: 320, y: 182+offset, "text-anchor": "middle", fill: "#b1b1b9", "font-size": 13,
      }, canvas, canPlot ? "Missing telemetry is not an empty map." : "Event times can still be reviewed.");
    }
    return {exactMarkers, relayout:labels ? () => renderPlayerLabels(canvas,leaders,labels,badges,markers,frame,camera.scale) : null};
  }

  function timeLabel(moment) {
    const time = moment && moment.time;
    if (typeof time === "string" && time.trim()) return time;
    return typeof time === "number" && Number.isFinite(time) && time >= 0
      ? "+" + time.toFixed(1) + " s" : "Time unavailable";
  }

  function relativeTime(round,moment) {
    const tick=moment?.tick, freeze=round?.source?.freezeEndTick, rate=round?.source?.tickRate;
    if(tickInt(tick) && tickInt(freeze) && [64,128].includes(rate)){
      const offset=tick-freeze;
      return (offset<0?"−":"+")+Number((Math.abs(offset)/rate).toFixed(2))+" s";
    }
    const fallback=timeLabel(moment);
    return fallback==="Time unavailable"?null:fallback;
  }

  function headerText(round,moment) {
    const number=round?.round;
    const parts=[Number.isSafeInteger(number)&&number>0?"Round "+number:"Round replay"];
    const time=relativeTime(round,moment);
    if(time)parts.push(time);
    if(tickInt(moment?.tick))parts.push("Tick "+moment.tick);
    return parts.join(" · ");
  }

  function studioEvents(round, sampleIndex) {
    const pins=[], contacts=round.contacts, roster=uniquePlayers(round.roster);
    for (const [kind,field,source,label] of [["damage","firstDamage","player_hurt","First contact"],
        ["kill","firstKill","player_death","First kill"]]) {
      const rows=contacts?.[field], tick=rows?.[0]?.tick;
      if (contacts?.coverage?.[kind]!=="observed" || contacts.coverageReason?.[kind]!=null ||
          !Array.isArray(rows) || !rows.length || tick>=round.source.roundEndTick || !sampleIndex.has(tick)) continue;
      if (rows.every(row=>row?.tick===tick && row.moment==="tick-"+tick && row.kind===kind &&
          row.tickClock==="demo" && row.source===source && tickInt(row.sourceOrdinal) &&
          row.id===source+":"+row.sourceOrdinal && ["CT","T"].includes(row.attackerSide) &&
          ["CT","T"].includes(row.victimSide) && row.attackerSide!==row.victimSide &&
          roster.get(row.attackerId)?.side===row.attackerSide && roster.get(row.victimId)?.side===row.victimSide))
        pins.push({kind,tick,label});
    }
    const plant=round.plant, proof=round.plantEvidenceCoverage;
    if (proof?.status==="observed" && proof.source==="bomb_planted" &&
        plant?.evidence?.source==="bomb_planted" && plant.evidence.anchorCoverage==="exact_tick_retained" &&
        plant.moment==="tick-"+plant.tick && sampleIndex.has(plant.tick))
      pins.push({kind:"plant",tick:plant.tick,label:"Bomb plant"});
    return pins;
  }

  // The Studio canvas shares the radar scene transform. Draw in its unzoomed
  // backing pixels; persisted points stay normalized to the authored map.
  function drawStudioStrokes(ctx,strokes,width,height) {
    if(!ctx || !Array.isArray(strokes) || !Number.isFinite(width) || !Number.isFinite(height) ||
        width<=0 || height<=0)return;
    const colors={gold:"#eab308",blue:"#3b82f6"};
    const unit=n=>Number.isFinite(n) && n>=0 && n<=1;
    ctx.save();
    for(const stroke of strokes) {
      if(!Object.hasOwn(colors,stroke?.color) || !Array.isArray(stroke.points) ||
          stroke.points.length<2 || !stroke.points.every(p=>unit(p?.x) && unit(p?.y)))continue;
      const tool=stroke.tool??"freehand", [a,b]=stroke.points;
      const ax=a.x*width,ay=a.y*height,bx=b.x*width,by=b.y*height;
      if(tool!=="freehand" && (stroke.points.length!==2 || !["arrow","circle"].includes(tool)))continue;
      ctx.strokeStyle=colors[stroke.color];ctx.beginPath();
      if(tool==="freehand") {
        ctx.moveTo(ax,ay);
        for(let i=1;i<stroke.points.length;i++)ctx.lineTo(stroke.points[i].x*width,stroke.points[i].y*height);
      }else if(tool==="circle"){
        if(ax===bx || ay===by)continue;
        ctx.ellipse((ax+bx)/2,(ay+by)/2,Math.abs(bx-ax)/2,Math.abs(by-ay)/2,0,0,2*Math.PI);
      }else{
        const dx=bx-ax,dy=by-ay,length=Math.hypot(dx,dy);
        if(!length)continue;
        const ux=dx/length,uy=dy/length,back=Math.min(length*.4,ctx.lineWidth*4),wing=back*.6;
        const hx=bx-back*ux,hy=by-back*uy;
        ctx.moveTo(ax,ay);ctx.lineTo(bx,by);
        ctx.moveTo(hx-wing*uy,hy+wing*ux);ctx.lineTo(bx,by);ctx.lineTo(hx+wing*uy,hy-wing*ux);
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  function render(container, round, momentId, onMoment, options = {}) {
    if (!container || typeof container.replaceChildren !== "function") {
      throw new TypeError("A viewer container is required");
    }
    const seen = new Set();
    const real = round?.evidenceKind === "recorded";
    const source=round?.source;
    const studio=options.studioTransport===true && real && source?.tickClock==="demo" &&
      [64,128].includes(source.tickRate) && tickInt(source.freezeEndTick) &&
      tickInt(source.roundEndTick) && source.roundEndTick>source.freezeEndTick;
    const map = real && window.BobbyLibrary?.mapMeta(round.mapKey || round.map || round.source?.mapName);
    const label = map?.label || "Recorded map";
    const profile = real ? window.BobbyLibrary?.projectionFor(round) || "unavailable" : "synthetic";
    const gridCanPlot = profile !== "unavailable";
    const artwork = real ? window.BobbySetposRadar : null;
    const backdropAvailable = Boolean(artwork?.backdropProfile(round));
    const artMatchesOverview = gridCanPlot && Boolean(artwork?.profile(round,profile));
    const alignmentReviewed = artMatchesOverview && Boolean(artwork?.alignmentReviewed(round,profile));
    const gridFallbackCanPlot = gridCanPlot && (!backdropAvailable || artMatchesOverview || round?.mapKey === "de_dust2");
    let radar = artwork?.currentBackdrop(round) || null;
    let frame = radar ? RADAR_FRAME : BASE_FRAME;
    const side = real ? options.focusSide : "CT";
    const focusPlayerId = real ? options.focusPlayerId : null;
    const raw=round && Array.isArray(round.moments) ? round.moments : [];
    const tickCounts=new Map();
    if(studio) for(const m of raw) if(tickInt(m?.tick))tickCounts.set(m.tick,(tickCounts.get(m.tick)||0)+1);
    const moments = raw.filter(moment => {
      if (!moment || typeof moment.id !== "string" || !moment.id.trim() || seen.has(moment.id)) return false;
      if (studio && (tickCounts.get(moment.tick)!==1 || moment.id!=="tick-"+moment.tick ||
          moment.tick<source.freezeEndTick || moment.tick>source.roundEndTick)) return false;
      seen.add(moment.id);
      return true;
    });
    if(studio)moments.sort((a,b)=>a.tick-b.tick);
    const root = html("div", "bobby-viewer");
    root.setAttribute("data-bobby-projection", profile);
    const header = html("div", "bobby-viewer__header");
    const heading=html("h3",null,headerText(round,null));heading.dataset.bobbyHeader="";
    const momentLabel = html("span", null);
    const clock = html("div", "bobby-viewer__sr");
    const time = html("span", null);
    const tick = html("span", null);
    time.setAttribute("data-bobby-time", "");
    tick.setAttribute("data-bobby-tick", "");
    clock.append(momentLabel,time,tick);
    if(options.externalHeader!==true && options.header!==false)header.append(heading);
    root.append(html("style", null, style));
    if(header.childElementCount)root.append(header);
    root.append(clock);
    if(real && round.has_zone_timings===false) {
      const zones=html("p","bobby-viewer__zone-note","Zones unavailable — position-only");
      zones.dataset.bobbyZoneStatus="";
      root.append(zones);
    }
    const stage=html("div","bobby-viewer__stage");
    const hud=html("aside","bobby-viewer__hud");
    hud.dataset.bobbyHud="";hud.setAttribute("aria-label","Player status");
    let presentation=viewerPresentation.get(container);
    if(!presentation) {
      presentation={hud:true,layers:Object.fromEntries(layerOptions.map(([key,,on])=>[key,on]))};
      viewerPresentation.set(container,presentation);
    }
    stage.append(hud);root.append(stage);
    const mapSlot = html("div", "bobby-viewer__map");
    mapSlot.tabIndex=0;
    mapSlot.setAttribute("aria-label","Replay minimap. Wheel to zoom. Hold Space or the middle mouse button and drag to pan.");
    stage.append(mapSlot);
    const scene=html("div","bobby-viewer__scene");
    mapSlot.append(scene);
    const canvas = svg("svg", {
      class: "bobby-viewer__schematic", viewBox: frame.viewBox, role: "img", preserveAspectRatio:"xMidYMid meet",
    }, scene);
    const zoomTools=html("div","bobby-viewer__map-tools");
    zoomTools.setAttribute("role","group");zoomTools.setAttribute("aria-label","Minimap zoom");
    function zoomButton(action,text,label) {
      const button=html("button",null,text);button.type="button";
      button.setAttribute("data-bobby-zoom-"+action,"");
      button.setAttribute("aria-label",label);button.title=label;
      return button;
    }
    const zoomOut=zoomButton("out","−","Zoom minimap out"), zoomIn=zoomButton("in","+","Zoom minimap in");
    const zoomReset=zoomButton("reset","100%","Reset minimap zoom (100%)");
    const zoomReading=html("output",null,"100%");
    zoomReading.setAttribute("aria-label","Current minimap zoom");
    zoomTools.append(zoomOut, zoomIn, zoomReset, zoomReading);
    function syncHud() {
      hud.hidden=!real || !presentation.hud;
      stage.toggleAttribute("data-bobby-hud-visible",!hud.hidden);
      hudToggle.setAttribute("aria-pressed",String(!hud.hidden));
    }
    const hudToggle=html("button","bobby-viewer__hud-toggle","HUD");
    hudToggle.type="button";hudToggle.dataset.bobbyHudToggle="";
    hudToggle.setAttribute("aria-label","Player status HUD");
    const hudGlyph=glyph("toggle-hud");if(hudGlyph)hudToggle.prepend(hudGlyph);
    hudToggle.addEventListener("click",()=>{
      presentation.hud=!presentation.hud;syncHud();
      applyCamera(false);relayout?.();reportFrame();
    });
    const layerPicker=html("details","bobby-viewer__layers");layerPicker.dataset.bobbyLayers="";
    const layerMenu=html("div","bobby-viewer__layer-menu");
    const layerSummary=html("summary",null,"Layers"),layerGlyph=glyph("toggle-layers");
    if(layerGlyph)layerSummary.prepend(layerGlyph);
    layerPicker.append(layerSummary,layerMenu);
    for(const [key,title] of layerOptions) {
      const checkbox=html("input");checkbox.type="checkbox";
      checkbox.dataset.bobbyLayerToggle=key;checkbox.checked=presentation.layers[key];
      checkbox.addEventListener("change",()=>{
        presentation.layers[key]=checkbox.checked;
        select(index,false);
      });
      const label=html("label");
      label.append(checkbox,document.createTextNode(title));layerMenu.append(label);
    }
    if(real)zoomTools.append(hudToggle,layerPicker);
    syncHud();
    mapSlot.append(zoomTools);
    const scopeKey=JSON.stringify([round?.source?.demoSha256 || round?.id || null,
      round?.source?.mapName || round?.mapKey || round?.map || null, round?.round ?? null]);
    let camera=viewerCameras.get(container);
    if (!camera || camera.key!==scopeKey) {
      camera={key:scopeKey,scale:1,x:0,y:0};viewerCameras.set(container,camera);
    }
    let appliedScale=1, appliedX=0, appliedY=0, pan=null, suppressClick=false;

    const rail = html(studio?"div":"label", "bobby-viewer__rail", real ? "Recorded samples" : "Sample positions");
    const slider = html("input", null);
    slider.type = "range";
    slider.min = 0;
    slider.max = Math.max(0, moments.length - 1);
    slider.step = 1;
    slider.setAttribute("data-bobby-scrub", "");
    slider.setAttribute("aria-label", "Seek evidence moments");
    const sampleIndex=studio?new Map(moments.map((m,i)=>[m.tick,i])):null;
    let frameRequest=0, speed=1, zero=0, zeroTick=0;
    let play, prev, next, speeds, pips;
    if (studio && moments.length) {
      const transport=html("div","bobby-viewer__transport");transport.dataset.bobbyPlayback="";
      transport.setAttribute("role","group");transport.setAttribute("aria-label","Replay transport");
      const control=(key,label,aria,action)=>{
        const button=html("button",null,label);button.type="button";
        button.setAttribute("data-bobby-"+key,"");button.setAttribute("aria-label",aria);
        button.addEventListener("click",action);return button;
      };
      play=control("play","Play","Play",togglePlayback);
      prev=control("step","←","Previous sample",()=>step(-1));prev.dataset.bobbyStep="-1";
      next=control("step","→","Next sample",()=>step(1));next.dataset.bobbyStep="1";
      speeds=[.5,1,2].map(value=>{
        const b=control("speed",value+"×",value+"× playback speed",()=>{
          if(frameRequest){const now=performance.now();zeroTick=currentClock(now);zero=now;}
          speed=value;syncTransport();
        });
        b.dataset.bobbySpeed=String(value);return b;
      });
      transport.append(play,prev,next,...speeds);root.append(transport);
      const track=html("div","bobby-viewer__track");
      pips=html("div","bobby-viewer__pips");pips.setAttribute("role","group");
      pips.setAttribute("aria-label","Exact replay events");
      slider.disabled=moments.length<2;
      track.append(slider,pips);rail.append(track);root.append(rail);
      setAnnotations([]);
    } else if (moments.length > 1) {
      rail.append(slider);
      root.append(rail);
    }

    const foot = html("div", "bobby-viewer__foot");
    const presence = html("p", "bobby-viewer__presence");
    presence.setAttribute("role", "status");
    presence.setAttribute("aria-atomic", "true");
    const footNote=html("p",null,real
      ? gridCanPlot ? "Dotted lines connect samples, not a verified path between them." : "Evidence only: spatial projection is unavailable."
      : "Schematic, not an in-game radar or continuous replay");
    const credit=html("a",null,"Minimaps by setpos.gg");
    credit.setAttribute("href","https://setpos.gg");
    credit.setAttribute("target","_blank");
    credit.setAttribute("rel","noopener noreferrer");
    credit.toggleAttribute("hidden",!radar);
    const info=html("details","bobby-viewer__info");info.dataset.bobbyReplayInfo="";
    const infoButton=html("summary",null,"ⓘ");infoButton.setAttribute("aria-label","Replay information");
    infoButton.title="Replay information: map, build, and recorded positions";
    const infoBody=html("div","bobby-viewer__info-body");
    const diagnostic=html("p",null);diagnostic.dataset.bobbyReplayDiagnostic="";
    diagnostic.hidden=!real;
    if(real){
      const build=String(round.source?.patchVersion ?? "");
      const date=round.source?.recordedAt ?? round.source?.recordingDate;
      const dateLabel=typeof date==="string" && /^\d{4}-\d{2}-\d{2}(?:T.*)?$/.test(date)?date.slice(0,10):null;
      diagnostic.textContent=[label,"Recording build "+(/^[1-9][0-9]{0,8}$/.test(build)?build:"unknown"),
        dateLabel?"Recorded "+dateLabel:null].filter(Boolean).join(" · ");
    }
    infoBody.append(diagnostic,presence,footNote);
    info.append(infoButton,infoBody);
    info.addEventListener("keydown",event=>{
      if(event.key!=="Escape" || !info.open)return;
      event.preventDefault();event.stopPropagation();info.open=false;infoButton.focus();
    });
    foot.append(credit,info);
    root.append(foot);
    let index = -1;
    let relayout = null;
    let activeFrame = null;
    let artAttemptFailed = !backdropAvailable;

    function reportFrame() {
      if (typeof options.onMapFrame === "function" && activeFrame) options.onMapFrame(activeFrame);
    }

    function artworkBounds() {
      const matrix=canvas.getScreenCTM?.(), sceneRect=scene.getBoundingClientRect();
      if (!matrix || !sceneRect.width || !sceneRect.height) return null;
      const rect=canvas.viewBox.baseVal;
      const min=new DOMPoint(rect.x,rect.y).matrixTransform(matrix);
      const max=new DOMPoint(rect.x+rect.width,rect.y+rect.height).matrixTransform(matrix);
      return {x:[(min.x-sceneRect.left)/sceneRect.width,(max.x-sceneRect.left)/sceneRect.width],
              y:[(min.y-sceneRect.top)/sceneRect.height,(max.y-sceneRect.top)/sceneRect.height]};
    }
    function fitHudInLetterbox() {
      // Measure the original grid item, never change its track or the map.
      if (hud.hasAttribute("data-bobby-hud-borrowed")) {
        hud.removeAttribute("data-bobby-hud-borrowed");
        hud.style.removeProperty("--bobby-hud-borrowed");
      }
      if (hud.hidden || mapSlot.hidden || appliedScale!==1 ||
          !window.matchMedia("(min-width:1000px) and (min-height:680px)").matches) return;
      const panel=hud.getBoundingClientRect(), viewport=mapSlot.getBoundingClientRect();
      // Let the same viewport, not the rewrapped HUD, continue to set row height.
      if (!panel.width || !panel.height || panel.height+12>viewport.height || panel.right>viewport.left) return;
      const matrix=canvas.getScreenCTM?.(), rect=canvas.viewBox.baseVal;
      if (!matrix) return;
      const edge=new DOMPoint(rect.x,rect.y).matrixTransform(matrix).x;
      // Leave clearance before the entire painted viewBox, not just the radar image.
      const extra=Math.floor(Math.min(56,edge-viewport.left-12));
      if (extra<12 || !Number.isFinite(extra)) return;
      hud.style.setProperty("--bobby-hud-borrowed",extra+"px");
      hud.setAttribute("data-bobby-hud-borrowed",String(extra));
    }
    function cameraAxis(offset, range) {
      const floor=1-camera.scale;
      if (!range || !range.every(Number.isFinite) || range[1]<=range[0]) return clamp(offset,floor,0);
      // Letterboxing can reduce actual map area, especially on tall displays.
      // Retain a visible part of the plotted SVG even at the hardest pan.
      const visibleFraction=Math.min(.12,(range[1]-range[0])*camera.scale/2);
      const lo=Math.max(floor,visibleFraction-camera.scale*range[1]);
      const hi=Math.min(0,1-visibleFraction-camera.scale*range[0]);
      return clamp(offset,lo,hi);
    }
    function applyCamera(notify=true) {
      const bounds=artworkBounds();
      camera.x=cameraAxis(camera.x,bounds?.x);camera.y=cameraAxis(camera.y,bounds?.y);
      scene.style.transform=`translate(${camera.x*100}%,${camera.y*100}%) scale(${camera.scale})`;
      appliedScale=camera.scale;
      appliedX=camera.x;appliedY=camera.y;
      mapSlot.dataset.bobbyZoom=String(camera.scale);
      mapSlot.dataset.bobbyPanX=String(camera.x);
      mapSlot.dataset.bobbyPanY=String(camera.y);
      zoomReading.value=Math.round(camera.scale*100)+"%";
      zoomOut.disabled=camera.scale<=1;zoomIn.disabled=camera.scale>=4;
      zoomReset.disabled=camera.scale===1;
      if(activeFrame)activeFrame.zoom=appliedScale;
      fitHudInLetterbox();
      if(notify)reportFrame();
    }
    function zoomTo(scale, x=.5, y=.5) {
      const next=clamp(scale,1,4), ratio=next/camera.scale;
      camera.x=x-(x-camera.x)*ratio;camera.y=y-(y-camera.y)*ratio;
      camera.scale=next;applyCamera();
    }
    zoomOut.addEventListener("click",()=>zoomTo(camera.scale/1.25));
    zoomIn.addEventListener("click",()=>zoomTo(camera.scale*1.25));
    zoomReset.addEventListener("click",()=>zoomTo(1));
    function sceneArea() {
      const rect=scene.getBoundingClientRect(), width=rect.width/appliedScale,height=rect.height/appliedScale;
      return {width,height,left:rect.left-appliedX*width,top:rect.top-appliedY*height};
    }
    mapSlot.addEventListener("wheel",event=>{
      if(event.ctrlKey || event.metaKey || !event.deltaY)return;
      const area=sceneArea();
      if(!area.width || !area.height)return;
      event.preventDefault();
      const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?area.height:1);
      zoomTo(camera.scale*Math.exp(clamp(-delta*.0018,-12,12)),
        clamp((event.clientX-area.left)/area.width,0,1),clamp((event.clientY-area.top)/area.height,0,1));
    },{passive:false});
    mapSlot.addEventListener("pointerenter",()=>{hoveredViewport=mapSlot;});
    mapSlot.addEventListener("pointerleave",()=>{if(hoveredViewport===mapSlot)hoveredViewport=null;});
    mapSlot.addEventListener("pointerdown",event=>{
      if(zoomTools.contains(event.target))return;
      suppressClick=false;
      const spaceDrag=event.button===0 && (spaceViewport===mapSlot || spacePlayback?.root===root);
      if(event.button!==1 && !spaceDrag)return;
      if(spaceDrag)spacePanned=true;
      event.preventDefault();event.stopImmediatePropagation();
      suppressClick=true;
      if(camera.scale<=1 || pan)return;
      pan={pointer:event.pointerId,x:event.clientX,y:event.clientY,tx:camera.x,ty:camera.y};
      mapSlot.setPointerCapture?.(event.pointerId);
      mapSlot.toggleAttribute("data-bobby-panning",true);
    },true);
    mapSlot.addEventListener("pointermove",event=>{
      if(pan?.pointer!==event.pointerId)return;
      event.preventDefault();event.stopImmediatePropagation();
      const area=sceneArea();
      if(!area.width || !area.height)return;
      camera.x=pan.tx+(event.clientX-pan.x)/area.width;
      camera.y=pan.ty+(event.clientY-pan.y)/area.height;
      applyCamera();
      // Keep reversals responsive immediately after reaching a boundary.
      Object.assign(pan,{x:event.clientX,y:event.clientY,tx:camera.x,ty:camera.y});
    },true);
    function finishPan(event) {
      if(pan?.pointer!==event.pointerId)return;
      pan=null;mapSlot.removeAttribute("data-bobby-panning");
      if(event.type!=="lostpointercapture"){
        event.preventDefault();event.stopImmediatePropagation();
      }
    }
    for(const type of ["pointerup","pointercancel","lostpointercapture"])mapSlot.addEventListener(type,finishPan,true);
    mapSlot.addEventListener("click",event=>{
      if(!suppressClick || zoomTools.contains(event.target))return;
      suppressClick=false;
      event.preventDefault();event.stopImmediatePropagation();
    },true);
    for(const type of ["mousedown","auxclick"])mapSlot.addEventListener(type,event=>{
      if(event.button===1)event.preventDefault();
    });

    function syncTransport() {
      if(!play)return;
      const playing=Boolean(frameRequest);
      root.dataset.bobbyPlaying=String(playing);
      play.textContent=playing?"Pause":"Play";
      play.setAttribute("aria-label",play.textContent);
      play.disabled=moments.length<2;
      prev.disabled=index<1;
      next.disabled=index>=moments.length-1;
      for(const b of speeds)b.setAttribute("aria-pressed",String(Number(b.dataset.bobbySpeed)===speed));
    }
    function pausePlayback() {
      if(frameRequest)window.cancelAnimationFrame(frameRequest);
      frameRequest=0;syncTransport();
    }
    function currentClock(now) {
      return zeroTick+Math.max(0,now-zero)/1000*source.tickRate*speed;
    }
    function advance(now) {
      if(container.firstChild!==root || !visible(root)){pausePlayback();return;}
      const through=currentClock(now);
      let nextIndex=index;
      while(nextIndex+1<moments.length && moments[nextIndex+1].tick<=through)nextIndex++;
      if(nextIndex!==index)select(nextIndex,true);
      // A Studio callback may pause or unmount while processing the new sample.
      if(!frameRequest || index>=moments.length-1 || container.firstChild!==root){pausePlayback();return;}
      frameRequest=window.requestAnimationFrame(advance);
    }
    function togglePlayback() {
      if(!play || play.disabled || !visible(root))return false;
      if(frameRequest){pausePlayback();return true;}
      if(index===moments.length-1)select(0,true);
      if(container.firstChild!==root)return false;
      zero=performance.now();zeroTick=moments[index].tick;
      frameRequest=window.requestAnimationFrame(advance);syncTransport();return true;
    }
    function step(direction) {
      if(!play || (direction!==1 && direction!==-1) || !visible(root))return false;
      pausePlayback();
      const nextIndex=index+direction;
      if(nextIndex<0 || nextIndex>=moments.length)return false;
      select(nextIndex,true);return true;
    }
    function setAnnotations(rows) {
      if(!pips)return;
      const pins=studioEvents(round,sampleIndex);
      const counts=new Map(), used=new Set();
      for(const row of Array.isArray(rows)?rows:[]) {
        if(!tickInt(row?.id) || used.has(row.id) || !sampleIndex.has(row.tick) ||
            (row.round_number!=null && row.round_number!==round.round) ||
            (row.demo_hash!=null && row.demo_hash!==source.demoSha256))continue;
        used.add(row.id);counts.set(row.tick,(counts.get(row.tick)||0)+1);
      }
      for(const [tick,count] of counts)pins.push({kind:"annotation",tick,count,label:"Saved annotation"});
      const groups=new Map();
      pips.replaceChildren();
      for(const pin of pins.sort((a,b)=>a.tick-b.tick)) {
        const position=sampleIndex.get(pin.tick);
        const time=relativeTime(round,moments[position]);
        const tooltip=pin.label+" · "+time+(pin.count>1?" ("+pin.count+" saved)":"");
        if(!groups.has(position)) {
          const group=html("div","bobby-viewer__pip-group");
          group.style.left=(moments.length===1?50:100*position/(moments.length-1))+"%";
          groups.set(position,group);pips.append(group);
        }
        const b=html("button",null);
        b.type="button";b.dataset.bobbyPip=pin.kind;b.dataset.bobbyPipTick=String(pin.tick);
        b.setAttribute("aria-label",tooltip);b.title=tooltip;
        b.addEventListener("click",()=>{pausePlayback();select(position,true);});
        groups.get(position).append(b);
      }
    }

    function select(wanted, notify) {
      if (notify && (container.firstChild !== root || !slider.isConnected ||
          !Number.isInteger(wanted) || wanted < 0 || wanted >= moments.length)) return;
      const changed = index !== wanted;
      index = wanted;
      const moment = moments[index];
      const waitingForMap = backdropAvailable && !radar && !artAttemptFailed;
      // Canonical overview metadata, not a reviewed patch header, determines plot eligibility.
      const canPlot = radar ? artMatchesOverview : gridFallbackCanPlot && (!waitingForMap || artMatchesOverview);
      if (real) root.setAttribute("data-bobby-art", radar ? (artMatchesOverview
        ? (alignmentReviewed ? "aligned" : "overview-unverified") : "reference-only") : "none");
      const contact = real && options.contact?.tick === moment?.tick ? options.contact : null;
      const victim = contact && ["kill", "finalKill"].includes(contact.uiKind) ? String(contact.victimId) : null;
      const players = canPlot ? observedPlayers(moment, real, side, profile).filter(player => player.id !== victim) : [];
      const route = canPlot && focusPlayerId ? moments.slice(0, index + 1).map(m =>
        observedPlayers(m, true, side, profile).find(player => player.id === focusPlayerId)) : [];
      const overlays = real && canPlot ? replayOverlay(round,moment,players,profile) : emptyOverlay();
      const evidence=hudEvidence(real?round:null,moment), flashes=flashAt(evidence.states,overlays);
      if(real) renderHud(hud,evidence,flashes,options.studioHud===true,options.onRefreshPlayerStates);
      const hasExact = canPlot && ["attacker", "victim", "effect"].some(role => contactPoint(contact, moment?.tick, role, profile));
      const outside = real && [
        ...(Array.isArray(moment?.players) ? moment.players : []),
        contact?.attackerPosition, contact?.victimPosition, contact?.effect,
      ].some(point => point?.projectionStatus === "outside_overview");
      const canShowGrid = canPlot && (profile !== "candidate" || players.length > 0 || hasExact || overlays.effects.length>0);
      const canShowMap = Boolean(radar) || canShowGrid;
      mapSlot.hidden = !canShowMap;
      canvas.toggleAttribute("hidden", !canShowMap);
      zoomTools.hidden=!canShowMap;
      root.dataset.bobbySurface=radar ? "art" : canShowMap ? "grid" : "none";
      const plotted = canShowMap ? draw(canvas, players, {real, side, focusPlayerId, route, label, canPlot,
        contact, tick: moment?.tick, profile, radar, frame, overlays, clock:round?.source, camera,
        evidence,presentation,flashes}) : (canvas.replaceChildren(), null);
      applyCamera(false);
      const exactMarkers = plotted?.exactMarkers || 0;
      relayout = plotted?.relayout;
      relayout?.();
      root.setAttribute("data-bobby-space", players.length ? "present" : exactMarkers || overlays.effects.length ? "markers" : outside ? "outside" : "unavailable");
      momentLabel.textContent = moment ? (moment.label || "Moment " + (index + 1)) : "No evidence moments";
      if (moment) {
        momentLabel.setAttribute("data-bobby-moment", moment.id);
        momentLabel.setAttribute("aria-current", "step");
      } else {
        momentLabel.removeAttribute("data-bobby-moment");
        momentLabel.removeAttribute("aria-current");
      }
      heading.textContent=headerText(round,moment);
      time.textContent = timeLabel(moment);
      tick.textContent = moment && Number.isInteger(moment.tick) && moment.tick >= 0
        ? "Tick " + moment.tick : "Tick unavailable";
      root.setAttribute("data-bobby-state", players.length || exactMarkers || overlays.effects.length ? "positioned" : "unknown");
      root.setAttribute("data-bobby-selected", moment ? moment.id : "");
      const counts = ["CT","T"].map(team=>[team,players.filter(p=>p.side===team).length])
        .filter(pair=>pair[1]).map(([team,n])=>(team==="CT" ? "● " : "◆ ")+n+" "+team).join(" · ");
      const positionStatus = radar && !artMatchesOverview
        ? "Illustrated map only · projection metadata unavailable. Recorded event times are still reviewable."
        : waitingForMap && !artMatchesOverview ? "Loading map reference · recorded event times are still reviewable."
        : !canPlot ? "Grid unavailable · recorded ticks and native labels are still reviewable."
        : outside && !players.length && !exactMarkers ? "No player positions within the map overview at this tick."
        : !canShowGrid ? "No qualified projected positions at this tick." : players.length
        ? counts+" · "+(players.length===1 ? "1 position shown" : players.length+" positions shown")
        : "Position evidence unavailable";
      if (real) footNote.textContent = radar && !artMatchesOverview ? "Not an in-game radar."
        : !canPlot ? "Evidence only: spatial projection is unavailable."
        : "Dotted lines connect samples, not a verified path between them.";
      presence.textContent = positionStatus + (overlays.effects.length ? " · recorded utility shown" : "") + (exactMarkers ? " · exact contact markers shown" : "") +
        (round && round.known === false ? (real ? " · Opening setup unverified" : " · Setup unknown") : "");
      slider.value = String(index);
      slider.setAttribute("aria-valuetext", momentLabel.textContent + ", " + time.textContent
        + ", " + tick.textContent);
      syncTransport();
      if (typeof options.onMapFrame === "function") {
        activeFrame = {slot:mapSlot, scene, svg:canvas, rectangle:{x:frame.x,y:frame.y,width:frame.width,height:frame.height},
          moment, drawable:real && canPlot && canShowMap, zoom:appliedScale};
        reportFrame();
      }
      if (notify && changed && moment && typeof onMoment === "function") onMoment(moment.id);
    }

    slider.addEventListener("input", () => {if(studio)pausePlayback();select(Number(slider.value), true);});
    const initial = moments.findIndex(moment => moment.id === momentId);
    viewerLayouts.get(container)?.disconnect();
    container.replaceChildren(root);
    select(initial === -1 && moments.length ? 0 : initial, false);
    if(play)studioKeys={root,step,togglePlayback};
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(() => {
        if (container.firstChild !== root || !root.isConnected) {observer.disconnect(); return;}
        applyCamera(false);relayout?.();reportFrame();
      });
      observer.observe(canvas);
      viewerLayouts.set(container, observer);
    }
    if (typeof options.onRadarStatus === "function") {
      options.onRadarStatus(radar ? "shown" : backdropAvailable ? "loading" : "ineligible");
    }
    if (!radar && backdropAvailable) artwork.loadBackdrop(round).then(asset=>{
      if (radar || container.firstChild!==root) return;
      if (!asset) {
        artAttemptFailed=true; select(index,false);
        if (typeof options.onRadarStatus === "function") options.onRadarStatus("failed");
        return;
      }
      radar=asset; frame=RADAR_FRAME;
      canvas.setAttribute("viewBox",frame.viewBox);
      credit.removeAttribute("hidden");
      // Redraw only the current moment. Do not seek, refocus or invoke the evidence callback.
      select(index,false);
      if (typeof options.onRadarStatus === "function") options.onRadarStatus("shown");
    });
    return Object.freeze({
      seek(id) {
        const target = moments.findIndex(moment => moment.id === id);
        if (target < 0 || container.firstChild !== root) return false;
        if(studio)pausePlayback();
        if (moments.length === 1) select(target, false);
        else select(target, true);
        return true;
      },
      ...(studio?{togglePlayback,pausePlayback,step,setAnnotations}:{}),
    });
  }

  window.BobbyViewer = Object.freeze({render,headerText,drawStudioStrokes,playerNumberBadge});
}());
