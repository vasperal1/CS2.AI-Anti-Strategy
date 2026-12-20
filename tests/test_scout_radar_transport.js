/* Node-only transport and session guards. Uses local pinned art, no live network. */
"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const {webcrypto} = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const origin = "http://127.0.0.1:48613";
const web = path.resolve(__dirname,"../web");
const code = fs.readFileSync(path.join(web,"setpos-radar.js"),"utf8");
const bytes = fs.readFileSync(path.join(web,"radar/dust2-1024.png"));
const round = {
  mapKey:"de_dust2", evidenceKind:"recorded",
  source:{mapName:"de_dust2",patchVersion:"14199",projection:"dust2-world-northup-v1",
    projectionConfig:{originX:-2476,originY:3239,scale:4.4,referencePixels:1024}},
};
const old = {...round, source:{...round.source,patchVersion:"14166"}};

function host(events, location=origin) {
  const calls=[], revoked=[], created=[], timeouts=[];
  let hide;
  const ctx = {
    location:{origin:location}, crypto:webcrypto, Blob,
    URL:{
      createObjectURL() { const url="blob:"+origin+"/"+created.length; created.push(url); return url; },
      revokeObjectURL(url) { revoked.push(url); },
    },
    AbortSignal:{timeout(ms){timeouts.push(ms);return {ms};}},
    addEventListener(key,callback){if(key==="pagehide")hide=callback;},
    async fetch(url, options) {
      const event=events[calls.length];
      calls.push({url,options});
      if (event==="connection") throw new TypeError("Simulated connection interrupted");
      if (typeof event==="function") return event();
      const data=Uint8Array.from(bytes);
      if (event==="corrupt") data[300]^=1;
      return {
        ok:event!=="404", url:event==="url"?url+"?other":url,
        headers:{get:field=>field==="content-type" ? (event==="type"?"text/plain":"image/png") :
          event==="size"?"4":String(data.length)},
        async arrayBuffer(){
          if (event==="stream") throw new TypeError("Simulated incomplete transfer");
          return event==="body"?data.slice(0,4).buffer:data.buffer;
        },
      };
    },
    Image:class {
      async decode(){
        if(events[0]==="decode")throw new Error("Bad raster");
        this.naturalWidth=this.naturalHeight=events[0]==="geometry"?512:1024;
      }
    },
  };
  vm.runInNewContext(code,ctx);
  return {api:ctx.BobbySetposRadar, calls, created, revoked, timeouts, hide};
}

test("one interrupted image read recovers once, same path, no duplicate concurrent fetches",async()=>{
  for (const interrupt of ["connection","stream"]) {
    const h=host([interrupt,"ok"]);
    const [a,b,c]=await Promise.all([h.api.loadBackdrop(round),h.api.loadBackdrop(old),h.api.loadBackdrop(round)]);
    assert.ok(a); assert.equal(a,b); assert.equal(a,c);
    assert.equal(h.api.currentBackdrop(old),a);
    // Alignment confidence belongs to diagnostics, not image eligibility.
    assert.equal(h.api.current(old,"verified"),a);
    assert.equal(h.api.current(round,"verified"),a);
    assert.equal(h.created.length,1);
    assert.equal(h.calls.length,2);
    assert.deepEqual(h.timeouts,[5000,5000]);
    for(const {url,options} of h.calls){
      assert.equal(url,origin+"/radar/dust2-1024.png");
      assert.equal(options.credentials,"omit");
      assert.equal(options.redirect,"error");
      assert.equal(options.cache,"no-store");
      assert.equal(options.referrerPolicy,"no-referrer");
      assert.ok(options.signal);
    }
  }
});

test("persistent interruptions and unsuccessful retry are bounded across renders",async()=>{
  for(const second of ["stream","connection","404","corrupt"]){
    const h=host(["stream",second,"ok"]);
    for(const r of [old,round,old,round])assert.equal(await h.api.loadBackdrop(r),null);
    assert.equal(h.calls.length,2); assert.equal(h.created.length,0);
  }
});

test("completed errors, redirects, invalid bytes, dimensions and decode failures stay terminal",async()=>{
  for(const fault of ["404","url","type","size","body","corrupt","geometry","decode"]){
    const h=host([fault,"ok"]);
    for(const r of [round,old])assert.equal(await h.api.loadBackdrop(r),null);
    assert.equal(h.calls.length,1,fault);
    assert.equal(h.api.currentBackdrop(round),null);
    assert.deepEqual(h.revoked,h.created);
  }
});

test("an ended session cannot retry or poison a new attempt; page cache restore retains one asset",async()=>{
  let reject;
  const h=host([()=>new Promise((_,rej)=>{reject=rej;}),"ok"]);
  const flight=h.api.loadBackdrop(old);
  h.hide({persisted:false});
  reject(new Error("interrupted after leaving"));
  assert.equal(await flight,null);
  assert.equal(h.calls.length,1);
  const asset=await h.api.loadBackdrop(round);
  assert.ok(asset); assert.equal(h.calls.length,2);
  h.hide({persisted:true});
  assert.equal(await h.api.loadBackdrop(old),asset); assert.equal(h.calls.length,2);
  h.hide({persisted:false});
  assert.deepEqual(h.revoked,h.created);assert.equal(h.api.currentBackdrop(old),null);
});

test("only matching recorded identities on the launcher origin may request illustrations",async()=>{
  for(const off of ["https://example.invalid","file://","http://localhost:8765","http://127.0.0.1:80.example.invalid"]){
    const h=host([],off);
    assert.equal(await h.api.loadBackdrop(round),null); assert.equal(h.calls.length,0);
  }
  const h=host([]);
  for(const bad of [{...round,evidenceKind:"synthetic"},{...round,mapKey:"de_mirage"},
      {...round,source:{...round.source,mapName:"de_inferno"}}]){
    assert.equal(await h.api.loadBackdrop(bad),null);
  }
  assert.equal(h.calls.length,0);
});
