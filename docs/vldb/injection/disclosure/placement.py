"""Five-slot obstruction for opaque placement with an explicit satisfying witness."""
from dataclasses import dataclass
from itertools import combinations, product

from ..factor_span import require


@dataclass(frozen=True)
class Transcript:
    blocks: tuple
    known: tuple
    changed: tuple | None


def observations(words, slots):
    """Every key is a direct degree-one anchored lookup. Five initially empty slots."""
    cache = [None] * 5
    events = []
    for request in words:
        hits = []
        for key in request:
            slot = slots[key]
            require(0 <= slot < len(cache), "bad assignment")
            hits.append(cache[slot] == key)
            cache[slot] = key
        n, h = len(request), sum(hits)
        # Lookups, hits, writes, searches and visits. Every full request returns one.
        events.append((n, h, n - h, n - h, n - h))
    return tuple(events), 0 if hits[0] else 2


def build(n, edges, coloring=None):
    """Reduce a simple graph. A given 3-coloring produces a second certificate."""
    pairs = []
    known = [0] * n
    changed = None if coloring is None else list(coloring)
    if changed is not None:
        require(len(changed) == n and set(changed) <= {0, 1, 2}, "invalid coloring")
    for u, v in edges:
        require(0 <= u < v < n, "invalid edge")
        w, a, b = range(len(known), len(known) + 3)
        pairs.extend(((w, v), (a, b), (u, a), (u, b), (w, a), (w, b)))
        known.extend((1, 2, 3))
        if changed is not None:
            require(changed[u] != changed[v], "bad witness")
            changed.extend((changed[u], (changed[u] + 1) % 3, (changed[u] + 2) % 3))


    x, y, z = range(len(known), len(known) + 3)
    pairs.extend(product((x, y), range(x)))
    pairs.append((x, z))
    fillers = tuple(range(x + 3, x + 8))
    blocks = [fillers, fillers]
    for u, v in pairs:
        blocks.extend(((u, v, u), fillers))
    blocks.extend(((x,), (z,), (y,), (x, z)))
    known.extend((4, 4, 0, *range(5)))
    if changed is not None:
        changed.extend((3, 4, 4, *range(5)))
    return Transcript(tuple(blocks), tuple(known), None if changed is None else tuple(changed))


def palette_checks():
    for assignment in product(range(5), repeat=5):
        words = tuple(range(5))
        logs, _ = observations((words, words), assignment)
        require((logs[-1][1] == 5) == (len(set(assignment)) == 5), "invalid reset")
    for x, y, z in product(range(5), repeat=3):
        if x == z:
            continue
        logs, effect = observations(((0,), (2,), (1,), (0, 2)), (x, y, z))
        require((logs[-1][1] == 1) == (y in (x, z)), "last ambiguity")
        require(effect == 2 * (x == y), "wrong displacement")
    for u, v in product(range(5), repeat=2):
        fillers = tuple(range(2, 7))
        logs, _ = observations((fillers, (0, 1, 0), fillers), (u, v, *range(5)))
        require((logs[1][1], logs[2][2]) == (int(u != v), 1 + int(u != v)), "bad test")
    for u, v in product(range(3), repeat=2):
        possible = any(w != v and a != b and u not in (a, b) and w not in (a, b)
                       for w, a, b in product(range(3), repeat=3))
        require(possible == (u != v), "unexpected gadget projection")


def validate(limit=5):
    palette_checks()
    cases = changed = 0
    for n in range(1, limit + 1):
        palette = tuple(combinations(range(n), 2))
        for mask in range(1 << len(palette)):
            edges = [(u, v) for i, (u, v) in enumerate(palette) if mask & (1 << i)]
            witness = next((c for c in product(range(3), repeat=n) if all(c[u] != c[v] for u, v in edges)), None)
            trace = build(n, edges, witness)
            logs, effect = observations(trace.blocks, trace.known)
            require(effect == 2 and max(map(len, trace.blocks)) <= 5, "wrong base")
            require(logs[1][1] == 5 and all(r[1] == 1 for r in logs[2:-4:2])
                    and all(r[1] == 3 for r in logs[3:-4:2]), "wrong edge profile")
            if trace.changed is not None:
                require(observations(trace.blocks, trace.changed) == (logs, 0), "new placement mismatch")
                changed += 1
            cases += 1
    return dict(max_vertices=limit, graphs=cases, both_witnesses=changed, known_only=cases-changed,
                palette_assignments=5**5, decisive_edges=25, terminal_colors=100, gadget_endpoints=9)
