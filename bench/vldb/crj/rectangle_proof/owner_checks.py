"""Audit delayed promotions against eager owner states at each completed row."""
from collections import Counter
from fractions import Fraction
from itertools import product
import json

from .contact_traces import _certificate, _prepare
from .owner_history import History, Ownership
from .owner_shapes import cached, decoy, threshold, worlds
from .owner_streams import checks as streams
from .probe_traces import _Replay
from .rectangle_checks import oracle
from .rent import replay
from .rent_units import SHAPES, fixture
from .walks import Snapshot


def _trial(graph, left, right, inverse=False, *, baseline=False, prefix=None):
    closure = graph.closure(left, True, inverse)
    rows, columns = (right, left) if len(left) < len(right) else (left, right)
    result = {}
    tape = None
    prior = None
    linked = None
    eager = None
    for mode, deferred in product(("any", "paid", "full") if baseline else ("paid", "full"),
                                  (False, True)):
        job = _Replay(graph, inverse, len(left) < len(right))
        name = {"any": ("switch", "rent"), "paid": ("paid", "replay"),
                "full": ("full", "restore")}[mode][int(deferred)]
        pair = lambda s, t: (t, s) if job.row else (s, t)
        _prepare(job, rows, columns, pair, True)
        complete, _ = _certificate(job, rows, columns, pair, True)
        if complete:
            return {}
        preclosed = {t for t in columns
                     if job._paths(pair(rows[0], t))[job.anchor].done(
                         job._depths(pair(rows[0], t))[job.anchor])}
        if linked is None:
            control = _Replay(graph, inverse, len(left) < len(right))
            _prepare(control, rows, columns, pair, True)
            linked, _, _ = replay(control, rows, columns, closure, "retire")
            tape = control.events
            if prefix is not None:
                prefix.extend(e for e in tape if e[1] != rows[-1] or e[0] <= len(columns))
        charges = Counter()
        observed = []

        def state(ranks, owners):
            observed.append(Ownership(ranks, owners))

        def cut(ledger, reverse, pending):
            recovered = ledger.recover(reverse, set(pending) - preclosed)
            size = sum(map(len, reverse.values()))
            if max(recovered.validation_reads, recovered.assignment_reads, ledger.reads) > size:
                raise ArithmeticError("recovered owner phase exceeded a linear pass")
            charges["cuts"] += 1
            charges["retired"] += bool(recovered.retired_candidates)
            charges["owned"] += bool(recovered.state.owners)
            observed.append(recovered.state)

        ledger = History(paid_only=mode == "paid") if deferred and mode != "any" else None
        visits, _, totals = replay(job, rows, columns, closure, "rent" if deferred else "switch",
                                   mode=mode, audit=state, history=ledger,
                                   history_audit=cut if ledger is not None else None)
        if tape is not None and tape != job.events:
            raise ArithmeticError("tape changed across policies")
        tape = job.events
        if not deferred:
            prior = observed
            eager = visits
        elif ledger is not None and prior != observed:
            raise ArithmeticError(f"owner history differs in {name}")
        if ledger is not None:
            charges.update(_price(rows, columns, totals, eager, linked, visits, tape, ledger))
        result[name] = dict(calls=len(visits), events=len(tape), nominations=len(ledger) if ledger else 0,
                            promotions=totals.get("contact_promotions", 0),
                            upgrade=totals.get("rent_state") == "upgrade",
                            rows=totals.get("rent_rows", 0), **charges)
    return result


def _price(rows, columns, totals, eager, linked, visits, tape, ledger):
    """Check pair-order identity, event-ledger charge and both arm inequalities."""
    m, n = len(rows), len(columns)
    position = {key: i for i, key in enumerate(linked)}
    if any(k not in position for k in eager):
        raise ArithmeticError("eager visit outside linked order")
    if sorted(eager, key=position.get) != eager:
        raise ArithmeticError("eager visit ordering changed")
    indexed = totals["rent_state"] == "upgrade"
    before = totals["rent_calls"] if indexed else len(linked)
    cut = totals["rent_events"] if indexed else len(tape)
    if visits != linked[:before] + [k for k in eager if position[k] >= before]:
        raise ArithmeticError("delayed suffix differs from eager call sequence")
    history = n + ledger.reads
    if history > cut - n:
        raise ArithmeticError("proposal charge exceeded reserved slack")
    events = len(tape)
    for gamma in (1, 2, 3):
        charge = m + n + gamma * events
        adaptive = events + history + len(visits) + (charge if indexed else 0)
        best = events + min(len(linked), charge + len(eager))
        if adaptive > (1 + gamma) * best:
            raise ArithmeticError("competitive bound violated")
    return dict(history=history, linked=len(linked))


