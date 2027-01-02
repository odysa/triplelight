"""Direct paired control with neither optional nor up-front dictionary."""

from pathlib import Path
from collections import Counter
import sys
import importlib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
base = importlib.import_module("check")
prior = base.prior
require = prior.require


def main():
    counts = dict(
        x.split() for x in (base.BASE / "lexical/counts.txt").read_text().splitlines()
    )
    known = {}
    for r in base.table(base.BASE / "demand.tsv"):
        prior.check(r, known, counts, 12)
    for path in [base.BASE / "panel.tsv", base.ROOT / "panel.tsv"]:
        previous = base.table(path)
        for r in previous:
            prior.check(r, known, counts, 2)
    keys = [r["key"] for r in previous[::2]]
    data = base.table("integrated.tsv")
    require(len(data) == 480, "roster")
    modes = ["off", "grow"]
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        require(
            (r["index"], r["pos"], r["key"], r["mode"])
            == (str(j), str(pos), keys[j], modes[(j + pos) % 2]),
            r,
        )
        prior.check(r, known, counts, 2)
    parts = []
    for m in modes:
        _, rss = prior.log("integrated-" + m, keys)
        part = [r for r in data if r["mode"] == m]
        parts.append(part)
        print(
            m,
            *prior.summary(part),
            rss,
            round(sum(int(r["peak"]) for r in part) / len(part), 2),
        )
    pairs = list(zip(*parts, strict=True))
    print(sorted(Counter((a["state"], b["state"]) for a, b in pairs).items()))
    print(
        "peak delta over control",
        sorted(
            Counter(
                "higher"
                if int(b["peak"]) > int(a["peak"])
                else "same"
                if a["peak"] == b["peak"]
                else "lower"
                for a, b in pairs
            ).items()
        ),
    )
    for a, b in pairs:
        if a["state"] != b["state"] or a["key"] in counts:
            print(
                a["key"],
                a["state"],
                b["state"],
                a["rows"],
                b["rows"],
                a["peak"],
                b["peak"],
                round(int(a["ns"]) / 1e6, 3),
                round(int(b["ns"]) / 1e6, 3),
            )


if __name__ == "__main__":
    main()
