"""Decide the all-input bound for a finite catalogue of stable routes.

See FOREST.md for the proof. This module uses standard-library Python only.
"""
from typing import NamedTuple


class Failure(NamedTuple):
    level: int                     # one-based depth of the first failing layer
    cache: int
    threshold: int                 # largest safe capacity at this merge
    route: int                     # zero-based catalogue index for all X keys
    auxiliary: tuple[tuple[int, int], ...]  # (route index, count) for Y and Z


def _witness(d, v, leaf, thresholds, arrivals, caps, paths, tree, parent,
             sole, mass, representative):
    """Construct the proof's compressed multiset, trimming redundant copies."""
    route = arrivals[v][leaf]
    q = caps[v]
    branch = leaf
    side = []
    while branch is not None and sole[branch] == v:
        up = parent.get(branch)
        if up is not None and sole[up] == v:
            side.extend(w for w in tree[up] if w != branch)
        branch = up

    # In a pure side subtree use its top capacity or the disjoint child sum.
    aux = []
    while side:
        w = side.pop()
        if mass[w] == caps[w]:
            aux.append((representative[w], caps[w]))
        else:
            side.extend(tree[w])
    if not aux:
        alt = next(i for w, i in arrivals[v].items() if w != leaf)
        aux.append((alt, 1))
    if branch is not None:
        # branch is the deepest mixed ancestor, possibly the leaf itself.
        z = next(i for i, s in enumerate(paths) if branch in s and s[d] != v)
        aux.append((z, max(caps[u] for u in paths[route][:d])))

    # Keep a Y and enough keys to meet each earlier load independently.
    kept = {aux[0][0]: 1}
    for j, node in enumerate(paths[route][:d]):
        need = caps[node] - q + 1
        for i, available in aux:
            if need <= 0:
                break
            if paths[i][j] == node:
                take = min(need, available)
                kept[i] = max(kept.get(i, 0), take)
                need -= take
        if need > 0:
            raise AssertionError("incomplete auxiliary multiset")
    return Failure(d + 1, v, thresholds[leaf], route, tuple(kept.items()))


def first_failure(routes, capacities):
    """Return None for universal safety, else a compressed first witness.

    routes is a nonempty sequence of same-length paths. A cache is named by
    a nonnegative integer unique across layers. capacities[node] is positive.
    One route can supply arbitrarily many distinct keys in any desired order.
    """
    paths = tuple(tuple(r) for r in routes)
    if not paths or not paths[0]:
        raise ValueError("need a nonempty route catalogue and positive depth")
    depth = len(paths[0])
    at = {}
    for r in paths:
        if len(r) != depth:
            raise ValueError("all paths must have the same depth")
        for d, node in enumerate(r):
            if type(node) is not int or node < 0 or at.setdefault(node, d) != d:
                raise ValueError("cache identifiers must be nonnegative and layer-specific")
            if type(capacities[node]) is not int or capacities[node] < 1:
                raise ValueError("cache capacities must be positive integers")

    leaves = [s[0] for s in paths]
    tree = {v: [] for v in leaves}  # parents inserted before children
    parent = {}
    for d in range(1, depth):
        arrivals = {}
        destinations = {}
        for i, leaf in enumerate(leaves):
            v = paths[i][d]
            arrivals.setdefault(v, {})[leaf] = i
            destinations.setdefault(leaf, {})[v] = i

        mass = {}
        sole = {}
        representative = {}
        for u in reversed(tree):
            children = tree[u]
            mass[u] = max(capacities[u], sum(mass[w] for w in children))
            if children:
                colors = {sole[w] for w in children}
                representative[u] = representative[children[0]]
            else:
                colors = destinations[u]
                representative[u] = next(iter(colors.values()))
            sole[u] = next(iter(colors)) if len(colors) == 1 else None

        thresholds = {}
        for u, children in tree.items():
            delta = mass[u] - sum(mass[w] for w in children)
            thresholds[u] = thresholds.get(parent.get(u), 0)
            if sole[u] is not None:
                thresholds[u] += delta
        for v, sources in arrivals.items():
            if len(sources) > 1:
                leaf = min(sources, key=thresholds.__getitem__)
                if capacities[v] > thresholds[leaf]:
                    return _witness(d, v, leaf, thresholds, arrivals, capacities,
                                    paths, tree, parent, sole, mass, representative)

        # A safe merge is transparent in the baseline. Keep the distinct
        # histories feeding it. Only unmerged nodes extend a history.
        for v, sources in arrivals.items():
            if len(sources) == 1:
                u = next(iter(sources))
                tree[u].append(v)
                tree[v] = []
                parent[v] = u
        leaves = [s[d] if len(arrivals[s[d]]) == 1 else leaf
                  for leaf, s in zip(leaves, paths, strict=True)]
    return None
