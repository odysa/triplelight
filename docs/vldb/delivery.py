"""Partition WDBench by evidence, independently of the worker stop reason."""

from collections import Counter
import json
from pathlib import Path

from .role_costs import require


RESULTS = Path(__file__).resolve().parents[2] / "bench/results"


def load(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def partition(labels, verified):
    labels = Counter(labels)
    independent = labels["prior"] + labels["independent_update"]
    additional = labels["refusal"] + labels["control"]
    remaining = labels["unresolved"] + labels["within_rows"] - verified
    require(labels["within_rows"] >= verified, "more completions than under-cap witnesses")
    parts = (verified, independent, additional, labels["blank"], remaining)
    require(sum(parts) == sum(labels.values()), "unclassified evidence")
    return parts


def coverage(data):
    corpus, runs = data["corpus"], data["attempts"]
    require(data["row_limit"] == 100000 and not data["agreement"]["conflicts"], "row rule")
    require(corpus["assigned"] == data["agreement"]["cases"] == 2658, "assignment")
    expected = {f"full-{worker}-{mode}-{arm}" for mode in ("ids", "http")
                for worker, arm in (("crj1", "meeting"), ("crjmain", "base"))}
    require(runs.keys() == expected, "control and meeting on both interfaces")
    verified, refused = set(), set()
    for name, run in runs.items():
        statuses = run["statuses"]
        require(run["assigned"] == 2658 and not run["disputes"], name)
        require(all(type(n) is int and n >= 0 for row in statuses.values() for n in row.values()),
                "invalid status count")
        observed = sum(map(Counter, statuses.values()), Counter())
        require(observed == corpus["reasons"] and sum(observed.values()) == 2658, name)
        require(set(statuses["ok"]) == {"within_rows"}, name)
        verified.add(statuses["ok"]["within_rows"])
        if name.endswith("-meeting"):
            refused.add(partition(statuses["memory_limit"], 0))
    require(verified == {1211} and len(refused) == 1, "different comparison cohorts")
    memory = refused.pop()
    require(sum(memory) == 752, "different meeting refusal count")
    all_cases = partition(corpus["reasons"], verified.pop())
    _, independent, additional, blanks, other = all_cases
    require(corpus["independent_excluded"] == independent, "independent union")
    require(corpus["combined_excluded"] == independent + additional, "conditional union")
    for level, count in (("independent", 2658 - independent), ("combined", 1211 + other + blanks)):
        require(corpus[f"{level}_delivery_ceiling"] == count, level)
        require(corpus[f"{level}_comparison_ceiling"] == count - blanks, level)
    return (("Assigned", all_cases), ("Memory", memory))


def calibrated(data):
    require(data["agreement"]["exact_inputs"].get("subject") == 1148 and
            data["agreement"]["exact_inputs"].get("calibrated") == 44 and
            "extended" not in data["agreement"]["exact_inputs"], "post-primary tier")
    require(data["evidence"]["calibrated"]["prior"] ==
            {"exact": 7, "threshold": 19, "unknown": 18}, "changed overlap")
    require(data["evidence"]["calibrated"]["parent"] ==
            "fa7dbefcf743fcba75965ac2445819429d071f115de6a9ece08b9252bc99b202",
            "changed subject ledger")
    return coverage(data)


def paths(packet):
    """Keep the higher-heap path diagnostic separate and reconcile every prior overlap."""
    data = packet["cumulative"]
    tiers = (("primary", 230, 23), ("repeat", 69, 1), ("secondary", 85, 0))
    inputs = data["agreement"]["exact_inputs"]
    require(inputs["extended"] == 2 and inputs["calibrated"] == 44 and inputs["subject"] == 1148,
            "different direct evidence")
    require(set(packet["stages"]) == {k for k, _, _ in tiers}, "different path cohort")
    parent = "ec0932700d1a1cbc6d8ce6d5407b5fbc51f165656b3fbd60b256b1c9e6d79862"
    lower = 1139
    for name, size, controls in tiers:
        status = packet["stages"][name]
        source = data["evidence"]["path_"+name]
        receipt = source["receipt"]
        require(source["parent"] == parent and source["examined"] == size == inputs["path_"+name],
                "different path stage or overlap")
        require(receipt["diagnostic"] is True and receipt["controls"] == controls
                and receipt["failed_heap_credit"] == 0, "incorrect path calibration")
        require(receipt["capture"] ==
                "cb91d613316d357e3c4b60085fa52c1ff8dae64e501ba6b775f84b4bc47c75e5", "path capture")
        prior = source["prior"]
        upper = status["corpus"]["independent_excluded"]
        require(sum(prior.values()) == size and 0 <= upper-lower <= prior["unknown"],
                "double-counted paths")
        lower, parent = upper, status["summary"]
    require(status["corpus"] == data["corpus"] and status["delivery"] == data["delivery"]["all"],
            "inconsistent cumulative thresholds")
    refusals = {k: run["statuses"]["memory_limit"] for k, run in data["attempts"].items()
                if k.endswith("-meeting")}
    require(status["refusals"] == refusals, "changed memory cohorts")
    full = status["delivery"]
    exact, bound = full["exact"], full["threshold"]
    require(exact["checked"] + bound["checked"] + full["unresolved"] == 2658 and
            exact["row_cap"] + bound["row_cap"] == lower, "changed threshold accounting")
    return coverage(data)


def products():
    reference = load("optional-hdt/products.json")
    report = load("optional-hdt/report.json")
    require(reference["row_limit"] == 100000, "same delivery rule")
    require(sum(part["assigned"] for part in report["groups"].values()) == 47, "mirrors")
    for key, batch in report["groups"].items():
        n = batch["assigned"]
        require(reference["groups"][key]["checked"] == n, key)
        require(len(batch["workers"]) == 9, key)
        require(all(row == {"match": n} for row in batch["workers"].values()), key)
    open_group = reference["groups"]["open"]
    require(open_group["above_row_limit"] == open_group["disconnected"] == 7, "products")
    require(open_group["both_fit_but_product_exceeds"] == 1, "coupled overflow")
    require((open_group["component_rows"], open_group["output_rows"]) ==
            (82508043, 744927942087), "component expansion")


def advanced(paths_data, formulas, dependent):
    """Reconcile the later lower bounds without promoting an earlier refusal."""
    before = paths(paths_data)
    exact, final = formulas["cumulative"], dependent["cumulative"]
    old = paths_data["cumulative"]
    via = formulas["projected"]
    for parent, child in ((old, exact), (exact, final)):
        require(all(child["evidence"][k] == value for k, value in parent["evidence"].items()),
                "replaced earlier evidence")
    proofs = exact["evidence"]
    path, product = proofs["path_formula"], proofs["factor_identities"]
    require(path["parent"] == paths_data["stages"]["secondary"]["summary"] and
            product["parent"] == via["summary"] and via["corpus"] == old["corpus"],
            "different predecessor")
    require(path["prior"] == {"threshold": 5} and path["outcomes"] == {"above": 5} and
            product["prior"] == {"threshold": 2, "unknown": 1} and
            product["outcomes"] == {"above": 3}, "symbolic overlap")
    exposure = dependent["classified"]["exposure"]
    changes = dependent["classified"]["transitions"]
    n = changes["unresolved to independent_update"]
    prior = changes["independent_update to independent_update"] + changes["prior to prior"]
    require(sum(changes.values()) == 73 and prior == exposure["already_over"] == 17 and
            n == exposure["new_local"] + exposure["new_wildcard"] == 52 and
            final["evidence"]["wildcard_floor"]["prior"]["unresolved"] == n,
            "dependent OPTIONAL overlap")
    for data, additions in ((exact, 1), (final, 1+n)):
        current = coverage(data)
        for (_, (typed, over, extra, blank, other)), (_, row) in zip(before, current, strict=True):
            require(row == (typed, over+additions, extra, blank, other-additions),
                    "misplaced exclusion")
        a = data["delivery"]["all"]
        require(a["exact"]["checked"] + a["threshold"]["checked"] + a["unresolved"] == 2658 and
                a["exact"]["row_cap"] + a["threshold"]["row_cap"] == current[0][1][1],
                "unbalanced evidence")
    return current


def rows():
    products()
    return advanced(*(load("wd-output-limits/" + name + ".json")
                      for name in ("paths-extended", "path-equalities", "wildcard")))

def description():
    for label, values in rows():
        yield [label, *(f"{n:,}" for n in values)]


def graphic():
    for y, (label, values) in zip((8, 0), rows(), strict=True):
        n = sum(values)
        print(r"\deliveryrow{%d}{%s}{%s}" % (y, label, f"{n:,}"))
        start = 0
        for i, value in enumerate(values):
            print(r"\segment{%d}{%d}{%.6f}{%.6f}{%s}" %
                  (y, i, 65 * start / n, 65 * (start + value) / n, f"{value:,}"))
            start += value


if __name__ == "__main__":
    graphic()
