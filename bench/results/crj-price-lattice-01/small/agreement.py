"""Compare both component numberings against semantic classes of optimum membership."""

from collections import Counter, defaultdict
from itertools import combinations, permutations

from arithmetic import periods, determinant
from cuts import bits, charges, dot, graph_minima, indices, require, sub

import chain
import moves
import residual
from bench.vldb.crj.prefixes.flow import verify


def groups(masks, stop):
    """Two vertices are equivalent exactly when their membership columns agree."""
    signatures = defaultdict(int)
    for vertex in range(stop):
        column = bits((s >> vertex) & 1 for s in masks)
        signatures[column] |= 1 << vertex
    bottom = signatures.pop((1 << len(masks)) - 1)
    never = signatures.pop(0)
    return bottom, never, tuple(sorted(signatures.values()))


def proof_sides(paper, face):
    for mask in paper.closed(face):
        yield bits(b == chain.SOURCE or b >= 0 and (mask >> b) & 1 for b in face.blocks)


def cut_set(paper, tap, expected, projected, counts):
    full = graph_minima(tap, expected, counts)
    g, r = tap.graph, tap.residual
    n = len(g.edges)
    face = chain.residual_face(g, r, n)
    require(set(proof_sides(paper, face)) == full, "full proof closure")
    # Include auxiliary-only choices. Each distinct binary minimizer occurs once.
    complete = residual.project(g, r, n)
    all_sides = [bits(side) for side in complete.sides(len(full))]
    require(len(all_sides) == len(full) and set(all_sides) == full, "all auxiliary ties")
    reduced = {side & ((1 << tap.stop) - 1) for side in full}
    require(reduced == projected, "minimum-cut projection versus prefix optima")
    raw = tap.finish()
    reduced_sides = [bits(side) for side in raw.sides(len(projected))]
    require(
        len(reduced_sides) == len(projected) and set(reduced_sides) == projected, "raw projected cuts"
    )
    low, high, parts = groups(projected, tap.stop)
    members = tuple(sorted(sum(1 << v for v in group) for group in raw.classes))
    require((bits(raw.source), bits(raw.sink), members) == (low, high, parts), "raw SCC projection")
    counts.update(auxiliary_ties=len(full) - len(projected), projected_cuts=len(projected))
    return low, high, parts


def prefix_side(net, plan):
    side = 1
    for root, marks in net.marks.items():
        take = plan[root]
        require(take == 0 or take in marks, "optimal position missing")
        for n, v in marks.items():
            if (take >= n) == (root[0] == "r"):
                side |= 1 << v
    return side


def contexts(rows, parts, counts):
    """Enumerate every one-component addition, including incomparable decisions."""
    choices = {}
    for part in parts:
        observed = []
        for side, row in rows.items():
            larger = side | part
            if larger != side and larger in rows:
                observed.append(sub(rows[larger], row))
        require(observed and len(set(observed)) == 1, "context-dependent paid move")
        choices[part] = observed[0]
        counts.update(covers=len(observed), nonzero_covers=len(observed) * int(any(observed[0])))
    return choices


def all_orders(net, prices, low, never, parts, rows, choices, counts):
    """Exercise each admissible topological order using the production ledger."""
    found = 0
    for order in permutations(parts):
        source = low
        for block in order:
            source |= block
            if source not in rows:
                break
        else:
            labels = [-1 if low >> v & 1 else -2 if never >> v & 1 else 0 for v in range(net.next_node)]
            for i, block in enumerate(order, 1):
                for v in indices(block):
                    labels[v] = i
            require(0 not in labels, "unassigned purchase")
            origin, steps = moves.ledger(net, labels, len(parts), prices)
            require(
                origin == rows[low] and steps == tuple(choices[p] for p in order),
                "alternative ordering changed a paid move",
            )
            found += 1
    require(found, "empty chain family")
    counts.update(admissible_orders=found, multiple_admissible_orders=int(found > 1))


def raw_steps(net, tap, prices, classes, rows, choices):
    labels, components, n = moves.chain(tap)
    low, never, parts = classes
    blocks = tuple(bits(label == i for label in labels) for i in range(1, n + 1))
    require(
        bits(x == -1 for x in labels) == low and bits(x == -2 for x in labels) == never,
        "raw forced labels",
    )
    require(tuple(sorted(blocks)) == parts, "raw purchase classes")
    origin, steps = moves.ledger(net, labels, n, prices)
    require(origin == rows[low], "raw lower anchor")
    side = low
    for block, step in zip(blocks, steps, strict=True):
        larger = side | block
        require(
            larger in rows and sub(rows[larger], rows[side]) == choices[block] == step,
            "raw chain increment",
        )
        side = larger
    return labels, components, origin, steps


def reference(paper, net, prices, plans, rows, choices, components, origin):
    face, affine = chain.solve(net, prices, verify)
    require(
        len(face.requires) == components and affine.origin == origin, "full component count or anchor"
    )
    reverse_order = []
    for i, step in enumerate(affine.steps):
        block = bits(b == i for b in face.blocks)
        if block:
            reverse_order.append(block)
            require(step == choices[block], "reference step")
        else:
            require(not any(step), "auxiliary-only step")
    require(set(reverse_order) == set(choices), "reference classes")
    seen = set()
    for mask in paper.closed(face):
        plan = face.lengths(net, mask)
        side = prefix_side(net, plan)
        require(plans[side] == plan, "wrong rooted prefixes")
        h = paper.bits(mask, len(face.requires))
        require(affine.totals(1, h) == rows[side], "reference reconstruction")
        seen.add(side)
    require(seen == set(rows), "reference closure incomplete")
    return face, affine, reverse_order


