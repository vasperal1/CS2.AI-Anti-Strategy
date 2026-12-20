/* Public-version handshake contract with a fictional loopback health response. */
"use strict";
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { resolve } = require("node:path");
const { test } = require("node:test");
const diag = require("../web/radar-diagnostics.js");

const server = readFileSync(resolve(__dirname, "../src/bobby/scout_server.py"), "utf8");
const parsed = server.match(/^DESKTOP_PACKAGE_EDITION = "([a-z0-9-]+)"$/m);
const api = value => ({ok:true, api:"bobby-scout", desktopPackage:{edition:value, radarAssets:{de_dust2:"ready"}}});
const home = {protocol:"http:", hostname:"127.0.0.1"};

test("the exact packaged server identity confirms the same release advertised by the UI", () => {
  assert.ok(parsed);
  assert.equal(diag.session(api(parsed[1]), home).code, "edition-confirmed");
  assert.match(diag.session(api(parsed[1]), home).text, /CS2\.AI Desktop Preview \(desktop-w1\)/);
});

test("prior, future, missing and near-match identities never confirm a package", () => {
  for (const bad of ["minimap-preview-a2", "replay-evidence-maps-a4", "replay-review-maps-a6",
                     "pistol-evidence-maps-a6", "bobby-desktop-w1 ", undefined, null]) {
    const status = diag.session(api(bad), home);
    assert.equal(status.code, "edition-unconfirmed");
    assert.match(status.text, /extract|EXE|\.exe/i);
    assert.doesNotMatch(status.text, /Local desktop package/);
  }
  assert.equal(diag.session(api(parsed[1]), {protocol:"file:"}).code, "offline-html");
});

test("compatibility warning does not claim that a validated map backdrop or dots are unavailable", () => {
  const round = {evidenceKind:"recorded",mapKey:"de_dust2",
    source:{mapName:"de_dust2",patchVersion:"14199"}};
  for (const canAlign of [false,true]) {
    const status = diag.replay({round,api:api("minimap-preview-a2"),phase:"shown",
      artMode:canAlign ? "aligned" : "reference-only",
      positionPhase:canAlign ? "present" : "unavailable",canAlign});
    assert.equal(status.artCode, "art-shown");
    assert.equal(status.dotCode,canAlign ? "positions-present" : "alignment-unverified");
  }
});

test("unreviewed and missing builds state visible overview dots without claiming verified alignment", () => {
  for (const [patchVersion, code] of [[14196, "build-unverified"],[null,"build-unknown"]]) {
    const status = diag.replay({round:{evidenceKind:"recorded",mapKey:"de_dust2",
      source:{mapName:"de_dust2",patchVersion,projectionAlignment:"unverified"}},
      api:api(parsed[1]),canAlign:true,phase:"shown",positionPhase:"present",artMode:"overview-unverified"});
    assert.equal(status.dotCode,code);
    assert.match(status.text,/alignment unverified/i);
    assert.match(status.text,/Recorded positions shown/);
    assert.doesNotMatch(status.text,/alignment checked|reviewed alignment/);
  }
});
