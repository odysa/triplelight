"""Compute the two donor optima, independent and recorded controls, and capped primary certificates."""

import argparse
import csv
from functools import partial
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path

from demand_barrier import certify
from demand_inputs import extents, inputs, problem, workload
from demand_model import DENOM, REFERENCE, require
from demand_primary import cost
from demand_solver import bounded, unrestricted
from audit import archive, unpack
from yago_cases import encoded


PRICES = tuple(product((100, 1000), (64, 256)))
WORKLOADS = ("scan", "predicate", "prefix", "packet")


def fixed(case, chosen, requests, reuse):
    """Reprice every fixed layout under both access models. A sparse cut alone promises no legal batch."""
    relaxed = case.evaluate(chosen, case.uncapped_charge)
    legal = case.evaluate(chosen, partial(case.batch_charge, reuse=reuse))
    greedy = case.evaluate(chosen, partial(case.greedy_charge, reuse=reuse))
    regret = legal["gain"] - greedy["gain"]
    require(regret >= 0 and (not reuse or not regret), "illegal longest-prefix gain")
    require(relaxed["gain"] >= legal["gain"], "invalid donor relaxation")
    premiums = {}
    lengths = [REFERENCE if i in chosen else width for i, width in enumerate(case.local)]
    for physical, spans in requests.items():
        premiums[physical] = cost(case, chosen, lengths, spans, legal["donor"], reuse)
    active = [i for i in chosen if case.load[i]]
    return dict(legal, read_gain=legal["gain"] - DENOM * legal["stored_saving"],
                active=len(active), active_saved=sum(case.local[i] - REFERENCE for i in active),
                direct_charge=sum(case.load[i] * (case.limits.call + case.payload[i]) for i in chosen),
                relaxed_gain=relaxed["gain"], primary=premiums, greedy_loss=regret,
                choice=sha256(encoded(sorted(chosen))).hexdigest())


def trial(source, profile, demand, q, call, reuse):
    case = problem(source, profile, demand, q, call)
    eligible = set(case.offers)
    loose, graph = unrestricted(case)
    placed = bounded(case, reuse, verify=True)
    choices = {"inline": frozenset(), "recorded": source.observed, "all": frozenset(eligible),
               "independent": case.independent(), "cut": loose, "bounded": placed, "alternate": bounded(case, not reuse)}
    runs = {label: list(extents(case.queries, order)) for label, order in
            (("ordered", range(len(case.local))), ("scatter", profile["scatter"]))}
    unique = {}
    results = {}
    for label, selected in choices.items():
        if selected not in unique:
            unique[selected] = fixed(case, selected, runs, reuse)
        results[label] = unique[selected]
    for fixed_result in results.values():
        require(results["cut"]["relaxed_gain"] >= fixed_result["relaxed_gain"]
                and results["bounded"]["gain"] >= fixed_result["gain"], "control beats optimum")
    for layout in runs:
        lower = results["bounded"]["primary"][layout]["lower"]
        baseline = results["inline"]["primary"][layout]["lower"]
        for fixed_result in results.values():
            charge = fixed_result["primary"][layout]
            require(baseline - charge["lower"] == fixed_result["gain"] and lower <= charge["upper"],
                    "primary charge discrepancy")
    return dict(q=q, call=call, carry=reuse, cut_graph=graph, results=results,
                touched=sum(case.load[i] > 0 for i in eligible),
                unobserved_saving=sum(case.local[i] - REFERENCE for i in eligible if not case.load[i]),
                touched_requests=sum(count for ranks, count in workload(profile, demand, len(case.local))
                                     if eligible.intersection(ranks)),
                cut_upper_gap=results["cut"]["relaxed_gain"] - results["bounded"]["gain"],
                choosing_cut_loss=results["bounded"]["gain"] - results["cut"]["gain"],
                independent_loss=results["bounded"]["gain"] - results["independent"]["gain"])


