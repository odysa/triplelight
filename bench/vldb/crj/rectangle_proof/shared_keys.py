"""Independent sequential schedules over same-direction physical posting keys."""
from dataclasses import asdict, dataclass
from fractions import Fraction

from .walks import verdict


@dataclass
class Work:
    cost: int = 0
    purchases: int = 0
    replays: int = 0
    batches: int = 0
    paired: int = 0
    shared: int = 0
    largest: int = 0
    conflicts: int = 0

    def summary(self):
        return asdict(self)


class Instance:
    """A priced snapshot. The online policy may inspect only current frontiers."""

    def __init__(self, graph, demands, known, *, plus=True, inverse=False, meeting=False,
                 price=None):
        self.demands = tuple(demands)
        self.arms = {}
        self.known = {}
        self.free = {}
        self.meeting = meeting
        self._price = price or {}
        if any(type(v) is not int or v <= 0 for v in self._price.values()):
            raise ValueError("prices must be positive integers")
        forward = int(inverse)
        for s, t in self.demands:
            left, right = graph.paths(s, t, inverse)
            self.arms[0, s] = left
            self.arms[1, t] = right
            if s not in self.known:
                choices = tuple(dict.fromkeys(known.get(s, ())))
                self.known[s] = choices
                for a in choices:
                    if a not in graph._edges[forward].get(s, ()):
                        raise ValueError("source does not have the promised direct edge")
                    self.arms[2, a] = graph.route(forward, a)
            free = graph.free(s, t, plus)
            if t in self.known[s]:
                free = True
            if free is not None:
                self.free[s, t] = free
        self.keys = {key for tape in self.arms.values() for key, _ in tape.events}
        self.width = max(map(len, self.known.values()), default=0)

    def price(self, key):
        return self._price.get(key, 1)

    def value(self, keys):
        return sum(map(self.price, keys))

    def answer(self, s, t, positions):
        if (s, t) in self.free:
            return self.free[s, t]
        left, right = self.arms[0, s], self.arms[1, t]
        i, j = positions[0, s], positions[1, t]
        for a in self.known[s]:
            if right.reaches(a, j) or self.arms[2, a].reaches(t, positions[2, a]):
                return True
        proof = verdict(left, right, i, j, self.meeting)
        return proof and proof[1]

    def depths(self, bought):
        result = {}
        for arm, path in self.arms.items():
            k = 0
            while k < len(path.events) and path.events[k][0] in bought:
                k += 1
            result[arm] = k
        return result

    def solved(self, bought, *, shared):
        positions = self.depths(bought)
        if not shared:
            for arm in self.arms:
                if arm[0] == 2:
                    positions[arm] = 0
        return all(self.answer(*p, positions) is not None for p in self.demands)


def schedule(problem, rate, *, policy="clocks", speeds=None):
    """Run a physical-key clock, one shared quota, or an intentionally bad logical pair."""
    rate = Fraction(rate)
    if not 0 <= rate <= 1 or policy not in ("clocks", "quota", "logical"):
        raise ValueError("unknown policy or out-of-range rate")
    if policy != "clocks" and (problem._price or rate and
            (problem.width != 1 or sum(arm[0] == 2 for arm in problem.arms) != 1
             or not all(problem.known.values()))):
        raise ValueError("quota and logical controls price one common continuation at unit cost")
    if speeds is not None and policy != "clocks":
        raise ValueError("role rates require physical clocks")
    if speeds is not None and any(not 0 < Fraction(v) <= 1 for v in speeds.values()):
        raise ValueError("invalid role rate")
    stats = Work()
    pos = dict.fromkeys(problem.arms, 0)
    paid, raised = {}, {}
    answers = []

    def step(arm):
        key, value = problem.arms[arm].events[pos[arm]]
        pos[arm] += 1
        if key in paid:
            if paid[key] != value:
                raise ArithmeticError("inconsistent physical token")
            stats.replays += 1
        else:
            paid[key] = value
            stats.cost += problem.price(key)
            stats.purchases += 1

    for s, t in problem.demands:
        while (answer := problem.answer(s, t, pos)) is None:
            active = [(0, s), (1, t)]
            if rate:
                active.extend((2, a) for a in problem.known[s]
                              if not problem.arms[2, a].done(pos[2, a]))
            front = {arm: problem.arms[arm].events[pos[arm]][0] for arm in active}
            if policy == "logical":
                step(active[0])
                step(active[1])
                stats.paired += 1
                if len(active) == 3 and stats.shared < int(rate * stats.paired):
                    step(active[2])
                    stats.shared += 1
                stats.batches += 1
                continue
            hits = [arm for arm, key in front.items() if key in paid]
            if hits:
                for arm in hits:
                    step(arm)
                continue
            stats.batches += 1
            if policy == "quota":
                if len(active) == 3 and stats.shared < int(rate * (stats.paired + 1)):
                    step(active[2])
                    stats.shared += 1
                else:
                    step(active[0])
                    step(active[1])
                    stats.paired += 1
                continue

            # One undelivered key can occur on several frontiers. Simultaneous
            # demands for it use one clock and the largest required speed.
            speed = {}
            for arm, key in front.items():
                v = rate if arm[0] == 2 else Fraction(1)
                if speeds is not None:
                    v = Fraction(speeds.get(arm, v))
                speed[key] = max(speed.get(key, 0), v)
            stats.largest = max(stats.largest, len(speed))
            stats.conflicts += len(front) - len(speed)
            delta = min((problem.price(k) - raised.get(k, 0)) / v for k, v in speed.items())
            if delta <= 0:
                raise ArithmeticError("invalid clock boundary")
            for k, v in speed.items():
                raised[k] = raised.get(k, 0) + delta * v
            for arm, k in front.items():
                if raised[k] == problem.price(k):
                    step(arm)
        answers.append(answer)
    return stats, answers
