from collections import Counter
import csv
from pathlib import Path
import sys
import re
from verify_order import read, require, summary


def rowset(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def reference(results):
    base = results / "embedded-full-order-01/single"
    singles = dict(
        line.split() for line in (base / "reference.txt").read_text().splitlines()[1:]
    )
    require(len(singles) == 280, "single count")
    audited = {}
    for name in ("projected-leaves", "bridge-layout", "guard-pairs"):
        for r in rowset(results / f"embedded-{name}-01/audit.tsv"):
            audited[r["key"]] = (r["rows"], r["sha256"])
    require(len(audited) == 13, "previous")
    r = rowset(results / "embedded-reciprocal-01/ranked/audit.tsv")[0]
    require(
        r["key"] == "multiple_bgps/656" and r["state"] == "ok" and r["rows"] == "130",
        "reciprocal",
    )
    audited[r["key"]] = (r["rows"], r["sha256"])
    for key, name in [("paths/431", "second"), ("paths/446", "endpoint")]:
        audited[key] = ("1", (base / (name + ".sha")).read_text().strip())
    return singles, audited


def main(results, live):
    arms = read(not live)
    singles, audited = reference(results)
    change = set()
    for a, b in zip(*arms.values(), strict=True):
        k = a["key"]
        if a["path"] != b["path"]:
            require(
                a["path"] == "general"
                and b["path"] == "star"
                and (k.startswith("single_bgps/") or k == "multiple_bgps/656"),
                k,
            )
            change.add(k)
        if a["state"] == b["state"] == "ok":
            require(
                (a["rows"], a["bag"], a["sha256"])
                == (b["rows"], b["bag"], b["sha256"]),
                k,
            )
        if a["state"] != b["state"] and not live:
            print(k, "routed" if k in change else "same path", a["state"], b["state"])
    for mode, rows in arms.items():
        verified = Counter()
        for r in rows:
            if r["state"] != "ok":
                continue
            k = r["key"]
            if k in singles:
                require(singles[k] == r["rows"], k)
                verified["HDT count"] += 1
            if k in audited:
                require(audited[k] == (r["rows"], r["sha256"]), k)
                verified["independent stream or constant"] += 1
        print(mode, dict(sorted(verified.items())))
        for label, cohort in [
            ("routed", [r for r in rows if r["key"] in change]),
            ("unchanged", [r for r in rows if r["key"] not in change]),
        ]:
            if cohort:
                print(label, end=" ")
                summary(cohort)
        if not live:
            events = re.findall(
                r"^account (\S+) refused=(\d+) refused_bytes=(\d+) rows=(\d+) bytes=(\d+) flat=(\d+)$",
                Path(f"full-{mode}.err").read_text(),
                re.M,
            )
            require([e[0] for e in events] == [r["key"] for r in rows], mode)
            print(
                "memory without recorded refusal",
                sum(
                    r["state"] == "memory" and e[1] == "0"
                    for r, e in zip(rows, events, strict=True)
                ),
            )


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--live" in sys.argv)
