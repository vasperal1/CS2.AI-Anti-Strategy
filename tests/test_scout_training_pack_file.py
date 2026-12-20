"""Test the trusted-folder, exclusive-output seam (not a live Windows picker)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

from bobby import scout_export_file as module


class TrainingPackFileTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.folder = Path(base.name).resolve()
        self.make = lambda: {"version": 1, "rounds": [{"labels": ["Retake"], "note": "Café 自"}]}

    def test_fixed_names_are_exclusive_and_do_not_treat_notes_as_paths(self):
        first = self.folder / "CS2.AI Training Pack.json"
        first.write_bytes(b"previous pack")
        payload = self.make()
        payload["rounds"][0]["note"] = "../untouched.json Café 自"
        chooser = Mock(return_value=self.folder)
        report = module.save_training_pack(chooser,payload)
        chooser.assert_called_once_with()
        self.assertEqual(report["status"],"saved")
        self.assertEqual(report["filename"],"CS2.AI Training Pack (1).json")
        data = (self.folder/report["filename"]).read_bytes()
        self.assertEqual(json.loads(data),payload)
        self.assertEqual(report["bytes"],len(data))
        self.assertEqual(first.read_bytes(),b"previous pack")
        self.assertFalse((self.folder.parent/"untouched.json").exists())

    def test_cancel_and_no_folder_mutations(self):
        chooser=Mock(return_value=None)
        self.assertEqual(module.save_training_pack(chooser,self.make()),{"status":"cancelled"})
        chooser.assert_called_once_with()
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_oversize_or_invalid_json_never_opens_picker(self):
        chooser=Mock(return_value=self.folder)
        with patch.object(module,"MAX_TRAINING_PACK_BYTES",64):
            with self.assertRaisesRegex(module.TrainingPackSaveError,"too large"):
                module.save_training_pack(chooser,{"large":"é"*90})
        with self.assertRaisesRegex(module.TrainingPackSaveError,"encoded"):
            module.save_training_pack(chooser,{"invalid":float("nan")})
        chooser.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_concurrent_save_does_not_open_second_picker(self):
        duplicate=Mock(return_value=self.folder)
        def choose():
            with self.assertRaisesRegex(module.TrainingPackSaveError,"current"):
                module.save_training_pack(duplicate,self.make())
            return None
        self.assertEqual(module.save_training_pack(choose,self.make()),{"status":"cancelled"})
        duplicate.assert_not_called()

    def test_write_failure_leaves_no_partial_pack(self):
        with patch.object(module.os,"fsync",side_effect=OSError("fixture")):
            with self.assertRaisesRegex(module.TrainingPackSaveError,"writable"):
                module.save_training_pack(lambda:self.folder,self.make())
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_bad_destination_cannot_write_to_alias(self):
        actual=self.folder/"real";actual.mkdir()
        alias=self.folder/"alias"
        try:
            alias.symlink_to(actual,target_is_directory=True)
        except (OSError,NotImplementedError):
            self.skipTest("local environment disallows directory symlinks")
        with self.assertRaisesRegex(module.TrainingPackSaveError,"ordinary"):
            module.save_training_pack(lambda:alias,self.make())
        self.assertEqual(list(actual.iterdir()),[])
