"""Independent hit-cell evaluator. Counts logical pushes and predicts trace languages."""

from collections import Counter, defaultdict
from itertools import repeat

from truth import require


def factors(graph, q):
    """Recover weighted arm keys from RDF predicates without enumerating the BGP."""
    seed, first, g, c, last, a, d, extra = q.atoms
    (root,) = graph.inverse[seed[1]][seed[2]]
    fwd = graph.forward

    def one(node, triple):
        (term,) = fwd[triple[1]][node]
        return term

    def targets(node, triple):
        result = fwd[triple[1]][node]
        require(result, "missing local endpoint data")
        return result

    left, right = {}, {}
    for x in targets(root, first):
        local = targets(x, c)
        if extra[0] == "?w":
            hs = [one(w, extra) for w in local]
        elif c[2] == "?h":
            hs = list(local)
        elif extra[0] == "?x":
            hs = [one(x, extra)] * len(local)
        else:
            hs = [x] * len(local)
        left[x] = (one(x, g), Counter(hs))
    for y in targets(root, last):
        if d[2] == "?v":
            bs = [one(v, extra) for v in targets(y, d)]
        elif extra[0] == "?y":
            bs = [one(y, d)] * len(targets(y, extra))
        else:
            bs = [one(y, d)]
        right[y] = (one(y, a), Counter(bs))

    # Check that every path edge goes between disjoint terminal sets.
    # In this graph family the Boolean positive closure is exactly this relation.
    reverse = (q.start == "?y") ^ q.reverse
    relation = (graph.inverse if reverse else graph.forward)[q.prop]
    masks = {x: frozenset(ys) for x, ys in relation.items()}
    require(left.keys().isdisjoint(right), "nonterminal relation")
    require(
        masks.keys() == left.keys() and frozenset.union(*masks.values()) == right.keys(), "inactive endpoint"
    )
    return left, right, masks


def margins(left, right, masks):
    return (
        left,
        right,
        {x: len(ys) for x, ys in masks.items()},
        Counter(y for ys in masks.values() for y in ys),
        {x: sum(right[y][1].total() for y in ys) for x, ys in masks.items()},
        Counter(y for x, ys in masks.items() for y in ys for _ in range(left[x][1].total())),
    )


def evaluate(graph, q, explicit, candidates):
    require(q.columns == ("g", "a", "b") and q.limit is None, "projection")
    require(
        q.keys
        in (
            (("?g", False), ("?a", False), ("?h", False), ("?b", False)),
            (("?g", False), ("?a", False), ("?x", False), ("?b", False)),
        ),
        "layout",
    )
    left, right, masks = factors(graph, q)
    outer = sum(hs.total() for _, hs in left.values())
    inner = sum(bs.total() for _, bs in right.values())
    require(outer * inner == candidates <= 1 << 19, "candidate guard")
    match = weighted = pushes = expanded = 0
    groups = defaultdict(set)
    support = defaultdict(set)
    counts = Counter()
    singleton = 0
    maximum = 0
    for x, (g, hs) in left.items():
        groups[g].add(masks[x])
        for y in masks[x]:
            a, bs = right[y]
            copies = hs.total() * bs.total()
            match += 1
            flat = len(hs) == len(bs) == 1
            weighted += int(flat)
            pushes += 1 if flat else copies
            singleton += int(copies == 1)
            maximum = max(maximum, copies)
            expanded += copies
            for h, m in hs.items():
                for b, n in bs.items():
                    support[g, a].add((h, b))
                    counts[g, a, h, b] += m * n

    ordered = [row for (g, a, h, b), n in sorted(counts.items()) for row in repeat((g, a, b), n)]
    require(len(ordered) == expanded and ordered == explicit, "weighted expansion and explicit BGP disagree")
    strict = sum(h < u and b > v for cells in support.values() for h, b in cells for u, v in cells)
    first = next((i for i, (u, v) in enumerate(zip(ordered, sorted(ordered), strict=True)) if u != v), -1)
    require((first != -1) == bool(strict), "strict crossing / order equivalence")
    require(len(counts) <= pushes <= expanded, "push bound")
    require(all(len(set(col)) > 1 for col in zip(*counts)), "constant order lane")
    nx, ny = len(left), len(right)
    sides = (nx, ny) if q.start == "?x" else (ny, nx)
    require(nx != ny and min(nx, ny) <= 128, "source orientation")
    runs = sum(right[y][1].total() for words in groups.values() for y in frozenset.union(*words))
    details = dict(
        full_rows=expanded,
        matches=match,
        encoded=outer + inner,
        outer=outer,
        inner=inner,
        runs=runs,
        mixed=sum(len(v) > 1 for v in groups.values()),
        nx=nx,
        ny=ny,
        candidates=candidates,
        keys=4,
        distinct=len({v for t in counts for v in t}),
        unique_keys=len(counts),
        prefixes=len(groups),
        strict_crossings=strict,
        first_wrong=first,
        flip=int(sides[0] > sides[1]),
        reverse=int(q.reverse),
        visits=match,
        variant=q.prop[-1],
        weighted=weighted,
        pushes=pushes,
        singletons=singleton,
        max_weight=maximum,
        nonuniform_outer=sum(len(hs) > 1 for _, hs in left.values()),
        nonuniform_inner=sum(len(bs) > 1 for _, bs in right.values()),
    )
    return markers(details, sides, tuple(counts)), details, margins(left, right, masks)


