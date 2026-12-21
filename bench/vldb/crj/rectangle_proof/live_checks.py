"""Certify the mixed-sign live-anchor shortcut and retain every grid regression."""
from collections import Counter
from dataclasses import asdict
from itertools import product
import json
from random import Random

from ..oracle.cut import minimum
from .first_cut import optimum
from .rectangle_checks import _staircase
from .reserve import evaluate
from .walks import Snapshot


def _instances():
    plans = [((0, 1, 2), (0, 1, 2)), ((0, 1), (1, 2)), ((0, 1), (0,)),
             ((0, 1), (0, 1)), ((0,), (2,))]
    edges = list(product(range(3), repeat=2))
    for mask in range(1 << len(edges)):
        graph = Snapshot(range(3), (p for i, p in enumerate(edges) if mask & (1 << i)))
        for plan, plus, model in product(plans, (True, False), ("direct", "first", "meeting")):
            yield "grid", graph, *plan, plus, False, model
    rng = Random(23433)
    for _ in range(2000):
        n = rng.randrange(4, 11)
        p = rng.choice((.015, .07, .2, .4, .7))
        graph = Snapshot(range(n), (e for e in product(range(n), repeat=2) if rng.random() < p))
        m = rng.randrange(3, n + 1)
        k = rng.randrange(2, m)
        rows = tuple(sorted(rng.sample(range(n), m)))
        columns = tuple(sorted(rng.sample(range(n), k)))
        yield "seeded", graph, rows, columns, rng.choice((False, True)), rng.choice((False, True)), rng.choice(
            ("direct", "first", "meeting"))


def verify(graph, left, right, plus, inverse, model):
    cfg = dict(model=model, plus=plus, inverse=inverse)
    source = [(v, i + 1) for i, v in enumerate(left)]
    target = [(v, i + 2) for i, v in enumerate(right)]
    verdicts = graph.closure(left, plus, inverse)
    count = sum(a * b for s, a in source for t, b in target if t in verdicts[s])
    domain = set(left) | set(right)
    staircase = {(s, t): _staircase(graph, domain, s, t, plus, inverse, model)
                 for s, t in product(left, right)}
    eligible = all(c.decided(1, 1) for c in staircase.values())
    exact = minimum(staircase).cost
    positive = all(t in verdicts[s] or graph.free(s, t, plus) is not None for s, t in staircase)
    transpose = len(left) < len(right)
    bigger, smaller = sorted((len(left), len(right)), reverse=True)
    a, b, c = [evaluate(graph, source, target, transpose=transpose, policy=policy, **cfg)
            for policy in ("contact", "live", "groups")]
    for run in (a, b, c):
        if run.count != count or run.bulk + run.explicit != len(staircase):
            raise ArithmeticError("wrong weighted scalar or missing cells")
        if not exact <= run.events <= 2 * exact:
            raise ArithmeticError("purchase bound failed")
    if eligible and (not b.certified or b.events > 2 * bigger
                     or positive and b.events > bigger + smaller):
        raise ArithmeticError("linear mixed-sign case missed")
    if b.anchor_visits > 2 * bigger + b.edges or b.certified and b.explicit:
        raise ArithmeticError("invalid anchor-scan or materialization bound")
    if c.certified != b.certified or c.explicit > sum(not z.decided(1, 1) for z in staircase.values()):
        raise ArithmeticError("grouped fallback exceeded first-contact exceptions")
    return a, b, c, eligible, exact


def finite():
    summary = {}
    losses = []
    grouped_losses = []
    for i, (family, *args) in enumerate(_instances()):
        a, b, c, eligible, exact = verify(*args)
        row = summary.setdefault(family, Counter())
        row["runs"] += 1
        row["eligible"] += eligible
        row["purchases_win" if a.events > b.events else
            "purchases_loss" if a.events < b.events else "purchases_tie"] += 1
        row["sampled"] += a.certified
        row["live"] += b.certified
        row["sampled_missed_eligible"] += eligible and not a.certified
        row["unopened"] += b.unopened
        row["anchor_visits"] += b.anchor_visits
        row["sampled_explicit"] += a.explicit
        row["live_explicit"] += b.explicit
        row["grouped_explicit"] += c.explicit
        row["grouped_win" if c.events < b.events else
            "grouped_loss" if c.events > b.events else "grouped_tie"] += 1
        if b.events < c.events or b.explicit < c.explicit:
            grouped_losses.append([i, exact, b.events, c.events, b.explicit, c.explicit])
        if a.events < b.events or a.explicit < b.explicit:
            losses.append([i, exact, a.events, b.events, a.explicit, b.explicit])
    return dict(totals=summary, regressions=losses, grouped_regressions=grouped_losses)


def negative(rows, columns):
    # Each row has no outgoing edges, each column has a unique predecessor.
    graph = Snapshot(range(rows + 2 * columns),
                     ((rows + columns + i, rows + i) for i in range(columns)))
    left = [(v, 1) for v in range(rows)]
    right = [(rows + v, 1) for v in range(columns)]
    answer = optimum(graph, left, right)
    run = evaluate(graph, left, right, model="meeting", policy="live")
    if (not run.certified or run.count or run.explicit or run.bulk != rows * columns
            or run.events != 6 * columns or answer.optimum != 3 * columns):
        raise ArithmeticError("unexpected mixed-sign shortcut work")
    return dict(rows=rows, columns=columns, optimum=answer.optimum, online=asdict(run))


if __name__ == "__main__":
    print(json.dumps(dict(finite=finite(), exhausted=[negative(5, 1), negative(32768, 1024)]),
                     sort_keys=True, separators=(",", ":")))
