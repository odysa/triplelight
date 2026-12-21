"""Compare exhaustion against a shortcut using only wholly cached adjacency."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import count, product
import json

from .walks import Snapshot, verdict


@dataclass
class History:
    paid: list
    boundaries: list
    deliveries: list
    answers: list
    reasons: list


def _excluded(guard, path, level, goal):
    if guard is None:
        return False
    u = path.sole_pending[level]
    return ((u == guard.root or u in guard.arrival)
            and goal != guard.root and goal not in guard.arrival)


def simulate(graph, rows, *, meeting, seal, plus=True, inverse=False):
    """Advance all available next postings before any new purchase."""
    position = defaultdict(int)
    purchased = {}
    guards = [None, None]
    history = History([], [], [], [], [])
    for s, t in rows:
        pair = graph.paths(s, t, inverse)
        roles = (0, s), (1, t)
        delivered = 0
        changed = seal
        free = graph.free(s, t, plus)
        answer = None if free is None else ("zero", free)
        while answer is None:
            x, y = (position[key] for key in roles)
            answer = verdict(*pair, x, y, meeting)
            if answer is not None:
                break
            if changed and (_excluded(guards[0], pair[0], x, t)
                            or _excluded(guards[1], pair[1], y, s)):
                answer = "seal", False
                break
            changed = False
            upcoming = pair[0].events[x], pair[1].events[y]
            hit = [key in purchased for key, _ in upcoming]
            for side, (key, value) in enumerate(upcoming):
                if any(hit) and not hit[side]:
                    continue
                if not hit[side]:
                    history.paid.append(key)
                    purchased[key] = value
                elif purchased[key] != value:
                    raise ArithmeticError("a physical posting was assigned two values")
                position[roles[side]] += 1
                delivered += 1
                if seal and value is None:
                    changed = True
                    path, old = pair[side], guards[side]
                    size = 0 if old is None else len(old.arrival)
                    if path.done(position[roles[side]]) and len(path.arrival) > size:
                        guards[side] = path
        history.boundaries.append(len(purchased))
        history.deliveries.append(delivered)
        history.answers.append(answer[1])
        history.reasons.append(answer[0])
    return history


def compare(graph, rows, *, meeting, plus=True, inverse=False):
    options = dict(meeting=meeting, plus=plus, inverse=inverse)
    ordinary = simulate(graph, rows, seal=False, **options)
    shortcut = simulate(graph, rows, seal=True, **options)
    closure = graph.closure({s for s, _ in rows}, plus, inverse)
    reference = [t in closure[s] for s, t in rows]
    if ordinary.answers != reference or shortcut.answers != reference:
        raise ArithmeticError("replay disagrees with reachability")
    if ordinary.paid != shortcut.paid or ordinary.boundaries != shortcut.boundaries:
        raise ArithmeticError("posting purchases changed")
    a = b = 0
    for paid, union, seal in zip(ordinary.boundaries, ordinary.deliveries, shortcut.deliveries):
        a += union
        b += seal
        if b > 2 * a - paid:
            raise ArithmeticError("delivery bound violated")
    return ordinary, shortcut


def family(m, r):
    """m entry roots sharing a forward tail and m exit roots sharing a reverse tail."""
    if m < 1 or m % 2 == 0 or r < 0 or (r == 0 and m != 1):
        raise ValueError("positive odd width, positive depth or the base case")
    fresh = count()
    a, b, q, z = (next(fresh) for _ in range(4))
    sources, targets, left, right = [[next(fresh) for _ in range(n)] for n in (m, m, r, r)]
    edges = []

    def chain(vertices):
        edges.extend(zip(vertices, vertices[1:]))

    for s in sources:
        chain([a, s, *left])
    for t in targets:
        chain([a, *right, t, q])
    guard = 6 * m + 4 * r + 1
    preload = 3 * m + 2 * r
    chain([b, *(next(fresh) for _ in range((preload - 1) // 2))])
    chain([*(next(fresh) for _ in range((guard + 1) // 2)), z])
    rows = [(a, z), (b, q)]
    for s, t in zip(sources, targets):
        rows.extend([(s, z), (s, t)])
    return Snapshot(range(next(fresh)), edges), rows


def equality(m, r, meeting):
    graph, rows = family(m, r)
    ordinary, shortcut = compare(graph, rows, meeting=meeting)
    f, b, tail = 6 * m + 4 * r + 1, 3 * m + 2 * r, 2 * r + 1
    if (len(ordinary.paid) != 2 * (f + b) or
            ordinary.deliveries != [2 * f, 2 * b] + [tail, 0] * m or
            shortcut.deliveries != [2 * f, 2 * b] + [0, 2 * tail] * m or
            shortcut.reasons.count("seal") != m):
        raise ArithmeticError("failed equality construction")
    first, second = compare(graph, rows[:1] + rows[2::2], meeting=meeting)
    if first.deliveries != [2 * f] + [tail] * m or second.deliveries != [2 * f] + [0] * m:
        raise ArithmeticError("failed savings construction")
    return dict(m=m, r=r, meeting=meeting, purchased=len(ordinary.paid),
                union=sum(ordinary.deliveries), seal=sum(shortcut.deliveries),
                reduced_union=sum(first.deliveries), reduced_seal=sum(second.deliveries))


def exhaustive():
    """Every 3-node relation with fixed, explicitly enumerated demand orders."""
    keys = list(product(range(3), repeat=2))
    orders = [keys, keys[::-1], [(b, a) for a, b in keys], keys[::2] + keys[1::2]]
    totals = Counter(fewer=0, same=0, more=0)
    for mask in range(1 << len(keys)):
        graph = Snapshot(range(3), (p for i, p in enumerate(keys) if mask & (1 << i)))
        for rows, meeting, plus in product(orders, (False, True), (False, True)):
            union, seal = compare(graph, rows, meeting=meeting, plus=plus)
            a, b = sum(union.deliveries), sum(seal.deliveries)
            totals["cases"] += 1
            totals["cuts"] += seal.reasons.count("seal")
            totals["same" if a == b else "more" if b > a else "fewer"] += 1
    return totals


if __name__ == "__main__":
    widths = [(1, 0), (1, 1), (3, 5), (9, 9), (31, 31), (101, 101)]
    cases = [equality(m, r, meet) for m, r in widths for meet in (False, True)]
    print(json.dumps(dict(tiny=exhaustive(), equality=cases), indent=2, sort_keys=True))
