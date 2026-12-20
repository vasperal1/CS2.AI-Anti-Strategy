"use strict";
const test=require("node:test"), assert=require("node:assert/strict");
const {replay}=require("../web/radar-diagnostics.js");
const src={mapName:"de_mirage"}, round={evidenceKind:"recorded",mapKey:"de_mirage",source:src};
const api={ok:true,api:"bobby-scout",desktopPackage:{edition:"bobby-desktop-w1",radarAssets:{de_mirage:"ready"}}};
const get=(r,args={})=>replay({round:r,api,phase:"shown",surface:"art",artMode:"aligned",canAlign:true,
  positionPhase:"present",reviewedBuilds:["14201"],...args});
test("same-recording header and round-local numeric build display do not create reviewed geometry",()=>{
  for (const r of [{...round,recordingPatchVersion:14201},{...round,patchVersion:"14201"}]) {
    const d=get(r);
    assert.match(d.text,/recording build 14201/);assert.equal(d.dotCode,"alignment-unverified");
  }
  const conflict=get({...round,recordingPatchVersion:14166,source:{...src,patchVersion:"14201"}});
  assert.equal(conflict.dotCode,"build-conflict");assert.match(conflict.text,/conflicting metadata/);
  for(const bad of [null," 14201",true,0,2.5,"Infinity"]) assert.equal(get({...round,patchVersion:bad}).dotCode,"build-unknown");
});
test("grid vs map, pending and markers-only text derives from actual surface not installed files",()=>{
  const r={...round,source:{...src,patchVersion:"14166"}};
  const grid=get(r,{phase:"failed",surface:"grid",artMode:"none"});
  assert.equal(grid.artCode,"art-load-failed");assert.match(grid.text,/grid shown/);assert.match(grid.text,/positions shown on the coordinate grid/);
  assert.doesNotMatch(grid.text,/minimap shown/);
  const pending=get(r,{phase:"pending",surface:null,artMode:null,positionPhase:null});
  assert.match(pending.text,/pending|not displayed yet/);assert.doesNotMatch(pending.text,/positions shown using|minimap shown/);
  const only=get(r,{surface:"art",positionPhase:"markers",artMode:"overview-unverified"});
  assert.match(only.text,/minimap shown/);assert.match(only.text,/event markers shown; no player dots/);
  const none=get(r,{phase:"ineligible",surface:"none",artMode:"none",positionPhase:"unavailable"});
  assert.match(none.text,/No spatial view rendered/);assert.doesNotMatch(none.text,/Recorded positions shown/);
});
