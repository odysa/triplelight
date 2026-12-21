"""Preserve every refusal and disagreement before deriving any residual cardinality."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import calibration, report, separator, separator_trial
from .capture import canonical
from audit_pack import LIMITS, parse, require, same
from prepare import digest


def read(folder):
    registration = separator_trial.registration()
    receipt = parse((folder / "capture.json").read_bytes())
    raw = (folder / "residual.out").read_bytes()
    require(same(receipt, dict(plan=separator_trial.PIN, stream_sha256=digest(raw))), "capture mismatch")
    return receipt, registration, separator_trial.validate(raw, registration)


def controls(keys, rows, reference):
    """Use independently verified typed answers, including the rejected nested control."""
    out = {}
    for method in separator.ARMS:
        stats = Counter()
        disputes = {}
        for k in keys:
            entry = rows[k][method]
            expected = reference[k][1][0]
            if entry["size"] is None:
                stats[entry["status"]] += 1
            elif entry["size"] == expected:
                stats["verified"] += 1
            else:
                disputes[k] = [entry["size"], expected]
        out[method] = dict(statuses=stats, disagreements=disputes)
    return out


def diagnose(keys, rows):
    """Censored work, common completions and individual arm successes stay distinct."""
    joint = Counter()
    activity = {label: {m: Counter() for m in separator.ARMS} for label in ("assigned", "jointly_exact")}
    work = {name: Counter() for name in ("plans", "searches", "visits", "calls")}
    sizes, mismatches = {}, {}
    for k in keys:
        pair = rows[k]
        a, b = [pair[m] for m in separator.ARMS]
        joint[a["status"] + "/" + b["status"]] += 1
        for method, entry in pair.items():
            activity["assigned"][method].update(entry["activity"])
        if a["size"] is None or b["size"] is None:
            n = a["size"] if b["size"] is None else b["size"]
            if n is not None:
                sizes[k] = n
            continue
        if a["size"] != b["size"]:
            mismatches[k] = [a["size"], b["size"]]
            continue
        sizes[k] = a["size"]
        for method, entry in pair.items():
            activity["jointly_exact"][method].update(entry["activity"])
        for field in work:
            one = a["activity"][field]
            two = b["activity"][field]
            work[field]["less" if two < one else "more" if two > one else "equal"] += 1
    return sizes, dict(assigned=len(keys), outcomes=joint, disagreements=mismatches, exact=len(sizes),
                       zero=sum(n == 0 for n in sizes.values()), above=sum(n > LIMITS["max_rows"] for n in sizes.values()),
                       max_bits=max((n.bit_length() for n in sizes.values()), default=0),
                       activity=activity, split_relative_to_single=work)


def compare(folder, direct):
    prior = calibration.counts(direct, include_diagnostic=True)
    ordinary, anchored, lower, _ = report.anchors()
    receipt, registration, rows = read(folder)
    test = controls(registration["controls"], rows, ordinary)
    strata = registration["observed_work"]
    low = controls(strata["lower"], rows, ordinary)
    high = {k: dict(historical=strata["records"][k], current=rows[k], expected=ordinary[k][1][0])
            for k in strata["higher"]}
    all_keys = registration["assignment"]
    focus = registration["focus"]
    sizes, combined = diagnose(all_keys, rows)
    require(not (set(focus) & (prior.keys() | anchored.keys() | lower)), "changed unanchored cohort")
    disagreements = {}
    verified = Counter()
    for k, n in sizes.items():
        for name, expected in (("direct", prior.get(k)),
                               ("earlier", anchored[k][1] if k in anchored else None)):
            if expected is None:
                continue
            if n != expected:
                disagreements.setdefault(k, {})[name] = [n, expected]
            else:
                verified[name] += 1
        if k in lower:
            if n <= LIMITS["max_rows"]:
                disagreements.setdefault(k, {})["lower"] = [n, LIMITS["max_rows"] + 1]
            else:
                verified["threshold"] += 1
    focused = {f: diagnose([k for k in focus if k.startswith(f + "/")], rows)[1] for f in ("multiple_bgps", "opts")}
    new = {k: n for k, n in sizes.items() if k not in prior}
    result = dict(format="wd-separator-comparison-v1", receipt=receipt, controls=test,
                  strict_all_thirteen=strict(test), lower_observed_work=low, higher_observed_work=high,
                  direct_sha256=digest(canonical(prior)), sizes_sha256=digest(canonical(sizes)),
                  cross_verified=verified, disagreements=disagreements, all_cases=combined,
                  repeat=diagnose(registration["comparison"], rows)[1],
                  focus=diagnose(focus, rows)[1], families=focused, new_after_direct=len(new),
                  residual_open=[k for k in all_keys if k not in sizes],
                  open_in_both=[k for k in all_keys if k not in sizes and k not in prior])
    return result, sizes


def strict(controls):
    """The all-supported criterion remains visible even when one fresh arm times out."""
    return all(not item["disagreements"] and item["statuses"] == {"verified": 13, "algebra": 1}
               for item in controls.values())


def blocked(report):
    if report["disagreements"] or report["all_cases"]["disagreements"]:
        return True
    if any(item["disagreements"] for item in report["controls"].values()):
        return True
    return any(item["disagreements"] or item["statuses"] != {"verified": 11}
               for item in report["lower_observed_work"].values())


def counts(folder, direct):
    data, sizes = compare(folder, direct)
    require(not blocked(data), "control or cross-method comparison failed")
    return sizes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("direct", type=Path)
    args = parser.parse_args()
    data, _ = compare(args.folder, args.direct)
    print(json.dumps(data, indent=2, sort_keys=True))
    raise SystemExit(int(blocked(data)))
