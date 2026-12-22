"""Simulate payload walks on raw Python cycles, without packed columns."""

from collections import Counter

import turn_closure as cut
import turn_oracle as movement

PRICE = 144


def before(orbit, terminal, short, probe, mark, previous):
    start = min(orbit)
    cost = mark(start)
    if start == orbit[0] and not short:
        return cost
    order = [*orbit, terminal]
    for k in range(orbit.index(start), len(orbit)):
        cost += probe(order[k])
        if not short or k+1 < len(orbit):
            cost += mark(order[k+1])
    return cost + (0 if short else previous(terminal))


def footprint(orbit, end, p, width):
    if len(orbit) < 3:
        return 0, set()
    fragments = 0
    lines = set()
    for src, target in zip(orbit, [*orbit[1:], end]):
        changed = target ^ p[src]
        assert changed
        where = {int((width * src + j) // 64) for j in range(width) if changed & (1 << j)}
        fragments += len(where)
        lines.update(word // 8 for word in where)
    return fragments, lines


def service(path, end, short, forward, backward, mark, previous, probe):
    """Walk from each destination back through its source fields."""
    ring = {*path} if short else set()
    direct = dict(zip(path, [*path[1:], end]))
    result = [0, 0, 0]
    for src in path:
        dst = direct[src]
        result[0] += forward[src] * probe(src)
        at = dst
        may_jump = True
        while True:
            if may_jump:
                result[0] += backward[dst] * mark(at)
                if at == end and at not in ring:
                    result[0] += backward[dst] * previous(at)
                    may_jump = False
                    at = path[0]
            result[0] += backward[dst] * probe(at)
            if at == src:
                break
            at = direct[at]
        if dst != end or short:
            result[1] += backward[dst] * mark(dst)
        result[2] += (forward[src] + backward[dst])*8

    first = path[0]
    turned = [first, *path[:0:-1]]
    reverse = dict(zip(turned, [*turned[1:], end]))
    charge = 0
    for src in path:
        dst = direct[src]
        at = src
        charge += mark(at) * forward[src]
        jumped = False
        while True:
            charge += probe(at)*forward[src]
            at = reverse[at]
            if at == src:
                break
            if not jumped:
                charge += mark(at)*forward[src]
                if at == end and not short:
                    if src == first:
                        break
                    charge += previous(at)*forward[src]
                    at = first
                    jumped = True
        if dst == end and not short:
            fee = mark(end)+previous(end)+probe(first)
        else:
            tail = reverse[dst]
            fee = mark(dst)+probe(dst)+mark(tail)
            if not short and tail == end:
                fee += previous(end)
        charge += fee*backward[dst]
    canonical, extra, tags = result
    return canonical, charge, canonical+extra+tags, charge+tags

def quote(rows, requests, repeat):
    p = sorted(range(len(rows)), key=lambda i: (rows[i][1], rows[i][2], rows[i][0]))
    inv = [None]*len(p)
    for j, i in enumerate(p):
        inv[i] = j
    f, b = Counter(), Counter()
    for x, y, backward in requests:
        assert (inv if backward else p)[x] == y
        (b if backward else f)[x] += repeat
    mark, previous = movement.metadata(p)
    n = len(p)
    width = (n-1).bit_length()

    def probe(i):
        return movement.probe(width, i)

    uniform = movement.prediction(rows)
    subject = sum(movement_cost(step) for step in (uniform[1], uniform[4]))
    setup = 2*(24*n + movement.ceiling(n))
    tags = movement.vector_bytes(n)
    tagged = setup + tags + 64*((tags+63)//64)
    posting = 0
    values, touched = [], []
    for orbit in movement.orbits(p):
        short = len(orbit) <= movement.STRIDE
        for i in range(0, len(orbit), movement.STRIDE):
            group = orbit[i:i+movement.STRIDE]
            end = p[group[-1]]
            other = [group[0], *group[:0:-1]]
            a, h, stalled, active = service(group, end, short, f, b, mark, previous, probe)
            standard = before(group, end, short, probe, mark, previous)
            back = before(other, end, short, probe, mark, previous)
            count, lines = footprint(other, end, p, width)
            payload = sum(probe(x) for x in group)
            discovery = payload + sum(mark(p[x]) for x in group if not short or p[x] != end)
            posting += a
            subject += h
            tagged += stalled + 2*(standard+discovery) + 8*(len(group) > 2) + 8
            moved = count*32 + 2*payload*(len(group)>2) + 16*len(group)
            values.append(stalled - active + standard - back - moved)
            touched.append(lines)
    gain, chosen = cut.close(values, touched, PRICE)
    if len(values) <= 12:
        assert cut.exhaustive(values, touched, PRICE) == (gain, chosen)
    singles = {i for i, x in enumerate(values) if x > PRICE*len(touched[i])}
    own = sum(values[i] for i in singles) - PRICE*len(set().union(*(touched[i] for i in singles)))
    actual = set().union(*(touched[i] for i in chosen))
    assert singles <= chosen and tagged-gain >= 0
    return dict(posting=posting, subject=subject, tagged=tagged-gain, independent=tagged-own,
                groups=len(values), forced=len(singles), selected=len(chosen),
                positive=sum(x > 0 for x in values), applied_lines=len(actual))


def movement_cost(step):
    return sum(step[key] for key in ("turn_reads", "writes", "tag_reads", "tag_writes",
                                     "scratch_reads", "scratch_writes")) + 64*(step["lines"]+step["tag_lines"])
