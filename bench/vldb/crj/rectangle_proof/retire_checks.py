"""Compare retirement with unchanged grouped order, independent signs and closed forms."""
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import chain, product
import json

from .live_checks import _instances
from .price_checks import _additional
from .price_shapes import CASES, shape
from .rectangle_checks import _staircase
from .retirement import evaluate
from .walks import Snapshot


def _forest(decisions):
    later_rows, later_columns = set(), set()
    for s, t, answer in reversed(decisions):
        if not answer and s in later_rows and t in later_columns:
            raise ArithmeticError("both endpoints returned after a negative decision")
        later_rows.add(s)
        later_columns.add(t)


def compare(graph, left, right, *, inverse=False, plus=True, model="meeting"):
    cfg = dict(plus=plus, inverse=inverse, model=model)
    first, second, a, b = [], [], [], []
    old = evaluate(graph, left, right, trace=first, decisions=a, retire=False, **cfg)
    new = evaluate(graph, left, right, trace=second, decisions=b, **cfg)
    if old.failure or new.failure or old.count != new.count or first != second:
        raise ArithmeticError("retirement changed completion, scalar or ordered events")
    for field in ("events", "edges", "matched", "probes", "reserved", "redeemed",
                  "unopened", "anchor_visits"):
        if getattr(old, field) != getattr(new, field):
            raise ArithmeticError(f"changed prelude or traversal for {field}")
    remaining = iter(a)
    if not all(decision in remaining for decision in b):
        raise ArithmeticError("residual order changed")
    if len(b) != new.explicit or new.bulk + new.explicit != len(left) * len(right):
        raise ArithmeticError("incomplete product")
    if (new.negative_pairs != sum(not answer for _, _, answer in b)
            or new.negative_pairs > max(0, len(left) + len(right) - 1)):
        raise ArithmeticError("forest count failed")
    _forest(b)
    return old, new, b


def finite():
    output = defaultdict(Counter)
    for family, graph, sources, targets, plus, inverse, model in chain(_instances(), _additional()):
        row = output[family]
        a = [(s, i + 1) for i, s in enumerate(sources)]
        b = [(t, i + 2) for i, t in enumerate(targets)]
        try:
            old, new, decisions = compare(graph, a, b, plus=plus, inverse=inverse, model=model)
            transpose = len(a) < len(b)
            signs = graph.closure(sources, plus, inverse)
            expected = sum(x * y for s, x in a for t, y in b if t in signs[s])
            if expected != new.count:
                raise ArithmeticError("changed weighted scalar")
            for s, t, answer in decisions:
                u, v = (t, s) if transpose else (s, t)
                if answer != (v in signs[u]):
                    raise ArithmeticError("wrong explicit sign")
            domain = set(sources) | set(targets)
            positive = sum(t in signs[s] and not _staircase(graph, domain, s, t, plus, inverse,
                                                              model).decided(1, 1)
                           for s, t in product(sources, targets))
            if new.explicit - new.negative_pairs > positive:
                raise ArithmeticError("positive exceptions exceeded their bound")
        except ArithmeticError as error:
            raise ArithmeticError(f"{family} at {row['cases']}") from error
        row["cases"] += 1
        row["old_explicit"] += old.explicit
        row["positive_bound"] += positive
        row["saved"] += new.explicit < old.explicit
        for field in ("explicit", "events", "edges", "closed_rows", "closed_columns", "forward_pairs",
                      "future_pairs", "replaced_pairs", "negative_pairs"):
            row[field] += getattr(new, field)
    return output


def chains(n):
    left = [(i + 1, 1) for i in range(n)]
    right = [(n + i + 1, 1) for i in range(n)]
    arcs = []
    end = 2 * n
    for axis, long, reverse in ((left, 0, False), (right, n - 1, True)):
        for i, (v, _) in enumerate(axis):
            for _ in range(n if i == long else 1):
                end += 1
                arcs.append((end, v) if reverse else (v, end))
                v = end
    return Snapshot(range(1, end + 1), arcs), left, right


def bridge(n):
    left = [(i + 3, 1) for i in range(n)]
    right = [(i + n + 3, 1) for i in range(n)]
    arcs = [(s, 0) for s, _ in left] + [(0, 2), (2, 1)] + [(1, t) for t, _ in right]
    return Snapshot(range(2 * n + 3), arcs), left, right


def sharp(n, negative):
    args = chains(n) if negative else bridge(n)
    if n <= 128:
        old, current, _ = compare(*args)
        if old.explicit != n * n:
            raise ArithmeticError("expected all-pairs baseline")
    else:
        current = evaluate(*args)
    expected = 0 if negative else n * n
    visits = 2 * n - 1 if negative else n * n
    if (current.count, current.events, current.explicit) != (expected, 10 * n - 4, visits):
        raise ArithmeticError("incorrect separation")
    return dict(n=n, old_checked=n <= 128, optimum=5 * n - 2 if negative else 6 * n,
                new=asdict(current))


def panels():
    for name, reverse in product(CASES, (False, True)):
        args, (answer, opt, unknown) = shape(name, reverse)
        before, after, _ = compare(*args, inverse=reverse)
        if after.count != answer or not opt <= after.events <= 2 * opt or before.explicit > unknown:
            raise ArithmeticError(f"wrong large-product work or answer for {name}")
        yield dict(case=name, reverse=reverse, old_explicit=before.explicit, optimum=opt,
                   new=asdict(after))


if __name__ == "__main__":
    data = dict(finite=finite(), panels=list(panels()), chains=[sharp(n, True) for n in (2, 128, 32768)],
                bridge=[sharp(n, False) for n in (2, 128)])
    print(json.dumps(data, sort_keys=True, indent=2))
