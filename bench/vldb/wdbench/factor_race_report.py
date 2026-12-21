"""Verify every attempt and compare lower medians with both forced schedules."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re
from statistics import median_low

from audit_pack import sha, uint
from factor_fixtures import SIZE, fixtures, graph
from factor_follow_panel import POINT, check as check_follow
from factor_intersection import check_meetings, components
from factor_joined import joined
from factor_panel import LOADER, WORK, expected_document
from factor_race import (CACHE, FOLLOW, INTERSECTION, JOINED, REPETITIONS, REQUESTS, ROUTES, SIZES, UNION,
                         cases as panel_cases, controls, schedule, source_graph)
from factor_scope import digest, parse, require
from factor_union import profiles
from factor_union_panel import validate
from run import unique_object

BASE = Path(__file__).resolve().parents[2] / "results/optional-mass/fixtures.json"
OLD = "6d36cf506b06f4fcf5c83b81c2774435b587ef1d995c207f6197c409ee03209c"
COUNTERS = ("cpu_ns", "disk_bytes", "pageins")
EXTRA = {"intersections", "meetings", "last_candidates"}
UNION_FIELDS = {"unions", "aliases", "sources", "heads_bytes", "heads_refused"}
JOINED_FIELDS = {"joined", "live", "base_probes"}
UNION_REPORT = "d9f9133448016efe9a2ae07323b9217f8665c8a196e4fc6aaca90fe7f5d53577"
JOINED_REPORT = "fcc09ae06f7dafefc89015947854a527a4ba97199058c0841356a58c44fd388a"
RACE = "c733f514965439e0a64be8e0bece5cde0647b0930c8e91946010295aa2808e91"


def width(item):
    """Count only the raced component, excluding an independent product factor."""
    left, arms = parse(f"SELECT * WHERE {{ {item.body} }}".encode())
    if not arms:
        return 0
    require(all(not nested for _, nested in arms))
    optional = [atom for arm, _ in arms for atom in arm]
    variables = {x for atom in left for x in atom if x.startswith(b"?")}
    shared = variables.intersection(x for atom in optional for x in atom)
    require(len(shared) == 1)
    return sum(bool(shared.intersection(atom)) for atom in left) + len(optional)


def probes(plan):
    return plan["seeks"] + plan["counts"]


def cost_check(item, plans, routes=ROUTES, text=None):
    # Only one component per generated query can have optional arms.
    if routes == FOLLOW:
        return check_follow(item, text, plans)
    race = plans["race"]
    forced = min(probes(plans[k]) for k in ("direct", "exceptions"))
    winner = "exceptions" if race["exceptions"] else "direct"
    m = width(item)
    require(race["races"] == int(m > 0) and race["exceptions"] <= race["races"])
    bound = 2 * forced + m + 1 if m else probes(plans["direct"])
    require(probes(race) <= bound)
    require(probes(race) - race["abandoned"] == probes(plans[winner]))
    result = dict(bound=bound, abandoned=race["abandoned"], winner=winner,
                  probes={k: probes(plans[k]) for k in routes})
    if routes != ROUTES:
        query = f"SELECT * WHERE {{ {item.body} }}".encode()
        single = components(query)
        multi = [(n, q) for n, q in profiles(query) if n > 1]
        bases = joined(query) if routes == JOINED else []
        candidate = plans[routes[-1]]
        require(single in (0, 1) and candidate["last_candidates"] == 0)
        if routes == JOINED and not bases:
            require(all(candidate[k] == 0 for k in JOINED_FIELDS))
        if routes in (UNION, JOINED):
            require(candidate["heads_refused"] == 0)
            if not multi and not bases:
                require(all(candidate[k] == 0 for k in UNION_FIELDS))
        if routes in (UNION, JOINED) and (multi or bases):
            physical, = multi + bases
            require(not single)
            extra = validate(item, text, physical, candidate, probes(plans["direct"]),
                             probes(plans["exceptions"]), probes(candidate))
            result.update(extra)
        elif single:
            require(candidate["intersections"] == candidate["exceptions"] == 1)
            require(candidate["races"] == candidate["abandoned"] == 0)
            require(2 * probes(candidate) <= 3 * forced)
            result["bound"] = (3 * forced) // 2
        else:
            require({k: v for k, v in candidate.items() if k not in EXTRA | UNION_FIELDS | JOINED_FIELDS} == race)
            require(candidate["meetings"] == candidate["intersections"] == 0)
        active = single if routes == INTERSECTION else multi
        if routes == JOINED:
            active = any(m for _, m, _ in bases)
        result.update(active=bool(active), meetings=candidate["meetings"],
                      race_abandoned=result.pop("abandoned"), race_winner=result.pop("winner"))
    return result


def metrics(row, traced):
    require(all(uint(row[k]) for k in (*COUNTERS, "elapsed_ns")))
    values = {k: row[k] for k in (*COUNTERS, "elapsed_ns")}
    for side in ("index", "dictionary"):
        require(set(row[side]) == set(CACHE))
        for name, value in row[side].items():
            require(uint(value) and (traced or value == 0))
            values[f"{side}_{name}"] = value
    return values


def contrast(rows, candidate="race"):
    """Unitless diagnostic ratios. Never divide by zero."""
    ratios = []
    zero_to_positive = zero_both = 0
    for sample in rows:
        best = min(sample["direct"], sample["exceptions"])
        if best:
            ratios.append(sample[candidate] / best)
        elif sample[candidate]:
            zero_to_positive += 1
        else:
            zero_both += 1
    return dict(positive_denominators=len(ratios), zero_both=zero_both, zero_to_positive=zero_to_positive,
                median_ratio=median_low(ratios) if ratios else None, max_ratio=max(ratios, default=None))


def predictions(logical, actual, candidate="race"):
    """Does lower forced work pick the lower measured cost? Count every tie."""
    results = Counter()
    for case, row in zip(logical, actual, strict=True):
        work = case["probes"]
        delta = work["direct"] - work["exceptions"]
        measured = row["direct"] - row["exceptions"]
        if not delta:
            results["logical_ties"] += 1
        elif not measured:
            results["measured_ties"] += 1
        else:
            results["agree" if delta * measured > 0 else "disagree"] += 1
        minimum = min(row["direct"], row["exceptions"])
        if minimum and row[candidate] * min(work["direct"], work["exceptions"]) > minimum * case["bound"]:
            results["above_logical_ratio"] += 1
    return results


def overhead(plain, detail, metric, routes):
    ratios = [detail[name][arm][metric] / sample[arm][metric]
              for name, sample in plain.items() for arm in routes if sample[arm][metric]]
    return dict(positive_denominators=len(ratios), median_ratio=median_low(ratios) if ratios else None,
                max_ratio=max(ratios, default=None))


def phase_summary(rows, phase, routes):
    traces = []
    for traced in (False, True):
        key = "traced" if traced else "plain"
        traces.append({name: {arm: record[phase][arm][key] for arm in routes}
                       for name, record in rows.items()})
    plain, detail = traces
    report = {"tracing_overhead": {k: overhead(plain, detail, k, routes) for k in ("cpu_ns", "elapsed_ns")}}
    for source, metric in [(plain, "cpu_ns"), (plain, "elapsed_ns"), (detail, "cpu_ns"),
                           (detail, "elapsed_ns"), (detail, "index_bytes"),
                           (detail, "dictionary_bytes"), (plain, "disk_bytes"), (detail, "disk_bytes"),
                           (plain, "pageins"), (detail, "pageins")]:
        name = ("traced_" if source is detail else "plain_") + metric
        grouped = [{arm: record[arm][metric] for arm in routes} for record in source.values()]
        report[name] = dict(contrast(grouped, routes[-1]), prediction=predictions(rows.values(), grouped, routes[-1]),
                            sums={arm: sum(v[arm] for v in grouped) for arm in routes})
    return report


def paired(rows, candidate="intersect", reference="race"):
    """Contrast two arms at the same scale and phase."""
    pairs = [(r[reference], r[candidate]) for r in rows]
    ratios = [w / v for v, w in pairs if v]
    return dict(fewer=sum(w < v for v, w in pairs), equal=sum(w == v for v, w in pairs),
                more=sum(w > v for v, w in pairs), positive_denominators=len(ratios),
                median_ratio=median_low(ratios) if ratios else None, max_ratio=max(ratios, default=None))


def paired_comparison(cases, candidate, reference="race"):
    report = dict(probes=paired((c["probes"] for c in cases.values()), candidate, reference))
    for phase in REQUESTS:
        for metric, profile in [("cpu_ns", "plain"), ("elapsed_ns", "plain"), ("index_bytes", "traced")]:
            report[f"{phase}_{metric}"] = paired(({arm: c[phase][arm][profile][metric]
                                                 for arm in (reference, candidate)} for c in cases.values()), candidate, reference)
    return report


def check_panel(lines, size, previous, routes):
    info = next(lines)
    text = b"".join(source_graph(size, routes))
    require(info["source"]["loader"]["revision"] == LOADER and sha(info["source"]["loader"]["sha256"]))
    require(info["size"] == size and info["source"]["graph"] == digest(text)
            and info["source"]["triples"] == text.count(b"\n"))
    files = info["source"]["files"]
    require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"})
    require(all(sha(f["sha256"]) and uint(f["bytes"], 1) for f in files.values()))
    seen = defaultdict(list)
    plans, bodies = {}, {}
    io = {"plain": Counter(), "traced": Counter()}
    pings, outcomes, failures = [], Counter(), Counter()
    for ident, item in schedule(size, routes):
        trial = next(lines)
        require(all(trial[k] == v for k, v in ident.items()))
        require(trial["query"] == digest(item.query()) and trial["count"] == item.count)
        if "ping" in trial:
            require(all(uint(trial["ping"][k]) for k in COUNTERS))
            pings.append(trial["ping"]["cpu_ns"])
        if "failure" in trial or trial.get("exit") != 0:
            failures[trial.get("failure", "exit")] += 1
        arm, traced = ident["route"], ident["traced"]
        for phase, row in zip(REQUESTS, trial["attempts"], strict=True):
            require(row["phase"] == phase)
            outcomes[row["status"]] += 1
            if row["status"] != "ok":
                continue
            require(row["typed"] == digest(json.dumps(expected_document(item.count), sort_keys=True).encode()))
            require(sha(row["body"]) and bodies.setdefault(item.name, row["body"]) == row["body"])
            plan = row["plan"]
            require(bool(plan) == traced)
            if traced:
                fields = set(WORK)
                if arm in ("race", "intersect", "union", "joined", "follow"):
                    fields.update(("races", "abandoned"))
                if arm in ("intersect", "union", "joined", "follow"):
                    fields.update(EXTRA)
                if arm in ("union", "joined", "follow"):
                    fields.update(UNION_FIELDS)
                if arm in ("joined", "follow"):
                    fields.update(JOINED_FIELDS)
                if arm == "follow":
                    fields.update(POINT)
                require(set(plan) == fields and all(uint(x) for x in plan.values()))
                require(plans.setdefault((item.name, arm), plan) == plan)
                if size == SIZE and item.name in previous and arm in ("direct", "exceptions", "auto"):
                    require(previous[item.name]["modes"][arm]["plan"] == plan)
            seen[(item.name, phase, arm, traced)].append(metrics(row, traced))
            totals = io["traced" if traced else "plain"]
            totals.update(observations=1, disk_bytes=row["disk_bytes"], pageins=row["pageins"],
                          read_intervals=int(row["disk_bytes"] > 0), fault_intervals=int(row["pageins"] > 0))
    report = dict(triples=info["source"]["triples"], inputs=info["source"], outcomes=outcomes, all_successful_io=io,
                  processes=len(list(schedule(size, routes))), pings=len(pings),
                  median_ping_cpu_ns=median_low(pings) if pings else None)
    if failures or any(key != "ok" for key in outcomes):
        report["failures"] = failures
        report["incomplete"] = True
        return report
    require(len(pings) == report["processes"])

    def medians(samples):
        require(len(samples) == REPETITIONS)
        return {k: median_low([values[k] for values in samples]) for k in samples[0]}

    cases = {}
    for item in panel_cases(size, routes):
        record = cost_check(item, {k: plans[item.name, k] for k in routes}, routes, text)
        if routes != ROUTES and components(f"SELECT * WHERE {{ {item.body} }}".encode()):
            check_meetings(f"SELECT * WHERE {{ {item.body} }}".encode(), text, plans[item.name, routes[-1]])
        for phase in REQUESTS:
            record[phase] = {arm: {profile: medians(seen[item.name, phase, arm, flag])
                                   for flag, profile in [(False, "plain"), (True, "traced")]}
                             for arm in routes}
        cases[item.name] = record
    report.update(cases=cases,
                  costs=contrast([case["probes"] for case in cases.values()], routes[-1]),
                  summary={phase: phase_summary(cases, phase, routes) for phase in REQUESTS})
    if routes == FOLLOW:
        prior = BASE.parent.parent / "optional-joined/report.json"
        require(digest(prior.read_bytes()) == JOINED_REPORT)
        earlier = json.loads(prior.read_bytes())["panels"][str(size)]
        require(digest(b"".join(graph(size))) == earlier["inputs"]["graph"])
        require(earlier["inputs"]["loader"] == report["inputs"]["loader"])
        for name, case in earlier["cases"].items():
            require(all(cases[name]["probes"][arm] == case["probes"][arm] for arm in routes[:-1]))
        active = {name: c for name, c in cases.items() if c["active"]}
        report["follow"] = dict(
            cases=len(active), prior=JOINED_REPORT, with_reads=sum(c["point_hits"] + c["point_misses"] > 0
                                                                for c in active.values()),
            versus_joined=paired_comparison(active, routes[-1], "joined"),
            costs=contrast([c["probes"] for c in active.values()], routes[-1]),
            summary={phase: phase_summary(active, phase, routes) for phase in REQUESTS})
    elif routes != ROUTES:
        prior = BASE.parent.parent / "optional-race/report.json"
        require(digest(prior.read_bytes()) == RACE)
        old = json.loads(prior.read_bytes())["panels"][str(size)]
        require(old["inputs"] == report["inputs"])
        require(set(old["cases"]) == {f.name for f in fixtures(size)})
        for name, case in old["cases"].items():
            require(all(cases[name]["probes"][arm] == case["probes"][arm] for arm in routes[:-1]))
        active = {name: c for name, c in cases.items() if c["active"]}
        if routes == JOINED:
            previous_union = BASE.parent.parent / "optional-union/report.json"
            require(digest(previous_union.read_bytes()) == UNION_REPORT)
            earlier = json.loads(previous_union.read_bytes())["panels"][str(size)]["cases"]
            for name, prior_case in earlier.items():
                now = cases[name]["probes"]
                require(all(now[k] == prior_case["probes"][k] for k in routes[:-1]))
                if not cases[name]["active"]:
                    require(now["joined"] == prior_case["probes"]["union"])
            report["previous_union"] = UNION_REPORT
        section = {INTERSECTION: "intersections", UNION: "unions", JOINED: "joins"}[routes]
        report[section] = dict(cases=len(active), prior=RACE, versus_race=paired_comparison(active, routes[-1]),
                                       costs=contrast([c["probes"] for c in active.values()], routes[-1]),
                                       summary={phase: phase_summary(active, phase, routes) for phase in REQUESTS})
    return report


def reduce(path, routes=ROUTES):
    require(digest(BASE.read_bytes()) == OLD)
    previous = json.loads(BASE.read_bytes())["cases"]
    with gzip.open(path) as raw:
        lines = (json.loads(line, object_pairs_hook=unique_object) for line in raw)
        header = next(lines)
        require(header["system"] == "Darwin" and sha(header["worker"]["sha256"]))
        require(re.fullmatch(r"[a-f0-9]{40}", header["worker"]["revision"]))
        require(len(header["timebase"]) == 2 and all(uint(n, 1) for n in header["timebase"]))
        panels = {str(size): check_panel(lines, size, previous, routes) for size in SIZES}
        require(next(lines) == {"complete": True} and next(lines, None) is None)
        return dict(previous=OLD, source=digest(path.read_bytes()), host=header, panels=panels)


def compact(report, routes=ROUTES):
    """Retain every case. The raw trace and --full expose all individual cache counters."""
    public = dict(report, panels={}, order=list(routes))
    for size, panel in report["panels"].items():
        if panel.get("incomplete"):
            public["panels"][size] = panel
            continue
        values = {}
        for name, record in panel["cases"].items():
            item = {key: v for key, v in record.items() if key not in REQUESTS}
            for phase in REQUESTS:
                arms = record[phase]
                item[phase] = {
                    metric: [arms[r][profile][metric] for r in routes]
                    for metric, profile in [("cpu_ns", "plain"), ("elapsed_ns", "plain"), ("index_bytes", "traced")]
                }
            values[name] = item
        public["panels"][size] = dict(panel, cases=values)
    return public


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--full", action="store_true", help="retain individual cache and process medians")
    controls(parser)
    args = parser.parse_args()
    routes = args.routes
    report = reduce(args.raw, routes)
    if not args.full:
        report = compact(report, routes)
    with args.output.open("x") as out:
        json.dump(report, out, sort_keys=True, indent=2)
        out.write("\n")
