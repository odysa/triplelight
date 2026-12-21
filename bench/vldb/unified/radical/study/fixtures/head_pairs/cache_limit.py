"""Counterexample to replacing a fixed tape price by shared LRU charge."""

from functools import lru_cache


def lookup(state, pos, side, miss, ways):
    line = side * ways + pos % ways
    hit = line in state
    stack = tuple(x for x in state if x != line)
    return (1 if hit else miss), (line, *stack[: ways - 1])


def paired(n, ways):
    """Advancing either tape to n is decisive. Requote before every step."""
    state = ()
    pos = [0, 0]
    balance = [0, 0]
    paid = 0
    while max(pos) < n:
        choices = [lookup(state, pos[i], i, n, ways) for i in range(2)]
        d = min(choices[i][0] - balance[i] for i in range(2))
        if d < 0:
            raise ValueError("overfunded")
        balance = [b + d for b in balance]
        side = 0 if balance[0] == choices[0][0] else 1
        amount, state = choices[side]
        if amount != balance[side]:
            raise ValueError("uncovered charge")
        balance[side] = 0
        paid += amount
        pos[side] += 1
    return paid


def optimal(n, ways):
    """Tiny instances only. Try every schedule through the first decisive hit."""

    @lru_cache(None)
    def cost(f, r, state):
        if max(f, r) == n:
            return 0
        a, left = lookup(state, f, 0, n, ways)
        b, right = lookup(state, r, 1, n, ways)
        return min(a + cost(f + 1, r, left), b + cost(f, r + 1, right))

    return cost(0, 0, ())


def check():
    for ways in range(1, 5):
        for n in range(ways, 11):
            # A one-way set lets the second cursor retain its only line.
            paid = 3 * n - 1 if ways == 1 and n > 1 else (2 * n - 1) * n
            if (paired(n, ways), optimal(n, ways)) != (
                paid,
                ways * n + n - ways,
            ):
                raise ValueError("unexpected frontier cost")
    ways = 8
    for n in (32, 256, 4096):
        paid = paired(n, ways)
        opt = ways * n + n - ways
        if paid != (2 * n - 1) * n:
            raise ValueError("unexpected cache behavior")
        print(n, paid, opt, paid / opt)


if __name__ == "__main__":
    check()
