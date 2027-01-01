from pathlib import Path
import re
import sys

lines = [
    line
    for line in Path(sys.argv[1]).read_text().splitlines()
    if line.startswith("multiple_bgps/656\t")
]
(line,) = lines
key, q = line.split("\t")
m = re.fullmatch(
    r"SELECT \* WHERE \{\s*\?x1 <([^>]+)> \?x2 \.\s*\?x2 <\1> \?x1 \.\s*\}", q
)
if not m:
    raise ValueError(key)
Path("predicate").write_text(m[1] + "\n")
Path("q.in").write_text(line + "\n")
with open("cases.in", "w") as f:
    print(line, file=f)
    print("reverse", q.replace("*", "?x2 ?x1"), sep="\t", file=f)
    print("partial", q.replace("*", "?x1"), sep="\t", file=f)
    print("limit", q + " LIMIT 1", sep="\t", file=f)
    print("filter", q.replace("}", "FILTER (?x1 != ?x2) }"), sep="\t", file=f)
