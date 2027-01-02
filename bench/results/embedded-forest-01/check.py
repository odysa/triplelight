"""Audit full result cardinalities against recorded embedded runs."""

import csv
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median


def table(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


if not __debug__:
    raise RuntimeError("checks require assertions")
answers = table("answer.tsv")
by_key = {r["key"]: r for r in answers}
assert len(by_key) == len(answers) == 240
print("answer digest", sha256(Path("answer.tsv").read_bytes()).hexdigest())
print("components", sorted(Counter(r["components"] for r in answers).items()))
paths = [
    "../embedded-band-full-01/full.tsv",
    "../embedded-band-leaf-01/panel.tsv",
    "../embedded-optional-leaf-01/panel.tsv",
    "../embedded-optional-leaf-01/integrated/integrated.tsv",
]
for path in paths:
    totals = Counter()
    seen = set()
    misses = []
    for r in table(path):
        k = r["key"]
        if k not in by_key:
            assert path == paths[0]
            continue
        mode = r["mode"]
        assert (k, mode) not in seen
        seen.add((k, mode))
        totals[mode, r["state"]] += 1
        a = by_key[k]
        n, m = int(a["rows"]), int(r["rows"])
        if r["state"] == "ok":
            assert m == n, (k, mode, m, n)
        else:
            assert r["state"] == "timeout" and 0 <= m <= n, (k, mode, m, n)
            if mode == "grow":
                assert n > 0
                misses.append((m / n, k, m, n, 8 * n * int(a["width"])))
    assert len(seen) == 480 and len({mode for _, mode in seen}) == 2
    print(path, sorted(totals.items()))
assert len(misses) == 68
print("median delivered percent", round(100 * median(r[0] for r in misses), 4))
print("largest rows", max(r[3] for r in misses))
for limit in (0.01, 0.1, 0.5, 0.7):
    print("fraction at least", limit, sum(x >= limit for x, *_ in misses))
for limit in (16 << 20, 1 << 30, 1 << 40):
    print("flat ID bytes above", limit, sum(r[-1] > limit for r in misses))
print("key delivered expected flat_ID_bytes percent")
for frac, k, m, n, size in sorted(misses, reverse=True):
    print(k, m, n, size, round(frac * 100, 7))

grouped = table("groups.tsv")
eligible = {k for _, k, *_ in misses if int(by_key[k]["centers"])}
assert len(grouped) == len(eligible) == 57 and {r["key"] for r in grouped} == eligible
log = Path("groups.err").read_text().splitlines()
assert "edges=1253567798" in log[0]
print("derived grouped IDs", sorted(Counter(r["state"] for r in grouped).items()))
print("request seconds", round(sum(int(r["ns"]) for r in grouped) / 1e9, 4))
print(
    "max peak and spill bytes",
    max(int(r["peak"]) for r in grouped),
    max(int(r["spill"]) for r in grouped),
)
print("key expected_groups emitted_groups expected_rows state elapsed_ms")
for r in grouped:
    k = r["key"]
    n = int(by_key[k]["rows"])
    centers = int(by_key[k]["centers"])
    [line] = [line for line in log if line.startswith("decode " + k + " ")]
    emitted = int(line.split()[2])
    assert r["mode"] == "ids" and 0 <= emitted <= centers
    if r["state"] == "ok":
        count, total, digest = r["answer"].split(":")
        assert (
            int(count) == centers == emitted
            and int(total) == n
            and len(bytes.fromhex(digest)) == 32
        )
    else:
        assert r["state"] == "error" and r["answer"] == "-"
        assert f"{k} query timed out partial={emitted}" in log
    print(k, centers, emitted, n, r["state"], round(int(r["ns"]) / 1e6, 4))
