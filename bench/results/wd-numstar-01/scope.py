"""Audit pinned original queries without exporting any query text."""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"vldb"/"wdbench"))
import prepare

cases = prepare.cases(Path(sys.argv[1]), "full")
if len(cases) != 2658 or any(not c.query.startswith(b"SELECT * WHERE { ") for c in cases):
    raise ValueError("unexpected workload")
if any(re.search(rb"\b(COUNT|AVG|SUM|MIN|MAX)\s*\(", c.query, re.I) for c in cases):
    raise ValueError("inspect possible scalar aggregates")
print("Pinned original cases", len(cases), "terminal numeric stars", 0)
