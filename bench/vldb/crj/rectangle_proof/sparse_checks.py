"""Cross-check the implicit product oracle and disclose its work on sparse failures."""
from collections import Counter
from dataclasses import asdict
from itertools import product
import json

from ..oracle.cut import minimum
from .live_checks import _instances
from .rectangle_checks import _staircase
from .reserve import evaluate
from .sparse_cut import solve
from .walks import Snapshot


def _exclude_cheaper(explicit, cost):
    """Prove a strict improvement impossible without flow, clauses or a dual."""
    forward, reverse = {}, {}

    def visit(remaining, slack):
        if slack <= 0:
            return 1
        pending = []
        best = None
        for s, t, points in remaining:
            x, y = forward.get(s, 0), reverse.get(t, 0)
            if any(a <= x and b <= y for a, b in points):
                continue
            choices = [(max(a - x, 0) + max(b - y, 0), a, b) for a, b in points]
            score = min(choices)[0]
            if score >= slack:
                return 1
            pending.append((s, t, points))
            if best is None or score > best[0]:
                best = score, s, t, x, y, choices
        if best is None:
            raise ArithmeticError("cheaper vector exists")
        _, s, t, x, y, choices = best
        visited = 1
        for charge, a, b in choices:
            if charge < slack:
                forward[s], reverse[t] = max(a, x), max(b, y)
                visited += visit(pending, slack - charge)
                forward[s], reverse[t] = x, y
        return visited

    return visit([(s, t, cell.points) for (s, t), cell in explicit.items()], cost)


def compare(graph, left, right, plus, inverse, model, checks=None):
    cfg = dict(model=model, plus=plus, inverse=inverse)
    source = [(v, i + 1) for i, v in enumerate(left)]
    target = [(v, i + 2) for i, v in enumerate(right)]
    verdicts = graph.closure(left, plus, inverse)
    scalar = sum(a * b for s, a in source for t, b in target if t in verdicts[s])
    domain = set(left) | set(right)
    explicit = {(s, t): _staircase(graph, domain, s, t, plus, inverse, model)
                for s, t in product(left, right)}
    exact = minimum(explicit).cost
    branches = _exclude_cheaper(explicit, exact)
    if checks is not None:
        checks["search_nodes"] += branches
        checks["max_search_nodes"] = max(branches, checks["max_search_nodes"])
    report, plan = solve(graph, source, target, **cfg)
    plan.check(explicit)
    capped, trimmed = solve(graph, source, target, **cfg, method="delete")
    trimmed.check(explicit)
    if (capped.count, capped.optimum) != (scalar, exact):
        raise ArithmeticError("adaptive cap changed the answer")
    if (exact != report.optimum or scalar != report.count
            or report.exceptions != sum(not cell.decided(1, 1) for cell in explicit.values())):
        raise ArithmeticError("incorrect count, work or exception set")
    if (report.events_read > 4 * report.baseline + 2 or report.vertices > 3 * report.events_read + 2
            or report.arcs > 10 * report.events_read + report.clauses):
        raise ArithmeticError("linear size bound exceeded")
    packed, packed_plan = solve(graph, source, target, **cfg, method="packing")
    packed_plan.check(explicit)
    unit, unit_plan = solve(graph, source, target, **cfg, method="delete", compressed=False)
    unit_plan.check(explicit)
    if (packed.count != scalar or packed.optimum != exact or unit.optimum != exact or
            unit.count != scalar or unit.arcs < capped.arcs or unit.vertices < capped.vertices):
        raise ArithmeticError("packing or level pruning changed the answer")
    return report, packed, capped, unit


