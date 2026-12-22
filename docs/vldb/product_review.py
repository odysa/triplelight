"""Recheck the same sealed product captures against separately registered independent lengths."""

import argparse
from collections import Counter
from pathlib import Path

from . import guarded_capture, guarded_scope, guarded_score, product_capture, product_reference, product_score
from .terminal_products import jobs
from factor_compressed_receipts import read
from factor_compressed_trials import order
from factor_diagnostic import encoded, write
from factor_scope import digest, require

PIN = "ab91856bce2a660f92ff28d3203fb94d7b27d60e52eb4b8ddee4270057e67c33"


def verdict(row, reference):
    if "number" not in row:
        require(row["status"] != "ok")
        return row["status"]
    require(row["status"] == "ok" and row["shutdown"] == "complete")
    if reference is None:
        return "unverified"
    return product_score.compare(row, reference)


def paired(items, rows, modes, values):
    outcomes = {mode: Counter() for mode in modes}
    routes = {mode: Counter() for mode in modes}
    transitions, comparisons = Counter(), Counter()
    for p in items:
        before, after = cells = [rows[p.query, m] for m in modes]
        left, right = results = [verdict(r, values.get(p.key)) for r in cells]
        for mode, row, result in zip(modes, cells, results, strict=True):
            outcomes[mode][result] += 1
            routes[mode][row["route"]] += 1
        transitions[f"{left} to {right}"] += 1
        if "number" not in before or "number" not in after:
            comparisons["incomplete"] += 1
        else:
            comparisons["same" if before["number"] == after["number"] else "different"] += 1
    return dict(assigned=len(items), outcomes=outcomes, routes=routes,
                transitions=transitions, paired_scalars=comparisons)


def origin(key, old, independent):
    if key in old:
        require(old[key] == independent.get(key))
        return "prior"
    return "supplement" if key in independent else "unknown"


def assess(items, rows, modes, old, independent):
    def split(label):
        grouped = {}
        for p in items:
            grouped.setdefault(label(p), []).append(p)
        return {k: paired(part, rows, modes, independent) for k, part in grouped.items()}

    return dict(all=paired(items, rows, modes, independent),
                origins=split(lambda p: origin(p.key, old, independent)),
                tiers=split(lambda p: p.tier),
                bands=split(lambda p: product_reference.band(independent.get(p.key))))


def checked(folder, original, identity, items, modes, scorer, prior, header, values):
    basis = encoded(dict(original, independent_sources=header))
    require(identity.read_bytes() == basis)
    records = {}
    for i, (_, mode, item) in enumerate(order(items, modes)):
        path = folder / f"{i:03}"
        proof = read(path.with_suffix(".json"))
        row = scorer(path, proof, item, mode)
        if "number" in row:
            require(type(proof["reply"].get("id_rows")) is int and proof["reply"]["id_rows"] == 1)
        records[item.query, mode] = row
    require(len(records) == len(items) * len(modes))
    require(digest(encoded(list(records.values()))) == original["receipts"])
    return dict(original=digest(basis), receipts=original["receipts"], archive=original["archive"],
                references=digest(encoded([(p.key, values.get(p.key)) for p in items])),
                **assess(items, records, modes, prior, values))


def review(args):
    frozen, values = product_reference.freeze(args.checkout)
    require(digest(encoded(frozen)) == PIN and encoded(frozen) == args.plan.read_bytes())
    prior, header = product_score.reconcile(args.checkout, {})
    single = jobs(args.checkout)
    stars = list(guarded_scope.requests(args.checkout))
    earlier = guarded_capture.previous(args.terminal, args.rematch)
    old_a = product_score.reduce(args.terminal, single, prior)
    old_b = guarded_score.reduce(args.guarded, stars, earlier, prior)
    panels = {
        "terminal": checked(args.terminal, old_a, args.terminal_report, single, product_capture.CONTROLS,
                            product_score.score, prior, header, values),
        "guarded": checked(args.guarded, old_b, args.guarded_report, stars, guarded_capture.MODES,
                           guarded_score.score, prior, header, values),
    }
    for name, result in panels.items():
        counts = {band: row["assigned"] for band, row in result["bands"].items()}
        require(counts == frozen["panels"][name]["overall"]["bands"])
    return dict(registration=PIN, panels=panels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for tag in ("checkout", "plan", "terminal", "rematch", "guarded", "terminal_report", "guarded_report", "output"):
        parser.add_argument(tag, type=Path)
    arguments = parser.parse_args()
    write(arguments.output, review(arguments))
