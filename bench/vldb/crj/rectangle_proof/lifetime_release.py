"""Replay a dense release word with a linear charge ledger or expand its pair order."""


def _positions(word):
    rows, cols = [], []
    for t, letter in enumerate(word):
        if letter == "r":
            rows.append(t)
        elif letter == "c":
            cols.append(t)
        else:
            raise ValueError("need only row and column moves")
    if not (rows and cols):
        raise ValueError("need both axes")
    return rows, cols


def peak(word, points, rest=None):
    """Pay each nonzero purchase at its earlier release, then refund the owner."""
    rows, cols = _positions(word)
    buys, drops = [0]*len(word), [0]*len(word)
    last = (-1, -1)
    for i, j, x, y in points:
        if (not 0 <= i < len(rows) or not 0 <= j < len(cols) or
                (i, j) <= last or min(x, y) < 0 or x+y == 0):
            raise ValueError("invalid sparse ledger")
        last = i, j
        buys[min(rows[i], cols[j])] += x+y
        drops[rows[i]] += x
        drops[cols[j]] += y
    if rest is not None:
        for side, retained in zip((rows, cols), rest, strict=True):
            for t, amount in zip(side, retained, strict=True):
                if not 0 <= amount <= drops[t]:
                    raise ValueError("invalid retained charge")
                drops[t] -= amount
    live = high = 0
    for cost, refund in zip(buys, drops, strict=True):
        live += cost
        high = max(high, live)
        live -= refund
    return high


def pairs(word):
    """Expand to the full partner-ordered grid, including all zero-growth pairs."""
    rows, cols = _positions(word)
    i = j = 0
    for letter in word:
        if letter == "r":
            for k in range(j, len(cols)):
                yield i, k
            i += 1
        else:
            for k in range(i, len(rows)):
                yield k, j
            j += 1


def commands(word):
    """Return upper-case strip instructions, leaving the last cell implicit."""
    rows, cols = _positions(word)
    # The first axis exhausted determines the suffix, since each remaining pair is forced.
    cut = min(rows[-1], cols[-1])
    prefix = word[:cut]
    count = len(word)-2-cut
    return prefix.upper()+("C" if rows[-1] == cut else "R")*count
