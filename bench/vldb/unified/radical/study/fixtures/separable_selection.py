"""Verify rank-box selection by jumping along paths of a common ordered tree."""
from collections import Counter
from itertools import product
from random import Random

from separable_fanout import Branch


def matches(signature, before, after):
    return signature & before == before and signature & after == 0


def profile(node, before, after):
    return sum(n for signature, n in node.sides.items() if matches(signature, before, after))


def first_edge(top, bottom, before, after, threshold):
    """Explicit ancestor walk for the monotone crossing primitive."""
    assert profile(top, before, after) < threshold <= profile(bottom, before, after)
    while True:
        i = top.child(bottom.start)
        child = top.children[i]
        if profile(child, before, after) >= threshold:
            return top, i
        top = child


class Segment:
    def __init__(self, top, pivot, marks, out, before_output):
        self.top, self.pivot, self.out = top, pivot, out
        self.before = (1 << out) if before_output else 0
        self.after = 0 if before_output else (1 << out)
        self.forward = before_output
        for k, _, earlier in marks:
            if earlier:
                self.before |= 1 << k
            else:
                self.after |= 1 << k
        self.base = profile(top, self.before, self.after)
        self.limit = profile(pivot, self.before, self.after)
        self.size = self.limit - self.base
        assert self.size >= 0

    def at(self, k, tally):
        assert 0 <= k < self.size
        threshold = self.base + k + 1 if self.forward else self.limit - k
        node, edge = first_edge(self.top, self.pivot, self.before, self.after, threshold)
        if self.forward:
            k -= profile(node, self.before, self.after) - self.base
        else:
            k -= self.limit - profile(node.children[edge], self.before, self.after)
        tally["before" if self.forward else "after"] += 1
        assert k >= 0
        for i in node.perms[self.out]:
            if i == edge or not matches(node.directions(i, edge), self.before, self.after):
                continue
            if k < node.children[i].size:
                return node.children[i].views[self.out][k]
            k -= node.children[i].size
        raise AssertionError("missing sibling")


def chunks(node, marks, out):
    if not marks:
        yield node
        return
    endpoints = [i for _, i, _ in marks]
    pivot = node.lca(min(endpoints), max(endpoints))
    yield Segment(node, pivot, marks, out, True)
    if pivot.children:
        for i in pivot.perms[out]:
            internal = []
            for k, leaf, earlier in marks:
                j = pivot.child(leaf)
                if i == j:
                    internal.append((k, leaf, earlier))
                elif (pivot.keys[k][i] < pivot.keys[k][j]) != earlier:
                    break
            else:
                yield from chunks(pivot.children[i], internal, out)
    yield Segment(node, pivot, marks, out, False)


def check(tree, intervals, out, tally):
    allowed = set(tree.views[out])
    marks = []
    for k, (lo, hi) in enumerate(intervals):
        keys = tree.views[k]
        assert 0 <= lo < hi <= tree.size
        allowed.intersection_update(keys[lo:hi])
        if lo:
            marks.append((k, keys[lo-1], False))
        if hi != tree.size:
            marks.append((k, keys[hi], True))
    recovered = []
    for fragment in chunks(tree, marks, out):
        if isinstance(fragment, Segment):
            recovered.extend(fragment.at(i, tally) for i in range(fragment.size))
        else:
            recovered.extend(fragment.views[out])
            tally["covered"] += fragment.size
    assert recovered == [leaf for leaf in tree.views[out] if leaf in allowed]
    tally["boxes"] += 1
    tally["empty"] += int(not allowed)


def main():
    tally = Counter()
    rng = Random(0x4D055E9)
    for n, shape in product(range(1, 6), ("chain", "mixed")):
        tree = Branch(n, 0, 3, rng, shape)
        tree.prepare(Counter(), {})
        windows = [(i, r) for i in range(n) for r in range(i+1, n+1)]
        for intervals in product(windows, repeat=3):
            for out in range(3):
                check(tree, intervals, out, tally)
    for shape, axes, n in product(("chain", "mixed"), (2, 3, 6), (9, 27, 81)):
        for _ in range(3):
            tree = Branch(n, 0, axes, rng, shape)
            tree.prepare(Counter(), {})
            for _ in range(100):
                intervals = [tuple(sorted(rng.sample(range(n+1), 2))) if rng.randrange(3)
                             else (0, n) for _ in range(axes)]
                check(tree, intervals, rng.randrange(axes), tally)
    print(*(tally[k] for k in ("boxes", "empty", "before", "after", "covered")))


if __name__ == "__main__":
    main()
