const test = require("node:test");
const assert = require("node:assert/strict");
const {displayImpact} = require("../flash-impact");
const round = {
  source: {tickClock:"demo", freezeEndTick:100, openingEndTick:740, roundEndTick:1200},
  moments: [{tick:305, id:"tick-305"}]
};
const utility = {item:"Flashbang", evidence:{effect:[{tick:305, source:"flashbang_detonate"}]}};
const impact = {
  effectRef:"flash-effect-1", status:"observed", reason:null,
  coverage:"native_effects_not_guaranteed_complete", detonationTick:305, moment:"tick-305",
  confirmedCounts:{enemy:4, teammate:1, self:1},
  reportedDurationsSeconds:{enemy:[3.49,4.12,3.75,4], teammate:[.3], self:[.4]}
};
test("positive flash distinguishes groups and exact native detonation", () => {
  assert.deepEqual(displayImpact(impact,round,utility), {
    momentId:"tick-305", tick:305, label:"Recorded blind: 4 opponents, 1 teammate, self",
    duration:"Opponents: 3.49–4.12 s recorded.", known:true
  });
});
test("partial, unavailable, or inconsistent effects do not imply a miss", () => {
  for (const row of [{...impact,status:"unknown",moment:null}, {...impact,status:"partial"},
    {...impact,confirmedCounts:{enemy:0,teammate:0,self:0}},
    {...impact,confirmedCounts:{enemy:6,teammate:0,self:0}},
    {...impact,reportedDurationsSeconds:{enemy:[Infinity],teammate:[],self:[]}}]) {
    const out=displayImpact(row,round,utility);
    assert.equal(out.label,"Flash impact not established");
    assert.equal(out.known,false);
  }
});
test("reject a wrong utility event, stale or ambiguous pin, and an out-of-window effect", () => {
  assert.equal(displayImpact(impact,round,{...utility,item:"HE grenade"}),null);
  assert.equal(displayImpact(impact,round,{...utility,evidence:{effect:[{source:"weapon_fire",tick:305}]}}),null);
  assert.equal(displayImpact(impact,{...round,moments:[...round.moments,...round.moments]},utility),null);
  assert.equal(displayImpact(impact,{...round,source:{...round.source,openingEndTick:304}},utility),null);
  assert.equal(displayImpact({...impact,moment:"tick-306"},round,utility),null);
});
