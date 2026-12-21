"""Reprice the archived path exclusions using only the pinned graph domain and nullable syntax."""

import argparse
from collections import Counter
from dataclasses import replace
from pathlib import Path

from . import archived, columns, costs, identity, identity_check, reference, union
from audit_pack import parse, require
import corpus_memory
from factor_diagnostic import encoded, write
from factor_scope import MANIFEST, digest, pinned

CHECK = "126c1ff7dd0d2ef606f249fae0330359e451adef43a7e4d7587a85f1a6677b3f"


def verify_syntax(selection):
    raw = columns.SYNTAX.with_name("identity-check.json").read_bytes()
    require(digest(raw) == CHECK, "syntax reference changed")
    goals = parse(raw)
    cases = [q.query for q in selection]
    require(goals["reader"] == digest(identity_check.JAVA.read_bytes())
            and goals["evaluator"] == digest(identity_check.RUNNER.read_bytes()), "program sources changed")
    require(goals["manifest"] == MANIFEST and goals["frozen"] == len(cases)
            and goals["syntax"] == digest(identity_check.signs(cases)), "changed path certificate")
    fixtures = [q for q, _ in identity_check.samples()]
    require(goals["combined"] == digest(identity_check.signs(cases + fixtures)), "fixture signature")
    for group in goals["fixture"].values():
        require(group["assigned"] == len(fixtures) and group["status"] == {"verified": len(fixtures)},
                "missing ARQ checks")


def bounds(checkout):
    cases = pinned(checkout)
    layout = columns.frozen(cases)
    selection = [c for c in cases if c.category in ("paths", "c2rpqs")]
    verify_syntax(selection)
    domain, _ = corpus_memory.references()
    cases_by_family = Counter()
    eligible = Counter()
    weights, floors = Counter(), Counter()
    values = {}
    for c in selection:
        cases_by_family[c.category] += 1
        rule = identity.parse(c.query)
        if rule.edges:
            n = rule.lower(domain)
            values[c.key] = n
            eligible[c.category] += 1
            weights[rule.weight()] += 1
            floors.update(costs.width(layout[c.key]).price(n))
    return values, dict(domain=domain, graph=corpus_memory.REFERENCE["crj-closed/oversize-hdt"], syntax=CHECK,
                        considered=cases_by_family, eligible=eligible, weights=sorted(weights.items()), floors=floors,
                        fingerprint=digest(encoded(list(values.items()))))


def add(sources, claims, evidence, *, name="identity"):
    """An exact reference must dominate the proof itself, even when both exceed the output cap."""
    require(claims.keys() <= set(sources.keys), "unknown target")
    proofs, _ = reference.reconcile(sources.keys, sources.batches, sources.thresholds)
    labels, _, _ = union.partitions(sources, proofs)
    exposure = Counter()
    additions = set()
    for key, n in claims.items():
        require(type(n) is int and n > 0 and labels[key] != "conflict", "bad lower bound or conflicted target")
        require(proofs[key].exact is None or proofs[key].exact >= n, "lower bound exceeds the independent count")
        probe = sources.probes.get(key)
        require(probe is None or not probe.exact or probe.lower >= n, "lower bound exceeds the exact index proof")
        exposure[labels[key]] += 1
        if n > costs.ROWS:
            additions.add(key)
    require(name not in sources.evidence, "duplicate bound name")
    recorded = dict(evidence, prior=exposure)
    return replace(sources, thresholds=sources.thresholds | additions,
                   evidence={**sources.evidence, name: recorded})


def replay(checkout):
    values, summary = bounds(checkout)
    return union.summarize(add(archived.inputs(checkout), values, summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, replay(args.checkout))
