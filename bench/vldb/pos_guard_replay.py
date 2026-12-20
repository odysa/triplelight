#!/usr/bin/env python3
"""Export audited menus and independently price each Rust guard assignment."""

import argparse
import csv
from pathlib import Path
import struct
import sys

if __package__:
    from .pos_guard import VARIANTS, extend, load_endpoints, local_guard, total
    from .pos_pareto import KINDS, RATES, load, records
    from .verify_frames import check
else:
    from pos_guard import VARIANTS, extend, load_endpoints, local_guard, total
    from pos_pareto import KINDS, RATES, load, records
    from verify_frames import check


TAGS = (*KINDS, "first", "last")
POLICIES = ("base", "Local", "Price", "Best", "Raw")
CAPS = (512, 1024, 2048)


def panels(root):
    samples = load(root / "pos-options.csv.gz")
    extras = load_endpoints(root / "endpoint-actions.csv.gz", samples)
    check(len(samples) == 6 and all(len(frames) == 1024 for frames in samples.values()),
          "unexpected physical sample")
    for key, frames in sorted(samples.items()):
        for variant in VARIANTS:
            name = "-".join((*key, variant))
            yield name, extend(frames, key, extras, variant)


def export(root, folder):
    folder.mkdir()
    for name, menus in panels(root):
        with (folder / (name + ".bin")).open("xb") as stream:
            for menu in menus:
                actions = {item.kind: item for item in menu}
                check(len(actions) == len(menu), "duplicate candidate")
                for tag in TAGS:
                    item = actions.get(tag)
                    if item is None:
                        stream.write(bytes(5))
                    else:
                        stream.write(struct.pack("<HHB", item.stored, item.source, item.calls))


def reconstruct(menus, encoded):
    check(len(menus) == len(encoded) and all(c in "01234567" for c in encoded), "bad choice vector")
    plan = []
    for menu, slot in zip(menus, encoded):
        candidates = [item for item in menu if item.kind == TAGS[int(slot)]]
        check(len(candidates) == 1, "choice absent from physical menu")
        plan.append(candidates[0])
    return plan


def audit(root, selections):
    reference = {}
    for row in records(root / "endpoint-guard.csv"):
        name = "-".join(row[k] for k in ("suite", "codec", "variant"))
        reference[name, int(row["rate"]), int(row["cap"]), row["method"]] = row
    plans = {}
    for row in records(selections):
        key = row["panel"], int(row["rate"]), int(row["cap"]), row["policy"]
        check(key not in plans, "duplicate Rust plan")
        plans[key] = row["choices"]
    for name, menus in panels(root):
        for rate in RATES:
            for cap in CAPS:
                key = name, rate, cap
                cases = {p: reconstruct(menus, plans.pop((*key, p))) for p in POLICIES}
                values = {p: total(items) for p, items in cases.items()}
                base = values["base"]
                check(base.calls <= cap and values["Raw"].calls <= cap, "Rust cap exceeded")
                check(all(a.kind in KINDS for a in cases["base"]), "borrowed endpoint in base")
                for exposed, previous in (("base", "base"), ("Raw", "raw")):
                    expected = int(reference[*key, previous]["cost"])
                    check(values[exposed].score(rate) == expected, f"wrong single-cap optimum at {key}")
                check(local_guard(cases["base"], menus, rate) == cases["Local"], "wrong per-frame replacement")
                for p in ("Local", "Price", "Best"):
                    check(values[p].fits(base) and values[p].score(rate) <= base.score(rate),
                          f"resource regression {key} {p}")
                candidates = [values[p] for p in ("Price", "Local")]
                def order(v):
                    return v.score(rate), v.calls
                check(order(values["Best"]) == min(map(order, candidates)), "missed feasible fallback")
                for p, v in values.items():
                    yield (*key, p, v.stored, v.read, v.calls, v.score(rate))
    check(not plans, "extra Rust selections")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--export", type=Path)
    mode.add_argument("--audit", type=Path)
    args = parser.parse_args()
    if args.export:
        export(args.root, args.export)
    else:
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(["panel", "rate", "cap", "policy", "stored", "requested", "calls", "score"])
        out.writerows(audit(args.root, args.audit))


if __name__ == "__main__":
    main()
