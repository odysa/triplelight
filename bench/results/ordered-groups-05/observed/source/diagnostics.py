"""A separate relational oracle, exact finite-support comparisons and trace expectations."""

from collections import Counter, defaultdict
from itertools import repeat

from truth import require


def relation(graph, q):
    # Normalize path direction first. Warshall's recurrence, with no
    # reflexive initialization, is independent of the per-root BFS in truth.
    base = graph.forward[q.prop]
    reverse = (q.start == "?y") ^ q.reverse
    edges = [(v, u) if reverse else (u, v) for u, vs in base.items() for v in vs]
    nodes = sorted({n for edge in edges for n in edge})
    closure = {n: set() for n in nodes}
    for x, y in edges:
        closure[x].add(y)
    for k in nodes:
        for v in nodes:
            if k in closure[v]:
                closure[v].update(closure[k])
    return closure, len(edges)


def factors(graph, q):
    seed, first, g, w, last, a, b, extra = q.atoms
    (root,) = graph.inverse[seed[1]][seed[2]]
    fwd = graph.forward
    hidden = "x" if extra[2] == "?v" else "h"

    def only(term, x):
        (one,) = fwd[term[1]][x]
        return one

    lhs, rhs = {}, {}
    for x in fwd[first[1]][root]:
        h = x if hidden == "x" else only(extra, x)
        lhs[x] = ({"g": only(g, x), hidden: h}, len(fwd[w[1]][x]))
    for y in fwd[last[1]][root]:
        n = len(fwd[extra[1]][y]) if hidden == "x" else 1
        rhs[y] = ({"a": only(a, y), "b": only(b, y)}, n)
    closure, visits = relation(graph, q)
    masks = {x: frozenset(closure[x] & rhs.keys()) for x in lhs}
    require(all(masks.values()) and frozenset.union(*masks.values()) == set(rhs), "unused endpoint")
    # Every root is active. Flat edges or one private cyclic relay are
    # traversed once because the relay has just one source in each direction.
    extra_edges = visits - sum(map(len, masks.values()))
    require(extra_edges in (0, 3) and visits <= 100000, "unexpected path topology")
    return hidden, lhs, rhs, masks, visits


def expand(cells, omit=None):
    def key(item):
        ranks = item[0]
        return ranks if omit is None else ranks[:omit] + ranks[omit + 1 :]

    return [row for _, row, n in sorted(cells, key=key) for row in repeat(row, n)]


def inversions(points):
    return sum(h < j and b > c for h, b in points for j, c in points)


