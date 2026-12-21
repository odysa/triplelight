"""Summarize all failures before conditioning timing estimates on matched strict answers."""

import argparse
from collections import Counter, defaultdict
from itertools import groupby
import math
from pathlib import Path
from statistics import geometric_mean, median

from audit import archive, audit, from_run, unpack
from compile_panel import journals
from differences import compare
from protocol import FROZEN, PASSES, PUBLISHED, names, registered, require
from yago_cases import encoded


ARMS = ("native", "default", "auto", "packed-product", "fuseki", "qlever")
CONTRASTS = (("native", "default"), ("native", "auto"), ("default", "auto"),
             ("packed-product", "auto"), ("fuseki", "auto"), ("qlever", "auto"),
             ("fuseki", "native"), ("qlever", "native"))


def failure(row, bodies):
    status = row["status"]
    if status == "http_error":
        if "reason" in row:
            return row["reason"]
        if bodies[row["wire_sha256"]].strip() == "Query timed out":
            return "timeout"
        return f"http_{row['code']}"
    if status == "invalid_answer":
        body = bodies[row["wire_sha256"]]
        if "Query cancelled due to timeout during execution" in body and "Incomplete results" in body:
            return "truncated_timeout"
    return status


def service(rows):
    times = sorted(r["ns"] for r in rows)
    if not times:
        return None
    return dict(n=len(times), total_ns=sum(times), service_qps=round(1e9 * len(times) / sum(times), 6),
                **{f"p{pct}_ns": times[math.ceil(pct * len(times) / 100) - 1] for pct in (50, 95, 99)})


def cohort(spec):
    name = spec["family"]
    if name.startswith("positive-"):
        return name + ("-count" if spec["scalar"] else "-select")
    return name


def measure(answers, finish, bodies, specs):
    by_label = defaultdict(list)
    states, phases = Counter(), defaultdict(Counter)
    for row in answers:
        state = failure(row, bodies)
        states[state] += 1
        phases[row["phase"]][state] += 1
        if row["phase"] not in {"open", "check"}:
            by_label[row["label"]].append(row)
    guard = [answers[1], *by_label["predicates"]]
    accepted = {"ok", "count_representation"}
    valid = not finish["blocked"] and all(r["status"] in accepted for r in guard)
    strict = all(r["status"] == "ok" for r in guard)
    medians, dropped, usable = {}, {}, []
    for label, rows in by_label.items():
        outcomes = [failure(row, bodies) for row in rows]
        if valid and outcomes == ["ok"] * PASSES:
            usable.extend(rows[1:])
            medians[label] = median(r["ns"] for r in rows[1:])
        else:
            dropped[label] = outcomes
    windows = finish["windows_ns"]
    windows_qps = {}
    for phase, group in groupby(answers, lambda r: r["phase"]):
        rows = list(group)
        if phase.startswith("warm") and valid and all(r["status"] == "ok" for r in rows):
            windows_qps[phase] = round(1e9 * len(rows) / windows[phase], 6)
    first = answers[0]
    report = dict(assigned=len(answers), states=states, phase_states=phases, value_guard=valid, strict_guard=strict,
                  opening=dict(status=first["status"], ns=first.get("ns")),
                  eligible=len(medians), dropped=dropped, warm=service(usable),
                  full_exact_window_qps=windows_qps, stats=finish["stats"], medians_ns=medians)
    report["cohorts"] = {
        key: service([r for r in usable if cohort(specs[r["label"]]) == key])
        for key in sorted({cohort(v) for k, v in specs.items() if k != "graph"})}
    return report


def reduce_ratios(values):
    if not values:
        return None
    gains = sum(v > 1 for v in values)
    losses = sum(v < 1 for v in values)
    return dict(n=len(values), gains=gains, losses=losses, ties=len(values) - gains - losses,
                gmean=round(geometric_mean(values), 7))


def contrast(left, right, specs):
    common = sorted(left.keys() & right.keys())
    all_values = {key: left[key] / right[key] for key in common}

    def summary(labels):
        if not labels:
            return None
        total = sum(left[k] for k in labels) / sum(right[k] for k in labels)
        return dict(reduce_ratios([all_values[k] for k in labels]), by_total=round(total, 7))

    cohorts = {key: summary([k for k in common if cohort(specs[k]) == key])
               for key in sorted({cohort(specs[k]) for k in common})}
    positive = [k for k in common if specs[k]["family"].startswith("positive-")]
    return dict(matched=summary(common), cohorts=cohorts, positive=summary(positive),
                positive_select=summary([k for k in positive if not specs[k]["scalar"]]),
                positive_count=summary([k for k in positive if specs[k]["scalar"]]),
                left_only=sorted(left.keys() - right.keys()), right_only=sorted(right.keys() - left.keys()),
                ratios={k: round(all_values[k], 8) for k in common})


def ingestion(build, triples):
    metrics = build["metrics"]
    if build["blocked"]:
        return dict(blocked=build["blocked"], metrics=metrics)
    elapsed = metrics["load"]["elapsed_ns"] + metrics.get("statistics", {}).get("elapsed_ns", 0)
    db = metrics["store"]
    return dict(metrics=metrics, triples_per_s=round(triples * 1e9 / elapsed, 3),
                logical_per_triple=round(db["logical"] / triples, 6),
                allocated_per_triple=round(db["allocated"] / triples, 6),
                peak_excess=max(0, metrics["scratch"]["allocated"] - db["allocated"]))


def analyze(data):
    events = audit(data)
    states = Counter()
    result = dict(header=events[0], end_ns=events[-1]["end_ns"], states=states,
                  distinct_entities=len(data["bodies"]), graphs={}, discrepancies=compare(data))
    for scale in FROZEN:
        manifest, specs, _ = registered(scale)
        builds, arms, pairs = {}, {}, {}
        graph = [r for r in events if r.get("scale") == scale]
        for subject in names(scale):
            event, = [r for r in graph if r["subject"] == subject and r["event"] == "build"]
            builds[subject] = ingestion(event, manifest["triples"])
        samples = {}
        for arm in ARMS:
            selected = [r for r in graph if r.get("arm") == arm]
            answers = [r for r in selected if r["event"] == "answer"]
            finish, meter = selected[-2:]
            summary = measure(answers, finish, data["bodies"], specs)
            states.update(summary["states"])
            summary["scratch"] = meter["scratch"]
            samples[arm] = answers
            arms[arm] = summary
        common = sorted(set.intersection(*(set(r["medians_ns"]) for r in arms.values())))
        for arm in ARMS:
            arms[arm]["common_warm"] = service([r for r in samples[arm]
                                               if r["label"] in common and r["phase"].startswith("warm-")])
        for a, b in CONTRASTS:
            pairs[f"{a}/{b}"] = contrast(arms[a]["medians_ns"], arms[b]["medians_ns"], specs)
        result["graphs"][scale] = dict(references=journals(PUBLISHED / scale, manifest), common=common,
                                       builds=builds, arms=arms, pairs=pairs)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pack", type=Path, help="read a fresh run and write new archive and report")
    args = parser.parse_args()
    raw = from_run(args.source) if args.pack else unpack(args.source)
    result = analyze(raw)
    if args.pack:
        archive(raw, args.pack)
        with args.report.open("xb") as stream:
            stream.write(encoded(result))
    else:
        require(encoded(result) == args.report.read_bytes(), "published summary disagrees with replay")
    print(result["states"])


if __name__ == "__main__":
    main()
