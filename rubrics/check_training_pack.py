"""Check the committed rubric, or print an updated copy with --emit."""
import argparse
import hashlib
import json
from pathlib import Path

from bobby.dataset_store import FORMAT
from bobby.training_pack_revision import rubric_provenance
from bobby.scout_storage import STUDIO_BEATS, STUDIO_EXCLUSIONS
from bobby.scout_studio import _LABELS, _POST_PLANT_BEATS, _annotation_labels
from bobby.scout_studio_codebook import new_codebook

PATH = Path(__file__).with_name("training_pack_v2_codebook.json")


def rubric():
    return {
        "format": FORMAT,
        "evidence_version": 2,
        "codebook": new_codebook(),
        "beat_rules": {
            "beats": list(STUDIO_BEATS),
            "allow_null": True,
            "side_categories": {"T": ["t"], "CT": ["ct"], "BOTH": ["t", "ct"]},
            "post_plant_category_allowed_on": list(_POST_PLANT_BEATS),
            "labels": "Up to 24 unique keys from the allowed categories.",
            "exclusions": "Unique exclusion keys go in exclusions, separate from labels.",
            "anchor": "Label the individual CT player. Never use as the overall round tactic.",
            "not_lurk": "Select exactly one isolated player in players for this beat.",
            "mop_up_no_setup": "At plant, if either side has at most one survivor against four or more, skip structured post-plant labels.",
        },
    }


def check(data):
    if data != rubric():
        raise SystemExit("Rubric drift. Review changes against --emit before labeling.")
    rules = data["beat_rules"]
    book = data["codebook"]
    exclusions = {k for k, v in book.items() if v["category"] == "exclusion"}
    if exclusions != STUDIO_EXCLUSIONS or rules["side_categories"].keys() != _LABELS.keys():
        raise SystemExit("Studio exclusions or sides changed.")
    for side, categories in rules["side_categories"].items():
        for beat in [None, *rules["beats"]]:
            allowed = set(categories)
            if beat in rules["post_plant_category_allowed_on"]:
                allowed.add("post_plant")
            keys = {k for k, v in book.items() if v["category"] in allowed}
            if keys != _annotation_labels(side, beat):
                raise SystemExit(f"Studio label mismatch for {side} at {beat}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit", action="store_true")
    if parser.parse_args().emit:
        print(json.dumps(rubric(), ensure_ascii=False, indent=2))
    else:
        raw = PATH.read_bytes()
        data = json.loads(raw)
        check(data)
        if rubric_provenance()["rubric_sha256"] != hashlib.sha256(raw).hexdigest():
            raise SystemExit("Installed rubric drift: refresh the package-data mirror from the canonical file.")
        print(data["format"], "evidence", data["evidence_version"],
              len(data["codebook"]), "tags", "sha256", hashlib.sha256(raw).hexdigest())
