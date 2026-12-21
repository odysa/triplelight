"""Compare paid structural markers, prefixes of exterior labels and their union."""
import argparse
from dataclasses import asdict
from itertools import product
import json
from pathlib import Path
import sys

from yago_family import load, probes_at, read, relations, term_order
from yago_oracle import count
from yago_profile import BUDGET, replay
from yago_scope import groups, marker, policy
from yago_source import require
from yago_sweep import verify
from oracle.cut import Certificate
from oracle.graph import complete, offline
from oracle.rectangle import rectangle
from oracle.rectangle_cut import minimum_rectangle

sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from crj.twolabel.comparator import optimum
from crj.twolabel.product import count_product

ARMS = {"direct": (0, False), "first": (1, False), "marker": (0, True),
        "two": (2, False), "first_marker": (1, True), "two_marker": (2, True)}


def index(path):
    records = list(map(json.loads, path.read_bytes().splitlines()))
    rows = {r["label"]: r for r in records}
    require(len(rows) == len(records), "duplicate profile")
    return rows


def collect(graph, left, right, answer, anchor):
    """Check the two-column sweep on independently reconstructed staircase points."""
    require(len(right) == 2, "expected two sibling parents")
    batch = offline(graph, product(left, right), True, False, max_events=BUDGET, max_cells=BUDGET)
    require(sum(batch.decisions.values()) == answer, "expanded and sparse counts disagree")
    forward = {s: complete(s, graph.forward, BUDGET).arrivals for s in left}
    reverse = {t: complete(t, graph.reverse, BUDGET).arrivals for t in right}
    endpoints = left.keys() | right.keys()

    def priority(arrivals):
        exterior = sorted(arrivals.keys() - endpoints, key=arrivals.get)
        return {v: j for j, v in enumerate(exterior[:2], 1)}

    first = {s: priority(row) for s, row in forward.items()}
    last = {t: priority(row) for t, row in reverse.items()}
    tables = {name: {} for name in ARMS}
    for (s, t), simple in batch.one_sided.items():
        common = (forward[s].keys() & reverse[t].keys()) - {s, t}
        for name, (limit, marked) in ARMS.items():
            meetings = [(forward[s][v], reverse[t][v]) for v in common
                        if (marked and v == anchor) or max(first[s].get(v, 3), last[t].get(v, 3)) <= limit]
            tables[name][s, t] = Certificate.witnesses(simple.points[-1][0], simple.points[0][1], meetings)
    require(tables["direct"] == batch.one_sided, "wrong direct comparator")
    tables["all"] = batch.meeting
    return {name: verify(table, right) for name, table in tables.items()}


def stream(graph, left, right, marker_id, answer, best):
    """A second schedule with at most one common group, advancing matching pairs once."""
    data = {}
    for matched in (False, True):
        result = rectangle(graph, left, right, count_only=True, anchor=marker_id, matching=matched)
        require(result.count == answer and best <= result.work <= 2 * best, "single marker replay")
        data["matched" if matched else "plain"] = dict(events=result.work, probes=result.probes,
                                                       inspected=result.inspected, bulk=result.bulk,
                                                       scanned=result.scanned)
    return data


def schedule(graph, left, right, answer, best, limit, anchor):
    """Use the same pivot rule and prefix tape for all six certificate families."""
    data = {}
    for matched in (False, True):
        result = count_product(graph, left, right, k=limit, matching=matched, anchor=anchor)
        require(result.count == answer and best <= result.work <= 2 * best, "wrong product count or cost")
        record = asdict(result)
        reverse = record.pop("reverse_steps")
        require(result.work == 2 * sum(reverse.values()), "unbalanced tapes")
        if len(right) == 2:
            record["reverse"] = [reverse[t] for t in right]
        data["matched" if matched else "plain"] = record
    return data


def measure(graph, left, right, marker_id, two_targets):
    baseline = replay(graph, left, right)
    direct = baseline["optimum"]
    marked = minimum_rectangle(graph, left, right, anchor=marker_id, max_events=BUDGET)
    require(marked.cost <= direct, "marker increased optimal cost")
    answer = baseline["answer"]
    costs = {"direct": direct, "first": baseline["optimum_label"], "marker": marked.cost}
    result = dict(profile=baseline, stream=stream(graph, left, right, marker_id, answer, marked.cost),
                  costs=costs, source_marker=marker_id in left, target_marker=marker_id in right)
    if two_targets:
        sweep = collect(graph, left, right, answer, marker_id)
        for name, (limit, use) in ARMS.items():
            best = optimum(graph, left, right, True, False, limit, anchor=marker_id if use else None,
                           max_events=BUDGET, max_cells=BUDGET)
            require(best == costs.get(name, best) == sweep[name]["cost"], "different offline optima")
            costs[name] = best
        costs["all"] = sweep["all"]["cost"]
        result["sweep"] = sweep
    result["runs"] = {name: schedule(graph, left, right, answer, best, ARMS[name][0],
                                     marker_id if ARMS[name][1] else None)
                      for name, best in costs.items() if name in ARMS}
    return result


def profile(root, output):
    edges, graph = load(root)
    ranks = term_order(edges)
    require(policy(output) == read(output / "protocol.json"), "different scope")
    with (output / "profiles.jsonl").open("x") as log:
        for group, folder, choose in groups(output):
            queries = probes_at(folder)
            by_name = {k: q for k, q, *_ in choose(edges)}
            require({k: queries[k] for k in by_name} == by_name, "different queries")
            typed = read(folder / "direct.json")
            earlier = index(folder / "rectangles.jsonl") if folder != output else {}
            for name, paths, left, right in relations(edges, choose):
                anchor = ranks[marker(queries[name])]
                result = measure(paths, left, right, anchor, group != "classes")
                require(count(result["profile"]["answer"]) == typed[name], "typed aggregate mismatch")
                if earlier:
                    require(all(earlier[name][k] == v for k, v in result["profile"].items()), "v2 changed")
                row = dict(group=group, label=name, nt=graph["sha256"], **result)
                print(json.dumps(row, sort_keys=True), file=log, flush=True)
                print(name, result["costs"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    profile(args.root, args.output)
