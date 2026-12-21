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


def rows():
    products()
    return calibrated(load("wd-output-limits/calibrated.json"))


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
