"""A fixed set of purchased leaf answers disconnects a binary realization space."""
from collections import Counter
from itertools import combinations, product
from runpy import run_path


# The first four vertices on either side are hidden, high then low per class.
ROWS = (3, 3, 4, 4)
COLS = (5, 5, 6, 6)
MARGINS = (3, 1, 3, 1)
NAMES = range(4)


def require(ok, text):
    if not ok:
        raise AssertionError(text)


def counts(edges):
    return (Counter(i for i, j in edges), Counter(j for i, j in edges))


def complete(core):
    """Attach distinct degree-one leaves in fixed order to reach original degrees."""
    rows, cols = counts(core)
    out = set(core)
    x = y = 4
    for i in NAMES:
        require(rows[i] <= ROWS[i] and cols[i] <= COLS[i], "negative deficit")
        for _ in range(ROWS[i] - rows[i]):
            out.add((i, y))
            y += 1
        for _ in range(COLS[i] - cols[i]):
            out.add((x, i))
            x += 1
    return out


def signature(edges):
    rows, cols = counts(edges)
    return rows, cols, Counter((rows[i], cols[j]) for i, j in edges)


def visible(edges):
    return {(i, j) for i, j in edges if max(i, j) >= 4}


def hidden():
    choices = [list(combinations(NAMES, d)) for d in MARGINS]
    target = Counter(dict(enumerate(MARGINS)))
    blocks = {(g, h): 2 for g in range(2) for h in range(2)}
    for lists in product(*choices):
        core = {(i, j) for i, row in enumerate(lists) for j in row}
        if counts(core)[1] != target:
            continue
        if Counter((i // 2, j // 2) for i, j in core) == blocks:
            yield core


def marks(a, b):
    # Give a and b opposite marks, with one of each per class.
    labels = [0, 1, 0, 1]
    for i, bit in ((a, 0), (b, 1)):
        labels[i] = bit
        labels[i ^ 1] = 1 - bit
    return labels


def witness(box, prior, recorded):
    (i, j), (u, v), (s, t), (x, y) = box
    require(i != u and j != v and {(s, t), (x, y)} == {(i, v), (u, j)}, "rectangle")
    left, right = marks(i, u), marks(j, v)
    a = complete({(r, c) for r in NAMES for c in NAMES if left[r] == right[c]})
    b = a ^ set(box)
    require(set(box[:2]) == a.intersection(box), "orientation")
    require(signature(a) == prior == signature(b), "prior")
    require(visible(a) == visible(b) != recorded, "different common transcript")
    return a, b


def main():
    completions = list(hidden())
    require(len(completions) == 2, "completion count")
    a, b = completions
    require((0, 0) in a & b and len(a ^ b) == 8, "forced high pair")
    aa, bb = complete(a), complete(b)
    prior, recorded = signature(aa), visible(aa)
    require(prior == signature(bb) and recorded == visible(bb), "same transcript")
    require(len(recorded) == 20, "number of leaves")
    x, y = witness(((0, 0), (1, 1), (0, 1), (1, 0)), prior, recorded)
    require((0, 0) in x - y, "score-changing prior trade")

    # Each formal term has some binary realization with these original statistics.
    trades = run_path("short.py")["trades"]
    boxes = list(trades(a, b, ROWS, COLS))
    total = Counter()
    for box in boxes:
        x, y = witness(box, prior, recorded)
        total.update(x - y)
        total.subtract(y - x)
    target = Counter(a)
    target.subtract(b)
    require(total == target and len(boxes) <= len(a ^ b) - 2, "signed sum")
    print("leaves", len(recorded), "completions", len(completions),
          "changed", len(a ^ b), "terms", len(boxes))


if __name__ == "__main__":
    main()
