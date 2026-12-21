"""Exhaustive topology check of aliasing an expired rank table in place."""

from itertools import product

NONE = -1


def union(parents, selected):
    n = len(parents)
    to = list(range(n))
    kept = []
    answers = []
    wanted = set()

    def old(x):
        if parents[x] == NONE:
            return 0
        return None if to[x] < n else to[x] - n

    for rank in selected:
        x = rank
        while parents[x] != NONE:
            wanted.add(x)
            x = parents[x]
        if parents[rank] == NONE:
            answers.append(NONE)
            continue
        if not kept:
            kept.append((NONE, NONE))
        x = rank
        while old(x) is None:
            to[x] = n + len(kept)
            assert n <= to[x] < 2 * n
            y = parents[x]
            link = old(y)
            kept.append((x, link if link is not None else len(kept) + 1))
            x = y
        answers.append(old(rank))

    assert len(kept) <= n
    assert len(kept) == len(wanted) + bool(wanted)
    assert {x for x, _ in kept if x != NONE} == wanted
    for x, j in zip(selected, answers, strict=True):
        while parents[x] != NONE:
            assert 0 < j < len(kept)
            label, j = kept[j]
            assert label == x
            x = parents[x]
        assert j in (NONE, 0)
    return len(wanted)


def exhaustive(limit=6):
    trials = labels = 0
    for n in range(1, limit + 1):
        for parents in product(*(range(-1, i) for i in range(n))):
            for mask in range(1 << n):
                subset = [i for i in range(n) if mask >> i & 1]
                # Repeated answers sharing the same endpoint must be free
                # after translating each corresponding ancestry path once.
                labels += union(parents, subset + subset)
                labels += union(parents, subset[::-1] + subset[::-1])
                trials += 2
    return trials, labels


if __name__ == "__main__":
    print(*exhaustive())
