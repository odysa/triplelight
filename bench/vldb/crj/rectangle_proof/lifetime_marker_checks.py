"""Independent finite tests of exact advice prices and a safe wrong-guess recovery."""
from collections import Counter
from fractions import Fraction
from itertools import combinations, product
import json

from .lifetime_checks import _zero
from .lifetime_markers import Units, hidden, markers, policy, size, words


def _play(problem, word, stats):
    m, n = problem.shape
    rows, cols = [0]*m, [0]*n
    held = set()
    peak = 0
    game = policy(m, n, word)
    cell = next(game)
    for k in range(m*n):
        i, j = cell
        if i != cols[j] or j != rows[i] or i >= m or j >= n:
            raise ArithmeticError(("out of order or already destroyed", problem, word, i, j))
        on = problem.cell(i, j)
        for key, fresh in zip((i, m+j), on, strict=True):
            if fresh:
                if key in held:
                    raise ArithmeticError("duplicate acquisition")
                held.add(key)
        peak = max(peak, len(held))
        stats["commits"] += 1
        stats["two_held"] += int(len(held) == 2)
        rows[i] += 1
        cols[j] += 1
        # Destroy the finishing endpoint before resuming the generator.
        if rows[i] == n and i < m-1:
            held.remove(i)
        if cols[j] == m and j < n-1:
            held.remove(m+j)
        try:
            cell = game.send(on)
        except StopIteration as end:
            if k != m*n-1 or held:
                raise ArithmeticError("incomplete coverage")
            repairs = end.value
            if peak != int(m+n > 2)+int(repairs > 0):
                raise ArithmeticError(("repair charge", problem, word, repairs, peak))
            stats["plays"] += 1
            stats["repairs"] += repairs
            stats["repaired"] += int(repairs > 0)
            stats["multiple_repairs"] += int(repairs > 1)
            return peak
    raise ArithmeticError("too many pairs")


def _forms(m, n):
    return tuple(words((m-1)//2, (n-1)//2))


def _instances(m, n):
    for left in product(range(n), repeat=m-1):
        for right in product(range(m), repeat=n-1):
            yield Units(left, right)


def _profiles(m, n):
    options = _forms(m, n)
    stats = Counter()
    for case in _instances(m, n):
        stats["profiles"] += 1
        legal = case.feasible()
        if m+n <= 8:
            best = case.problem().exact()
            if (best <= 1) != legal:
                raise ArithmeticError(("crossing test", case, best))
            stats["all_ideals"] += 1
        if not legal:
            continue
        stats["admitted"] += 1
        advice = markers(case.comparator())
        succeeds = {word for word in options if _play(case, word, stats) <= 1}
        if advice not in succeeds:
            raise ArithmeticError(("marker decoder failed", case, advice))
        if m+n <= 8:
            for path in words(m-1, n-1):
                pos = [i for i, arm in enumerate(path) if arm == "R"]
                neg = [i for i, arm in enumerate(path) if arm == "C"]
                if (all(j == n-1 or pos[i] < neg[j] for i, j in enumerate(case.rows))
                        and all(i == m-1 or neg[j] < pos[i] for j, i in enumerate(case.columns))):
                    stats["optimal_paths"] += 1
                    if markers(path) not in succeeds:
                        raise ArithmeticError(("another optimum failed", case, path))
        stats["unique"] += int(len(succeeds) == 1)
    return stats


def _prices(total):
    # The verified hidden payoff matrix is exactly two off the diagonal
    # and one on it, so the optimal distributions need just their sizes.
    for bits in range((total-1).bit_length()+1):
        count = min(1 << bits, total)
        largest = (total+count-1)//count
        private = [Fraction(1, len(range(i % count, total, count))) for i in range(total)]
        if min(private) != Fraction(1, largest):
            raise ArithmeticError("unbalanced partition")
        public = [sum((i-j) % total < count for j in range(total)) for i in range(total)]
        if any(v != count for v in public):
            raise ArithmeticError("wrong rotation probability")
        yield [bits, str(2-min(private)), str(2-Fraction(count, total))]


def _lower(m, n):
    options = _forms(m, n)
    total = size(m, n)
    stats = Counter()
    if total != len(options):
        raise ArithmeticError("word count")
    alternatives = {w: hidden(m, n, w) for w in options}
    for w, case in alternatives.items():
        if not case.feasible() or markers(case.comparator()) != w:
            raise ArithmeticError(("invalid hidden path", m, n, w))
        for guess in options:
            price = _play(case, guess, stats)
            if price != 1+int(guess != w):
                raise ArithmeticError(("hidden payoff", m, n, w, guess))
    for u, v in combinations(options, 2):
        t = next(i for i, (a, b) in enumerate(zip(u, v, strict=True)) if a != b)
        x, y = 2*u[:t].count("R"), 2*u[:t].count("C")
        a, b = alternatives[u], alternatives[v]
        first, second = (a, b) if u[t] == "R" else (b, a)
        for i in range(m):
            for j in range(n):
                if i < x or j < y or (i == x and j == y):
                    if a.cell(i, j) != b.cell(i, j):
                        raise ArithmeticError("visible earlier divergence")
                    stats["prefix_checks"] += 1
        for i, j in ((x+1, y), (x, y+1)):
            if first.cell(i, j) != (True, False) or second.cell(i, j) != (False, True):
                raise ArithmeticError("broken fork")
        stats["forks"] += 1
    return dict(stats, words=total, prices=list(_prices(total)))


def _diagonal():
    # Separate unrestricted subclass. The same total per cell, but varying
    # terminal splits. No neutral endpoint or output promise is needed.
    stats = Counter()
    for g in range(1, 9):
        n = 2*g
        for axes in product("RC", repeat=g):
            events, order = [], []
            for block, side in enumerate(axes):
                k = block*2
                for i in (k, k+1):
                    for j in range(k, n):
                        order.append((i, j) if side == "R" else (j, i))
                for j in (k, k+1):
                    for i in range(k+2, n):
                        order.append((i, j) if side == "R" else (j, i))
            for side in "RC":
                events.append(tuple(tuple(int(axes[i//2] == side and j >= (i ^ 1))
                                          for j in range(n)) for i in range(n)))
            p = _zero(*events)
            live = peak = 0
            rows, cols = [0]*n, [0]*n
            for i, j in order:
                if rows[i] != j or cols[j] != i or p.price(i, j) != int(j == (i ^ 1)):
                    raise ArithmeticError("joint increments differ")
                rows[i] += 1
                cols[j] += 1
                live += p.price(i, j)
                peak = max(peak, live)
                if rows[i] == n:
                    live -= p.rows[i][j]
                if cols[j] == n:
                    live -= p.columns[j][i]
            if peak != 1 or live or len(order) != n*n:
                raise ArithmeticError("unit optimum failed")
            stats["inputs"] += 1
            stats["cells"] += len(order)
    return stats


def run():
    cases = list(product(range(1, 5), repeat=2))
    cases += [(3, 5), (5, 3), (4, 5), (5, 4), (5, 5)]
    narrow = [(1, 11), (11, 1), (2, 11), (11, 2), (3, 7), (7, 3)]
    hidden_shapes = list(product(range(1, 10), repeat=2))
    hidden_shapes += [(10, 9), (9, 10), (10, 10), (5, 17), (17, 5)]
    return dict(diagonal=_diagonal(),
                profiles={f"{m}x{n}": _profiles(m, n) for m, n in cases+narrow},
                lower={f"{m}x{n}": _lower(m, n) for m, n in hidden_shapes if m+n > 2})


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
