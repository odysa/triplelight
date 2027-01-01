"""Joint completions by the observed scope of the batched path."""

from statistics import median
from crosscheck import rows
from verify_order import ROOT, require

data = rows(ROOT / "singles/singles.tsv")
arms = {
    m: {r["key"]: r for r in data if r["mode"] == m} for m in ("off", "bound", "all")
}


def kind(k):
    if arms["bound"][k]["path"] == "star":
        require(arms["all"][k]["path"] == "star", k)
        return "bound"
    return "open" if arms["all"][k]["path"] == "star" else "other"


for name in ["bound", "open", "other"]:
    keys = [k for k in arms["off"] if kind(k) == name]
    for m, arm in arms.items():
        subset = [arm[k] for k in keys]
        joint = [
            arm[k] for k in keys if all(a[k]["state"] == "ok" for a in arms.values())
        ]
        print(
            name,
            m,
            len(subset),
            sum(r["state"] == "ok" for r in subset),
            round(sum(int(r["ns"]) for r in subset) / 1e9, 3),
            len(joint),
            round(sum(int(r["ns"]) for r in joint) / 1e9, 3),
            round(median(int(r["first_ns"]) for r in joint if int(r["rows"])) / 1e6, 3),
        )
