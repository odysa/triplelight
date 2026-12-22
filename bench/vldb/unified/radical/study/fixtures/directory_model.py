"""Full-tree reference for grouping directions. No compact-directory decoder."""

from collections import Counter, defaultdict
from math import ceil

import directory_cut as cut
import place_oracle as oracle
from place_oracle import movement

MODES = ("posting", "subject", "dense", "forest-0", "forest-1", "forest-2")
STRIDE = movement.STRIDE


def dimension(n, mode):
    layers = []
    if mode.startswith("forest-"):
        layers = [64*8**d for d in range(int(mode[-1])+1)]
    count = sum(ceil(n/span) for span in layers)
    roots = ceil(n/layers[-1]) if layers else 0
    return layers, count, roots


def ceiling(n, mode, profile, size):
    levels, v, u = dimension(n, mode)
    tags = movement.vector_bytes(n)
    lines = ceil(n*(n-1).bit_length()/512)
    scratch = tags+movement.vector_bytes(lines)
    if mode in ("posting", "subject"):
        live = 0 if mode == "posting" else scratch
    else:
        nodes = 2+n+lines+2*v
        arcs = 3*n+lines+(2*n+3*v-2*u if levels else 0)
        cut_memory = 8*n+2*tags+8*v+24*nodes+48*arcs
        build = 2*tags+5*v if levels else 0
        live = max(cut_memory, build, scratch+max(2*tags, 4*v+tags))
    return size+(16 << 20)+max(tags, 12*profile+live)


def stages(p, histogram):
    """Walk every cycle and every candidate order from raw permutation values."""
    n = len(p)
    width = (n-1).bit_length()
    mark, prior = movement.metadata(p)
    visits = Counter()
    edge = []
    groups = []
    dirty = []
    local = []
    for ring in movement.orbits(p):
        short = len(ring) <= STRIDE
        for t in range(0, len(ring), STRIDE):
            path = ring[t:t+STRIDE]
            end = p[path[-1]]
            changed = [path[0], *path[:0:-1]]
            k = len(path)

            def probe(x):
                return movement.probe(width, x)

            unknown = revised = 0
            for x in path:
                y = p[x]
                f, b = histogram[x][0], histogram[y][1]
                visits[x] += f
                visits[path[0] if y == end else y] += b
                charges = oracle.service(path, end, short, Counter({x: f}), Counter({y: b}),
                                         mark, prior, probe)
                edge.append(charges[:2])
                unknown += charges[2]-charges[3]+charges[1]
                revised += charges[1]
            visits[path[0]] += int(k > 2)
            f0 = oracle.before(path, end, short, probe, mark, prior)
            f1 = oracle.before(changed, end, short, probe, mark, prior)
            fragments, lines = oracle.footprint(changed, end, p, width)
            packed = sum(map(probe, path))
            gather = packed + sum(mark(x) for x in path[1:]) + (0 if short else mark(end))
            writes = 2*packed*(k > 2) + 32*fragments
            local.append((unknown+2*(f0+gather), revised+f0+f1+2*gather+writes+16*k))
            groups.append(path)
            dirty.append(lines)
    tags = movement.vector_bytes(n)
    base = 2*(24*n + movement.ceiling(n)) + tags + 64*ceil(tags/64) + 8*len(groups)
    return dict(n=n, groups=groups, fees=local, lines=dirty, base=base,
                tags=tags, visits=visits, edge=edge)


def mixed(model, mode, rent):
    """Construct independent full incidence lists at every directory level."""
    n, paths = model["n"], model["groups"]
    freq = model["visits"]
    visits = sum(freq.values())
    layers, nodes, roots = dimension(n, mode)
    tags = model["tags"]
    if not layers:
        return 8*visits+rent*tags, []
    base = tags+4*nodes-2*roots+4*roots*(1+rent)+4*visits
    price = []
    for d, span in enumerate(layers):
        blocks = defaultdict(set)
        for i, path in enumerate(paths):
            for x in path:
                blocks[x//span].add(i)
        for j, members in blocks.items():
            lo, hi = j*span, min(n, (j+1)*span)
            mass = sum(freq[x] for x in range(lo, hi))
            if d == 0:
                toll, amount = 8*(2+rent+mass), 8
            else:
                amount = 4*ceil((hi-lo)/layers[d-1])
                toll = amount*(1+rent) + 4*mass
            price.append((members, toll, amount))
    return base, price


def plan(model, mode, rent):
    constant, taxes = mixed(model, mode, rent)
    values = model["fees"]
    limit = 1+sum(a for a, _ in values)
    arcs = []
    for g, (a, b) in enumerate(values):
        arcs.extend([("s", g, a), (g, "t", b)])
        for j in model["lines"][g]:
            arcs.append((g, ("line", j), limit))
    for j in set().union(*model["lines"]):
        arcs.append((("line", j), "t", 144))
    for j, (members, price, _) in enumerate(taxes):
        start, end = ("a", j), ("b", j)
        arcs.append((start, end, price))
        for i in members:
            arcs.extend([(i, start, limit), (end, i, limit)])
    flow, reached = cut.solve(arcs)
    selected = set(range(len(values))) & reached
    return model["base"]+constant+flow, selected


def price(model, mode, rent, chosen):
    constant, taxes = mixed(model, mode, rent)
    cost = model["base"]+constant
    cost += sum(pair[i in chosen] for i, pair in enumerate(model["fees"]))
    written = set().union(*(model["lines"][i] for i in chosen))
    cost += 144*len(written)
    _, _, roots = dimension(model["n"], mode)
    size = 4*roots if taxes else model["tags"]
    for members, price, amount in taxes:
        if members & chosen and members-chosen:
            cost += price
            size += amount
    return cost, size, len(written)


def reference(rows, forecast, demand, rent):
    p = sorted(range(len(rows)), key=lambda x: (rows[x][1], rows[x][2], rows[x][0]))
    initial = stages(p, forecast)
    actual = stages(p, demand)
    uniform = movement.prediction(rows)
    setup = sum(oracle.movement_cost(uniform[i]) for i in (1, 4))
    material = []
    result = {}
    for direction, mode in enumerate(("posting", "subject")):
        hits = sorted((v[direction] for v in actual["edge"]), reverse=True)
        total = sum(hits) + direction*setup
        result[mode] = dict(applied=total, resident=0)
        material.append((total, hits))
    width = max(1, (len(rows)-1).bit_length())
    controls = {}
    for mode in MODES[2:]:
        predicted, chosen = plan(initial, mode, rent)
        assert predicted == price(initial, mode, rent, chosen)[0]
        billed, size, count = price(actual, mode, rent, chosen)
        result[mode] = dict(forecast=predicted, applied=billed, resident=size, lines0=count, lines1=count,
                            selected=len(chosen), groups=len(actual["groups"]))
        # Free associative lookup in either direction, exact choice after
        # seeing all demand, zero cost to create or hit a stored mapping.
        cap = (8*size)//width
        controls[mode] = min(total-sum(hits[:cap]) for total, hits in material)
    return result, controls
