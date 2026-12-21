"""Output bounds for the SELECTs, using only their pinned syntax and independent lengths."""

import argparse
from collections import Counter
from pathlib import Path
import re

from factor_compressed_receipts import read
from factor_compressed_trials import TIERS
from factor_diagnostic import write
from factor_hdt_capture import choose
from factor_hdt_oracle import BYTE_LIMIT, ROW_LIMIT
from factor_hdt_verified import replies
from factor_scope import RECEIPTS, digest, parse, require, variables


def array_floor(n, required):
    """UTF-8 bytes for a bindings array, dropping all term content and optional-only slots."""
    require(type(n) is int and n >= 0 and required)
    require(all(re.fullmatch(r"x[0-9]+", v) for v in required))
    return 2 if n == 0 else 1 + n * (2 + sum(29 + len(v) for v in set(required)))


def fixed_width(n, columns):
    """One full solution buffer under the explicit executor Row pricing convention."""
    require(type(n) is int and n >= 0 and columns and len(columns) == len(set(columns)))
    return n * (24 + 8 * len(columns))


def classify(rows, syntax, buffer, limits):
    names = ("rows", "json", "row_buffer")
    exceeded = [name for name, n, cap in zip(names, (rows, syntax, buffer), limits, strict=True) if n > cap]
    return "+".join(exceeded) or "no_exclusion"


def bounds(item, result, bag, limits):
    if result["status"] != "ok":
        return "unavailable", Counter()
    left, _ = parse(item.query)
    mandatory = {v[1:].decode("ascii") for atom in left for v in variables(atom)}
    require(mandatory <= set(item.variables))
    count = result["count"]
    syntax = array_floor(count, mandatory)
    model = fixed_width(count, item.variables)
    has_bag = result["bag_status"] == "ok"
    require(has_bag == bag.is_file())
    if has_bag:
        require(bag.stat().st_size >= syntax)
        rows = read(bag)["results"]["bindings"]
        require(len(rows) == count and all(mandatory <= row.keys() for row in rows))
    measured = Counter(checked=1, full_bags=int(has_bag), rows=count, json_minimum=syntax,
                       row_buffer_price=model, exceeds_rows=int(count > limits[0]),
                       exceeds_json=int(syntax > limits[1]), exceeds_row_budget=int(model > limits[2]))
    return classify(count, syntax, model, limits), measured


def reduce(checkout, receipts, private, report):
    targets = list(choose(checkout, receipts))
    data, identity = replies(private, targets)
    require(identity == read(report)["private"])
    return dict(reference=digest(report.read_bytes()), **audit(targets, data, receipts, private))


def audit(targets, data, receipts, private):
    original = receipts / "sweep7-ids.json"
    require(digest(original.read_bytes()) == RECEIPTS[original.name])
    baseline = read(original)
    caps = (baseline["limits"]["max_rows"], baseline["limits"]["max_bytes"],
            baseline["budgets"]["memory_mib"] << 20)
    require(caps == (ROW_LIMIT, BYTE_LIMIT, 1 << 30))
    groups = {key: dict(categories=Counter(), observations=Counter()) for key in TIERS}
    for i, item in enumerate(targets):
        bag = private / "responses" / f"{i}.bag"
        category, recorded = bounds(item, data[item.query], bag, caps)
        tier = groups[item.tier]
        tier["categories"][category] += 1
        tier["observations"].update(recorded)
    for group in groups.values():
        classes = group["categories"]
        require(sum(classes.values()) == classes["unavailable"] + group["observations"]["checked"])
    return dict(row_limit=caps[0], byte_limit=caps[1],
                memory_limit=caps[2], groups=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("queries", "receipts", "private", "report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, reduce(args.queries, args.receipts, args.private, args.report))
