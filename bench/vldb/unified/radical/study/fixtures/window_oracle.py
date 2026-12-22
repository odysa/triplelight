"""Reference every source from raw cycles, including the untouched groups."""

from collections import Counter
from dataclasses import dataclass

import place_oracle as old
from place_oracle import cut, movement


def book(n):
    return 4*(n+(1 << (2*n-1).bit_length())) if n else 0


def ceiling(n, q, repeat, size, mode):
    words = movement.vector_bytes
    count = min(n, q)
    changed = min(count, n//3, repeat*q//4)
    edges = 2*min(n, 16*changed)
    lines = min(edges, (n*(n-1).bit_length()+511)//512)
    solve = 24*(count+lines+2) + 48*(count+lines+edges) + words(count) + lines
    emit = words(count) + 12*q + 8*changed + 9*lines
    work = 12*q
    if mode != "stay":
        work += book(count)+40*count+4*edges+book(lines)+max(solve, emit)
    return size+(16 << 20)+max(words(n), work)


@dataclass
class Offer:
    incoming: int
    ordinary: int
    reversed: int
    reads: int
    stores: int
    fields: int
    lines: set
    short: bool

    def gain(self):
        applies = 2*(self.reads+self.stores+8*(self.fields > 0))
        return self.ordinary-self.reversed-applies


def prices(p, requests, repeat):
    mark, previous = movement.metadata(p)
    width = (len(p)-1).bit_length()
    forward, backward = Counter(), Counter()
    for x, y, back in requests:
        assert (p[y] == x if back else p[x] == y)
        (backward if back else forward)[x] += repeat

    def probe(x):
        return movement.probe(width, x)

    for ring in movement.orbits(p):
        short = len(ring) <= movement.STRIDE
        for i in range(0, len(ring), movement.STRIDE):
            path = ring[i:i+movement.STRIDE]
            end = p[path[-1]]
            ordinary, revised, _, _ = old.service(path, end, short, forward, backward,
                                                  mark, previous, probe)
            rev = [path[0], *path[:0:-1]]
            count, lines = old.footprint(rev, end, p, width)
            k = len(path)
            fields = k if k >= 3 else 0
            pay = 2*sum(map(probe, path)) + sum(map(mark, path[1:]))
            pay += 0 if short else mark(end)
            incoming = sum(backward[p[x]] for x in path)
            item = Offer(incoming, ordinary, revised, pay if fields else 0, count*8, fields, lines, short)
            if not incoming or (fields and incoming < 4):
                assert item.gain() <= 0
            yield item


def replay(offers, chosen):
    dirty = set().union(*(offers[i].lines for i in chosen))
    moving = [offers[i] for i in chosen if offers[i].fields]
    cycles = sum(item.short for item in moving)
    service = sum(o.reversed if i in chosen else o.ordinary for i, o in enumerate(offers))
    changes = dict(turn_reads=sum(x.reads for x in moving), writes=sum(x.stores for x in moving),
                   lines=len(dirty), scratch_reads=8*(len(moving)+len(dirty)), scratch_writes=0,
                   fields=sum(x.fields for x in moving), gaps=len(moving)-cycles, cycles=cycles,
                   eligible=len(moving), switched=len(moving), tag_reads=0, tag_writes=0, tag_lines=0)
    application = service + 2*old.movement_cost(changes)
    both = {key+str(i): value for key, value in changes.items() for i in (0, 1)}
    return dict(reads=service, applied=application, selector=0, **both)


def check(rows, requests, repeat):
    p = sorted(range(len(rows)), key=lambda i: (rows[i][1], rows[i][2], rows[i][0]))
    offers = list(prices(p, requests, repeat))
    active = [i for i, item in enumerate(offers) if item.gain() > 0]
    forced = {i for i in active if offers[i].gain() > 144*len(offers[i].lines)}
    gains = [offers[i].gain() for i in active]
    touched = [offers[i].lines for i in active]
    benefit, chosen = cut.close(gains, touched, 144)
    if len(active) <= 12:
        assert cut.exhaustive(gains, touched, 144) == (benefit, chosen)
    chosen = {active[i] for i in chosen}
    assert forced <= chosen
    outcomes = dict(stay=replay(offers, set()), single=replay(offers, forced),
                    window=replay(offers, chosen))
    base = outcomes["stay"]["applied"]
    outcomes["stay"].update(posting=base, planner_reads=0, planner_vectors=0)
    for mode in ("single", "window"):
        outcomes[mode].update(posting=base, window=base-benefit, independent=outcomes["single"]["applied"],
                              groups=sum(item.incoming > 0 for item in offers), selected=len(chosen),
                              positive=len(active), forced=len(forced))
    assert outcomes["window"]["applied"] == base-benefit
    dense = old.quote(rows, requests, repeat)
    assert dense["posting"] == base
    return outcomes, dense
