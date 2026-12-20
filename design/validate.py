"""Verify that the six-layer design installs together in fresh SQLite.

This is independent of the installed bobby v0 schema and does not migrate it.
"""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ORDER = ("layers_0_1.sql", "layers_2_3.sql", "layers_4_5.sql")
DUST2 = "dust2_ct_pistol.sql"
LAYER_FIXTURES = ("fixture_layers_0_1.sql", "fixture_layers_2_3.sql", "fixture_layers_4_5.sql")


def main():
    with sqlite3.connect(":memory:") as db:
        db.execute("PRAGMA foreign_keys = ON")
        for filename in (*ORDER, DUST2):
            db.executescript((ROOT / filename).read_text(encoding="utf-8"))
        if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise RuntimeError("SQLite foreign keys were disabled")
        tables = {
            name for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'l%'"
            )
        }
        for layer in range(6):
            if not any(t.startswith(f"l{layer}_") for t in tables):
                raise RuntimeError(f"No data tables for layer {layer}")
        for table in sorted(tables):
            for fk in db.execute("SELECT * FROM pragma_foreign_key_list(?)", (table,)):
                if fk[2] not in tables:
                    raise RuntimeError(f"{table} refers to missing {fk[2]}")
            # DELETE prepares SQLite's FK statements and exposes parent key mismatches
            # even for a fresh, empty child table. Nothing in this DB is persistent.
            db.execute(f'DELETE FROM "{table.replace(chr(34), chr(34) * 2)}"')
        for filename in LAYER_FIXTURES:
            fixture = ROOT / filename
            db.executescript(fixture.read_text(encoding="utf-8"))
            print(f"Passed synthetic cases: {filename}")
        checker = ROOT / "check_layers_4_5.py"
        if checker.is_file():
            from check_layers_4_5 import check
            check(db)
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("SQLite foreign key check failed")
        print(f"Validated all six layers in SQLite ({len(tables)} tables including the Dust II study).")
    with sqlite3.connect(":memory:") as study:
        study.execute("PRAGMA foreign_keys = ON")
        for filename in (*ORDER, DUST2, "fixture_dust2_ct_pistol.sql"):
            study.executescript((ROOT / filename).read_text(encoding="utf-8"))
        if study.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Dust II fixture foreign key check failed")
        print("Passed synthetic case: 5 recordings in the Dust II Team A CT pistol study.")


if __name__ == "__main__":
    main()
