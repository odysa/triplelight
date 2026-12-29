"""Price sensitivity on pinned exact optima for ten WDBench batches."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from brackets import interval

PINS = {
    "wdbench.jsonl": "9f8e6f8106298eff3478afd84b2fcbcff940c3729db6f69f8f48eae8c13e6be1",
    "mixed/wdbench.jsonl": "0921af07e9029f76b180fedc864b95546d0957b652b5b4e2140260640165fdbf",
}
PRICES = (1, 4, 16)
SHAPE = ("id", "model", "trace_sha256", "demand_sha256", "prefix_opt",
         "pairs", "positive", "sources", "targets", "rows")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def observations(root, name):
    raw = (root / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PINS[name], name)
    for line in raw.splitlines():
        record = json.loads(line)
        bound = record["bound"]
        require(bound["exact"] is True and bound["lower"] == bound["upper"]
                and bound["stopped"] == "exact", "unresolved cut")
        yield record


def report(root):
    bare = list(observations(root, "wdbench.jsonl"))
    priced = list(observations(root, "mixed/wdbench.jsonl"))
    idx = {(row["id"], row["model"], row["alpha"]): row for row in priced}
    cases = {row["id"] for row in bare}
    require(len(cases) == 10 and len(bare) == 20 and len(priced) == len(idx) == 60,
            "roster sizes")
    require({(r["id"], r["model"]) for r in bare} ==
            {(q, m) for q in cases for m in ("paired", "meeting")}, "roster")
    for row in sorted(bare, key=lambda r: (r["model"], r["id"])):
        u = row["bound"]["lower"]
        r = max(row["sources"], row["targets"])
        samples = {0: row["prefix_opt"]}
        for a in PRICES:
            t = idx.pop((row["id"], row["model"], a))
            require(t["beta"] == 1 and all(row[k] == t[k] for k in SHAPE), "cohort")
            samples[a] = t["bound"]["lower"]
            require(all(t[mode]["paid"] == t[mode]["events"] + a * t[mode]["items"]
                        and t[mode]["paid"] >= samples[a] for mode in ("memo", "union")),
                    "observed costs")
        lower, upper, pure = interval(r, u, samples)
        yield [row["model"], row["id"], r, u, *samples.values(),
               lower, upper, pure, *[f"{float(v):.6f}" for v in (lower, upper, pure)]]
    require(not idx, "unmatched scalar cuts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path, nargs="?", default=HERE.parent / "crj-posting-oracle")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow("model id r U E J1 J4 J16 lower mix_hi pure_hi lo_dec mix_dec pure_dec".split())
    writer.writerows(report(args.records))


if __name__ == "__main__":
    main()
