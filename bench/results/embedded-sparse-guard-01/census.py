import ast
import re
from replay import audit as v

from pathlib import Path

base = v.reference(v.PREV, [435, 151])
base["multiple_bgps/357"] = v.reference(v.ROOT, v.EXTRA)["multiple_bgps/357"]
data = v.reader(Path("census.tsv"))
v.require(len(data) == 6, "roster")
rows = {}
for i, r in enumerate(data):
    j, pos = divmod(i, 2)
    m = ["both-4096", "fused-4096"][(pos + j) % 2]
    v.require(
        (r["mode"], r["key"], r["trial"], r["pos"])
        == (m, list(base)[j], "0", str(pos)),
        r,
    )
    v.verify_row(r, base[r["key"]])
for mode in ["both", "fused"]:
    log, rss = v.trace("census-" + mode + "-4096", Path.cwd())
    fixed = re.findall(r"^fixed calls,physical,eager,untouched (.*)$", log, re.M)
    census = re.findall(r"^census distinct=(\d+) Census \{ (.*) \}$", log, re.M)
    v.require(len(fixed) == len(census) == 3, mode)
    for key, a, (n, c) in zip(base, fixed, census):
        calls, physical, eager, untouched = ast.literal_eval(a)
        d = {k: int(val) for k, val in (x.split(": ") for x in c.split(", "))}
        v.require(
            0 < int(n) <= calls == d["misses"]
            and 0 < physical <= calls
            and untouched == 0,
            key,
        )
        v.require(eager == (physical if mode == "fused" else 0), key)
        v.require(
            sum(d[k] for k in ("negative", "single", "multiple", "misses"))
            == d["bridges"],
            key,
        )
        counts = (
            n,
            physical,
            *[
                d[k]
                for k in (
                    "outer",
                    "bridges",
                    "misses",
                    "negative",
                    "single",
                    "multiple",
                )
            ],
        )
        v.require(rows.setdefault(key, counts) == counts, key)
        print(
            mode,
            key,
            counts,
            round(100 * (d["hit_ns"] + d["miss_ns"]) / d["total_ns"], 3),
        )
