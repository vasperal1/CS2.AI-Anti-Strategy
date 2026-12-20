/* Reviewed local line icons. Only fixed registry entries can resolve a symbol. */
(function (root) {
  "use strict";
  const svgNS="http://www.w3.org/2000/svg";
  const square="nav-home nav-tools nav-settings toggle-hud toggle-layers armor armor-helmet defuse-kit c4 smoke flashbang hegrenade molotov incendiary decoy blind scope spotted walk crouch skull";
  const wide=new Set("glock usp p2000 p250 fiveseven deagle cz75 tec9 dualies mac10 mp9 mp7 ump45 p90 ak47 m4a4 m4a1s galil famas aug sg553 awp ssg08 nova xm1014 mag7 knife".split(" "));
  const aliases=Object.create(null);
  const compact=text=>text.replace(/[ _-]/g,"");
  for (const id of [...square.split(" "), ...wide]) aliases[compact(id)]=id;
  for (const [id,keys] of Object.entries({
    "armor-helmet":"helmet",
    "defuse-kit":"defuser defuse defusing kit",
    smoke:"smokegrenade",flashbang:"flash flashbanggrenade",hegrenade:"highexplosivegrenade frag",
    incendiary:"incgrenade incendiarygrenade",decoy:"decoygrenade",c4:"c4explosive",
    blind:"flashed",scope:"scoped",crouch:"duck ducking",walk:"walking",
    glock:"glock18",usp:"usps uspsilencer",p2000:"hkp2000",deagle:"deserteagle",
    cz75:"cz75a cz75auto",dualies:"elite dualberettas",m4a4:"m4a1",
    m4a1s:"m4a1silencer",galil:"galilar",sg553:"sg556",
  })) for (const key of keys.split(" ")) aliases[key]=id;
  const textBadges=Object.freeze({
    mp5sd:"MP5",bizon:"BIZ",ppbizon:"BIZ",negev:"NGV",m249:"M249",scar20:"SCAR",
    g3sg1:"G3SG1",revolver:"R8",r8revolver:"R8",sawedoff:"SAW",taser:"ZEUS",zeus:"ZEUS",
  });
  const melee=/knife|bayonet|karambit|butterfly|talon|stiletto|ursus|navaja|skeleton|nomad|paracord|survival|classic|kukri|daggers/;
  function names(value) {
    if (typeof value!=="string" || value.length>96) return ["",""];
    const raw=value.toLowerCase().trim().replace(/^weapon_/,"").replace(/[‐‑–—]/g,"-");
    if (!/^[a-z0-9]+(?:[ _-]+[a-z0-9]+)*$/.test(raw)) return ["",""];
    const normalized=compact(raw);
    return [aliases[normalized] || (melee.test(normalized) ? "knife" : ""), normalized];
  }
  const key=value=>{
    const [symbol,normalized]=names(value);
    return symbol || normalized;
  };
  function classes(node,value) {
    if (typeof value==="string") for (const part of value.split(/\s+/))
      if (/^[a-z][a-z0-9_-]{0,51}$/i.test(part)) node.classList.add(part);
  }
  function glyph(value,{size=14,className}={}) {
    const [symbol]=names(value);
    if (!symbol || !document.getElementById("bobby-icon-sprite")) return null;
    const isWide=wide.has(symbol), h=Number.isFinite(size)?Math.max(9,Math.min(20,size)):14;
    const svg=document.createElementNS(svgNS,"svg"), use=document.createElementNS(svgNS,"use");
    classes(svg,className);
    svg.setAttribute("viewBox",isWide?"0 0 36 16":"0 0 24 24");
    svg.setAttribute("width",String(isWide?h*36/16:h));svg.setAttribute("height",String(h));
    svg.setAttribute("aria-hidden","true");svg.setAttribute("focusable","false");
    svg.setAttribute("fill","none");svg.setAttribute("stroke","currentColor");
    use.setAttribute("href","#bobby-icon-"+symbol);
    svg.append(use);
    return svg;
  }
  function render(value,{label,className}={}) {
    const [symbol,normalized]=names(value);
    const valueText=typeof value==="string" && value.length<=96?value.replace(/^weapon_/i,"").replaceAll("_"," ").trim():"";
    const text=(typeof label==="string"?label.trim():"")||valueText||"Unknown equipment";
    const span=document.createElement("span");
    span.className="equipment-icon";
    classes(span,className);
    span.title=text.slice(0,64);
    span.setAttribute("role","img");
    span.setAttribute("aria-label",span.title);
    const icon=glyph(value);
    if (!icon) {
      span.classList.add("equipment-icon-fallback");
      span.textContent=Object.hasOwn(textBadges,normalized)?textBadges[normalized]:
        text.toUpperCase().replace(/[^A-Z0-9]/g,"").slice(0,3)||"—";
    } else {
      if (wide.has(symbol)) span.classList.add("equipment-icon-wide");
      span.append(icon);
    }
    return span;
  }
  root.BobbyIcons=Object.freeze({glyph,render,key});
})(globalThis);
