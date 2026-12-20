"""Charge repeats under a hard cap on simultaneously resident traversal roots."""
from collections import Counter, OrderedDict
from dataclasses import dataclass

from .cut import minimum
from .graph import Cursor, LimitExceeded
from .rectangle import rectangle, weights
from .replay import verdict


@dataclass
class Schedule:
    answers: dict
    episodes: dict
    lengths: dict
    peak: int
    degree_limit: int

    @property
    def work(self):
        return sum(self.lengths.values())

    def bounds(self, demands):
        """Independent, offline check. No clone from another episode can pay an obligation."""
        clones = {keys: demands[pair] for pair, keys in self.episodes.items()}
        global_opt = minimum(demands)
        episode_opt = minimum(clones)
        truncated = 0
        for (role, root, _), length in self.lengths.items():
            allocation = global_opt.forward if role == "f" else global_opt.reverse
            truncated += min(length, allocation[root])
        # Truncation bounds the online charge. It need not be a feasible cut.
        if not (global_opt.cost <= episode_opt.cost <= self.work <= 2 * min(episode_opt.cost, truncated)
                and max(episode_opt.cost, truncated) <= self.degree_limit * global_opt.cost):
            raise ArithmeticError("episode cost bound violated")
        return global_opt.cost, episode_opt.cost, truncated


def bounded(graph, rows, slots, *, plus=True, inverse=False, meeting=False, policy="pin", max_events=65_536):
    """Retain pins and use recency for everything else, with both current roots protected."""
    if type(slots) is not int or slots < 2 or policy not in ("pin", "lru", "reset"):
        raise ValueError("expected at least two root slots and a known policy")
    forward, reverse = graph.orient(inverse)
    degree = Counter()
    demands = dict.fromkeys(rows)
    for s, t in demands:
        if graph.free(s, t, plus) is None:
            degree["f", s] += 1
            degree["r", t] += 1
    pins = {key for key, _ in degree.most_common(slots - 2)} if policy == "pin" else set()
    limit = max((d for key, d in degree.items() if key not in pins), default=1)
    result = Schedule({}, {}, {}, 0, limit)
    cache = OrderedDict()
    serial = events = 0
    for s, t in demands:
        answer = graph.free(s, t, plus)
        if answer is not None:
            result.answers[s, t] = answer
            continue
        if policy == "reset":
            cache.clear()
        keys = ("f", s), ("r", t)
        for key, adjacency in zip(keys, (forward, reverse)):
            if key not in cache:
                if len(cache) == slots:
                    victim = next(k for k in cache if k not in pins and k not in keys)
                    del cache[victim]
                serial += 1
                episode = (*key, serial)
                cache[key] = episode, Cursor(key[1], adjacency)
            cache.move_to_end(key)
        result.peak = max(result.peak, len(cache))
        (left, f), (right, r) = (cache[key] for key in keys)
        result.episodes[s, t] = left, right
        met = meeting and not f.arrived.isdisjoint(r.arrived)
        while (answer := verdict(f, r, met)) is None:
            if events + 2 > max_events:
                raise LimitExceeded("online_events")
            a, b = f.step(), r.step()
            events += 2
            if meeting:
                met |= (a is not None and r.seen(a)) or (b is not None and f.seen(b))
        result.answers[s, t] = answer[1]
        result.lengths[left], result.lengths[right] = f.length, r.length
        # Avoid keeping references to evicted cursors in the next iteration.
        del f, r
    return result


def strips(graph, left, right, slots, *, plus=True, inverse=False):
    """One-sided count only. Hold at most slots - 1 roots from the smaller side."""
    if type(slots) is not int or slots < 2:
        raise ValueError("at least two root slots required")
    left, right = weights(left), weights(right)
    if len(left) < len(right):
        left, right, inverse = right, left, not inverse
    count = work = blocks = 0
    keys = list(right)
    for start in range(0, len(right), slots - 1):
        strip = {v: right[v] for v in keys[start:start + slots - 1]}
        result = rectangle(graph, left, strip, plus=plus, inverse=inverse, count_only=True)
        count += result.count
        work += result.work
        blocks += 1
    return count, work, blocks
