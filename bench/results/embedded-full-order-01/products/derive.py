from pathlib import Path
import sys

keys = {line.split()[0] for line in Path("factors.tsv").read_text().splitlines()}
for line in Path(sys.argv[1]).read_text().splitlines():
    if line.split()[0] in keys:
        assert "?x99" not in line and line.count("SELECT *") == 1
        print(line.replace("SELECT *", "SELECT (COUNT(*) AS ?x99)"))
