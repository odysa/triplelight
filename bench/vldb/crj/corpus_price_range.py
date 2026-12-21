"""Exact uncertainty sets for prices on a fixed multiset of queries."""
from fractions import Fraction

import corpus_price_game as game
from corpus_pack import require, uint

SCOPES = ("common", "independent", "arbitrary")


def strongest(bounds, costs):
    """Worst finite price assignment for fixed expected costs. A one selects the high endpoint."""
    require(list(bounds) == list(costs) and costs, "unscored query")
    shifts = []
    numerator = denominator = 0
    for i, (key, (low, high)) in enumerate(bounds.items()):
        left, right = costs[key]
        require(0 < low < high, "non-increasing offline price endpoints")
        numerator += left
        denominator += low
        shifts.append((Fraction(right-left, high-low), i, right-left, high-low))
    mask = ["0"] * len(bounds)
    best, witness = Fraction(numerator, denominator), "".join(mask)
    for _, i, delta, slope in sorted(shifts, reverse=True):
        numerator += delta
        denominator += slope
        mask[i] = "1"
        candidate = Fraction(numerator, denominator)
        if candidate > best:
            best, witness = candidate, "".join(mask)
    return best, witness


class Panel:
    """Lower and upper costs use the same query and arm order throughout."""

    def __init__(self, bounds, queries, unbounded):
        require(bounds and list(bounds) == list(queries), "incomplete price panel")
        self.bounds = bounds
        self.queries = queries
        self.arms = list(next(iter(queries.values())))
        require(self.arms and all(list(row) == self.arms for row in queries.values()), "incomplete price arms")
        for key, opt in bounds.items():
            require(len(opt) == 2 and all(uint(v, 1) for v in opt), "invalid offline price endpoints")
            require(unbounded or opt[1] > opt[0], "finite range needs increasing costs")
            for pair in queries[key].values():
                require(len(pair) == 2 and all(uint(c, o) for c, o in zip(pair, opt)), "below offline optimum")
        self.unbounded = unbounded

    def _pooled(self, mask):
        which = dict(zip(self.bounds, map(int, mask), strict=True))
        best = sum(self.bounds[q][i] for q, i in which.items())
        return {a: Fraction(sum(self.queries[q][a][i] for q, i in which.items()), best) for a in self.arms}

    def _rows(self, scope):
        require(scope in SCOPES, "unknown price scope")
        n = len(self.bounds)
        initial = {}
        if scope != "arbitrary":
            for digit in ("0", "1"):
                initial[digit*n] = self._pooled(digit*n)
        if scope == "arbitrary" or (scope == "independent" and self.unbounded):
            for q, values in self.queries.items():
                for i in ((0, 1) if scope == "arbitrary" else (1,)):
                    initial[f"{q}/{i}"] = {a: Fraction(pair[i], self.bounds[q][i]) for a, pair in values.items()}
        return initial

    def _response(self, weights):
        costs = {k: [sum(w * row[a][i] for a, w in weights.items()) for i in (0, 1)]
                 for k, row in self.queries.items()}
        return strongest(self.bounds, costs)

    def solve(self, scope):
        """Add a finite independent-price assignment only when it violates the current optimum."""
        rows = self._rows(scope)
        separate = scope == "independent" and not self.unbounded
        while True:
            matrix = {a: [row[a] for row in rows.values()] for a in self.arms}
            choice = game.solve(list(rows), matrix)
            if not separate:
                break
            value, mask = self._response(choice["weights"])
            if value == choice["ratio"]:
                break
            require(value > choice["ratio"] and mask not in rows, "invalid assignment cut")
            rows[mask] = self._pooled(mask)
        # A losing pure arm might attain its worst loss outside the generated rows.
        scores = {a: self._response({a: 1})[0] if separate else max(matrix[a]) for a in self.arms}
        best = min(scores.values())
        ties = [a for a in self.arms if scores[a] == best]
        require(best >= choice["ratio"], "pure beats optimum")
        return dict(pure=ties[0], pure_ties=ties, scores=scores, mixed=choice, constraints=list(rows))

    def study(self):
        """Evaluate common prices, independent prices and arbitrary query frequencies."""
        answers = {scope: self.solve(scope) for scope in SCOPES}
        for a, b in zip(SCOPES, SCOPES[1:]):
            require(answers[a]["mixed"]["ratio"] <= answers[b]["mixed"]["ratio"]
                    and all(answers[a]["scores"][k] <= answers[b]["scores"][k] for k in self.arms),
                    "non-nested price scopes")
        return answers

    def assess(self, choices):
        """Score one already chosen distribution per query, including held-out decisions."""
        require(list(choices) == list(self.bounds), "unscored assignment")
        expected = {}
        for q, weights in choices.items():
            require(weights.keys() <= set(self.arms) and all(w > 0 for w in weights.values())
                    and sum(weights.values()) == 1, "invalid scoring probabilities")
            expected[q] = [sum(w * self.queries[q][a][i] for a, w in weights.items()) for i in (0, 1)]
        pooled = [Fraction(sum(pair[i] for pair in expected.values()),
                           sum(pair[i] for pair in self.bounds.values())) for i in (0, 1)]
        worst = [max(Fraction(expected[q][i], opt[i]) for q, opt in self.bounds.items()) for i in (0, 1)]
        independent = max(pooled[0], worst[1]) if self.unbounded else strongest(self.bounds, expected)[0]
        return dict(common=max(pooled), independent=independent, arbitrary=max(worst))

    def holdout(self):
        """Fit without each query, then deploy only that fold's distribution on the omitted query."""
        if len(self.bounds) < 2:
            return None
        held = {s: dict(pure={}, mixed={}) for s in SCOPES}
        ties = {s: {} for s in SCOPES}
        omitted = {}
        for q in self.bounds:
            bounds = {k: v for k, v in self.bounds.items() if k != q}
            panel = Panel(bounds, {k: self.queries[k] for k in bounds}, self.unbounded)
            for scope, choice in panel.study().items():
                ties[scope][q] = choice["pure_ties"]
                held[scope]["pure"][q] = {choice["pure"]: 1}
                held[scope]["mixed"][q] = choice["mixed"]["weights"]
            omitted[q] = {a: max(Fraction(x, y) for x, y in zip(self.queries[q][a], self.bounds[q]))
                          for a in ties["arbitrary"][q]}
        report = {s: {k: dict(choices=t, ratio=self.assess(t)[s]) for k, t in variants.items()}
                  for s, variants in held.items()}
        for scope, assignments in ties.items():
            report[scope]["pure"]["training_ties"] = assignments
        # With arbitrary query frequencies only the largest held-out ratio matters.
        report["arbitrary"]["pure"].update(
            omitted_scores=omitted, attainable_extrema=[max(f(v.values()) for v in omitted.values())
                                                     for f in (min, max)])
        return report