def extra_axes(face, net, prices, streams, plans, parts, labels, counts):
    """Use every pair of minimizers to check lattice closure and the exact modular caps."""
    caps = tuple(range(1, prices[-1][0] + 1))
    rows = {
        side: charges(streams, tuple(plan[k] for k in streams), caps) for side, plan in plans.items()
    }
    paid = set(dict(prices))
    valid = set(caps)
    for i, j in combinations(rows, 2):
        if (i & j) in (i, j):
            continue
        slack = [
            x + y - u - v for x, y, u, v in zip(rows[i], rows[j], rows[i & j], rows[i | j], strict=True)
        ]
        require(min(slack) >= 0, "intersection or union increased cost")
        valid.difference_update(k for k, z in enumerate(slack, 1) if z)
        counts.update(incomparable_pairs=1, strict_uncrossings=int(any(slack)))
    require(paid <= valid and valid == face.modular(net, caps), "unrecognized modular coordinates")
    counts["nonlinear_faces"] += int(len(valid) < len(caps))
    # The coefficients are zero only in this post-solve diagnostic.
    padded = tuple((k, dict(prices).get(k, 0)) for k in caps)
    origin, steps = moves.ledger(net, labels, len(parts), padded)
    reconstructed = set(caps)
    for side, row in rows.items():
        selected = {c for v, c in enumerate(labels) if c > 0 and side >> v & 1}
        pred = tuple(a + sum(steps[i - 1][j] for i in selected) for j, a in enumerate(origin))
        reconstructed.difference_update(k for k in caps if pred[k - 1] != row[k - 1])
    require(reconstructed == valid, "affine versus modular coordinates")
    return rows


def agree(paper, net, tap, prices, expected, streams, wanted, view, counts):
    """Use explicit prefix optima as the source of truth for both extractors."""
    plans, rows = {}, {}
    for lengths, vector in wanted.items():
        plan = dict(zip(streams, lengths, strict=True))
        view.verify(plan)
        side = prefix_side(net, plan)
        require(side not in plans, "different minima with identical projection")
        plans[side], rows[side] = plan, vector
    classes = cut_set(paper, tap, expected, set(rows), counts)
    low, never, parts = classes
    deltas = contexts(rows, parts, counts)
    all_orders(net, prices, low, never, parts, rows, deltas, counts)
    labels, components, origin, steps = raw_steps(net, tap, prices, classes, rows, deltas)
    face, affine, order = reference(paper, net, prices, plans, rows, deltas, components, origin)
    extra_axes(face, net, prices, streams, plans, parts, labels, counts)
    indices_by_part = [bits(x == i for x in labels) for i in range(1, len(steps) + 1)]
    counts.update(
        different_solver_orders=int(order != indices_by_part),
        mixed_zero_and_nonzero=int(0 < sum(map(any, steps)) < len(steps)),
    )
    weights = tuple(w for _, w in prices)
    require(all(dot(m, weights) == 0 for m in steps), "price changed")
    rank = periods(chain, origin, steps, rows.values(), weights, counts)
    require(chain.basis(affine.steps) == chain.basis(steps), "different proof lattice")
    seen = Counter()
    moves.verify_columns(net, tap, prices, wanted, streams, seen)
    require(
        seen["effective"] == sum(map(any, steps)) and seen["reconstructions"] == len(rows),
        "raw verifier missed moves",
    )
    counts.update(seen)
    result = moves.compress(net, tap, prices, view, expected)
    require(result["changes"] == sorted(Counter(steps).items()), "exported histogram")
    return labels, rank, face, plans


def unpaid(net, labels, face, plans, streams):
    """Deliberately include unpaid coordinates to expose a failed generalization."""
    caps = tuple(range(1, 8))
    rows = {
        side: charges(streams, tuple(plan[k] for k in streams), caps) for side, plan in plans.items()
    }
    prices = tuple((k, int(k in (1, 7))) for k in caps)
    origin, steps = moves.ledger(net, labels, 2, prices)
    differences = sorted({sub(r, origin) for r in rows.values() if r != origin})
    det = determinant([tuple(d[i] for i in (0, 1, 3)) for d in differences])
    require(
        len(rows) == 4 and det != 0 and len(chain.basis(steps)) == 2,
        "missing rank loss on unpaid coordinates",
    )
    missing = []
    for side, r in rows.items():
        selected = {c for v, c in enumerate(labels) if c > 0 and side >> v & 1}
        pred = tuple(a + sum(steps[i - 1][j] for i in selected) for j, a in enumerate(origin))
        if pred != r:
            missing.append((pred, r))
    require(len(missing) == 1, "expected one missed off-chain point")
    modular = sorted(face.modular(net, caps))
    require(modular == [1, 7], "extra modular coordinate")
    return dict(
        all_vectors=sorted(rows.values()),
        unpaid_chain=steps,
        misforecast=missing[0],
        minor_1_2_4=abs(det),
        modular_caps=modular,
        paid_rank=1,
        zero_extended_chain_rank=2,
        all_vectors_rank=3,
    )