def _families():
    profiles = []
    for name, n in product(("decoy", "cached"), (12, 18, 48, 147, 192, 258)):
        a = n // 3
        graph, left, right, optimum = decoy(n) if name == "decoy" else cached(n)
        runs = _trial(graph, left, right, baseline=True)
        if n <= 18:
            exact = oracle(graph, [(s, 1) for s in left], [(t, 1) for t in right], model="meeting")
            if exact[:2] != (n * n, optimum):
                raise ArithmeticError("incorrect exact price or count")
        if name == "decoy":
            events = 38 * a - 6
            calls = {"switch": 3 * n + a - 3}
            if n > 144:
                calls["rent"] = 9 * n + 2 + (n - 10) * (a + 1)
                for plan in ("replay", "restore"):
                    calls[plan] = 9 * n + (a - 1) + 2 * (n - 9)
        else:
            events = 8 * n + 4 * a - 6
            calls = dict(switch=a + 2 * n - 1, full=a + 2 * n - 1, paid=a * n + 2 * n - 2)
            if n >= 48:
                calls.update(replay=6 * n - 1 + (n - 6) * (a + 2),
                             restore=6 * n - 1 + 2 * (n - 6))
        if not optimum <= events <= 2 * optimum or not all(r["events"] == events for r in runs.values()):
            raise ArithmeticError("event count changed")
        for plan, value in calls.items():
            if runs[plan]["calls"] != value:
                raise ArithmeticError(f"{name} {plan} {n} expected {value} got {runs[plan]}")
        profiles.append(dict(shape=name, n=n, optimum=optimum, runs=runs))
    return profiles


def _census():
    arcs = list(product(range(3), repeat=2))
    counters = Counter()

    def test(g, left, right):
        for orientation in (False, True):
            a, b = (right, left) if orientation else (left, right)
            runs = _trial(g, list(a), list(b), orientation)
            counters["instances"] += 1
            if runs:
                counters["residual"] += 1
                for method in ("replay", "restore"):
                    counters.update({field: runs[method].get(field, 0)
                                     for field in ("cuts", "owned", "retired", "upgrade", "nominations")})

    for mask in range(512):
        graph = Snapshot(range(3), (e for i, e in enumerate(arcs) if mask & (1 << i)))
        for targets in (range(1), range(1, 3), range(3)):
            test(graph, range(3), targets)
    for n, name in product((8, 16, 32), SHAPES):
        test(*fixture(name, n)[:3])
    return counters


def reduced_width(n):
    graph, left, right = threshold(n)
    a = n // 6
    runs = _trial(graph, left, right)
    job = _Replay(graph, False, False)
    for s, t in zip(left, right, strict=True):
        job.match((s, t))
    closure = graph.closure(left, True, False)
    ledger = History(paid_only=False)
    visited, _, _ = replay(job, left, right, closure, "rent", mode="full",
                           history=ledger, original=False)
    if n <= 24:
        exact = oracle(graph, [(s, 1) for s in left], [(t, 1) for t in right], model="meeting")
        if exact[:2] != (4 * a * n, 47 * a):
            raise ArithmeticError("wrong dense threshold price")
    if (len(job.events) != 82 * a - 6 or runs["full"]["calls"] != 2 * n - 1
            or not all(row["events"] == len(job.events) for row in runs.values())):
        raise ArithmeticError("wrong dense threshold work")
    if n >= 132 and (runs["restore"]["calls"] != 62 * a + n - 15
                     or len(visited) != 62 * a + 2 * a * (n - 15)):
        raise ArithmeticError("dense threshold gap disappeared")
    return dict(n=n, optimum=47 * a, compact=len(visited), runs=runs)


def _prices(n, length, gamma):
    low, high = 10 * n - 4, 4 * length + 10 * n
    a = Fraction(low + n * n, low + (2 * n + gamma * low) + 2 * n - 1) - 1
    b = Fraction(high + (2 * n + gamma * high) + 2 * n - 1, high + n * (n - 1) + 1) - 1
    if min(a, b) <= 0:
        raise ValueError("worlds must favor opposite arms")
    return dict(gamma=gamma, eager_mass=str(a / (a + b)), minimax=str(1 + a * b / (a + b)))


def _coupled(n, length):
    previous = labels = None
    evidence = []
    for dead, (edges, left, right) in enumerate(worlds(n, length)):
        degree = Counter(u for u, _ in edges), Counter(v for _, v in edges)
        graph = Snapshot({v for e in edges for v in e}, edges)
        prefix = []
        runs = _trial(graph, left, right, prefix=prefix)
        if dead and (previous != prefix or labels != degree):
            raise ArithmeticError("the two inputs had distinguishable prefixes or degrees")
        previous, labels = prefix, degree
        events = 4 * length + 10 * n if dead else 10 * n - 4
        linked = n * (n - 1) + 1 if dead else n * n
        if len(prefix) != 10 * n - 8 or runs["full"]["calls"] != 2 * n - 1:
            raise ArithmeticError("wrong shared prefix or eager calls")
        if runs["restore"]["linked"] != linked or any(r["events"] != events for r in runs.values()):
            raise ArithmeticError("incorrect coupled exposure")
        evidence.append(runs)
    return dict(n=n, length=length, common=len(previous), runs=evidence,
                prices=[_prices(n, length, 1)])


if __name__ == "__main__":
    results = dict(streams=streams(), grids=_census(), families=_families(),
                   thresholds=[reduced_width(n) for n in (12, 18, 24, 132, 156)],
                   worlds=[_coupled(n, n * n) for n in (36, 48)],
                   symbolic_bounds=[dict(n=n, length=n**3, **_prices(n, n**3, gamma))
                                    for n, gamma in product((128, 4096, 65536), (1, 2, 3))])
    print(json.dumps(results, indent=2, sort_keys=True))
