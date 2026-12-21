"""Independent finite checks for implicit first-contact counts and optima."""
from collections import Counter
from dataclasses import asdict
from itertools import product
import json

from ..oracle.cut import minimum
from .first_cut import optimum
from .rectangle_checks import _staircase, hub
from .reserve import evaluate
from .walks import Snapshot


def _vectors(total, dimension):
    if dimension == 1:
        yield (total,)
        return
    for v in range(total + 1):
        for rest in _vectors(total - v, dimension - 1):
            yield v, *rest


def _brute(certs, left, right):
    # On eligible inputs, all ones is a feasible upper bound. Search every
    # lower cost in increasing order, including intermediate prefix lengths.
    size = len(left) + len(right)
    indexed = [(left.index(a), len(left) + right.index(b), cell) for (a, b), cell in certs.items()]
    for total in range(size + 1):
        for vector in _vectors(total, size):
            if all(cell.decided(vector[i], vector[j]) for i, j, cell in indexed):
                return total
    raise ArithmeticError("missing first-contact witness")


def _online(graph, inputs, cfg, expected, exact, answer, positive, trial):
    area = len(inputs[0]) * len(inputs[1])
    for transpose in (False, True):
        kwargs = dict(**cfg, transpose=transpose)
        result = evaluate(graph, *inputs, policy="contact", **kwargs)
        base = evaluate(graph, *inputs, policy="reserve", **kwargs)
        for run in (result, base):
            if run.count != expected or run.bulk + run.explicit != area:
                raise ArithmeticError("online answer differs from explicit closure")
            if not exact <= run.events <= 2 * exact:
                raise ArithmeticError("unexpected event purchases")
        if result.certified and (result.explicit or answer is None):
            raise ArithmeticError("invalid online first-contact certificate")
        if (answer is not None and positive and len(inputs[transpose]) >= len(inputs[not transpose])
                and (not result.certified or result.events > answer.roles)):
            raise ArithmeticError("missed an all-positive first-contact rectangle")
        if trial is not None:
            trial.append((transpose, result, base, exact))


def compare(graph, left, right, plus, model, *, inverse=False, vectors=True, trial=None):
    inputs = [(v, i + 1) for i, v in enumerate(left)], [(v, i + 2) for i, v in enumerate(right)]
    cfg = dict(plus=plus, model=model, inverse=inverse)
    domain = set(left) | set(right)
    truth = graph.closure(left, plus, inverse)
    expected = sum(a * b for s, a in inputs[0] for t, b in inputs[1] if t in truth[s])
    certs = {(s, t): _staircase(graph, domain, s, t, plus, inverse, model)
             for s, t in product(left, right)}
    answer = optimum(graph, *inputs, **cfg)
    exact = minimum(certs).cost
    positive = all(t in truth[s] or graph.free(s, t, plus) is not None for s, t in certs)
    _online(graph, inputs, cfg, expected, exact, answer, positive, trial)
    if answer is None:
        if all(c.decided(1, 1) for c in certs.values()):
            raise ArithmeticError("unsupported despite complete first proof")
        return None
    if not all(c.decided(1, 1) for c in certs.values()):
        raise ArithmeticError("accepted an unresolved pair")
    if vectors and exact != _brute(certs, left, right):
        raise ArithmeticError("ordinary cut differs from vector enumeration")
    compressed = optimum(graph, *inputs, force_cut=True, **cfg)
    if (answer.count != expected or answer.optimum != exact or compressed.optimum != exact
            or compressed.lower != answer.lower):
        raise ArithmeticError("compressed answer mismatch")
    if compressed.vertices > 4 * answer.roles + 2 or compressed.arcs > 14 * answer.roles:
        raise ArithmeticError("linear cut bound violated")
    return answer


def finite():
    plans = [((0, 1, 2), (0, 1, 2)), ((0, 1), (1, 2)), ((0, 1), (0,)),
             ((0, 1), (0, 1)), ((0,), (2,))]
    edges = list(product(range(3), repeat=2))
    tallies = {}
    losses = []
    for mask in range(1 << len(edges)):
        graph = Snapshot(range(3), (p for i, p in enumerate(edges) if mask & (1 << i)))
        for (left, right), plus, model in product(plans, (True, False), ("direct", "first", "meeting")):
            row = tallies.setdefault(model, Counter())
            trials = []
            result = compare(graph, left, right, plus, model, trial=trials)
            for transpose, test, base, exact in trials:
                row["online"] += 1
                row["certified"] += test.certified
                row["explicit"] += test.explicit
                row["control_explicit"] += base.explicit
                row["events"] += test.events
                row["control_events"] += base.events
                x, y = test.events, base.events
                row["win" if x < y else "loss" if x > y else "tie"] += 1
                if x > y or test.explicit > base.explicit:
                    losses.append([mask, plans.index((left, right)), plus, model, transpose,
                                   exact, y, x, base.explicit, test.explicit])
            row["tried"] += 1
            if result is None:
                row["outside"] += 1
                continue
            row["eligible"] += 1
            row["first_only"] += result.events_read == result.roles
            row["lower_exact"] += result.lower == result.optimum
            row["extra_events"] += result.events_read - result.roles
    return dict(totals=tallies, regressions=losses)


def shapes():
    results = []
    for m, n in ((3, 3), (32, 32), (4096, 4096), (32768, 4), (32768, 32768)):
        graph, left, right = hub(m, n)
        proof = optimum(graph, left, right, model="first")
        if proof.optimum != m + n or proof.count != sum(dict(left).values()) * sum(dict(right).values()):
            raise ArithmeticError("wrong implicit hub count")
        run = evaluate(graph, left, right, policy="contact")
        if (not run.certified or run.bulk != m * n or run.explicit != 0
                or run.events != proof.optimum or run.count != proof.count):
            raise ArithmeticError("missed linear first-contact certificate")
        row = dict(rows=m, columns=n, pairs=m * n, formula=asdict(proof), online=asdict(run))
        if m <= 4096:
            cut = optimum(graph, left, right, model="first", force_cut=True)
            if cut.optimum != proof.optimum or cut.count != proof.count:
                raise ArithmeticError("forced cut differs from formula")
            row["forced"] = asdict(cut)
        results.append(row)
    return results


def contrasts():
    results = []
    for n in (2, 3, 4, 12, 64):
        graph = Snapshot(range(n + 2), [(0, n + 1)])
        result = compare(graph, (0,), tuple(range(1, n + 1)), True, "direct", vectors=n <= 4)
        if result.optimum != min(3, n):
            raise ArithmeticError("a long exhaustion changed its cost")
        results.append(dict(columns=n, first_only=n, **asdict(result)))
    return results


if __name__ == "__main__":
    print(json.dumps(dict(finite=finite(), positive=shapes(), negative=contrasts()),
                     sort_keys=True, indent=2))
