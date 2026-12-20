"""Failure-path checks for the synthetic fixtures. Called by design/validate.py."""

import sqlite3


def check(db):
    # Assert the expected reason too: an unrelated FK violation isn't a pass.
    cases = [
        ("overlap", "INSERT INTO l4_segment VALUES (1,1016,1024,2,4001,'extra',NULL)",
         "inconsistent L4 interval"),
        ("wrong source actor", "INSERT INTO l4_stream VALUES "
         "(9,1,2,'other','inputs',NULL,4000,NULL,NULL)", "FOREIGN KEY"),
        ("wrong native run", "INSERT INTO l4_segment VALUES (1,1048,1056,2,4,'extra',NULL)",
         "inconsistent L4 interval"),
        ("out of bounds", "INSERT INTO l4_segment VALUES (1,4901,4909,2,4001,'extra',NULL)",
         "inconsistent L4 interval"),
        ("bad cadence", "INSERT INTO l4_segment VALUES (1,1048,1064,2,4001,'extra',NULL)",
         "inconsistent L4 interval"),
        ("unexplained modification", "INSERT INTO l5_annotation "
         "(review_id,revision,verdict,rationale) VALUES (1,4,'modify','Needs editing')", "CHECK"),
        ("overwrite", "UPDATE l5_annotation SET rationale='overwrite' WHERE review_id=1",
         "append-only"),
        ("replace", "INSERT OR REPLACE INTO l5_reviewer VALUES (1,'other','human',NULL)",
         "append-only"),
        ("revision gap", "INSERT INTO l5_annotation (review_id,revision,verdict,rationale) "
         "VALUES (1,5,'confirm','Skipping a revision')", "next revision"),
        ("extend reviewed cohort", "INSERT INTO l3_finding_round VALUES "
         "(3,2,'unknown','missing','new match')", "Reviewed cohort"),
        ("model label", "INSERT INTO l5_training_example VALUES (9,3,1,4003,4004,4005)",
         "human review"),
        ("superseded label", "INSERT INTO l5_training_example VALUES (9,1,1,4003,4004,4005)",
         "human review"),
        ("same match in two splits", "INSERT INTO l5_release_match VALUES (2,1,'test')",
         "UNIQUE"),
        ("eight-match finding crosses splits", "INSERT INTO l5_release_example VALUES (2,1)",
         "spanning splits"),
        ("partially assigned finding", "INSERT INTO l5_release_example VALUES (3,1)",
         "unassigned match"),
        ("same team across splits", "INSERT INTO l5_release_match VALUES (3,2,'test')",
         "another split"),
        ("publication change", "INSERT INTO l5_release_example VALUES (1,2)", "Published"),
        ("empty evaluation", "INSERT INTO l5_evaluation "
         "(release_id,split,model_artifact_id,run_spec_artifact_id,predictions_artifact_id) "
         "VALUES (1,'validation',4009,4011,4012)", "empty split"),
        ("silent score exclusions", "INSERT INTO l5_score VALUES (1,'partial',1.0,1,0)",
         "every example"),
    ]
    db.execute("SAVEPOINT l45_guard_check")
    try:
        for name, sql, expected in cases:
            try:
                db.execute(sql)
            except sqlite3.IntegrityError as exc:
                if expected not in str(exc):
                    raise AssertionError(f"{name}: wrong failure: {exc}") from exc
            else:
                raise AssertionError(f"Unexpectedly allowed: {name}")
        # Shared team is legal in a single split. A later reviewer decision
        # changes the current view, not the exact label pinned by the release.
        db.execute("INSERT INTO l5_release_match VALUES (3,2,'train')")
        db.execute("INSERT INTO l5_annotation (review_id,revision,verdict,rationale) "
                   "VALUES (1,4,'reject','Review after publication')")
        revisions = db.execute(
            "SELECT a.revision,x.revision FROM l5_current_review a "
            "JOIN l5_training_example x USING (review_id) "
            "JOIN l5_release_example e USING (example_id) "
            "WHERE a.review_id=1 AND e.release_id=1"
        ).fetchall()
        if revisions != [(4, 3)]:
            raise AssertionError(f"Review drifted: {revisions!r}")
    finally:
        db.execute("ROLLBACK TO l45_guard_check")
        db.execute("RELEASE l45_guard_check")
    print(f"Passed {len(cases)} L4/L5 rejection checks, same-split team and revision pinning.")
