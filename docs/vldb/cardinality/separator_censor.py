"""Sharp work-class possibilities for independent right-censored integer counters."""
from collections import Counter
from itertools import combinations, product

from . import separator, separator_observed as observed
from audit_pack import require

CLASSES = ("less", "equal", "mixed", "more")
VALUE = dict(less=1, more=-1, mixed=0, equal=0)


def signs(x, y, *, first_open, second_open):
    """Possible signs of completed y minus x. An open coordinate has no upper bound."""
    choices = []
    if first_open or y < x:
        choices.append(-1)
    if (first_open or y <= x) and (second_open or x <= y):
        choices.append(0)
    if second_open or x < y:
        choices.append(1)
    return choices


def mode(delta):
    lower, higher = min(delta), max(delta)
    if lower == higher == 0:
        return "equal"
    if lower < 0 < higher:
        return "mixed"
    return "less" if lower < 0 else "more"


def possible(a, b):
    """A Cartesian relaxation. No claim that an arbitrary tail can run on the graph."""
    require(all(v["status"] in separator.FAILED | {"count"} for v in (a, b)), "unsupported work status")
    directions = [signs(a["activity"][k], b["activity"][k],
                        first_open=a["size"] is None, second_open=b["size"] is None)
                  for k in observed.WORK]
    classes = {mode(d) for d in product(*directions)}
    return tuple(c for c in CLASSES if c in classes)


def region(cases):
    """All subset intervals together characterize feasible class histograms."""
    require(all(group and set(group) <= set(CLASSES) for group in cases), "invalid class set")
    groups = [set(g) for g in cases]
    limits = {}
    for size in range(1, len(CLASSES) + 1):
        for labels in combinations(CLASSES, size):
            subset = set(labels)
            minimum = sum(g <= subset for g in groups)
            maximum = sum(not g.isdisjoint(subset) for g in groups)
            limits["/".join(labels)] = [minimum, maximum]
    margins = [[VALUE[v] for v in group] for group in groups]
    return dict(cases=len(cases), options=Counter("/".join(group) for group in cases),
                subsets=limits, net_less_minus_more=[sum(map(min, margins)), sum(map(max, margins))])


def violations(arm):
    data = arm["activity"]
    status = arm["status"]
    if status in separator.REFUSED:
        if any(data.values()):
            yield "work_on_rejection"
        return
    if status == "plans":
        preflight = {"plans", "product_nodes", "searches"}
        if data["plans"] != separator.LIMITS["plans"] or data["searches"] > separator.LIMITS["triples"] or any(
                n for k, n in data.items() if k not in preflight):
            yield "bad_compile_limit"
        return
    if not data["plans"] or not data["calls"]:
        yield "missing_evaluation"
    excess = sum(max(0, data[k] - separator.LIMITS[k]) for k in observed.WORK)
    if excess > 1 or (status == "work" and not excess) or (status == "count" and excess):
        yield "wrong_work_boundary"


def no_product(label, b):
    """An in-progress compilation could yet create a product."""
    return label == "none" or observed.observed(b) == "absent"


def prefix_checks(a, b):
    """Two executions of one deterministic program must expose ordered prefixes."""
    x, y = a["activity"], b["activity"]
    if x["plans"] != y["plans"] or y["product_nodes"]:
        yield "different_compilers"
    statuses = {a["status"], b["status"]}
    if "plans" in statuses:
        if statuses != {"plans"} or x != y:
            yield "different_plan_limit"
        return
    first_at_most = all(x[k] <= y[k] for k in separator.MEASURES)
    second_at_most = all(y[k] <= x[k] for k in separator.MEASURES)
    if not (first_at_most or second_at_most):
        yield "incomparable_prefixes"
    if "timeout" not in statuses:
        if len(statuses) != 1 or x != y:
            yield "different_termination"
    if a["status"] != "timeout" and not second_at_most:
        yield "past_single_stop"
    if b["status"] != "timeout" and not first_at_most:
        yield "past_split_stop"


def cell(i, prediction, pair):
    a, b = [pair[name] for name in separator.ARMS]
    issues = list(observed.check(prediction, a, b))
    for name in separator.ARMS:
        issues.extend(name + "/" + reason for reason in violations(pair[name]))
    statuses = a["status"] + "/" + b["status"]
    event = dict(ordinal=i, statuses=statuses, discrepancies=issues)
    if any(v["status"] in separator.REFUSED for v in (a, b)):
        if a["status"] != b["status"]:
            issues.append("different_grammar")
        return dict(event, partition="unsupported")
    if observed.movement(a, b) == "disputed":
        return dict(event, partition="disputed")
    raw = possible(a, b)
    linked = no_product(prediction["label"], b)
    if linked:
        issues.extend(prefix_checks(a, b))
        if "equal" not in raw:
            issues.append("equality_infeasible")
    kind = "common" if observed.jointly_exact(a, b) else "censored"
    return dict(event, partition=kind, independent=raw, linked=linked,
                stable=("equal",) if linked and not issues else raw)


def combine(cells):
    valid = [v for v in cells if v["partition"] in ("common", "censored") and not v["discrepancies"]]
    return dict(assigned=len(cells), partitions=Counter(v["partition"] for v in cells),
                outcomes=Counter(v["statuses"] for v in cells), linked=sum(v["linked"] for v in valid),
                linked_censored=sum(v["linked"] and v["partition"] == "censored" for v in valid),
                independent=region([v["independent"] for v in valid]),
                stable=region([v["stable"] for v in valid]))
