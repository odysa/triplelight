"""Compare the first WDBench CRJ releases within one interface and matched typed bags."""

from argparse import ArgumentParser
from collections import Counter
import gzip
from itertools import combinations
import json
from math import isclose
from pathlib import Path
from statistics import geometric_mean, median

from . import full_logs, rescore_full as scoring
from .rescore import parse, require, RESULTS


ARCHIVE = RESULTS / "crj-corpus"
OBSERVER = "full-crjobserve-ids-observe"
SOURCES = {"crjmain": "8627e703a1f897a7360f9139994cb28000a8c15a",
           "crj1": "83c9f768a2339058bbb1a0d44c41803fffdf7194",
           "crjobserve": "25b1457a6c0e9e54d1c515c24a7c83a0874c8b4f"}
BOOT = "8d225b02b129ec86300da75f3c97e9c1056c40585243aacede72aa78ca65034d"
ORDER = ("base", "meeting", "paired", "forward", "reverse", "heuristic", "independent")


def observer():
    """One independent diagnostic defines eligibility for all timed policies."""
    row = parse(gzip.decompress((ARCHIVE / (OBSERVER + ".json.gz")).read_bytes()))
    full_logs.crj.validate(row, OBSERVER)
    logs = row["observations"]
    reasons = {k: [b["reason"] for b in v] for k, v in logs.items()}
    eligible = {k for k, v in logs.items() if any(b["eligible"] for b in v)}
    require(eligible == {k for k, v in reasons.items() if "eligible" in v}, "eligibility labels")
    counts = Counter(reason for vector in reasons.values() for reason in vector)
    return reasons, eligible, dict(queries=len(logs), path_checks=sum(counts.values()),
                                   queries_with_checks=sum(map(bool, reasons.values())),
                                   reasons=counts, eligible=sorted(eligible),
                                   archive_sha256=row["archive_sha256"])


def statuses(attempts, score):
    result = {}
    for a in attempts:
        if type(a.outcome) is str:
            result[a.case] = a.outcome
        elif a.case in score["mismatches"]:
            result[a.case] = "mismatch"
        elif a.case in score["no_reference"]:
            result[a.case] = "no_reference"
        else:
            result[a.case] = "matched"
    require(len(result) == len(attempts) and
            sum(v == "matched" for v in result.values()) == score["matched"]["queries"],
            "duplicate or mislabeled query")
    return result


def coverage(keys, cases, labels):
    valid = [cases[k] for k in keys if labels[k] == "matched"]
    return dict(assigned=len(keys), matched=len(valid), rows=sum(a.rows for a in valid),
                matched_ns=sum(a.clock_ns for a in valid),
                assigned_wall_ns=sum(cases[k].wall_ns for k in keys),
                status=Counter(labels[k] for k in keys))


def ratio(keys, a, b):
    """One execution per query. Compute both query-weighted and duration-weighted ratios."""
    first = [a[k].clock_ns for k in keys]
    second = [b[k].clock_ns for k in keys]
    require(all(a[k].outcome == b[k].outcome for k in keys) and
            all(type(n) is int and n > 0 for n in first+second), "bad matched pair")
    values = [x/y for x, y in zip(first, second, strict=True)]
    return dict(queries=len(keys), rows=sum(a[k].rows for k in keys),
                first_ns=sum(first), second_ns=sum(second),
                geometric=geometric_mean(values) if keys else None,
                median=median(values) if keys else None,
                ratio_of_sums=sum(first)/sum(second) if keys else None,
                faster=sum(x > 1 for x in values), slower=sum(x < 1 for x in values),
                tied=sum(x == 1 for x in values))


def compare(first, second, eligible):
    a, x = first
    b, y = second
    require(a.keys() == b.keys(), "different query populations")
    common = [k for k in a if x[k] == y[k] == "matched"]
    groups = dict(common=ratio(common, a, b),
                  observed=ratio([k for k in common if k in eligible], a, b),
                  outside=ratio([k for k in common if k not in eligible], a, b))
    if common:
        factors = {k: (v["geometric"] or 1)**(v["queries"]/len(common))
                   for k, v in groups.items() if k != "common"}
        require(isclose(factors["observed"]*factors["outside"], groups["common"]["geometric"]),
                "wrong cohort decomposition")
        groups["contributions"] = factors
    return dict(**groups, status_changes={k: [x[k], y[k]] for k in a if x[k] != y[k]})


