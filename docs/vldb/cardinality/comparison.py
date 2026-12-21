"""Join independent HDT sizes to frozen WD2 statuses after both acquisitions finish."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, java, report
from .capture import MAIN, OUT, canonical, load
from audit_pack import LIMITS, parse, require, same, uint
from prepare import digest


def collect(folder, plan):
    receipt = parse((folder / "capture.json").read_bytes())
    observed = {name: (folder / f"{name}.out").read_bytes() for name in ("scan", "join")}
    expected = dict(plan=acquire.PIN, stages={k: digest(raw) for k, raw in observed.items()})
    require(same(receipt, expected), "capture receipt mismatch")
    return receipt, {k: acquire.validate(raw, plan, k) for k, raw in observed.items()}


def combine(records):
    """Check duplicate estimates before choosing a source for any answer."""
    sizes, conflicts = {}, {}
    overlap = Counter()
    for label, batch in records.items():
        for key, row in batch.items():
            if row["rows"] is None:
                continue
            size = row["rows"]
            if key not in sizes:
                sizes[key] = ("hdt_" + label, size)
            elif sizes[key][1] == size:
                overlap[label] += 1
            else:
                conflicts[key] = [sizes[key][1], size]
    return sizes, overlap, conflicts


def group(keys, sizes, base):
    """Keep missing sizes separate from zeros and compare every available baseline count."""
    stats = Counter(assigned=len(keys))
    totals = Counter()
    missing, disputes = [], {}
    for key in keys:
        status, n = base[key][:2]
        if key not in sizes:
            missing.append(key)
            continue
        method, amount = sizes[key]
        stats[method] += 1
        totals[method] += amount
        if n is None:
            stats["missing_worker_count"] += 1
            if amount > LIMITS["max_rows"]:
                stats["above_row_cap"] += 1
            elif not amount:
                stats["zero"] += 1
            else:
                stats["positive_in_row_cap"] += 1
        elif n != amount:
            disputes[key] = dict(status=status, archived=n, reference=amount)
        else:
            stats["typed_count" if status == "ok" else "incomplete_count"] += 1
    return dict(cases=stats, reference_rows=totals, no_reference=missing, disagreements=disputes)


def compare(folder):
    registration = acquire.registration()
    receipt, records = collect(folder, registration)
    packet = load(OUT / "observations.json.gz")
    require(digest(canonical(packet)) == registration["observation_sha256"], "unexpected raw roster")
    base = dict(zip(acquire.plan.ORDER, packet["profiles"][packet["jobs"][MAIN]["profile"]], strict=True))
    answers, duplicates, conflicts = combine(records)
    extra = {key: value for key, value in answers.items() if uint(value[1])}
    # Keep exact wider products even when the old worker schema only accepts u64.
    wide = {key: value for key, value in answers.items() if not uint(value[1])}
    focus = {}
    for family in acquire.plan.FAMILIES:
        keys = [k for k in registration["focus"] if k.startswith(family + "/")]
        focus[family] = group(keys, answers, base)
    controls = group(registration["controls"], answers, base)
    status = {mode: Counter(v["status"] for v in rows.values()) for mode, rows in records.items()}
    return dict(format="wd-independent-sizes-v1", receipt=receipt, statuses=status, focus=focus,
                cross_method=duplicates, method_conflicts=conflicts, wide_sizes=wide, controls=controls,
                all_direct=group(acquire.plan.DIRECT, answers, base), ledger=report.score(packet, extra))


def errors(data):
    return (bool(data["method_conflicts"] or data["all_direct"]["disagreements"])
            or report.errors(data["ledger"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=java.EVIDENCE)
    args = parser.parse_args()
    result = compare(args.folder)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(int(errors(result)))
