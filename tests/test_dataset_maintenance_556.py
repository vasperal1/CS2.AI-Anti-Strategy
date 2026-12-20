"""Training dataset maintenance only, with restorable WAL snapshots and locked resets."""

import sqlite3
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from bobby.dataset_store import DatasetStore, DatasetError, APP_ID
from test_dataset_store import SHA, OTHER, fixture


class TrainingMaintenance(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.path=root/"datasets.sqlite3"
        self.library=root/"library.sqlite3"
        with sqlite3.connect(self.library) as c:
            c.execute("CREATE TABLE replay_backup_test(x)")
            c.execute("INSERT INTO replay_backup_test VALUES('preserved')")
        self.before=self.library.read_bytes()
        self.store=DatasetStore(self.path,library_path=self.library)

    def test_absence_does_not_create_files(self):
        self.assertEqual(self.store.list_sets(),[])
        self.assertEqual(self.store.clear_quarantine()["markers_cleared"],0)
        self.assertFalse(self.store.reset_training_data()["reset"])
        self.assertFalse(self.path.exists())
        self.assertEqual(self.library.read_bytes(),self.before)

    def test_clear_quarantine_keeps_verified_rounds_and_other_sets(self):
        self.store.import_json(fixture(),"human","human")
        self.store.import_json(fixture(),"agent","agent")
        self.store.import_json({**fixture(),"run_id":"duplicate"},"agent","agent")
        other=fixture(OTHER,13)
        self.store.import_json(other,"agent","agent")
        self.store.import_json(other,"human","human")
        self.store.set_split(OTHER,13,"quarantine",locked_by_human=True)
        self.store.set_split(SHA,1,"golden_eval",locked_by_human=True)
        by_set={row["set_id"]:row for row in self.store.list_sets()}
        self.assertEqual(by_set["agent"]["quarantine_count"],2)
        self.assertEqual(by_set["human"]["quarantine_count"],1)
        result=self.store.clear_quarantine("agent")
        self.assertEqual(result,dict(markers_cleared=1,rounds_cleared=0,annotations_cleared=0,verdicts_cleared=0))
        self.assertEqual(self.store.list_sets()[1]["quarantine_count"],1)
        archive=self.store.export_pack(None,"human","quarantine","archive")["rounds"]
        self.assertEqual(archive[0]["demo_sha256"],OTHER)
        self.assertEqual(self.store.clear_quarantine()["markers_cleared"],0)
        self.assertEqual(self.store.clear_quarantine()["markers_cleared"],0)
        for set_id in ("agent","human"):
            pack=self.store.export_pack(None,set_id,"golden_eval","archive")
            self.assertEqual(pack["rounds"][0]["demo_sha256"],SHA)
        self.assertEqual(self.library.read_bytes(),self.before)

    def test_backup_contains_uncheckpointed_wal_and_live_schema_stays(self):
        self.store.import_json(fixture(),"human","human")
        # Keep a reader open to ensure the latest committed write remains in the WAL.
        reader=sqlite3.connect(self.path)
        self.addCleanup(reader.close)
        reader.execute("PRAGMA wal_autocheckpoint=0")
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM annotation_sets").fetchone()
        self.store.import_json(fixture(OTHER,13),"new_agent","agent")
        self.assertGreater(self.path.with_name("datasets.sqlite3-wal").stat().st_size,0)
        result=self.store.reset_training_data()
        self.assertEqual((result["sets_cleared"],result["rounds_cleared"]),(2,2))
        backup=Path(result["backup_path"])
        self.assertEqual(backup.parent,self.path.parent)
        self.assertTrue(backup.name.endswith(".bak"))
        self.assertEqual(backup.name,result["backup_filename"])
        with sqlite3.connect(backup.as_uri()+"?mode=ro&immutable=1",uri=True) as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchall(),[("ok",)])
            self.assertEqual(c.execute("PRAGMA application_id").fetchone()[0],APP_ID)
            self.assertEqual(c.execute("SELECT set_id FROM annotation_sets ORDER BY set_id").fetchall(),
                             [("human",),("new_agent",)])
            self.assertEqual(c.execute("SELECT count(*) FROM annotations").fetchone()[0],2)
        self.assertFalse(backup.with_name(backup.name+"-wal").exists())
        self.assertEqual(self.store.list_sets(),[])
        self.store.import_json(fixture(),"after-reset","corrected")
        self.assertEqual(self.store.list_sets()[0]["round_count"],1)
        self.assertEqual(self.library.read_bytes(),self.before)

    def test_reset_lock_and_failed_backup_preserve_live_rows(self):
        self.store.import_json(fixture(),"human","human")
        with patch.object(self.store,"_backup_locked",side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError,"disk full"):
                self.store.reset_training_data()
        self.assertEqual(self.store.list_sets()[0]["set_id"],"human")
        entered,released=threading.Event(),threading.Event()
        original=self.store._backup_locked
        outcomes=[]
        def backup():
            entered.set()
            if not released.wait(3):
                raise RuntimeError("test wait")
            return original()
        def reset():
            try:
                outcomes.append(self.store.reset_training_data())
            except Exception as exc:
                outcomes.append(exc)
        with patch.object(self.store,"_backup_locked",side_effect=backup):
            job=threading.Thread(target=reset)
            job.start()
            try:
                self.assertTrue(entered.wait(3))
                with sqlite3.connect(self.path,timeout=.05) as competitor:
                    with self.assertRaisesRegex(sqlite3.OperationalError,"locked"):
                        competitor.execute("BEGIN IMMEDIATE")
            finally:
                released.set()
                job.join(4)
        self.assertFalse(job.is_alive())
        self.assertIsInstance(outcomes[0],dict)
        self.assertEqual(self.library.read_bytes(),self.before)

    def test_other_database_is_never_reset(self):
        with self.assertRaises(DatasetError):
            DatasetStore(self.library,library_path=self.library)
        with sqlite3.connect(self.path) as c:
            c.execute("CREATE TABLE unrelated(x)")
        with self.assertRaisesRegex(DatasetError,"not a CS2.AI"):
            self.store.reset_training_data()
        self.assertFalse(list(self.path.parent.glob("*.bak")))
        self.assertEqual(self.library.read_bytes(),self.before)
