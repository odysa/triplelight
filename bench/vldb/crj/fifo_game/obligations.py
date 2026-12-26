"""Cross-check projected cut prices and observed outcomes without sharing traversal code."""

from collections import Counter
from itertools import permutations, product
from math import gcd

from .graph import Batch, require
from .terminal import bill, compile_work
from .visible import run
from .witness import shared_positive


def _truth(batch):
    # Least fixed point on edges. The goal seed is deliberately absent for +.
    hits = set()
    while True:
        extra = {x for x, y in batch.arcs if y == batch.goal or y in hits}
        if extra <= hits:
            return tuple(x in hits for x in batch.roots)
        hits.update(extra)


MODES = ("coin", "queue", "degree", "closure", "hybrid")


def verify(batch, meeting, p, q):
    """Compare every tied prefix, price and original-row verdict under both draws."""
    work = compile_work(batch, meeting)
    out = bill(work, p, q)
    truth = _truth(batch)
    observations = tuple((t.missing, t.pending, t.fresh, t.live) for t in out.ties)
    checks = {}
    for mode in MODES:
        for first, save in zip((True, False), out.gains(mode)):
            actual = run(batch, meeting, p, q, first, mode)
            require(actual.answers == truth, "answer mismatch")
            require(actual.cost == out.strict - save, "price mismatch")
            require(actual.observations == observations, "observable tie state mismatch")
            require(mode not in ("coin", "queue") or not actual.end_hints, "degree leak")
            require(actual.end_hints <= len(out.ties), "excess hints")
            checks[mode, first] = actual
    return out, checks


def matrices(full):
    """All graphs include loops. The four-label panel uses one order, mode and rate."""
    for n in ((3, 4) if full else (3,)):
        vertices = tuple(range(1, n + 1))
        candidates = tuple(product(vertices, repeat=2))
        if n == 3:
            sizes = (1, 2, 3) if full else (3,)
            orders = [o for nroots in sizes for o in permutations(vertices, nroots)]
            if not full:
                orders = orders[:1]
            settings = tuple(product((False, True), ((1, 1), (1, 4), (2, 1))))
        else:
            orders, settings = [(1, 2)], ((True, (1, 1)),)
        for mask in range(1 << len(candidates)):
            edges = tuple(e for i, e in enumerate(candidates) if mask & (1 << i))
            for order, (meeting, (p, q)) in product(orders, settings):
                yield n, Batch(edges, order, n), meeting, p, q


def _account(row, out, checks):
    row["requests"] += 1
    row["terminal_pairs"] += int(out.last is not None and (out.last.f_ok or out.last.r_ok))
    row["visible_runs"] += len(checks)
    row["late_hits_in_runs"] += sum(r.late_arrivals for r in checks.values())
    for mode in ("degree", "closure", "hybrid"):
        row[mode + "_bits_in_runs"] += sum(checks[mode, seed].end_hints for seed in (True, False))
    base = out.gains("coin")
    for mode in MODES[1:]:
        wins = sum(out.gains(mode)) - sum(base)
        if wins:
            row[mode + ("_better" if wins > 0 else "_worse")] += 1
            require(abs(wins) == out.p + out.q, "partial instability")
            require(not out.equality or wins > 0, "regression at equality")
    if not out.equality:
        return
    last = out.last
    row["equalities"] += 1
    row["both" if last.f_ok and last.r_ok else "f_only" if last.f_ok else "r_only"] += 1
    row["repeat"] += int(not last.fresh)
    if last.missing >= 2:
        row["missing_two_or_more"] += 1
        row["with_pending_successor"] += int(last.pending > 1)
    if last.live >= 2:
        row["live_two_or_more"] += 1
        row["negative_closure_finishes"] += int(last.f_ok)
    for mode in MODES:
        row[mode + "_certain"] += int(min(out.gains(mode)) > 0)


def check_terminal(full):
    rows = {3: Counter(closure_worse=0), 4: Counter(closure_worse=0)}
    for n, batch, meeting, p, q in matrices(full):
        out, checks = verify(batch, meeting, p, q)
        _account(rows[n], out, checks)
    for p, q in product(range(1, 9), repeat=2):
        graph = shared_positive(p, q, 2, residual=True)
        for meeting in (False, True):
            out, _ = verify(graph, meeting, p, q)
            require(out.strict == 2 * out.optimum - gcd(p, q) and not any(out.gains("coin")),
                    "sharp residual mismatch")
    return {str(n): dict(row) for n, row in rows.items() if row["requests"]}
