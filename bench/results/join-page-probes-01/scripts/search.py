"""Optional floating-point search for the block priors in discount.py.

For symmetric layer masses p, maximize their total subject to every
discounted decision-tree strategy having unnormalized success at most 1.
A small LP starts with individual mass caps. A dynamic program identifies
a violated linear inequality to add. The exact integer certificate is the
authority regardless of floating-point ties or stopping tolerances here.
"""

from math import comb, log2


def maximize(coefficients, objective):
    """Dictionary simplex for max c.x subject to Ax<=1 and x>=0."""
    n = len(objective)
    basic = list(range(n, n + len(coefficients)))
    free = list(range(n))
    rows = [list(x) + [1.0] for x in coefficients] + [list(objective) + [0.0]]
    for _ in range(2048):
        col = min(
            (i for i in range(n) if rows[-1][i] > 1e-9), key=free.__getitem__, default=None
        )
        if col is None:
            solution = [0.0] * n
            for i, j in enumerate(basic):
                if j < n:
                    solution[j] = rows[i][-1]
            return solution
        pivot_row = min(
            (i for i, row in enumerate(rows[:-1]) if row[col] > 1e-10),
            key=lambda i: (rows[i][-1] / rows[i][col], basic[i]),
        )
        row = rows[pivot_row]
        pivot = row[col]
        row[col] = 1.0
        normalized = [x / pivot for x in row]
        for i, other in enumerate(rows):
            if i == pivot_row:
                continue
            factor = other[col]
            other[col] = 0.0
            rows[i] = [a - factor * b for a, b in zip(other, normalized, strict=True)]
        rows[pivot_row] = normalized
        basic[pivot_row], free[col] = free[col], basic[pivot_row]
    raise RuntimeError("simplex iteration limit reached")


def payoff(row, masses):
    return sum(a * b for a, b in zip(row, masses, strict=True))


def candidate(q, gamma, t):
    """Find the symmetric prior for a single repeated block size q."""
    n = q // 2 + 1
    coefficients = [[float(i == j) for i in range(n)] for j in range(n)]
    objective = [1 if j * 2 == q else 2 for j in range(n)]
    binomial = [comb(q, j) for j in range(q + 1)]
    # With u unseen bits and j exposed ones, a guess of i more ones
    # selects a single weight layer with this coefficient.
    choices = [
        [
            [(min(i + j, q - i - j), comb(u, i) / binomial[i + j]) for i in range(u + 1)]
            for j in range(q - u + 1)
        ]
        for u in range(q + 1)
    ]
    for rounds in range(100):
        masses = maximize(coefficients, objective)
        rows = [[0.0] * n] * (q + 2)
        for choices_at_u in choices:
            current = []
            for j, guesses in enumerate(choices_at_u):
                row = [(a + b) / gamma for a, b in zip(rows[j], rows[j + 1], strict=True)]
                stop, i, weight = max((masses[i] * c, i, c) for i, c in guesses)
                if stop > payoff(row, masses):
                    row = [0.0] * n
                    row[i] = weight
                current.append(row)
            rows = current
        success = payoff(rows[0], masses)
        if success < 1.00000001:
            total = payoff(masses, objective)
            estimate = (4096 // q) * log2(total / success / gamma**t)
            return round(estimate, 3), rounds, [round(v * 10000) for v in masses]
        coefficients.append(rows[0])
    raise RuntimeError("separation iteration limit reached")


if __name__ == "__main__":
    for size in (13, 14):
        print(size, candidate(size, 1.2, 5))
