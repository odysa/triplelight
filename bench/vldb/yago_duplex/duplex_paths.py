"""Exact cross-role conflicts and the path decomposition of bounded continuations."""

from collections import defaultdict


def conflicts(pair):
    """The two rotations are reciprocal on any edge whose endpoints both qualify."""
    for i, donors in pair[0].offers.items():
        for j in donors:
            if j in pair[1].offers:
                if i not in pair[1].offers[j]:
                    raise ValueError("missing reverse conflict")
                yield i, j


def legal(pair, chosen):
    if len(chosen) != 2:
        return False
    for role, case in enumerate(pair):
        if not chosen[role] <= case.offers.keys():
            return False
        if any(j in chosen[1 - role] for i in chosen[role] for j in case.offers[i]):
            return False
    return True


def paths(pair):
    """Keep hard edges and the middle node of each two-hop same-role continuation."""
    neighbors = defaultdict(set)
    for role, side in enumerate(pair):
        for i, required in side.offers.items():
            vertex = role, i
            neighbors.setdefault(vertex, set())
            for j in required:
                if j in pair[1 - role].offers:
                    if i not in pair[1 - role].offers[j]:
                        raise ValueError("nonreciprocal conflict")
                    neighbors[vertex].add((1 - role, j))
        for i in side.links:
            middle = 1 - role, side.offers[i][0]
            for rank in (i - 1, i):
                neighbors[middle].add((role, rank))
                neighbors[role, rank].add(middle)
    if any(len(edges) > 2 for edges in neighbors.values()):
        raise ValueError("dependency branch")
    seen = set()
    for first in sorted(neighbors):
        if first in seen or len(neighbors[first]) > 1:
            continue
        component = []
        now = first
        while now is not None:
            seen.add(now)
            component.append(now)
            now = next((item for item in neighbors[now] if item not in seen), None)
        # A rotated row interval ending in a neighboring frame contains that frame's prefix.
        # Thus crossing two eligible vertices cannot change orientation.
        if len(component) > 2 and component[0][1] > component[2][1]:
            component.reverse()
        if any(a != b or x + 1 != y for (a, x), (b, y) in zip(component, component[2:])):
            raise ValueError("inconsistent continuation order")
        yield component
    if len(seen) != len(neighbors):
        raise ValueError("cyclic dependency")
