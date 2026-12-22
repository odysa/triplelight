"""Audit product opportunities against frozen planner and evaluator counters."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import java, separator, separator_comparison as compare, separator_trial
from .capture import canonical
from audit_pack import parse, require
from prepare import digest

PIN = "4a7c538bea888f1270325aad85b13cabafba172dff443fa7fa4d5014445f8ee1"
WORK = ("searches", "visits", "calls")


def signatures(record):
    raw = (separator.EVIDENCE / "activation.json").read_bytes()
    require(digest(raw) == PIN, "unknown syntax assignment")
    labels = parse(raw)
    keys = record["assignment"]
    require(labels["registered"] == separator_trial.PIN and
            labels["assignment_sha256"] == digest(canonical(keys)), "unknown registration")
    return dict(zip(keys, labels["assignments"], strict=True))


def observed(b):
    if b["status"] in separator.REFUSED:
        return "unsupported"
    if b["status"] == "plans":
        return "incomplete"
    if b["activity"]["products"]:
        return "activated"
    return "compiled_only" if b["activity"]["product_nodes"] else "absent"


def jointly_exact(a, b):
    return a["status"] == b["status"] == "count" and a["size"] == b["size"]


def movement(a, b):
    """Keep completion pairs separate from any comparison of censored work."""
    if not jointly_exact(a, b):
        return "disputed" if a["status"] == b["status"] == "count" else "unpaired"
    delta = [b["activity"][k] - a["activity"][k] for k in WORK]
    if not any(delta):
        return "equal"
    if min(delta) < 0 < max(delta):
        return "mixed"
    return "less" if min(delta) < 0 else "more"


def check(prediction, a, b):
    label = prediction["label"]
    state = observed(b)
    counters = b["activity"]
    if a["activity"]["product_nodes"] or a["activity"]["products"]:
        yield "unsplit_product"
    if (state == "unsupported") != (label == "unsupported"):
        yield "unexpected_syntax"
    if state in ("unsupported", "incomplete"):
        if counters["calls"] or counters["products"]:
            yield "ran_without_complete_plan"
        return
    if state == "activated" and not counters["product_nodes"]:
        yield "ran_without_product_plan"
    if label == "none" and state != "absent":
        yield "unexpected_product"
    if label in ("entry", "later") and state == "absent":
        yield "missed_plan"
    if label == "entry" and counters["calls"] and state != "activated":
        yield "missed_entry"
    if b["status"] == "count" and state != "activated":
        if prediction["required_if_complete"]:
            yield "missed_completion"
        if b["size"] and prediction["required_if_positive"]:
            yield "missed_positive"
    if a["status"] == b["status"] == "count":
        if a["size"] != b["size"]:
            yield "size_disagreement"
        if state == "absent" and a["activity"] != counters:
            yield "changed_work_without_product"


def classify(predictions, rows):
    require(list(predictions) == list(rows), "changed assignment or order")
    for i, (k, v) in enumerate(rows.items()):
        a, b = [v[m] for m in separator.ARMS]
        p = predictions[k]
        yield k, dict(ordinal=i, label=p["label"], state=observed(b), movement=movement(a, b),
                      discrepancies=list(check(p, a, b)))


def summarize(keys, facts, rows):
    names = list(keys)
    histogram = {field: Counter(facts[k][field] for k in names) for field in ("state", "movement", "label")}
    states = Counter(facts[k]["label"] + "/" + facts[k]["state"] for k in names)
    movement_by_state = Counter(facts[k]["state"] + "/" + facts[k]["movement"] for k in names)
    transitions = Counter()
    assigned = {m: Counter() for m in separator.ARMS}
    exact = {m: Counter() for m in separator.ARMS}
    joint = 0
    extrema = {field: [] for field in WORK}
    for k in names:
        a, b = [rows[k][m] for m in separator.ARMS]
        transitions[a["status"] + "/" + b["status"]] += 1
        for m in separator.ARMS:
            assigned[m].update(rows[k][m]["activity"])
        if not jointly_exact(a, b):
            continue
        joint += 1
        for m in separator.ARMS:
            exact[m].update(rows[k][m]["activity"])
        for field in WORK:
            delta = b["activity"][field] - a["activity"][field]
            if delta:
                extrema[field].append((delta, facts[k]["ordinal"]))
    changes = {}
    for field, values in extrema.items():
        by_delta = sorted(values, key=lambda pair: (-pair[0], pair[1]))
        changes[field] = dict(largest_increases=[v for v in by_delta if v[0] > 0][:3],
                              increased=sum(v[0] > 0 for v in by_delta),
                              decreased=sum(v[0] < 0 for v in by_delta))
    return dict(assigned=len(names), jointly_exact=joint, prediction_observed=states, outcomes=transitions,
                movement_by_state=movement_by_state,
                assigned_counters=assigned, common_counters=exact, common_changes=changes, **histogram)


def cohorts_by_field(facts):
    return {field + "_" + name: [k for k, v in facts.items() if v[field] == name]
            for field in ("state", "label") for name in sorted({v[field] for v in facts.values()})}


def report(folder, direct):
    receipt, record, rows = compare.read(folder)
    controls, _ = compare.compare(folder, direct)
    facts = dict(classify(signatures(record), rows))
    keys = record["assignment"]
    cohorts = {name: record[name] for name in ("assignment", "focus", "comparison", "controls")}
    for i, arm in enumerate(separator.ARMS):
        cohorts[arm + "_first"] = keys[i::2]
    for family in sorted({k.split("/")[0] for k in keys}):
        cohorts[family] = [k for k in keys if k.startswith(family + "/")]
    cohorts.update(cohorts_by_field(facts))
    return dict(format="separator-activation-audit-v1", receipt=receipt, assignment_sha256=PIN,
                comparison_sha256=digest(canonical(controls)),
                strict_all_thirteen=controls["strict_all_thirteen"],
                calibrated_block=compare.blocked(controls),
                discrepancies={v["ordinal"]: v["discrepancies"] for v in facts.values() if v["discrepancies"]},
                cohorts={name: summarize(members, facts, rows) for name, members in cohorts.items()},
                assignments=list(facts.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("direct", type=Path, nargs="?", default=java.EVIDENCE)
    args = cli.parse_args()
    result = report(args.folder, args.direct)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(bool(result["discrepancies"]) or result["calibrated_block"]))
