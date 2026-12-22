"""Small exhaustive checks for paired labels in FIFO queues and sequence digraphs."""
from collections import Counter
from itertools import combinations, permutations, product
import json

from .lifetime_chains_checks import _need
from .lifetime_channels import Channels


def separation(edges, order):
    active = set()
    adjacency = [set() for _ in order]
    for v, u in edges:
        adjacency[v].add(u)
        adjacency[u].add(v)
    width = 0
    for v in order:
        active.add(v)
        width = max(width, sum(bool(adjacency[u]-active) for u in active))
    return width


def _play(q, order):
    queues = q.queues()
    index = [0]*len(queues)
    active = set()
    peak = 0
    for line, token in q.schedule(order):
        _need(token == queues[line][index[line]], "violated local order")
        index[line] += 1
        if token in active:
            active.remove(token)
        else:
            active.add(token)
        peak = max(peak, len(active))
    _need(not active and index == list(map(len, queues)), "incomplete schedule")
    return peak


def _fifo(queues, limit):
    """Search queue prefixes directly. An available second copy is always safe."""
    start = (0,)*len(queues)
    goal = tuple(map(len, queues))
    visited, stack = {start}, [(start, 0)]
    while stack:
        cut, opened = stack.pop()
        if cut == goal:
            return True, len(visited)
        choices = range(len(queues))
        for i, j in enumerate(cut):
            if j < goal[i] and (opened >> queues[i][j]) & 1:
                choices = (i,)
                break
        for i in choices:
            j = cut[i]
            if j == goal[i]:
                continue
            after = opened ^ (1 << queues[i][j])
            if after.bit_count() <= limit:
                step = cut[:i]+(j+1,)+cut[i+1:]
                if step not in visited:
                    visited.add(step)
                    stack.append((step, after))
    return False, len(visited)


def _directed(queues, limit):
    """Search the independent directed layout problem by its first-introduction subsets."""
    size = 1+max(map(max, queues))
    outgoing = [0]*size
    for q in queues:
        later = 0
        for token in reversed(q):
            outgoing[token] |= later & ~(1 << token)
            later |= 1 << token
    all_bits = (1 << size)-1
    visited, stack = {0}, [0]
    while stack:
        placed = stack.pop()
        pending = candidates = all_bits ^ placed
        if not pending:
            return True, len(visited)
        targets = 0
        while pending:
            bit = pending & -pending
            targets |= outgoing[bit.bit_length()-1]
            pending ^= bit
        if (targets & placed).bit_count() > limit:
            continue
        # Introducing all sources of the remaining digraph can only shrink
        # the current and every subsequent incoming boundary.
        sources = candidates & ~targets
        if sources:
            new = placed | sources
            if new not in visited:
                visited.add(new)
                stack.append(new)
            continue
        while candidates:
            bit = candidates & -candidates
            new = placed | bit
            if new not in visited:
                visited.add(new)
                stack.append(new)
            candidates ^= bit
    return False, len(visited)


def _arcs(queues):
    return {(x, y) for q in queues for x, y in combinations(q, 2) if x != y}


def _shape(q):
    lines = q.queues()
    for side in lines[:q.shore], lines[q.shore:]:
        _need(sorted(t for line in side for t in line) == list(range(q.size)), "shore")
    _need(max(map(len, lines)) <= 9, "long line")
    for a, b in combinations(lines, 2):
        _need(len(set(a).intersection(b)) <= 1, "double intersection")
    arcs = _arcs(lines)
    _need(all((y, x) not in arcs for x, y in arcs), "opposite pair")
    for i in range(2):
        _need(max(Counter(pair[i] for pair in arcs).values()) <= 8, "semidegree")
    for copies in (3, 4):
        padded = [[t for t in line for _ in range(copies-1)] for line in lines[:q.shore]]
        padded.extend(lines[q.shore:])
        _need(_arcs(padded) == arcs, "changed by adjacent repeats")


def small():
    sums = Counter()
    for n in range(1, 5):
        pairs = list(combinations(range(n), 2))
        for enabled in product((0, 1), repeat=len(pairs)):
            edges = [e for e, bit in zip(pairs, enabled) if bit]
            q = Channels(n, edges)
            _need(q.size == n+6*(n+2*len(edges)), "size")
            _shape(q)
            sums["graphs"] += 1
            opt = n
            for pi in permutations(range(n)):
                width = separation(edges, pi)
                opt = min(opt, width)
                _need(_play(q, pi) == width+2, "construction")
                sums["schedules"] += 1
            if n <= 3:
                ok, states = _directed(q.queues(), opt)
                _need(not ok, "smaller directed width")
                sums["directed_cases"] += 1
                sums["directed_states"] += states
            if n <= 3 and len(edges) < 3:
                ok, states = _fifo(q.queues(), opt+1)
                _need(not ok, "smaller FIFO peak")
                sums["fifo_cases"] += 1
                sums["fifo_states"] += states
    return dict(sums)


def control():
    q = Channels(2, [(0, 1)], parallel=1)
    for solver, opt in ((_fifo, 2), (_directed, 1)):
        _need(not solver(q.queues(), opt-1)[0] and solver(q.queues(), opt)[0], "one path")
    return dict(directed_width=1, fifo_peak=2, separation=1)


def scale(n):
    path = [(i, i+1) for i in range(n-1)]
    cyclic = path+[(0, n-1)]
    ladder = [(i, i+1) for i in range(0, n, 2)]+[(i, i+2) for i in range(n-2)]
    result = {}
    for name, edges, width in (("path", path, 1), ("cycle", cyclic, 2), ("ladder", ladder, 2)):
        q = Channels(n, edges)
        peak = _play(q, range(n))
        _need(peak == width+2, name)
        result[name] = dict(vertices=n, edges=len(edges), queues=2*q.shore,
                            labels=q.size, peak=peak)
    return result


if __name__ == "__main__":
    print(json.dumps(dict(small=small(), single_path=control(), scale=scale(1024)),
                     indent=2, sort_keys=True))