def verify_reads(results):
    for trial in results:
        choices = trial["results"]
        for name, baseline in choices["inline"]["primary"].items():
            for score in choices.values():
                gain = baseline["upper"] - score["primary"][name]["upper"] - DENOM * score["stored_saving"]
                require(gain < 0 if score["active"] else gain == 0, "compulsory traffic certificate failed")


def analyze(records):
    summary = {}
    for scale, source, profile in inputs(records):
        proof = certify(source, profile)
        experiments = {}
        for demand in WORKLOADS:
            if demand == "packet" and scale == "sp2":
                continue
            results = [trial(source, profile, demand, q, call, reuse) for q, call in PRICES
                       for reuse in (False, True)]
            for fresh, reused in zip(results[::2], results[1::2], strict=True):
                for key in ("bounded", "alternate"):
                    target = "alternate" if key == "bounded" else "bounded"
                    left = fresh["results"][key]
                    right = reused["results"][target]
                    require(left["choice"] == right["choice"] and left["gain"] <= right["gain"],
                            "carry comparison identity")
            events = sum(count for _, count in workload(profile, demand, len(source.primary)))
            if proof["strict_deficit"]:
                verify_reads(results)
            experiments[demand] = dict(requests=events, prices=results)
        summary[scale] = dict(candidates=len(source.offers), blocks=len(source.primary), bytes=sum(source.primary),
                              direct=len(profile["direct"]), links=len(profile["links"]),
                              barrier=proof, experiments=experiments)
    return summary


def score_table(summary):
    """One row per comparison. All gains are integer thousandths of a byte-equivalent."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("graph", "workload", "weight", "call", "carry", "recorded", "all", "independent",
                     "ideal_cut", "cut_repriced", "alternate", "bounded", "selected", "active",
                     "stored_bytes", "read_gain", "ordered_gain", "scatter_vs_ordered_gain"))
    for graph, result in sorted(summary.items()):
        for label, demand in sorted(result["experiments"].items()):
            for trial in demand["prices"]:
                scores = trial["results"]
                base = scores["inline"]["primary"]["ordered"]["upper"]
                best = scores["bounded"]
                writer.writerow((graph, label, trial["q"], trial["call"], int(trial["carry"]),
                                 scores["recorded"]["gain"], scores["all"]["gain"], scores["independent"]["gain"],
                                 scores["cut"]["relaxed_gain"], scores["cut"]["gain"], scores["alternate"]["gain"],
                                 best["gain"], best["selected"], best["active"], best["stored_saving"],
                                 best["read_gain"], base - best["primary"]["ordered"]["upper"],
                                 base - best["primary"]["scatter"]["upper"]))
    return out.getvalue().encode()


def report_bytes(result):
    return (json.dumps(result, sort_keys=True, indent=1) + "\n").encode()


def merge(yago, sp2):
    left, right = (json.loads(path.read_bytes()) for path in (yago, sp2))
    require(set(left["profiles"]) == {"compact", "expanded"} and set(right["profiles"]) == {"sp2"}, "profile identity")
    return dict(profiles=left["profiles"] | right["profiles"], sources=dict(yago=left["source"], sp2=right["source"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("report", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pack", nargs=2, type=Path)
    group.add_argument("--compare", nargs=2, type=Path)
    args = parser.parse_args()
    records = merge(*args.pack) if args.pack else unpack(args.archive)
    if args.compare:
        require(records == merge(*args.compare), "reconstructed profiles differ")
    result = analyze(records)
    if args.pack:
        archive(records, args.archive)
    outputs = {args.report: report_bytes(result), args.report.with_suffix(".csv"): score_table(result)}
    for path, content in outputs.items():
        if args.pack:
            with path.open("xb") as out:
                out.write(content)
        else:
            require(content == path.read_bytes(), f"published donor results differ in {path.name}")
    for label, data in result.items():
        print(label, data["candidates"], "candidates", data["links"], "continuations",
              len(data["experiments"]) * len(PRICES) * 2, "scenarios")
