"""Verify the candidate's complete plan against the skip-only ordered plan."""

from factor_joined import joined
from factor_scope import require
from factor_union import profiles
from factor_union_panel import validate

POINT = {"credits", "point_reads", "point_hits"}


def coupled(ordered, active):
    """A successful point saves one seek. A miss pays one extra degree."""
    require(set(active) == set(ordered) | POINT)
    for key in set(ordered) - {"seeks", "counts"}:
        require(active[key] == ordered[key])
    hits, reads = active["point_hits"], active["point_reads"]
    require(hits <= reads)
    require(active["seeks"] + hits == ordered["seeks"])
    require(active["counts"] + hits == ordered["counts"] + reads)
    return hits, reads - hits


def check(item, text, plans):
    query = f"SELECT * WHERE {{ {item.body} }}".encode()
    merged, bases = profiles(query), joined(query)
    require(len(merged + bases) <= 1)
    ordered, active = plans["joined"], plans["follow"]
    calls = {arm: plan["seeks"] + plan["counts"] for arm, plan in plans.items()}
    direct, extra, old, new = (calls[arm] for arm in ("direct", "exceptions", "joined", "follow"))
    hits, misses = coupled(ordered, active)
    require(active["heads_refused"] == active["last_candidates"] == 0)
    result = dict(probes=calls, active=bool(active["intersections"]), meetings=active["meetings"],
                  credits=active["credits"], point_hits=hits, point_misses=misses)
    if bases:
        (n, m, q), = bases
        proof = validate(item, text, (n, m, q), ordered, direct, extra, old)
        if m:
            require(active["joined"] == 1 and active["credits"] == 0)
            require(hits + misses <= proof["aligned"])
            require(misses <= q * proof["roots"] - proof["aligned"])
            limit = (2*n + 3*q) * old // (2*n + 2*q)
            require(new <= limit and new <= proof["direct_ceiling"])
            result.update(versus_ordered_limit=limit, aligned=proof["aligned"], roots=proof["roots"])
    elif merged:
        n = 1
        (m, q), = merged
        if m > 1:
            validate(item, text, (m, q), ordered, direct, extra, old)
        require(misses <= active["credits"] + hits)
        require(2 * (old + active["credits"]) <= 3 * extra)
    else:
        n, m, q = 1, 0, 0
    if m:
        require(active["exceptions"] == active["intersections"] == 1)
        require(active["races"] == active["abandoned"] == 0)
        bound = min(max(n + m, n + 2*q) * direct // (n + m), 3 * extra // 2)
        require(new <= bound)
        result.update(mandatory=n, occurrences=m, postings=q, bound=bound)
    else:
        require(not result["active"] and hits == misses == active["credits"] == 0)
        # With no repeatable OPTIONAL, both candidates take the
        # forced baseline. Include its bound in all-case summaries.
        require(new == old == extra <= direct)
        result["bound"] = extra
    return result
