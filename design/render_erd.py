"""Print Graphviz DOT for the current six-layer physical SQLite model."""
import json
import sqlite3
from validate import ROOT, ORDER

LAYERS = [
    "0  Provenance", "1  Match & identity", "2  Gameplay events",
    "3  Scouting evidence", "4  Telemetry", "5  Review & evaluation",
]
COLORS = ["#edf4fe", "#eef7f2", "#faf4e8", "#f5eef9", "#e7f7f8", "#fceff1"]


def main():
    db = sqlite3.connect(":memory:")
    for name in (*ORDER, "dust2_ct_pistol.sql"):
        path = ROOT / name
        if name in ORDER or path.is_file():
            db.executescript(path.read_text(encoding="utf-8"))
    tables = [name for name, in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name GLOB 'l[0-5]_*' ORDER BY name"
    )]
    print('digraph Bobby {')
    print('graph [rankdir=LR, splines=polyline, bgcolor="#fafbfe", fontname="Helvetica", '
          'label="BOBBY / SIX-LAYER PHYSICAL TABLES", labelloc=t, fontsize=23];')
    print('node [shape=box, style="rounded,filled", fillcolor="#ffffff", fontname="Helvetica", fontsize=10];')
    print('edge [arrowsize=.45, color="#52667a88"];')
    for layer, (name, color) in enumerate(zip(LAYERS, COLORS)):
        print(f'subgraph cluster_{layer} {{ label={json.dumps(name)}; style=filled; color="{color}";')
        for table in tables:
            if table.startswith(f"l{layer}_"):
                print(f'{json.dumps(table)};')
        print('}')
    for table in tables:
        parent_tables = {row[2] for row in db.execute("SELECT * FROM pragma_foreign_key_list(?)", (table,))}
        for parent in sorted(parent_tables):
            print(f'{json.dumps(parent)} -> {json.dumps(table)};')
    print('}')


if __name__ == "__main__":
    main()
