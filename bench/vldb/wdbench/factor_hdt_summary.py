"""Rebuild the independent result from a fresh HDT capture, without any native worker archive."""

import argparse
from collections import Counter
from pathlib import Path

from factor_compressed_receipts import read
from factor_compressed_trials import TIERS
from factor_diagnostic import encoded, write
from factor_hdt_bounds import audit as bounds
from factor_hdt_capture import choose, register
from factor_hdt_products import audit as products
from factor_hdt_verified import reference_details, replies
from factor_scope import digest, observations_for, parse, pinned, require, variables


def observed(item, rows):
    """Count the projected binding slots that actually carry a term."""
    left, _ = parse(item.query)
    required = {v[1:].decode() for atom in left for v in variables(atom)}
    optional = set(item.variables) - required
    require(required and optional and required <= set(item.variables))
    result = Counter(bags=1, rows=len(rows))
    for row in rows:
        require(required <= row.keys() <= required | optional)
        absent = len(optional - row.keys())
        result.update(required_bound=len(required), optional_bound=len(optional) - absent,
                      optional_unbound=absent, rows_with_unbound=int(absent > 0))
    return result


def semantic(item, reply):
    """Commit typed scalars and comparable SELECT bags in the registered order."""
    record = dict(query=digest(item.query), status=reply["status"])
    if reply["status"] == "ok":
        record.update(scalar=reply["scalar"], bag_status=reply["bag_status"])
        if reply["bag_status"] == "ok":
            bag = reply["bag"]
            if item.tier == "blank" or bag.get("blank_nodes") or bag["status"] == "unsupported_bnode":
                record["comparison"] = "length_only"
            else:
                record.update(comparison="typed", typed=bag["typed"])
    return record


def summarize(checkout, receipts, private):
    jobs = list(choose(checkout, receipts))
    records, _ = replies(private, jobs)
    pool = pinned(checkout)
    _, jena, lengths = observations_for(pool, receipts)
    reference = {c.query: (jena[c.key], lengths[c.key]) for c in pool}
    roles = {key: reference_details(records, [j for j in jobs if j.tier == key], reference) for key in TIERS}
    presence = {key: Counter() for key in TIERS}
    outcomes = []
    for i, item in enumerate(jobs):
        reply = records[item.query]
        outcomes.append(semantic(item, reply))
        if reply.get("bag_status") == "ok":
            body = read(private / "responses" / f"{i}.bag")
            require(set(body["head"]["vars"]) == set(item.variables))
            presence[item.tier].update(observed(item, body["results"]["bindings"]))
    return dict(registration=digest(encoded(register(jobs))), outcomes=digest(encoded(outcomes)),
                reference=roles, observed=presence, products=products(jobs, records, receipts),
                bounds=bounds(jobs, records, receipts, private))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "receipts", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.receipts, args.private))
