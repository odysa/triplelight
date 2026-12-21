"""Aggregate native routing prices. Use only local, immutable WDBench inputs."""
from collections import Counter, defaultdict
import json

from audit_pack import require
from paired_geometry import wanted
from paired_route import CAP, Native, alternatives, lower, strategies
from paired_scope import HTTP, MANIFEST, RECEIPTS, cases_by_shape, direct, evidence, observations
from prepare import digest

CALLS = (0, 64, 256)


def labels(case, tables):
    keys, objects = wanted(case)
    pos, osp = tables
    absent = any(k not in pos for k in keys) or any(k not in osp for k in objects)
    if not keys:
        return ["outside", "outside_missing"] if absent else ["outside"]
    if absent:
        return ["missing"]
    prefixes = [pos[k] for k in keys] + [osp[k] for k in objects]
    tags = ["resolved", "empty" if any(b.lo == b.hi for b in prefixes) else "nonempty"]
    if len(keys) > 1:
        tags.append("multiple")
    if cases_by_shape(direct(case)[0])["shared_subject_distinct_objects"]:
        tags.append("same_subject")
    return tags


def comparison(before, after):
    deltas = [a - b for a, b in zip(before, after, strict=True)]
    return dict(wins=sum(v > 0 for v in deltas), losses=sum(v < 0 for v in deltas),
                ties=deltas.count(0), saved=sum(max(0, v) for v in deltas),
                lost=sum(max(0, -v) for v in deltas), best=max(0, *deltas), worst=max(0, *(-v for v in deltas)))


def signature(rows):
    return digest(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode())


def summarize(cases, records, call):
    rows = [records[c.key] for c in cases]
    scores = {k: [row[k].score(call) for row in rows] for k in rows[0]}
    work = {k: dict(payload=sum(r[k].payload for r in rows), calls=sum(r[k].calls for r in rows),
                    total=sum(prices)) for k, prices in scores.items()}
    return dict(queries=len(cases), work=work,
                versus_pos={k: comparison(scores["pos"], scores[k]) for k in ("osp", "separate", "grouped", "joint")},
                versus_grouped=comparison(scores["grouped"], scores["joint"]),
                versus_separate=comparison(scores["separate"], scores["joint"]),
                versus_one_role=comparison(map(min, scores["pos"], scores["osp"]), scores["joint"]),
                above_floor=sum(scores["joint"]) - sum(scores["uncapped"]))


def panel(groups, axes, tables, call, trimmed):
    native = [Native(a) for a in axes]
    free = [Native(a, None) for a in axes]
    records = {}
    audit = []
    for case in groups["resolved"]:
        requests, mandatory = alternatives(*wanted(case), tables, trimmed)
        costs = strategies(native, requests, mandatory, call)
        costs["uncapped"] = strategies(free, requests, mandatory, call)["joint"]
        cut = lower(axes, requests, mandatory, call)
        require(cut == costs["uncapped"].score(call) <= costs["joint"].score(call), "cut discrepancy")
        require(all(costs["joint"].score(call) <= x.score(call)
                    for k, x in costs.items() if k != "uncapped"), "infeasible control")
        records[case.key] = costs
        audit.append([case.rank, {k: (v.payload, v.calls) for k, v in costs.items()}, cut])
    return dict(call=call, trimmed=trimmed, records_sha256=signature(audit),
                groups={label: summarize(groups[label], records, call)
                        for label in ("resolved", "nonempty", "multiple", "same_subject")})


def replay(pool, receipts, axes, tables, proof):
    outcomes = observations(pool, receipts)
    groups = defaultdict(list)
    distribution = Counter()
    for case in pool:
        shape = labels(case, tables)
        for label in shape:
            groups[label].append(case)
        if "resolved" in shape:
            keys, _ = wanted(case)
            distribution[len(keys)] += 1
    negative = groups["missing"] + groups["outside_missing"] + groups["empty"]
    for case in negative:
        ids, jena, _, http = outcomes
        answer = ids[case.key]
        require(isinstance(answer, list) and answer[0] == 0 and answer == jena[case.key] == http[case.key],
                "independent empty-result check failed")
    return dict(manifest=MANIFEST, receipts={**RECEIPTS, HTTP[0]: HTTP[1]}, proof=proof, cap=CAP,
                keys=distribution, independently_empty=len(negative),
                cohorts={label: evidence(cases, outcomes) for label, cases in groups.items()},
                prices=[panel(groups, axes, tables, c, trimmed) for trimmed in (False, True) for c in CALLS])