def interval(low, high):
    """Full-match a bounded non-negative integer in canonical decimal notation."""
    require(0 <= low <= high, "invalid numeric interval")
    fragments = []
    while low <= high:
        size = 1
        while low > 0 and low % (size * 10) == 0 and low + size * 10 - 1 <= high:
            size *= 10
        suffix = "" if size == 1 else "[0-9]{" + str(len(str(size)) - 1) + "}"
        fragments.append(str(low // size) + suffix)
        low += size
    return fragments[0] if len(fragments) == 1 else "(?:" + "|".join(fragments) + ")"


def passes(codes):
    """After less significant columns, the sequence is ordered by that suffix.
    Strict descents between suffix classes force a pass. Ties can still depend on ID order.
    """
    mandatory = possible = 0
    for k in range(len(codes[0])):
        suffixes = defaultdict(set)
        for row in codes:
            suffixes[row[k + 1 :]].add(row[k])
        last = None
        forced = optional = False
        for s in sorted(suffixes):
            current = suffixes[s]
            forced |= last is not None and last > min(current)
            optional |= len(current) > 1
            last = max(current)
        mandatory += int(forced)
        possible += int(forced or optional)
    return mandatory, possible


def markers(d, sides, codes):
    """One ordered full-match expression per line. Bound only physical-order effects."""
    n, hits = d["full_rows"], d["matches"]
    bridge = (
        f"BRIDGE190 Bits Few {d['reverse']} 1 {d['candidates']} {sides[0]} {sides[1]} "
        f"{sides[0] * sides[1]} {d['flip']} {hits} {n} {d['visits']} 0 1"
    )
    grouped = f"rows={n} matches={hits} encoded={d['encoded']}"
    weighted = f"{grouped} weighted={d['weighted']} pushes={d['pushes']}"
    lo, hi = passes(codes)

    def packed(limit):
        return (
            f"ORDERED223 packed rows={n} runs={interval(len(codes), limit)} keys=4 "
            f"distinct={d['distinct']} varying=4 passes={interval(lo, hi)}"
        )

    pack = packed(d["pushes"])
    f = [bridge, pack, "GROUP253 packed " + grouped]
    t = [bridge, pack, "GROUP253 weighted " + weighted]
    if d["strict_crossings"] or d["inner"] > 128:
        x = [bridge, "BRIDGE190 fallback", packed(n)]
        z = [bridge, pack, "GROUP253 guarded-packed " + weighted]
    else:
        observed = f"{grouped} inner={d['inner']} runs={d['runs']} mixed={d['mixed']}"
        x = [bridge, "GROUP253 observed " + observed]
        z = [bridge, "GROUP253 guarded " + observed]
    return dict(F=f, T=t, X=x, Z=z, S=f)
