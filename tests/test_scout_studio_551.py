"""Focused 5.5.1 Studio codebook, export and saved-only sprint route gates."""
import json
import unittest
from collections import Counter
from unittest.mock import patch

from bobby.scout_storage import SCHEMA_VERSION
import test_scout_studio as fixture


class Studio551(unittest.TestCase):
    setUp=fixture.StudioHTTP.setUp
    post=fixture.StudioHTTP.post
    seed=fixture.StudioHTTP.seed
    identity=fixture.StudioHTTP.identity

    def test_part1_canonical_catalog_and_phase_scoped_validation(self):
        self.assertEqual(self.post("studio-codebook",{},token="b"*64)[0],403)
        self.assertEqual(self.post("studio-codebook",{"anything":True})[0],400)
        code,body=self.post("studio-codebook",{})
        self.assertEqual(code,200)
        book=body["codebook"]
        self.assertEqual(self.post("studio-codebook"),(200,body))
        self.assertEqual(Counter(e["category"] for e in book.values()),
                         {"t":16,"ct":13,"post_plant":3,"exclusion":9})
        self.assertEqual(book["upgrade_hero_buy"],{
            "label":"Upgrade / Hero Buy","category":"t",
            "definition":"Pistol or force-round setup built around 1–2 upgraded weapons supported by armor/utility teammates."})
        self.assertEqual(book["flank_late_push"]["label"],"Flank / Late Push")
        self.assertEqual(book["off_site_crossfire"]["label"],"Off-Site / Crossfire")
        self.assertEqual(book["staging_for_split"]["definition"],
                         "Temporarily isolated player is holding/staging to join a split execute, not lurking.")
        self.assertTrue(all(e["definition"].strip().endswith(".") for e in book.values()))
        self.assertEqual(book["anchor"],{
            "label":"Anchor","category":"ct","kind":"role",
            "definition":"Solo CT defender holding a bombsite who does not rotate immediately off early contact."})
        self.assertEqual(book["mop_up_no_setup"]["category"],"exclusion")

        row=self.seed()
        with patch("bobby.scout_server._run_worker",side_effect=AssertionError("parser called")):
            good=dict(row,labels=["lurk","execute","off_site_crossfire"],beat="post_plant",
                      exclusions=["not_lurk","staging_for_split","dry_no_util","not_gamble"])
            code,written=self.post("studio-save",good)
            self.assertEqual(code,200)
            self.assertEqual(written["annotation"]["labels"],good["labels"])
            self.assertEqual(written["annotation"]["exclusions"],good["exclusions"])
            self.assertEqual(self.post("studio-save",dict(good,beat=None))[0],400)
            self.assertEqual(self.post("studio-save",dict(good,beat="opening"))[0],400)
            self.assertEqual(self.post("studio-save",dict(good,labels=["contest_mid"]))[0],400)
            ct=dict(row,side="CT",labels=["contest_mid","play_retake","on_site_hold","anchor"],
                    beat="retake",player_id=None)
            self.assertEqual(self.post("studio-save",ct)[0],200)
            self.assertEqual(self.post("studio-save",dict(ct,labels=["support_util"]))[0],400)
            self.assertEqual(self.post("studio-verdict-save",dict(self.identity(row),round_number=13,
                                  side="T",primary_tactic="upgrade_hero_buy"))[0],200)
        diagnostics=self.post("diagnostics")[1]
        self.assertEqual((diagnostics["schema_version"],diagnostics["parser_calls_this_session"]),
                         (SCHEMA_VERSION,0))

    def test_part2_training_pack_references_canonical_book_and_only_exported_custom_tags(self):
        row=self.seed()
        external=self.seed("b")
        expected=self.post("studio-codebook",{})[1]["codebook"]
        synthetic_id="76561198" + str(99).zfill(9)  # Generated redaction fixture.
        note="One more look. C:\\Users\\Fixture\\private-round.dem."
        self.assertEqual(self.post("studio-save",dict(row,labels=["execute","on_site_hold"],beat="post_plant",
            exclusions=["dry_no_util"],custom_tags=["Fast Cat","lurk","Real Runner",synthetic_id],note=note))[0],200)
        self.assertEqual(self.post("studio-save",dict(external,custom_tags=["Other Demo Custom"]))[0],200)
        self.assertEqual(self.post("studio-verdict-save",dict(self.identity(row),round_number=13,side="T",
                                 primary_tactic="Private CT step",summary_note=note))[0],200)
        with (patch("bobby.scout_server._run_worker",side_effect=AssertionError("parser called")),
              patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("opened original"))):
            status,pack=self.post("studio-export",{"scope":"demo","demo_hash":row["demo_hash"],"omit_notes":True})
        self.assertEqual(status,200)
        self.assertEqual(pack["format"],"cs2ai-studio-training-v2")
        from bobby.training_pack_revision import rubric_provenance
        self.assertNotIn("codebook",pack)
        self.assertEqual(pack["provenance"],rubric_provenance())
        self.assertEqual(pack["schema_revision"],1)
        book=pack["custom_tag_extension"]["tags"]
        ann=pack["rounds"][0]["annotations"][0]
        self.assertEqual(ann["labels"],["execute","on_site_hold"])
        self.assertEqual(ann["exclusions"],["dry_no_util"])
        self.assertEqual(set(ann["custom_tags"]),{"Fast Cat","lurk",ann["player"],"[id]"})
        exported_custom={entry["label"] for entry in book.values() if entry["category"]=="custom"}
        self.assertEqual(exported_custom,set(ann["custom_tags"])|{"Private CT step"})
        self.assertEqual(expected["lurk"]["category"],"t")
        self.assertEqual(book["custom:lurk"]["category"],"custom")
        self.assertNotIn("Other Demo Custom",book)
        for raw in ("Real Runner",synthetic_id,"Fixture","private-round.dem",row["demo_hash"],row["player_id"]):
            self.assertNotIn(raw,json.dumps(pack))
        self.assertNotIn("note",ann)
        self.assertNotIn("summary_note",pack["rounds"][0]["round_verdict"]["T"])
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def seed_coverages(self,row,mode,numbers,*,bad_ticks=()):
        """Fixture only: build archived pistol/regulation modes using exact v2 shape."""
        from copy import deepcopy
        from bobby.scout_saved_rules import join_report, split_report
        sha=row["demo_hash"]
        archived=self.db.get_audit_payload(sha,"pistols")
        report=join_report(archived["evidence"],archived["findings"])
        base=report["rounds"][0]
        recipe=archived["evidence"]["inputs"]["rounds"][base["id"]]
        rounds=[]
        recipes={}
        for n in numbers:
            rnd=deepcopy(base)
            rnd.update(round=n,id=f"{sha}:r{n}")
            rnd["source"].update(roundNumber=n,roundPhase="regulation_pistol" if n in (1,13) else "regulation_buy")
            if n in bad_ticks:
                rnd["moments"]=[{"id":"tick-110","tick":110},{"id":"tick-110","tick":110}]
            rounds.append(rnd)
            recipes[rnd["id"]]=deepcopy(recipe)
        report.update(rounds=rounds,mode=mode)
        evidence,findings=split_report(report,{"format":1,"evidenceVersion":2,"rounds":recipes})
        self.db.save_analysis(sha,**self.server.local.versions(mode),rules_version=self.server.local.rules,
                              evidence=evidence,findings=findings,map_name=report["mapKey"])

    def test_part3_unlabeled_sprint_deduplicates_cycles_and_respects_live_saved_state(self):
        a=self.seed("a")
        b=self.seed("b")
        self.seed("c",version=1)
        self.seed_coverages(a,"pistols",(1,13))
        self.seed_coverages(a,"regulation",(1,2,13))
        # Simulate a regulation-only cache while retaining the original digest.
        self.seed_coverages(b,"regulation",(1,2,13),bad_ticks=(13,))
        conn=self.db._connection(write=True)
        with conn as c:
            c.execute("DELETE FROM parsed_evidence WHERE demo_sha256=? AND coverage_key='pistols'",(b["demo_hash"],))
        source=self.work/"Former Source.dem"
        self.db.record_file(source,120,0,b["demo_hash"])
        self.db.mark_availability(source,"unavailable")
        self.assertEqual(self.post("studio-sprint",{},token="b"*64)[0],403)
        self.assertEqual(self.post("studio-sprint",{"round_number":1})[0],400)
        self.assertEqual(self.post("studio-sprint",{"demo_hash":"not-a-hash","round_number":1})[0],400)
        archived=self.db.get_audit_payload(b["demo_hash"],"regulation")

        def cursor(row,n):
            return {"demo_hash":row["demo_hash"],"round_number":n}
        def simple(data):
            item=data["next"]
            return None if item is None else (item["demo_hash"],item["round_number"],item["coverage_key"],item["tick"])

        with (patch("bobby.scout_server._run_worker",side_effect=AssertionError("parser called")),
              patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("opened original")),
              patch.object(self.server.local.service,"verified_reader",side_effect=AssertionError("read original"))):
            status,first=self.post("studio-sprint")
            self.assertEqual(status,200)
            self.assertEqual(first["progress"],{"labeled":0,"total":3})
            self.assertEqual(simple(first),(a["demo_hash"],1,"pistols",110))
            self.assertFalse(first["complete"])
            self.assertEqual(simple(self.post("studio-sprint",cursor(a,1))[1]),(a["demo_hash"],13,"pistols",110))
            offline=self.post("studio-sprint",cursor(a,13))[1]
            self.assertEqual(simple(offline),(b["demo_hash"],1,"regulation",110))
            self.assertEqual(offline["next"]["filename"],source.name)
            self.assertEqual(simple(self.post("studio-sprint",cursor(b,1))[1]),simple(first))
            ident={"demo_hash":b["demo_hash"],"coverage_key":"regulation"}
            self.assertEqual(self.post("studio-open",ident)[0],200)
            self.assertEqual(self.db.get_audit_payload(b["demo_hash"],"regulation"),archived)

            annotation=self.post("studio-save",dict(a,round_number=1,tick=110))[1]["annotation"]
            data=self.post("studio-sprint",{})[1]
            self.assertEqual((data["progress"],simple(data)),({"labeled":1,"total":3},
                                                               (a["demo_hash"],13,"pistols",110)))
            self.assertEqual(self.post("studio-verdict-save",{**self.identity(a),**cursor(a,13),
                                 "side":"CT","primary_tactic":"standard"})[0],200)
            self.assertEqual(self.post("studio-verdict-save",{**ident,**cursor(b,1),
                                 "side":"BOTH","primary_tactic":"default"})[0],200)
            done=self.post("studio-sprint",{})[1]
            self.assertEqual(done,{"progress":{"labeled":3,"total":3},"next":None,"complete":True})
            self.assertEqual(self.post("studio-delete",{"id":annotation["id"]})[0],200)
            self.assertEqual(simple(self.post("studio-sprint",cursor(b,1))[1]),simple(first))
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_part3_empty_saved_sprint_is_not_all_labeled(self):
        data=self.post("studio-sprint",{})[1]
        self.assertEqual(data,{"progress":{"labeled":0,"total":0},"next":None,"complete":False})