def campaigns(root, raw):
    """Read the named first deployment only. Ignore gates and later study designs."""
    folder = root / "crj" if raw else root
    extension = ".verified" if raw else ".json.gz"
    identities, binaries = set(), {}
    for path in sorted(folder.glob("full-crj*" + extension)):
        tag = path.name.removesuffix(extension)
        label = tag.split("-")[1]
        if label not in SOURCES:
            continue
        info, attempts = full_logs.crj_run(path, tag, raw)
        key, worker = (label, info["mode"]), info["binary_sha256"]
        identity = info["archive_sha256"]
        require(info["boot_sha256"] == BOOT and info["revision"] == SOURCES[label]
                and identity not in identities and binaries.setdefault(key, worker) == worker,
                "changed boot, version, repeated archive or worker")
        identities.add(identity)
        yield tag, info, attempts


def report(root=ARCHIVE, *, raw=False, cases=False):
    reasons, eligible, diagnostic = observer()
    expected = [c.key for c in full_logs.ordered("full")]
    require(len(expected) == 2658 and list(reasons) == expected, "different corpus")
    lookup, refs = scoring.references(RESULTS / "wdbench-hdt-tail/answers.json")
    jobs = {"http": {}, "ids": {}}
    census, status = {}, {}
    for name, info, attempts in campaigns(root, raw):
        require([a.case for a in attempts] == expected, "incomplete or reordered full run")
        scores = scoring.score(attempts, lookup, refs)
        labels = statuses(attempts, scores)
        records = {a.case: a for a in attempts}
        census[name] = dict(run=info, scores=scores,
                            observed=coverage(eligible, records, labels),
                            outside=coverage(records.keys()-eligible, records, labels))
        status[name] = labels
        if info["diagnostic"]:
            require(diagnostic["archive_sha256"] == info["archive_sha256"], "observer changed")
            continue
        jobs[info["mode"]][info["policy"]] = records, labels

    require(OBSERVER in census, "missing diagnostic")
    pairs, absent = {}, {}
    for mode, arms in jobs.items():
        require("base" in arms and "meeting" in arms, "missing primary comparison")
        present = [p for p in ORDER if p in arms]
        require(arms.keys() == set(present), "unrecognized candidate")
        absent[mode] = [p for p in ORDER if p not in arms]
        pairs[mode] = {f"{x}/{y}": compare(arms[x], arms[y], eligible)
                       for x, y in combinations(present, 2)}
    result = dict(eligibility=diagnostic, references=refs, coverage=census,
                  not_in_archive=absent, matched_pairs=pairs)
    if cases:
        result["cases"] = {k: dict(checks=reasons[k], eligible=k in eligible,
                                   status={job: labels[k] for job, labels in status.items()})
                           for k in expected}
    return result


def table(report, *, extended=False):
    """Keep the first ten rows stable, optionally checking both later independent arms."""
    policies = ("forward", "reverse", "heuristic", "paired", "meeting")
    names = {"ids": "IDs", "http": "HTTP"}
    requested = [(m, p) for m in names for p in policies]
    if extended:
        requested.extend((m, "independent") for m in names)
    pairs_by_mode = report["matched_pairs"]
    missing = [f"{mode}/{policy}" for mode, policy in requested
               if "base/" + policy not in pairs_by_mode[mode]]
    require(not missing, f"missing table comparisons: {', '.join(missing)}")
    if extended:
        runs = report["coverage"]
        cohorts = [x["scores"]["matched"] for x in runs.values()]
        require(len(runs) == 15 and OBSERVER in runs
                and len({c["cases_sha256"] for c in cohorts}) == 1
                and all((c["queries"], c["rows"]) == (1211, 8880047) for c in cohorts),
                "different matched cohort")
    for mode, policy in requested:
        item = pairs_by_mode[mode]["base/" + policy]
        whole, active, other = (item[group] for group in ("common", "observed", "outside"))
        require([g["queries"] for g in (whole, active, other)] == [1211, 9, 1202],
                "different matched denominators")
        fields = [names[mode], policy, str(whole["faster"]), str(whole["slower"]),
                  *(f'{g["second_ns"]/1e9:.3f}' for g in (whole, active)),
                  *(f'{g["geometric"]:.4f}' for g in (whole, active, other))]
        yield "| " + " | ".join(fields) + " |"


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--published", type=Path, default=ARCHIVE)
    source.add_argument("--large", type=Path, help="original verified deployment root")
    output_format = p.add_mutually_exclusive_group()
    output_format.add_argument("--cases", action="store_true", help="also emit every query and status")
    output_format.add_argument("--table", action="store_true", help="check the first ten supplemental rows")
    output_format.add_argument("--extended-table", action="store_true", help="check all twelve comparisons")
    args = p.parse_args()
    output = report(args.large or args.published, raw=args.large is not None, cases=args.cases)
    if args.table or args.extended_table:
        block = "\n".join(table(output, extended=args.extended_table))
        require(block in Path(__file__).with_name("attribution.md").read_text(), "unmatched table")
        print(block)
    else:
        print(json.dumps(output, indent=2, sort_keys=True))
