"""Check independently typed controls before auditing counts without a typed answer."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, comparison, java, report
from .capture import canonical
from audit_pack import LIMITS, require
from prepare import digest


def controls(batch, keys, ordinary):
    """Assess only a predetermined roster. A refusal is neither a match nor a mismatch."""
    counts = Counter()
    differences = []
    for k in keys:
        row = batch[k]
        reference = ordinary[k][1][0]
        if row["rows"] is None:
            counts[row["status"]] += 1
        elif row["rows"] == reference:
            counts["match"] += 1
        else:
            counts["different"] += 1
            differences.append((k, row["rows"], reference))
    return dict(assigned=len(keys), statuses=counts, differences=differences)


def inspect(folder):
    registered = acquire.registration()
    receipt, stages = comparison.collect(folder, registered)
    ordinary, exact, thresholds, prior = report.anchors()
    roster = registered["controls"]
    require(len(roster) == len(set(roster)) == 14 and set(roster) <= ordinary.keys(),
            "missing independent controls")
    checked = {name: controls(batch, roster, ordinary) for name, batch in stages.items()}
    expected = {"scan": {"stars"}, "join": {"stars", "leaf_join", "arm_join"}}
    for name, allowed in expected.items():
        eligible = [k for k in roster if registered["shapes"][k][0] in allowed]
        checked[name]["syntactically_supported"] = controls(stages[name], eligible, ordinary)
    # Preserve the broader prior exact and threshold evidence independently of
    # the selected controls. Python integers retain arbitrary-precision products.
    intersections = {}
    disputes = []
    limit = LIMITS["max_rows"]
    for name, batch in stages.items():
        count = Counter()
        for key, row in batch.items():
            n = row["rows"]
            if n is None:
                continue
            count["available"] += 1
            count["above"] += n > limit
            if key in exact:
                count["prior_exact"] += 1
                count["prior_typed"] += key in ordinary
                if n != exact[key][1]:
                    disputes.append((key, name, "exact", n, exact[key][1]))
            if key in thresholds:
                count["prior_threshold"] += 1
                if n <= limit:
                    disputes.append((key, name, "threshold", n, limit + 1))
        intersections[name] = count
    answers, duplicates, conflicts = comparison.combine(stages)
    families = {}
    for family in acquire.plan.FAMILIES:
        keys = [k for k in acquire.plan.DIRECT if k.startswith(family + "/")]
        numbers = {k: answers[k][1] for k in keys if k in answers}
        unknown = {k: n for k, n in numbers.items() if k not in exact and k not in thresholds}
        families[family] = dict(assigned=len(keys), exact=len(numbers), missing=len(keys) - len(numbers),
                                over=sum(n > limit for n in numbers.values()),
                                empty=sum(n == 0 for n in numbers.values()),
                                new_sizes=sum(k not in exact for k in numbers),
                                new_from_threshold=sum(k in thresholds and k not in exact for k in numbers),
                                prior_unknown=len(unknown), new_crossings=sum(n > limit for n in unknown.values()),
                                max_bits=max((n.bit_length() for n in numbers.values()), default=0))
    return dict(format="wd-direct-controls-v1", receipt=receipt, prior=prior, controls=checked,
                stage_intersections=intersections, disputes=disputes, method_overlap=duplicates,
                method_differences=conflicts, families=families,
                all_sizes_sha256=digest(canonical({k: n for k, (_, n) in answers.items()})))


def conflicts(data):
    if data["disputes"] or data["method_differences"]:
        return True
    for stage, supported in (("scan", 6), ("join", 13)):
        item = data["controls"][stage]
        eligible = item["syntactically_supported"]
        if (item["differences"] or eligible["assigned"] != supported
                or eligible["statuses"] != {"match": supported}):
            return True
    return False


def counts(folder):
    """Strict reference consumer for subsequent, separately labeled checks."""
    checked = inspect(folder)
    require(not conflicts(checked), "unresolved reference conflict")
    receipt, stages = comparison.collect(folder, acquire.registration())
    require(receipt == checked["receipt"], "changed after checking")
    answers = comparison.combine(stages)[0]
    return {key: n for key, (_, n) in answers.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=java.EVIDENCE)
    result = inspect(parser.parse_args().folder)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(int(conflicts(result)))