def finite():
    results = {}
    losses = []
    for index, (family, *args) in enumerate(_instances()):
        row = results.setdefault(family, Counter())
        try:
            report, packed, capped, unit = compare(*args, checks=row)
        except ArithmeticError as exc:
            raise ArithmeticError(f"{family} index {results.get(family, {}).get('runs', 0)}") from exc
        row["runs"] += 1
        if (capped.events_read > packed.events_read or packed.events_read > report.events_read
                or capped.arcs > packed.arcs or packed.arcs > report.arcs):
            losses.append([index, report.events_read, packed.events_read, capped.events_read,
                           report.arcs, packed.arcs, capped.arcs])
        row["trimmed"] += capped.capped
        row["trimmed_read"] += capped.events_read
        row["trimmed_win" if capped.events_read < report.events_read else
            "trimmed_loss" if capped.events_read > report.events_read else "trimmed_tie"] += 1
        row["packing_read"] += packed.events_read
        row["packing_arcs"] += packed.arcs
        row["unit_arcs"] += unit.arcs
        row["unit_vertices"] += unit.vertices
        row["trimmed_arcs"] += capped.arcs
        row["trimmed_vertices"] += capped.vertices
        row["delete_win" if capped.events_read < packed.events_read else
            "delete_loss" if capped.events_read > packed.events_read else "delete_tie"] += 1
        row["partial"] += 0 < report.exceptions < report.cells
        row["extra_scans"] += report.events_read > report.baseline
        for key, value in asdict(report).items():
            row[key] += value
    return dict(totals=results, regressions=losses)


def fixture(n, scenario):
    edges = [(i, 0) for i in range(1, n)]
    edges.extend((0, t) for t in range(n + 1, 2 * n + 1))
    left = [(v, 1) for v in range(1, n + 1)]
    right = [(v, 1) for v in range(n + 1, 2 * n + 1)]
    if scenario == "detour":
        edges.extend([(n, 2 * n + 1), (2 * n + 1, 0)])
    elif scenario == "outlier":
        edges.extend((n, t) for t in range(n + 1, 2 * n + 1))
    elif scenario == "negative":
        edges.append((n, 2 * n + 1))
    elif scenario == "overlap":
        edges = edges[:-1]
        left = [(0, 1), *left[:-1]]
        right = [(0, 1), *right[:-1]]
    else:
        raise ValueError("unknown synthetic shape")
    return Snapshot(range(2 * n + 2), edges), left, right


def profile(n, scenario):
    inputs = fixture(n, scenario)
    report, _ = solve(*inputs, method="delete")
    weighted = evaluate(*inputs, model="meeting", policy="groups")
    counts = {"outlier": (n - 1, n * n, 3 * n - 1), "detour": (n, n * n, 2 * n + 2),
              "negative": (n, n * (n - 1), 2 * n + 2), "overlap": (1, n * n - 1, 4 * n - 3)}
    if (report.exceptions, report.count, report.optimum) != counts[scenario]:
        raise ArithmeticError("unexpected implicit optimum or answer")
    if (weighted.count != report.count or weighted.explicit > report.exceptions
            or not report.optimum <= weighted.events <= 2 * report.optimum):
        raise ArithmeticError("invalid grouped service")
    row = dict(n=n, delete=asdict(report), online=asdict(weighted))
    packed, _ = solve(*inputs, method="packing")
    if (report.optimum, report.count) != (packed.optimum, packed.count):
        raise ArithmeticError("horizon choices disagree")
    row["packing"] = asdict(packed)
    if n <= 128:
        unit, _ = solve(*inputs, method="delete", compressed=False)
        if unit.optimum != report.optimum:
            raise ArithmeticError("level compression changed the optimum")
        row["unit"] = asdict(unit)
    if n <= 128 or scenario in ("outlier", "overlap"):
        axis, _ = solve(*inputs)
        if (report.optimum, report.count) != (axis.optimum, axis.count):
            raise ArithmeticError("axis and adaptive optima disagree")
        row["axis"] = asdict(axis)
    if scenario == "overlap" and n <= 128:
        direct, _ = solve(*inputs, model="direct", method="delete")
        if direct.optimum != n * n + 2 * n - 2:
            raise ArithmeticError("wrong direct overlap optimum")
        row["direct"] = asdict(direct)
    return row


if __name__ == "__main__":
    data = {name: [profile(n, name) for n in (8, 128, 32768)]
            for name in ("outlier", "detour", "negative", "overlap")}
    # Retain interrupted pilot information separately from fresh measurements.
    history = [dict(shape="overlap", n=32768, compressed=False, status="manual_interrupt",
                    stage="blocking_flow", optimum=None)]
    print(json.dumps(dict(finite=finite(), shapes=data, prior_attempts=history),
                     sort_keys=True, indent=2))
