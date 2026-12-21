"""Derive row lower bounds before comparing with any engine or later count receipt."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

from . import grammar, optional, separator, shapes, transfer
from ..cardinality import acquire, report
from ..cardinality.capture import canonical
from ..rescore import RESULTS
from audit_pack import LIMITS, parse, require
from factor_scope import MANIFEST, pinned
from prepare import digest

EVIDENCE = RESULTS / "wd-injection-bounds"
SHAPE = "0fd5d6c64e59545973ff5b0088ce74ac92e47b7c3f5087044402545748400ed6"
CAP = LIMITS["max_rows"]
PRIMARY = ("domain", "direct", "paths", "optional", "partition", "product", "combined")
EXTRA = ("lifts", "separator", "best")
LAYERS = PRIMARY + EXTRA


def corpus(root):
    checks = (EVIDENCE / "shape.json").read_bytes()
    companion = parse(checks)
    require(companion["dependency"] == acquire.java.PIN and companion["reader_sha256"] == digest(shapes.CHECKER.read_bytes()),
            "parser dependency changed")
    letters = [digest(shapes.encode(q)) for q in pinned(root)]
    require(digest("".join(s + "\n" for s in letters).encode()) == SHAPE == companion["syntax_sha256"],
            "syntax reader disagreement")
    return grammar.corpus(root), digest(checks)


def inputs():
    _, exact, lower, pins = report.anchors()
    sizes = {key: n for key, (_, n) in exact.items()}
    methods = {key: source for key, (source, _) in exact.items()}
    for key in lower:
        require(key not in sizes or sizes[key] > CAP, "threshold conflict")
        sizes.setdefault(key, CAP + 1)
        methods.setdefault(key, "jena_row_threshold")
    require((len(exact), len(lower), len(sizes)) == (1248, 816, 2064), "changed independent anchor set")
    return exact, sizes, methods, pins


def measured(index, key, branches):
    values = index.derive(key, branches)
    amplified = []
    refined = []
    for branch in branches:
        proof = index.solve(key, branch)["combined"]
        lifted, _, _ = optional.lifts(index, key, branch, maximum=2)
        join = separator.solve(index, branch, key, maximum=6)
        amplified.append(transfer.best(proof, lifted))
        refined.append(transfer.best(proof, join))
    values.update(lifts=transfer.plus(amplified, "alternative"),
                  separator=transfer.plus(refined, "alternative"))
    values["best"] = transfer.best(values["lifts"], values["separator"])
    return values


def trace(bound):
    if bound.method == "witness":
        label, proof = bound.sources
        mapping = [[x.hex(), y.hex()] for x, y in proof.terms]
        return [label, bound.lower, proof.selected, mapping]
    return [bound.method, bound.lower, [trace(child) for child in bound.sources]]


def summarize(targets, table, label):
    subset = {k: table[k][label] for k in targets}
    over = {k: v for k, v in subset.items() if v.lower > CAP}
    return dict(assigned=len(subset), positive=sum(v.lower > 0 for v in subset.values()),
                above=len(over), family=Counter(k.split("/")[0] for k in over),
                operation=Counter(v.method for v in over.values()),
                over_sha256=digest(canonical(sorted(over))))


def progress(rows, before, after):
    pairs = [(v[before].lower, v[after].lower) for v in rows.values()]
    return dict(improved=sum(b > a for a, b in pairs), lower=sum(b < a for a, b in pairs),
                additional=sum(a <= CAP < b for a, b in pairs))


def nested(queries):
    nested = {k: v[0] for k, v in queries.items() if any(child.optional for child in v[0].optional)}
    risk = [k for k, group in nested.items() if any(grammar.exposed(group))]
    return dict(nested=len(nested), nested_sha256=digest(canonical(sorted(nested))),
                possible_scope_conflicts=len(risk), exposure_sha256=digest(canonical(sorted(risk))))


def solve(root):
    queries, syntax = corpus(root)
    exact, sizes, methods, pins = inputs()
    graph = acquire.registration()["graph"]
    index = transfer.Index(queries, sizes, graph)
    trials, missing, violations = {}, {}, []
    totals = Counter()
    commitment = sha256()
    for key, branches in queries.items():
        row = measured(index, key, branches)
        commitment.update(canonical([key, {name: trace(proof) for name, proof in row.items()}]))
        for label, proof in row.items():
            require(key not in proof.labels, "circular proof")
            if key in exact and proof.lower:
                totals[label] += 1
                if proof.lower > exact[key][1]:
                    violations.append([key, label, proof.lower, exact[key][1]])
        if key not in sizes:
            missing[key] = row
        trials[key] = row
    panel = {label: summarize(missing, trials, label) for label in LAYERS}
    contrasts = {name: progress(missing, "combined", name) for name in EXTRA}
    source = Counter(methods.get(name, name) for key in missing if trials[key]["best"].lower > CAP
                     for name in trials[key]["best"].labels)
    base = sum(n > CAP for n in sizes.values())
    report_data = dict(format="wd-variable-onto-v1", manifest=MANIFEST, syntax_sha256=syntax,
                       ref=pins, registration=acquire.PIN, ceiling=CAP, original=len(trials),
                       nested=nested(queries), exact=len(exact), known=len(sizes), certified=base,
                       initial_unknown=len(missing), direct_sources=len(index.direct_sources),
                       path_sources=len(index.path_sources), prior_only=True, extra_checks=contrasts,
                       lower_bounds=panel, witness_uses=source, exact_controls=totals,
                       violations=len(violations), disputes_sha256=digest(canonical(violations)),
                       proof_sha256=commitment.hexdigest(), certified_with_injections=base + panel["best"]["above"])
    return report_data, missing, violations, methods


def private(target, missing, violations, methods):
    items = {}
    for key, row in missing.items():
        values = {name: value.lower for name, value in row.items()}
        proof = row["best"]
        items[key] = dict(bounds=values, sources={s: methods.get(s, "graph") for s in set(proof.labels)},
                          witness_sha256=digest(canonical(trace(proof))))
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(canonical(dict(items=items, violations=violations)))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    args.add_argument("--private", type=Path)
    options = args.parse_args()
    record, results, disputes, prior = solve(options.source)
    if options.private:
        private(options.private, results, disputes, prior)
    print(json.dumps(record, sort_keys=True, indent=2))
    raise SystemExit(int(bool(disputes)))
