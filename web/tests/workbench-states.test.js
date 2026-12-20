const test = require("node:test"), assert = require("node:assert/strict");
// Run in isolation beside workbench-states.js, or from web/tests against the
// exact helper bundled before Bobby's Local UI bootstrap (no DOM required).
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const loose = path.join(__dirname,"workbench-states.js");
let states;
if (fs.existsSync(loose)) states = require(loose);
else {
  const code = fs.readFileSync(path.join(__dirname,"..","app.js"),"utf8");
  const end = code.indexOf("/* Local UI:");
  assert.ok(end > 0,"expected workbench helpers before the UI bootstrap");
  // Execute within the same realm so assert.deepStrictEqual retains Array prototypes.
  const holder = {exports:{}};
  new vm.Script("(function(module){"+code.slice(0,end)+"})").runInThisContext()(holder);
  states=holder.exports;
}
const inv = {name:"de_dust2.final.dem.zst", relativePath:"Fixtures/North/de_dust2.final.dem.zst", lastModified:1000, size:1048576};
const report = {real:true, mode:"pistols", multi:true, focusMap:"", focusTeam:"",
  batch:{mapOptions:[
    {key:"de_dust2",label:"Dust II",teamNames:["Wings","Fern"]},
    {key:"de_mirage",label:"Mirage",teamNames:["Ember"]}],
    captures:[{mapKey:"de_dust2",report:{rounds:[{evidenceKind:"recorded",mapKey:"de_dust2",source:{mapName:"de_dust2"}}]}},
      {mapKey:"de_mirage",report:{rounds:[]}}, {mapKey:"de_mirage",report:{rounds:[]}}]}};
test("inventory is file metadata, not a map/mode classification", () => {
  const m=states.inventoryModel(inv); assert.equal(m.name,inv.name); assert.equal(m.folder,"Fixtures/North"); assert.equal(m.size,"1.0 MiB");
  assert.equal(m.iso,"1970-01-01T00:00:01.000Z"); assert.ok(!("map" in m)); assert.ok(!("team" in m));
});
test("unavailable metadata is not silently zero / today / an invented folder",()=>{
  let m=states.inventoryModel({name:"x.dem",relativePath:"x.dem",size:null,lastModified:null}); assert.equal(m.folder,"Selected folder");
  assert.equal(m.modified,"Unavailable"); assert.equal(m.iso,null); assert.equal(m.size,"Unavailable");
  assert.equal(states.inventoryModel({name:"z.dem",relativePath:"x/z.dem",size:0,lastModified:0}).size,"0 B");
  for(const path of ["/private/x.dem","C:/private/x.dem","../../x.dem","other.dem","windows\\x.dem"])
    assert.equal(states.inventoryModel({name:"x.dem",relativePath:path}).folder,"Unavailable");
});
test("only confirmed batch maps, distinct by key; captures described as recordings not matches",()=>{
  const m=states.scopeModel(report,false);
  assert.equal(m.field,"map"); assert.deepEqual(m.choices.map(c=>c.value),["de_dust2","de_mirage"]);
  assert.deepEqual(m.choices.map(c=>c.meta),["1 recording","2 recordings"]); assert.ok(m.choices[0].round);
  assert.ok(!m.choices[1].round); assert.ok(!JSON.stringify(m).includes("R16"));
});
test("team choices limited to selected map and exact spelling",()=>{
  const m=states.scopeModel({...report,focusMap:"de_mirage"},false); assert.equal(m.field,"team");
  assert.deepEqual(m.choices.map(c=>c.value),["Ember"]); assert.ok(!JSON.stringify(m).includes("Wings"));
});
test("native replay, synthetic and idle never display scope tiles",()=>{
  for(const args of [[report,true],[{...report,real:false},false],[null,false]]) assert.equal(states.scopeModel(...args).hidden,true);
});
test("no round and no recorded team are distinct; regulation never requires a team",()=>{
  const teamless = {...report, batch:{mapOptions:[{key:"de_mirage",label:"Mirage",teamNames:[]}]}, focusMap:"de_mirage"};
  assert.equal(states.scopeModel(teamless,false).heading,"No recorded team");
  assert.equal(states.scopeModel({...teamless,mode:"regulation"},false).heading,"No rounds match");
  assert.equal(states.scopeModel({...report,focusMap:"de_mirage",focusTeam:"Ember"},false).heading,"No eligible CT pistol rounds");
});
test("thumbnails require actual observed source map, not fabricated rounds",()=>{
  const mixed = {...report, batch:{...report.batch,captures:[{mapKey:"de_dust2",report:{rounds:[
    {mapKey:"de_dust2",source:{mapName:"de_dust2"}},{mapKey:"de_dust2",evidenceKind:"recorded",source:{mapName:"de_mirage"}}]}}]}};
  assert.ok(!states.scopeModel(mixed,false).choices[0].round);
});
test("pistol heading follows the selected historical side",()=>{
  assert.equal(states.pistolReportHeading("CT"),"CT PISTOL REPORT");
  assert.equal(states.pistolReportHeading("T"),"T PISTOL REPORT");
  assert.equal(states.pistolReportHeading(""),"Pistol round study");
});
test("pistol display labels retain native samples, score ticks and real utility events",()=>{
  const moments = Object.freeze([Object.freeze({id:"t1",tick:77,time:"+8.4 s",label:"Opening utility window ends"}),
      Object.freeze({id:"t2",tick:60,label:"Exact flash detonation"})]);
  const round={round:13,moments},source={roundEndTick:77,roundPhase:"regulation_pistol"};
  assert.equal(states.replayMomentLabels(round,source,"regulation")[0].label,"Round result");
  let display=states.replayMomentLabels(round,{roundEndTick:90},"pistols");
  assert.deepEqual(display[0],{...moments[0],label:"Pistol replay sample"});
  assert.equal(display[1],moments[1]);
  assert.equal(moments[0].label,"Opening utility window ends");
  assert.equal(states.replayMomentLabels({round:7,moments},{roundPhase:"regulation_buy"},"regulation"),moments);
});

