"""Derive the stopping game and the discountable-work counterexample from actual arcs."""

from math import gcd

from .game import Game
from .graph import Batch, Observation, metadata, natural, require, walk


def profile(family):
    """Check both sides of every switch, then return the measured ranks and costs."""
    base = Observation(family.reference())
    public = metadata(base.adjacency, family.a, family.block)
    c = 4 * family.a + 2
    horizon = family.levels[-1]
    full = 2 * horizon * c
    require(all(len(word) == full for word in base.words), "unexpected base work")
    reveal, finish = [], []
    for length in family.levels:
        for arm in (0, 1):
            graph = family.negative(arm, length)
            observed = Observation(graph)
            require(metadata(observed.adjacency, family.a, family.block) == public,
                    "visible metadata changed")
            require(observed.words[1 - arm] == base.words[1 - arm], "opposite changed")
            rank = base.difference(observed, arm)
            bill = len(observed.words[arm])
            require(rank == (family.a + 1 if length == 1 else c * (length - 1) + 1),
                    "wrong differing cell")
            require(rank < bill == c * length, "wrong exhaustion")
            require(observed.optimum(False) == observed.optimum(True) == bill,
                    "incorrect negative certificate")
            if arm == 0:
                reveal.append(rank)
                finish.append(bill)
            else:
                require((reveal[-1], finish[-1]) == (rank, bill), "directions disagree")
    game = Game(tuple(reveal), tuple(finish))

    # A fixed positive alternative prevents free negative inference from a
    # promise. Its direct and meeting costs use actual arrival positions.
    pos = Observation(family.positive())
    require(metadata(pos.adjacency, family.a, family.block) == public,
            "positive metadata leak")
    last = game.reveal[-1]
    require(full >= game.finish[-1] + last, "long arm does not protect the prior")
    for arm in (0, 1):
        rank = base.difference(pos, arm)
        require(rank == c * (2 * horizon - 1) + 1 and rank >= 2 * last,
                "positive switch visible too early")
    direct = pos.optimum(False)
    require(direct == c * (4 * horizon - 2) + 1, "direct rank")
    require(pos.optimum(False, last) == direct + last, "direct continuation")
    require(pos.optimum(True, last) == pos.optimum(True) == c * (3 * horizon - 2) + 1 + last,
            "meeting continuation")
    return game


def shared_positive(p, q, h, m=1, *, residual=False, private=False):
    """Build an all-positive instance with real repeated cells and no useful early R."""
    require(all(natural(x) and x for x in (p, q, h, m)) and h >= 2, "invalid shared instance")
    unit = p + q
    b = m * (unit // gcd(p, q))
    if residual:
        require(h == 2 and not private and m == 1, "residual family")
        b = pow(p // gcd(p, q), -1, b)
    overhead = 4 if private else 2
    expected = p * h * (b + overhead) + q * (overhead * h + b)
    z, rem = divmod(expected, unit)
    require(rem == (gcd(p, q) if residual else 0), "inexact crossing")
    fillers = range(1, b)
    decoys = range(b, b + z)
    goal, y = b + z, b + z + 1
    roots = tuple(range(y + 1, y + 1 + h))
    arcs = [(x, y) for x in roots] + [(y, v) for v in fillers]
    if private:
        # Only the dead branch repeats. Each positive path is private.
        for x in roots:
            arcs.extend([(x, x + h), (x + h, goal)])
    else:
        arcs.append((y, goal))
    return Batch(tuple(arcs + [(x, goal) for x in decoys]), roots, goal)


def tied_bill(p, q, h, m=1, *, private=False):
    """Check the common completed successor of both legal tie orders."""
    graph = shared_positive(p, q, h, m, private=private)
    outgoing, incoming = graph.adjacency()
    backward = tuple(walk(incoming, graph.goal))
    selected = [tuple(walk(outgoing, root, graph.goal)) for root in graph.roots]
    events, keys, paid, r = 0, set(), 0, 0
    ties = repeats = 0
    exposed = set(graph.roots)
    for word in selected:
        require(word[-1][2] == graph.goal, "missing direct witness")
        for head, previous, child in word:
            if child:
                exposed.add(child)
            key = (head, previous)
            fresh = key not in keys
            keys.add(key)
            events += 1
            paid += p + q * fresh
            threshold = (p + q) * (r + 1)
            if paid >= threshold:
                r += 1
                require(r < len(backward), "opposite exhausted")
                if paid == threshold:
                    ties += 1
                    repeats += int(not fresh)
            require((p + q) * r <= paid < (p + q) * (r + 1), "gap")
        require(paid == (p + q) * r, "missing final tie")
    # Stronger than checking individual pairs. Every prefix of the first r
    # reverse deliveries misses every possible selected positive arrival.
    arrived = {cell[2] for cell in backward[:r]}
    require(0 not in arrived and exposed.isdisjoint(arrived), "premature reverse witness")
    b = m * ((p + q) // gcd(p, q))
    overhead = 4 if private else 2
    require(events == h * (b + overhead) and len(keys) == overhead * h + b, "physical counts")
    require(repeats >= h - 1 and ties >= h, "missing repeat ties")
    return dict(F=events, U=len(keys), R=r, optimum=paid, cost=paid + (p + q) * r,
                ties=ties, repeated_ties=repeats)


def _pair(fixed, extra_f, extra_r, roots, goal):
    return tuple(Batch(fixed + extra, roots, goal) for extra in (extra_f, extra_r))


def hidden_end():
    return _pair(((1, 2), (2, 3), (3, 3), (4, 4), (4, 5), (5, 6), (7, 7)),
                 ((7, 4),), ((3, 7),), (1, 2), 6)


def retired():
    return _pair(((1, 8), (2, 8), (5, 3), (5, 8)),
                 ((5, 9), (4, 8), (6, 7)), ((5, 7), (6, 8), (4, 9)), (2, 5), 8)


def unstable():
    return _pair(((1, 7), (6, 7), (3, 7)),
                 ((3, 8), (2, 7), (4, 5)), ((3, 5), (4, 7), (2, 8)), (6, 3), 7)
