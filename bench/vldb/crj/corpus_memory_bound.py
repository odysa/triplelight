"""One-sided, bounded lower witnesses for SELECT * products and correlated stars."""
from collections import Counter
from itertools import islice
from math import prod

from corpus_memory_index import prefix
from corpus_pack import require, uint


def variables(atom):
    return (v for v in atom if isinstance(v, str))


def partition(atoms):
    """Every free variable belongs to exactly one returned factor."""
    groups = []
    for atom in atoms:
        names = set(variables(atom))
        group = [atom]
        for i in reversed(range(len(groups))):
            other, terms = groups[i]
            if other & names:
                names |= other
                group.extend(terms)
                groups.pop(i)
        groups.append((names, group))
    return [tuple(group) for _, group in groups]


def factor(db, atoms, rounds):
    """Find one binding of the shared variable and count its private extensions."""
    counts = [db.count(a) for a in atoms]
    freq = Counter(x for a in atoms for x in variables(a))
    shared = [x for x, n in freq.items() if n > 1]
    if not all(counts):
        return 0, True
    if not shared:
        return prod(counts), True
    if len(shared) != 1:
        return 0, False
    var, = shared
    drivers = [a for a in atoms if var in a and prefix(a, var)]
    if not drivers:
        return 0, False
    target = 0
    for _ in range(rounds):
        values = [db.seek(a, var, target) for a in drivers]
        if None in values:
            return 0, True
        if min(values) == max(values):
            bound = [tuple(values[0] if t == var else t for t in a) for a in atoms]
            # Each remaining variable now occurs once. A singleton driver
            # also rules out any alternative value of the shared variable.
            return prod(db.count(a) for a in bound), min(map(db.count, drivers)) == 1
        target = max(values)
    return 0, False


def witness(db, atoms, rounds):
    factors = [factor(db, group, rounds) for group in partition(atoms)]
    exact = all(done for _, done in factors) or (0, True) in factors
    return dict(factors=[n for n, _ in factors], exact=exact)


def lower(record):
    return prod(record["factors"])


def centers(db, patterns, optional, paths, rounds=5):
    if not patterns:
        return dict(factors=[0], exact=False)
    # Maximum of independently valid lower bounds, never their sum.
    proofs = [witness(db, choice, rounds if i == 0 else 0) for i, choice in enumerate(patterns)]
    if optional:
        proofs.append(witness(db, (*patterns[0], *optional), 0))
    best = max(proofs, key=lower)
    best["exact"] &= not (paths or optional)
    return best


def triangle(db, atoms, cap=100_000):
    """Stream a lower certificate for a motif with three repeated roles.

    Only endpoint equalities and role positions matter. The center number
    in the public trace is its discovery ordinal within this proof.
    """
    first, second, third, root, left, right, tip, *extra = atoms
    x, a, i = first
    y, _, j = second
    z, _, k = third
    q, b, _ = root
    v, w, out, c = left[0], right[0], tip[2], extra[0][1]
    names = (x, y, z, i, j, k, q, v, w, out)
    require(len(set(names)) == 10 and all(isinstance(t, str) for t in names)
            and all(isinstance(t, int) for t in (a, b, c))
            and atoms == ((x,a,i), (y,a,j), (z,a,k), (q,b,i), (v,b,j), (w,b,k),
                           (w,b,out), (v,c,x), (w,c,y), (w,c,z)), "unexpected role structure")

    def values(atom, variable):
        target = 0
        while (item := db.seek(atom, variable, target)) is not None:
            yield item
            target = item + 1

    def pairs():
        for u in values(("u", a, "z"), "u"):
            for end in values((u, a, "z"), "z"):
                yield u, end

    def triangles(u, end):
        target = 0
        for _ in range(8):
            key = db.seek(("w", c, u), "w", target)
            if key is None:
                break
            candidate = db.seek(("w", b, end), "w", key)
            if candidate is None:
                break
            if candidate == key:
                yield key
                target = key + 1
            else:
                target = candidate

    # Bounded fan-out. Equal hidden terms reached through different
    # middle nodes still contribute separate SELECT * bindings.
    memo = {}

    def fringe(value):
        if value not in memo:
            memo[value] = sum(db.count(("v", b, end))
                              for u in islice(values((value, c, "u"), "u"), 18)
                              for end in islice(values((u, a, "end"), "end"), 18))
        return memo[value]

    centers, events = {}, []
    score = 0
    for pos, (u, end) in enumerate(islice(pairs(), 2048), 1):
        for key in triangles(u, end):
            degree = db.count((key, b, "z"))
            incoming = db.count(("v", b, end))
            index, terms, total = centers.get(key, (len(centers), 0, 0))
            score -= degree * terms * total
            terms += 1
            neighbors = []
            for neighbor in islice(values(("v", b, end), "v"), 256):
                n = fringe(neighbor)
                neighbors.append(n)
                total += n
                if score + degree * terms * total > cap:
                    break
            centers[key] = (index, terms, total)
            score += degree * terms * total
            events.append([pos, index, degree, incoming, neighbors])
            if score > cap:
                return dict(events=events, memo_keys=len(memo))
    return dict(events=events, memo_keys=len(memo))


def replay(trace, limit, triples, cap=100_000):
    """Check discovery order and replay only a prefix of each neighbor list."""
    centers = []
    previous, cohort = 0, set()
    require(trace.keys() == {"events", "memo_keys"} and uint(trace["memo_keys"]), "motif trace")
    neighbors = score = widest = 0
    for i, (pos, index, degree, incoming, marks) in enumerate(trace["events"]):
        require(score <= cap, "continued past threshold")
        require(uint(pos, 1) and previous <= pos <= 2048 and uint(index) and index <= len(centers)
                and uint(degree, 1) and degree <= triples and uint(incoming, 1) and incoming <= triples,
                "motif counters")
        if pos > previous:
            cohort.clear()
        previous = pos
        require(index not in cohort and len(cohort) < 8, "duplicate center or exceeded round budget")
        cohort.add(index)
        if index == len(centers):
            centers.append([degree, 0, 0, 0, 0])
        record = centers[index]
        require(record[0] == degree and isinstance(marks, list) and 0 < len(marks) <= min(256, incoming)
                and all(uint(v) and v <= 18 * 18 * triples for v in marks), "invalid degree or fringe")
        score -= degree * record[1] * record[4]
        record[1] += 1
        record[2] += incoming
        record[3] += sum(marks[:limit])
        record[4] += sum(marks)
        score += degree * record[1] * record[4]
        require(len(marks) == min(256, incoming) or
                (i == len(trace["events"]) - 1 and score > cap), "early truncation")
        neighbors += len(marks)
        widest = max(widest, len(marks))
    require(widest <= trace["memo_keys"] <= neighbors, "unexplained memo keys")
    return dict(prefix=previous, centers=len(centers), neighbor_probes=neighbors,
                diagonal=sum(d * s * s * f for d, s, f, _, _ in centers),
                lower=sum(d * s * h for d, s, _, h, _ in centers))