test("native FACEIT basenames shorten only when fully recognizable", () => {
  const full="1-00a05e64-1516-abcd-0000-000000000001-1-1.dem";
  const zst="1-12345678-1516-abcd-0000-000000000002-1-2.dem.zst";
  const human=["Team Alpha vs Team Beta.dem","00a05e64-practice-1-1.dem","My 1-00a05e64-1516-abcd-0000-000000000001-1-1.dem"];
  const display=states.inventoryDisplayNames([full,zst,...human]);
  assert.equal(display.get(full),"1-00a05e64…");
  assert.equal(display.get(zst),"1-12345678…");
  for(const baseline of human)assert.equal(display.has(baseline),false);
});
test("colliding visible UUIDs keep the ending then only enough extra UUID characters", () => {
  const a="1-00a05e64-1516-abcd-0000-000000000001-1-1.dem";
  const b="1-00a05e64-1516-abcd-0000-000000000001-1-2.dem";
  const c="1-00a05e64-15f6-abcd-0000-000000000001-1-1.dem";
  const zipped=a+".zst";
  const named=states.inventoryDisplayNames([a,a,b,c]);
  assert.equal(named.get(a),"1-00a05e64-151…-1-1");
  assert.equal(named.get(b),"1-00a05e64…-1-2");
  assert.equal(named.get(c),"1-00a05e64-15f…-1-1");
  assert.equal(states.inventoryDisplayNames([a,a]).get(a),"1-00a05e64…-1-1");
  const unresolved=states.inventoryDisplayNames([a,zipped]);
  assert.equal(unresolved.get(a),a);
  assert.equal(unresolved.get(zipped),zipped);
});
test("Path column takes the original parent without normalizing drive, UNC or slash spelling", () => {
  const {containingFolderPath}=states;
  assert.equal(containingFolderPath("C:\\Demos\\week 2\\a.dem"),"C:\\Demos\\week 2");
  assert.equal(containingFolderPath("C:\\a.dem"),"C:\\");
  assert.equal(containingFolderPath("C:/a.dem"),"C:/");
  assert.equal(containingFolderPath("\\\\server\\share\\scrims\\a.dem"),"\\\\server\\share\\scrims");
  assert.equal(containingFolderPath("\\\\server\\share\\a.dem"),"\\\\server\\share");
  assert.equal(containingFolderPath("\\\\?\\C:\\a.dem"),"\\\\?\\C:\\");
  assert.equal(containingFolderPath("D:/Demo/archive\\a.dem"),"D:/Demo/archive");
  assert.equal(containingFolderPath("/folder/a.dem"),"/folder");
  assert.equal(containingFolderPath("/a.dem"),"/");
  assert.equal(containingFolderPath("a.dem"),"");
});

test("team search normalizes case, punctuation and accents without guessing names", () => {
  const pair=["Blüe Squad","Sample-Garnet"];
  assert.equal(states.matchupMatches(pair,"BLUE! squad"),true);
  assert.equal(states.matchupMatches(pair,"sample.garnet"),true);
  assert.equal(states.matchupMatches(pair,"Garnet vs Blue"),true);
  assert.equal(states.matchupMatches(pair,"garnet unrelated"),false);
  assert.equal(states.matchupMatches(pair,"..."),false);
  assert.equal(states.matchupMatches(null,"garnet"),false);
});