def evaluate(graph, q, explicit, candidates):
    h, lhs, rhs, masks, visits = factors(graph, q)
    outer = sum(n for _, n in lhs.values())
    inner = sum(n for _, n in rhs.values())
    require(outer * inner == candidates <= 1 << 19, "candidate budget")
    keys = tuple(k[1:] for k, _ in q.keys)
    require(keys in (("g", "a", h, "b"), ("g", "a", h), ("g", h, "a", "b")), "unsupported layout")
    tags = {v for terms, n in (*lhs.values(), *rhs.values()) for k, v in terms.items() if k in keys}
    rank = {v: i for i, v in enumerate(sorted(tags))}
    cells = []
    levels = defaultdict(set)
    support = defaultdict(set)
    groups = defaultdict(set)
    before = keys[: keys.index("a")]
    multiplicities = Counter()
    for x, (left, wx) in lhs.items():
        groups[tuple(left[k] for k in before)].add(x)
        for y in masks[x]:
            right, wy = rhs[y]
            terms = left | right
            score = {v: (-1 if rev else 1) * rank[terms[v]] for v, (_, rev) in zip(keys, q.keys, strict=True)}
            full = tuple(score[k] for k in keys)
            cells.append((full, tuple(terms[v] for v in q.columns), wx * wy))
            ga = terms["g"], terms["a"]
            levels[ga].add(terms["b"])
            multiplicities[y] += wx
            if "b" in keys:
                support[ga].add((score[h], score["b"]))
    ordered = expand(cells)
    if q.limit is None:
        sliced = ordered
    else:
        # LIMIT and OFFSET apply to occurrences after ordering.
        sliced = ordered[q.offset : q.offset + q.limit]
    require(sliced == explicit, "BGP+path and weighted hit expansion disagree")
    crossing = sum(map(inversions, support.values()))
    runs = mixed = changed = blocked = 0
    for members in groups.values():
        masks_in_class = {masks[x] for x in members}
        runs += sum(rhs[y][1] for y in frozenset.union(*masks_in_class))
        mixed += int(len(masks_in_class) > 1)
        if len({lhs[x][0][h] for x in members}) > 1:
            changed += 1
            g = lhs[next(iter(members))][0]["g"]
            blocked += int(
                "b" in q.columns and any(len(bs) > 1 and group == g for (group, _), bs in levels.items())
            )
    exposed = h in q.columns and changed > 0
    decline = exposed or inner > 128
    evidence = bool(crossing and h not in before and "b" in q.columns)
    first = -2 if h in q.columns else -1
    if h not in q.columns:
        tentative = expand(cells, keys.index(h) if h not in before else None)
        first = next((i for i, (a, b) in enumerate(zip(ordered, tentative, strict=True)) if a != b), -1)
        require((first != -1) == evidence, "crossing test and exact sequence comparison disagree")
    accepted = dict(
        M=not (decline or changed or mixed),
        U=not (decline or changed),
        V=not (decline or blocked),
        X=not (decline or evidence),
    )
    require(not accepted["V"] or accepted["X"], "visible inclusion")
    codes = {record[0] for record in cells}
    varying = sum(len(set(column)) > 1 for column in zip(*codes))
    require(varying == len(keys), "constant order lane")
    nx, ny = len(lhs), len(rhs)
    sides = (nx, ny) if q.start == "?x" else (ny, nx)
    require(nx != ny and min(nx, ny) <= 128, "source side")
    flip = int(sides[0] > sides[1])
    details = dict(
        full_rows=len(ordered),
        matches=len(cells),
        encoded=outer + inner,
        outer=outer,
        inner=inner,
        runs=runs,
        mixed=mixed,
        nx=nx,
        ny=ny,
        candidates=candidates,
        keys=len(keys),
        distinct=len(tags),
        unique_keys=len(codes),
        prefixes=len(groups),
        changed=changed,
        blocked=blocked,
        strict_crossings=crossing,
        first_wrong=first,
        flip=flip,
        reverse=int(q.reverse),
        visits=visits,
        variant=q.prop[-1],
        limit=q.limit if q.limit is not None else "-",
        offset=q.offset,
    )
    marginal = (
        lhs,
        rhs,
        {x: len(m) for x, m in masks.items()},
        Counter(y for m in masks.values() for y in m),
        multiplicities,
    )
    return markers(q, accepted, details, sides, codes), details, marginal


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


def markers(q, accepted, d, sides, codes):
    """One fullmatch expression per marker line, in emission order."""
    n, hits = d["full_rows"], d["matches"]
    bridge = (
        f"BRIDGE190 Bits Few {d['reverse']} 1 {d['candidates']} {sides[0]} {sides[1]} "
        f"{sides[0] * sides[1]} {d['flip']} {hits} {n} {d['visits']} 0 1"
    )
    grouped = f"rows={n} matches={hits} encoded={d['encoded']}"
    lo, hi = passes(tuple(codes))
    routes = {"M": "mask", "U": "counts", "V": "visible", "X": "observed"}
    result = {}
    for arm in "WFMUVX":
        if q.limit is not None:
            result[arm] = []
            continue
        lines = [bridge]
        if arm in routes and accepted[arm]:
            record = f"GROUP253 {routes[arm]} {grouped} inner={d['inner']} runs={d['runs']}"
            if arm != "M":
                record += f" mixed={d['mixed']}"
            lines.append(record)
        else:
            if arm in routes:
                lines.append("BRIDGE190 fallback")
            bounds = interval(len(codes), n if arm in routes else hits)
            lines.append(
                f"ORDERED223 packed rows={n} runs={bounds} keys={d['keys']} "
                f"distinct={d['distinct']} varying={d['keys']} passes={interval(lo, hi)}"
            )
            if arm == "F":
                lines.append("GROUP253 packed " + grouped)
        result[arm] = lines
    return result
