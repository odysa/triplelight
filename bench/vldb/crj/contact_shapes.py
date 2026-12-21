"""Directed path fixtures that separate true exceptions, false exceptions and visits."""
BLOCKS = (2, 1, 2, 0, 2, 3, 1, 3)
EXTRA = {"blocks": ("blocks", 48, 48)}
for family in ("forest", "lag", "bridge", "private"):
    for prefix, size in (("", 127), ("cap-", 1200), ("billion-", 32768)):
        EXTRA[prefix + family] = (family, size, size)


def edges(kind, n):
    """The common query generator supplies disjoint source and target IDs."""
    if kind == "bridge":
        yield "a", "h"
        yield "h", "b"
    for i in range(n):
        s, t = f"s{i:05}", f"t{i:05}"
        if kind == "blocks":
            yield s, f"h{1 + i % 3}"
            if label := BLOCKS[i // 6]:
                yield f"h{label}", t
        elif kind == "forest":
            # Disjoint private chains. The first source and last target
            # have n edges each. All other roots have exactly one.
            for root, side, longest in ((s, "x", i == 0), (t, "y", i == n - 1)):
                for k in range(n if longest else 1):
                    token = f"{side}{i:05}_{k:05}"
                    yield (root, token) if side == "x" else (token, root)
                    root = token
        elif kind == "lag":
            x = f"x{i:05}"
            yield s, x
            yield x, "h"
            yield "h", t
        elif kind == "private":
            x, y = f"x{i:05}", f"y{i:05}"
            yield s, x
            yield x, "h"
            yield "h", y
            yield y, t
        elif kind == "bridge":
            yield s, "a"
            yield "b", t
        else:
            raise ValueError(kind)


def optimum(kind, n):
    """Exact arbitrary-meeting prefix costs for the generated families."""
    return {"forest": 5*n - 2, "lag": 4*n, "bridge": 6*n, "private": 6*n, "blocks": 1476}[kind]
