from pathlib import Path
import sys

line = Path(sys.argv[1]).read_text().strip()
q = line.split("\t", 1)[1]
assert q.count("/P40>") == 2
for n in (17, 22, 26, 131, 150, 279, 3373):
    print("derived/" + str(n), q.replace("/P40>", f"/P{n}>"), sep="\t")
