"""Role-order counterexamples for deferred reachability witness ownership."""

NAMES = ("decoy", "cached", "threshold", "evict")
EXTRA = {f"order-{name}-{n}": (name, n, n) for n in (192, 1536, 32766) for name in NAMES}


def expected(kind, n):
    return {
        "decoy": n * n,
        "cached": n * n,
        "threshold": 2 * n * n // 3,
        "evict": n * n - n + 1,
    }[kind]


def optimum(kind, n):
    """Private prefix optimum with arbitrary common arrivals."""
    return {
        "decoy": 7 * n + n // 3,
        "cached": 4 * n - 2 + 5 * (n // 3),
        "threshold": 47 * (n // 6),
        "evict": 7 * n + 5,
    }[kind]


def edges(kind, n):
    if n % 6 or n < 12 or kind not in NAMES:
        raise ValueError("expected one of four shapes on at least twelve roots per side")
    a = n // 3
    for i in range(n):
        x, y, s, t = (k * n + i for k in range(3, 7))
        if kind != "cached" or i:
            yield s, x
        if kind == "decoy":
            yield x, 1 if i == 9 else 2
            yield x, 3
            if i < a:
                yield 1, y
                yield 2, y
            else:
                yield 3, y
            yield y, t
        elif kind == "cached":
            yield x if i else s, 1
            yield x if i else s, 2
            if i == 0:
                yield 1, t
            elif i <= a:
                yield 1, y
                yield y, t
            else:
                yield 2, t
        elif kind == "threshold":
            yield x, 1
            yield x, 3 if i else 4
            yield y, t
            if i < n // 2:
                yield 4 if i < a else 2, y
                yield 3, y
            elif i < 2 * a:
                yield 1, y
        else:
            yield x, 2 if i else 1
            yield 1, y
            if i:
                yield 2, y
            yield y, t
    if kind in ("decoy", "threshold"):
        if kind == "threshold":
            yield 1, 2
        hubs = (1, 2, 3) if kind == "decoy" else (1, 3, 4)
        for prefix in range(max(hubs) + 1, 3 * n):
            for h in hubs:
                yield prefix, h
        for leaf in range(7 * n, 10 * n):
            yield 3 * n, leaf
    if kind == "cached":
        for prefix in range(3, 3 * n):
            yield prefix, 1
            yield prefix, 2
        for leaf in range(7 * n, 8 * n):
            yield 5 * n, leaf


def graph(kind, n):
    """Keep lexical and first-appearance node order aligned in both disk layouts."""

    def node(i):
        return f"<urn:i{i:06}>"

    for key in range(1, (8 if kind == "cached" else 7 if kind == "evict" else 10) * n):
        yield f"<urn:order> <urn:contains> {node(key)} ."
    for i in range(n):
        for key, axis, role in ((5 * n + i, "A", "owner"), (6 * n + i, "B", "tag")):
            yield f"{node(key)} <urn:k> <urn:{axis}> ."
            yield f"{node(key)} <urn:{role}> <urn:unit> ."
    for s, t in edges(kind, n):
        yield f"{node(s)} <urn:edge> {node(t)} ."
