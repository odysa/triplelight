"""Reconcile newly verified lengths with every prior proof on the same original assignments."""

from collections import Counter
from dataclasses import replace

from . import archived, columns, costs, identity_report, injection_report, reference, union
from audit_pack import require
from factor_diagnostic import encoded
from factor_scope import pinned
from prepare import digest

INJECTION = "b56a00f44af09cc778460e65c235d2bb5fa91696e5869893450da43c5d075fee"


def layout(checkout):
    return {k: costs.width(c) for k, c in columns.frozen(pinned(checkout)).items()}


def initial(checkout):
    diagonal = identity_report.bounds(checkout)
    injection = injection_report.claims(checkout)
    fixed = injection_report.add(archived.inputs(checkout), diagonal, injection)
    require(digest(encoded(union.summarize(fixed))) == INJECTION, "different starting union")
    return fixed, Counter(diagonal[0]) | Counter(injection[0])


def known(sources):
    proofs, agreement = reference.reconcile(sources.keys, sources.batches, sources.thresholds)
    labels, _, _ = union.partitions(sources, proofs)
    require(not agreement["conflicts"] and "conflict" not in labels.values(), "conflicting earlier evidence")
    return proofs, labels


def append(sources, lower, name, domain, counts, parent, receipt):
    """Every new exact length must dominate the strongest individual witness for the same key."""
    require(name not in sources.batches and name not in sources.evidence, "repeated count stage")
    require(len(domain) == len(set(domain)) and counts.keys() <= set(domain) <= set(sources.keys),
            "changed assignment scope")
    proofs, labels = known(sources)
    exposure, previous, tiers = Counter(), Counter(), Counter()
    evidence = []
    for key in domain:
        label, proof = labels[key], proofs[key]
        if key not in counts:
            exposure[f"{label}_missing"] += 1
            evidence.append((key, None))
            continue
        n = counts[key]
        require(type(n) is int and n >= 0, "invalid cardinality")
        require(proof.exact is None or proof.exact == n, "different prior exact count")
        require(not proof.threshold or n > costs.ROWS, "below verified threshold")
        require(n >= lower.get(key, 0), "below a stronger prior witness")
        probe = sources.probes.get(key)
        require(probe is None or probe.consistent(n), "disagrees with native witness")
        tier = "above" if n > costs.ROWS else "positive" if n else "empty"
        exposure[f"{label}_{tier}"] += 1
        previous[proof.kind()] += 1
        tiers[tier] += 1
        evidence.append((key, n))
    require(sum(exposure.values()) == len(domain) and sum(tiers.values()) == len(counts), "incomplete census")
    record = dict(parent=parent, receipt=receipt, assigned=len(domain), examined=len(counts),
                  assignment=digest(encoded(evidence)), prior=previous, outcomes=tiers, cross=exposure)
    return replace(sources, batches={**sources.batches, name: counts}, evidence={**sources.evidence, name: record})


def floors(keys, sources, lower, widths, proofs):
    """Independent delivery and buffered-output floors, with one strongest bound per assignment."""
    exact, threshold, missing, conditional = Counter(), Counter(), Counter(), Counter()
    for key in keys:
        proof = proofs[key]
        n = max(proof.floor() or 0, lower.get(key, 0))
        if proof.exact is not None:
            require(n == proof.exact, "an exact count fell below its floor")
            exact.update(widths[key].price(n))
        elif n:
            threshold.update(widths[key].price(n))
        else:
            missing["unresolved"] += 1
        probe = sources.probes.get(key)
        value = max(n, probe.lower if probe else 0)
        if value or proof.exact is not None or (probe is not None and probe.exact):
            conditional.update(widths[key].price(value))
    require(exact["checked"] + threshold["checked"] + missing["unresolved"] == len(keys), "delivery denominator")
    return dict(assigned=len(keys), unresolved=missing["unresolved"], exact=exact, threshold=threshold,
                with_snapshot=conditional)


def summarize(sources, lower, widths):
    report = union.summarize(sources)
    proofs, _ = known(sources)
    batches = {"all": sources.keys}
    for key in sources.keys:
        batches.setdefault(key.split("/")[0], []).append(key)
    delivery = {group: floors(keys, sources, lower, widths, proofs) for group, keys in batches.items()}
    all_cases = delivery["all"]
    require(all_cases["exact"]["row_cap"] + all_cases["threshold"]["row_cap"]
            == report["corpus"]["independent_excluded"], "different independent exclusions")
    require(all_cases["with_snapshot"]["row_cap"] == report["corpus"]["combined_excluded"],
            "different conditional exclusions")
    return dict(report, delivery=delivery)
