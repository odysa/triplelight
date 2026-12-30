"""Check directed and bag-union counts by explicitly enumerating three-edge joins."""
from collections import Counter
from itertools import product


def totals(edges):
    out = Counter(i for i, j in edges)
    inc = Counter(j for i, j in edges)
    table = Counter((out[i], inc[j]) for i, j in edges)
    counts = []
    for either_direction in (False, True):
        leaves = list(edges)
        if either_direction:
            # List concatenation preserves both witnesses of a loop or reciprocal edge.
            leaves.extend((j, i) for i, j in edges)
        explicit = sum(x == i and j == y for (_, x), (i, j), (y, _)
                       in product(leaves, edges, leaves))
        left = out + inc if either_direction else inc
        right = out + inc if either_direction else out
        if explicit != sum(left[i] * right[j] for i, j in edges):
            raise AssertionError("weighted count")
        counts.append(explicit)
    return (out, inc, table), counts


def main():
    a, x = totals({(0, 2), (1, 3), (2, 0)})
    b, y = totals({(0, 3), (1, 2), (2, 0)})
    _, loop = totals({(0, 0)})
    if a != b or (x, y, loop) != ([2, 9], [1, 8], [1, 4]):
        raise AssertionError("walk example")
    print("directed and bag-union counts", x, y, "loop", loop)


if __name__ == "__main__":
    main()
