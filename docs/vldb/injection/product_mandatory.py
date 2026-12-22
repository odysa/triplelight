"""Determine which complete nonconstant monomial responses are unavoidable on every extension."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache

from .factor_span import Span, require
from .product_probes import State, minimal


@dataclass(frozen=True)
class Classification:
    necessary: frozenset
    implied: frozenset
    omittable_positive: dict
    omittable_zero: dict
    stats: dict

    @property
    def optional(self):
        return frozenset(self.omittable_positive.keys() | self.omittable_zero.keys())


class Catalog:
    """The signs alone matter, assuming the prior magnitudes have a compatible completion."""

    def __init__(self, rows, observations):
        facts = State(rows)
        require(all(facts.support.values()), "empty support")
        for key, value in observations.items():
            facts.observe(key, value)
        facts.choices()
        self.unknown = {k: v - facts.active for k, v in facts.support.items()}
        self.incident = defaultdict(set)
        for k, symbols in self.unknown.items():
            for symbol in symbols:
                self.incident[symbol].add(k)
        self.pending = frozenset(facts.pending)
        self.implied = frozenset(set(rows) - self.pending - observations.keys())
        residuals = {z - facts.active for z in facts.zeros}
        self.blockers = tuple(sorted(minimal(residuals), key=lambda t: (len(t), sorted(t))))
        self.live = {k: facts.rows[k] for k, t in self.unknown.items() if not self.conflict(t)}
        require(self.live.keys() >= self.pending, "retained impossible product")
        self.stats = Counter(rows=len(rows), known=len(observations), live=len(self.live),
                             blockers=len(self.blockers), pending=len(self.pending))

    def conflict(self, active):
        return next((b for b in self.blockers if b <= active), None)

    def positive(self, cap):
        """Search for dependence circuits avoiding every forbidden simultaneous activation."""
        @cache
        def seek(allowed):
            self.stats["rank_systems"] += 1
            require(self.stats["rank_systems"] <= cap, "rank search budget")
            basis = Span({k: self.live[k] for k in sorted(allowed)})
            answers, pending = {}, []
            for circuit in basis.dependencies:
                labels = self.pending.intersection(circuit)
                if not labels:
                    continue
                active = frozenset().union(*(self.unknown[k] for k in circuit))
                conflict = self.conflict(active)
                if conflict:
                    pending.append((labels, conflict))
                else:
                    answers.update(dict.fromkeys(labels, active))
            conflict = next((b for labels, b in pending if not labels <= answers.keys()), None)
            if conflict:
                # Every feasible assignment disables at least one of these factors.
                self.stats["rank_splits"] += 1
                for x in sorted(conflict):
                    answers.update(seek(allowed - self.incident[x]))
            return answers

        result = seek(frozenset(self.live)) if self.pending else {}
        self.stats["rank_reuse"] += seek.cache_info().hits
        seek.cache_clear()
        return result

    def negative(self, cap):
        """Deactivate one shared symbol and certify all outside coordinates of a competing zero."""
        def cover(candidates, active):
            self.stats["support_states"] += 1
            require(self.stats["support_states"] <= cap, "support search budget")
            next_rows = next((options for v, options in candidates if v not in active), None)
            if next_rows is None:
                return active
            for name in next_rows:
                enlarged = active | self.unknown[name]
                if not self.conflict(enlarged):
                    answer = cover(candidates, enlarged)
                    if answer is not None:
                        return answer
            return None

        def alternative(label):
            own = self.unknown[label]
            for x in sorted(own):
                possible = self.live.keys() - self.incident[x]
                for other in sorted(self.incident[x] - {label}):
                    outside = self.unknown[other] - own
                    candidates = [(v, sorted(possible & self.incident[v])) for v in sorted(outside)]
                    candidates.sort(key=lambda item: len(item[1]))
                    if candidates and not candidates[0][1]:
                        continue
                    witness = cover(candidates, frozenset())
                    if witness is not None:
                        return witness
            return None

        result = {}
        for label in sorted(self.pending):
            witness = alternative(label)
            if witness is not None:
                result[label] = witness
        return result


def classify(rows, observations, *, cap=100_000):
    """Analyze a single catalog without opening missing responses. Refuse any truncated proof."""
    instance = Catalog(rows, observations)
    positive = instance.positive(cap)
    negative = instance.negative(cap)
    necessary = frozenset(instance.pending - positive.keys() - negative.keys())
    return Classification(necessary, instance.implied, positive, negative, dict(instance.stats))
