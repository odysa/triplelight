"""Strict cross-capacity replay. No timing or pooled diagnostic estimates."""

import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import protocol as p


def contrasts(group):
    oo, of, fo, ff = (group[a] for a in ("OO", "OF", "FO", "FF"))
    return dict(prior_if_off=fo-oo, prior_if_fence=ff-of,
                current_after_off=of-oo, current_after_fence=ff-fo,
                interaction=ff-of-fo+oo, diagonal=ff-oo)


def compare(plans):
    p.check(set(plans) == {128, 256, 384}, "capacity roster")
    common = None
    previous = 0
    records, inputs = [], []
    for cap in sorted(plans, key=lambda k: plans[k][2]):
        reg, report, start, stop = plans[cap]
        limits = dict(reg["limits"])
        p.check(report["valid"] is True and limits.pop("cache_mb") == report["cache_mb"] == cap
                and reg["study"] == report["study"] == p.study(cap), "capacity enrollment")
        common_now = [reg[k] for k in ("kit", "tree", "prior_report", "base", "snapshot", "host",
                                       "build", "env", "queries", "predicted")] + [limits]
        if common is None:
            common = p.wire(common_now)
        p.check(common == p.wire(common_now), "machine, build, input or query drift")
        p.check(previous <= start < stop, "overlapping sessions")
        previous = stop
        inputs.append(dict(cache_mb=cap, pin=report["plan"], close=report["close"]))
        cells = {}
        for item in report["diagnostics"]:
            key = (item["phase"], item["panel"], item["role"], item["metric"])
            p.check(key not in cells and item["cache_mb"] == cap, "duplicate diagnostic")
            cells[key] = {arm: item[arm] for arm in p.ARMS}
        p.check(len(cells) == 120, "counter support")
        for phase, panel, role, metric in list(cells):
            if role == "prior":
                prior = cells[phase, panel, "prior", metric]
                target = cells[phase, panel, "target", metric]
                cells[phase, panel, "prior_target", metric] = {a: prior[a]+target[a] for a in p.ARMS}
        for (phase, panel, role, metric), arms in sorted(cells.items()):
            other = cells["after" if phase == "before" else "before", panel, role, metric]
            records.append(dict(cache_mb=cap, phase=phase, panel=panel, role=role, metric=metric,
                                **arms, **contrasts(arms), differs_from_other_sweep=int(arms != other)))
    p.check(len(records) == 450, "cross-capacity support")
    return inputs, records


def load(spec):
    path, pin, close = spec
    root = Path(path)
    reg = p.read(root/"plan.json", pin)
    report, _, _ = audit.analyze(root, pin, close)
    final = p.read(root/"close.json", close)
    begin = p.read(root/"begin.json", final["begin"])
    return reg, report, begin["tick"], final["tick"]


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    for cap in (256, 128, 384):
        ap.add_argument("--mib"+str(cap), required=True, nargs=3, metavar=("ROOT", "PIN", "CLOSE"))
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    inputs, records = compare({cap: load(getattr(args, "mib"+str(cap))) for cap in (256, 128, 384)})
    args.out.mkdir(mode=0o700)
    table = args.out/"counters.tsv"
    audit.export(table, records)
    print("summary SHA-256", p.save(args.out/"summary.json", dict(inputs=inputs, rows=len(records),
          counters_sha256=p.file_hash(table))))
