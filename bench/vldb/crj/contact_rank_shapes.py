"""Private endpoint products with partially overlapping witness supports."""
from functools import cache

FAMILIES = {
    "split": ("split", 2, 0),
    "split3": ("split", 3, 0),
    "split7": ("split", 7, 0),
    "interleaved3": ("interleaved", 3, 0),
    "interleaved7": ("interleaved", 7, 0),
    "dilute1": ("dilute", 3, 1),
    "dilute7": ("dilute", 3, 7),
    "trap4": ("trap", 4, 0),
    "alternating4": ("alternating", 4, 0),
}
SCALES = (("", 127), ("cap-", 1200), ("billion-", 32768))
PROFILE = {prefix + key: (shape, n, k, q) for key, (shape, k, q) in FAMILIES.items()
           for prefix, n in SCALES}
CASES = {name: ("split" if (shape, k) == ("split", 2) else "ranked", n, n)
         for name, (shape, n, k, _) in PROFILE.items()}


def label(shape, n, k, j):
    if shape == "trap":
        return 1 + (j - 1) * (k - 1) // (n - 1) if j else 0
    if shape == "alternating":
        return j if j < 2 else (2 + (j - 2) % (k - 1)) % k
    if shape == "interleaved":
        return j % k
    return j * k // n


@cache
def optimum(name):
    shape, n, k, q = PROFILE[name]
    if n - q < 3 or sum(label(shape, n, k, j) == k-1 for j in range(n)) < k+2:
        raise ValueError("unsupported last hub size")
    return (k+5)*n + q*(n-k-1)


def edges(name):
    shape, n, k, q = PROFILE[name]
    omitted = {"trap": 0, "alternating": 1}.get(shape)
    # The first ordinary x exposes every hub before y private labels.
    # Every reverse list sees its own hub before exceptional predecessors.
    for h in range(k):
        yield f"x{q:05}", f"h{h}"
    for j in range(n):
        yield f"h{label(shape, n, k, j)}", f"y{j:05}"
    for i in range(n):
        x = f"x{i:05}"
        yield f"s{i:05}", x
        yield f"y{i:05}", f"t{i:05}"
        if i < q:
            for j in range(n):
                yield x, f"y{j:05}"
        elif i != q:
            for h in range(k):
                yield x, f"y{h:05}" if h == omitted else f"h{h}"
