/* Private automatic-art candidate. Only fixed local package paths can load. */
(function (root, make) {
  const api=make(root);
  if (typeof module === "object" && module.exports) module.exports=api;
  else root.BobbySetposRadar=api;
})(globalThis, function (root) {
  "use strict";
  const authorUrl="https://setpos.gg";
  // Pin reviewed QA headers and full-size dark PNGs, not a general map grant.
  const configs=Object.freeze({
    de_cache:Object.freeze({patches:Object.freeze(["14191"]),mode:"candidate",projection:"cs2-cache-world-northup-14191-candidate-v1",x:-2000,y:3250,s:5.5,
      path:"/radar/cache-1024.png",bytes:26712,hash:"ead1f3a6b707c06d921d48f1bccac73ffc94bb35692902e47b8668176003175c"}),
    de_mirage:Object.freeze({patches:Object.freeze(["14191","14201"]),mode:"verified",projection:"mirage-world-northup-v1",x:-3230,y:1713,s:5,
      path:"/radar/mirage-1024.png",bytes:61736,hash:"29ee84f3f5c75ee375d5a368f65556388e9203cdac95416f0ca730ee2480a513"}),
    de_ancient:Object.freeze({patches:Object.freeze(["14189"]),mode:"verified",projection:"ancient-world-northup-v1",x:-2953,y:2164,s:5,
      path:"/radar/ancient-1024.png",bytes:36176,hash:"c411b136581bce466010def09e7518634bbb30ca98e812af9123f597097db16d"}),
    de_dust2:Object.freeze({patches:Object.freeze(["14199"]),mode:"verified",projection:"dust2-world-northup-v1",x:-2476,y:3239,s:4.4,
      path:"/radar/dust2-1024.png",bytes:52374,hash:"63c630150c2d85d3701f5c168164d802ab53e6af8d8a3d71eaf224166f2e5b96"}),
    de_anubis:Object.freeze({patches:Object.freeze(["14191"]),mode:"candidate",projection:"anubis-world-northup-14191-candidate-v1",x:-2796,y:3328,s:5.22,
      path:"/radar/anubis-1024.png",bytes:56148,hash:"43acca235021f7997d17381752363909d1eab02fc3512a19cbb3e3620aa32570"}),
  });
  const ready=new Map(), attempts=new Map();
  let epoch=0;

  // Same authored illustration for recognized map identity; display is not an alignment claim.
  function backdropProfile(round) {
    const map=round?.mapKey;
    if (round?.evidenceKind!=="recorded" || typeof map!=="string" ||
        !Object.hasOwn(configs,map) || round?.source?.mapName!==map) return null;
    return configs[map];
  }

  function profile(round,mode) {
    const c=backdropProfile(round), src=round?.source, p=src?.projectionConfig;
    if (!c) return null;
    if ((mode!==c.mode && mode!=="overview") || src.projection!==c.projection ||
        p?.originX!==c.x || p.originY!==c.y || p.scale!==c.s || p.referencePixels!==1024) return null;
    if (c.mode==="candidate" && (src.projectionMode!=="coordinate_only" || src.projectionStatus!=="candidate_projected")) return null;
    return c;
  }

  function alignmentReviewed(round,mode) {
    const c = profile(round,mode);
    return Boolean(c && round?.source?.projectionAlignment !== "unverified" &&
      c.patches.includes(String(round?.source?.patchVersion)));
  }

  function localUrl(c) {
    const origin=root.location?.origin;
    return typeof origin==="string" && /^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/.test(origin) ? origin+c.path : null;
  }

  function currentBackdrop(round) {
    const c=backdropProfile(round);
    return c && localUrl(c) ? ready.get(c.path) || null : null;
  }

  // One shared, bounded retry for an interrupted loopback transfer. Do not
  // retry a rejected status, response metadata, completed body, hash or decode.
  async function readPackageImage(c,url,ticket) {
    for (let attempt=0; attempt<2 && ticket===epoch; ++attempt) {
      const options={credentials:"omit",redirect:"error",cache:"no-store",referrerPolicy:"no-referrer"};
      if (typeof root.AbortSignal?.timeout==="function") options.signal=root.AbortSignal.timeout(5000);
      let response;
      try { response=await root.fetch(url,options); }
      catch { continue; }
      if (ticket!==epoch || !response.ok || response.url!==url || response.headers.get("content-type")!=="image/png" ||
          response.headers.get("content-length")!==String(c.bytes)) return null;
      try { return await response.arrayBuffer(); }
      catch { continue; }
    }
    return null;
  }

  async function fetchAsset(c,url,ticket) {
    let tmp=null;
    try {
      const body=await readPackageImage(c,url,ticket);
      if (!body || body.byteLength!==c.bytes || ticket!==epoch) return null;
      const bytes=new Uint8Array(await root.crypto.subtle.digest("SHA-256",body));
      if ([...bytes].map(b=>b.toString(16).padStart(2,"0")).join("")!==c.hash || ticket!==epoch) return null;
      tmp=root.URL.createObjectURL(new Blob([body],{type:"image/png"}));
      const img=new root.Image(); img.src=tmp; await img.decode();
      if (ticket!==epoch || img.naturalWidth!==1024 || img.naturalHeight!==1024) return null;
      const value=Object.freeze({objectUrl:tmp,author:"setpos.gg",authorUrl});
      ready.set(c.path,value); tmp=null; return value;
    } catch {return null;}
    finally {if (tmp) root.URL.revokeObjectURL(tmp);}
  }

  function loadBackdrop(round) {
    const c=backdropProfile(round), url=c && localUrl(c);
    if (!url || !root.crypto?.subtle || typeof root.fetch!=="function" || typeof root.Image!=="function") return Promise.resolve(null);
    if (ready.has(c.path)) return Promise.resolve(ready.get(c.path));
    if (!attempts.has(c.path)) attempts.set(c.path,fetchAsset(c,url,epoch));
    return attempts.get(c.path);
  }

  root.addEventListener?.("pagehide", event=>{
    if (event.persisted) return;
    ++epoch;
    for(const entry of ready.values()) root.URL.revokeObjectURL(entry.objectUrl);
    ready.clear();attempts.clear();
  });
  const current=(round,mode)=>profile(round,mode)?currentBackdrop(round):null;
  const load=(round,mode)=>profile(round,mode)?loadBackdrop(round):Promise.resolve(null);
  return Object.freeze({backdropProfile,currentBackdrop,loadBackdrop,profile,alignmentReviewed,current,load});
});
