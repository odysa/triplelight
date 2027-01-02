import csv
from pathlib import Path
from statistics import median, mean


def read(name):
    with Path(name).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


if not __debug__:
    raise RuntimeError("assertions required")
root = Path("../..")
panel = Path("..")
source = [r["key"] for r in read(panel / "route/run0.tsv")[::3]]
keys = [
    k
    for k in source
    if int(k.split("/")[1]) in (126, 137, 138, 144, 151, 167, 168, 212, 357, 435, 638)
]
assert len(keys) == len(set(keys)) == 11
counts = {
    r["key"]: int(r["rows"]) for r in read(root / "embedded-forest-01/answer.tsv")
}
answers = {}


def answer(r):
    k = r["key"]
    v = (r["sha256"], r["bag"])
    assert counts[k] == int(r["rows"]) and answers.setdefault(k, v) == v


for t in range(3):
    for r in read(panel / f"route/run{t}.tsv"):
        if r["state"] == "ok" and r["arm"] == "route":
            answer(r)
for r in read(panel / "lexical/audit.tsv"):
    answer(r)
existing = set(answers)
arms = ["generic", "linear"]
data = {}
for t in range(6):
    rows = read(f"run{t}.tsv")
    assert len(rows) == 22
    for j, r in enumerate(rows):
        i, p = divmod(j, 2)
        a = arms[(i + p + int(t in (1, 4, 5))) % 2]
        k = keys[i]
        assert (int(r["index"]), int(r["pos"]), r["arm"], r["key"]) == (i, p, a, k)
        assert r["path"] == "star" and r["state"] in ("ok", "timeout")
        assert int(r["peak"]) <= 16 << 20 and int(r["spill"]) == 0
        assert 0 <= int(r["rows"]) <= counts[k]
        if r["state"] == "ok":
            answer(r)
        data[k, t, a] = r
    for a in arms:
        log = Path(f"run{t}-{a}.err").read_text().splitlines()
        assert [s.split()[1] for s in log if s.startswith("request ")] == keys
        assert log[0].split()[2] == "edges=1253567798"
        for s in log:
            if s.startswith("delivery "):
                _, k, ns = s.split()
                data[k, t, a]["consumer"] = int(ns)
assert set(answers) == existing
print("new", sorted(set(answers) - existing))
for k in keys:
    assert sum(data[k, t, "generic"]["pos"] == "0" for t in range(6)) == 3
for a in arms:
    obs = [data[k, t, a] for k in keys for t in range(6)]
    ok = sum(r["state"] == "ok" for r in obs)
    ns = sum(int(r["ns"]) for r in obs)
    print(
        a,
        ok,
        len(obs),
        round(ok * 1e9 / ns, 5),
        round(mean(int(r["peak"]) for r in obs), 2),
    )
for k in keys:
    for a in arms:
        obs = [data[k, t, a] for t in range(6)]
        print(
            k,
            a,
            sum(r["state"] == "ok" for r in obs),
            median(int(r["rows"]) for r in obs),
            round(median(int(r["ns"]) for r in obs) / 1e6, 3),
            round(median(r["consumer"] for r in obs) / 1e6, 3),
        )
