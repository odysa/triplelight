"""Keep coverage, server costs and diagnostics separate from matched embedded clocks."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from embedded_audit import audit
from embedded_packet import GROUPS, MODES, POLICIES, require, selections
from analyze import contrast, reduce_ratios, service
from audit import archive, from_run, unpack
from yago_cases import encoded


def times(rows, clock):
    return service([dict(ns=row[clock]) for row in rows])


def distribution(groups, mode):
    engine = f"{mode}_ns"
    ordered = {k: groups[k] for k in sorted(groups)}
    warm = [r for values in ordered.values() for r in values]
    return dict(eligible=len(ordered), warm=times(warm, engine), wall=times(warm, "wall_ns"),
                medians_ns={k: median(r[engine] for r in values) for k, values in ordered.items()})


def successes(rows, finish):
    guards = [r for r in rows if r["label"] in {"graph", "predicates"}]
    if finish["blocked"] or not all(r["status"] == "ok" for r in guards):
        return {}
    observations = {}
    for row in rows:
        if row["label"].startswith("id-") and row["phase"] != "open":
            observations.setdefault(row["label"], []).append(row)
    return {k: values[1:] for k, values in observations.items()
            if len(values) == 4 and all(r["status"] == "ok" for r in values)}


def summarize(processes, mode):
    by_arm = {k: [] for k in POLICIES}
    pooled = {}
    for tag, rows, finish in processes:
        if tag["stage"] == 2 or tag["mode"] != mode:
            continue
        groups = successes(rows, finish)
        report = distribution(groups, mode)
        first = [r for r in rows if r["phase"] == "first" and r["label"] in groups]
        report.update(stage=tag["stage"], opening=rows[0], metrics=finish["metrics"],
                      attempted=sum(r["status"] != "unattempted" for r in rows),
                      states=Counter(r["status"] for r in rows), blocked=finish["blocked"],
                      first=times(first, f"{mode}_ns"))
        by_arm[tag["arm"]].append((report, groups))
    for arm, blocks in by_arm.items():
        (a, first), (b, second) = blocks
        common = {key: first[key] + second[key] for key in first.keys() & second.keys()}
        row = distribution(common, mode)
        row["blocks"] = [a, b]
        pooled[arm] = row
    return pooled


def comparison(left, right, specs):
    by_block = [contrast(x["medians_ns"], y["medians_ns"], specs) for x, y in zip(left["blocks"], right["blocks"])]
    total = contrast(left["medians_ns"], right["medians_ns"], specs)
    stable = Counter()
    for label in total["ratios"]:
        signs = [(a["medians_ns"][label] > b["medians_ns"][label]) -
                 (a["medians_ns"][label] < b["medians_ns"][label])
                 for a, b in zip(left["blocks"], right["blocks"])]
        stable[{(1, 1): "gain", (-1, -1): "loss"}.get(tuple(signs), "tie_or_change")] += 1
    return dict(blocks=[r["matched"] for r in by_block], consistency=stable, pooled=total)


def factorial(arms, specs):
    contrasts = {}
    for i, key in enumerate(GROUPS):
        pairs, values = {}, []
        for j, name in enumerate(POLICIES):
            if j & (1 << i):
                continue
            other = POLICIES[j | (1 << i)]
            x, y = arms[name], arms[other]
            r = comparison(x, y, specs)
            pairs[f"{name}/{other}"] = dict(blocks=r["blocks"], consistency=r["consistency"],
                                            pooled=r["pooled"]["matched"])
            a, b = x["medians_ns"], y["medians_ns"]
            values.extend(a[k] / b[k] for k in sorted(a.keys() & b.keys()))
        contrasts[key] = dict(contexts=pairs, all_contexts=reduce_ratios(values))
    return contrasts


def traces(processes):
    result = {}
    for tag, rows, finish in processes:
        if tag["stage"] != 2:
            continue
        events = {}
        histogram = Counter()
        for row in rows:
            decisions = row.get("decisions")
            if decisions:
                events[f"{row['phase']}/{row['label']}"] = decisions
                for step in decisions.get("TL_REPR_LOG", []):
                    histogram["/".join(step[k] for k in ("shape", "operator", "reason", "outcome"))] += 1
                if "TL_CRJ_LOG" in decisions:
                    histogram["crj"] += len(decisions["TL_CRJ_LOG"])
        result[tag["arm"]] = dict(decisions=events, histogram=histogram, blocked=finish["blocked"],
                                   states=Counter(r["status"] for r in rows))
    return result


def analyze(data):
    report = dict(states=Counter(), timed=Counter(), diagnostic=Counter(), graphs={})
    for scale, runs in audit(data).items():
        _, specs, _ = selections(scale)
        for tag, rows, _ in runs:
            states = Counter(r["status"] for r in rows)
            report["states"].update(states)
            report["diagnostic" if tag["stage"] == 2 else "timed"].update(states)
        graph = dict(traces=traces(runs))
        for mode in MODES:
            arms = summarize(runs, mode)
            graph[mode] = dict(arms=arms, factorial=factorial(arms, specs),
                               headline=comparison(arms["base"], arms["CFP"], specs))
        report["graphs"][scale] = graph
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pack", type=Path)
    args = parser.parse_args()
    data = from_run(args.source) if args.pack else unpack(args.source)
    result = analyze(data)
    if args.pack:
        archive(data, args.pack)
        with args.report.open("xb") as stream:
            stream.write(encoded(result))
    else:
        require(encoded(result) == args.report.read_bytes(), "embedded report differs")
    print(result["states"])


if __name__ == "__main__":
    main()
