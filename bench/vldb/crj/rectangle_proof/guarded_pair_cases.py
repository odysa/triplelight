"""Observable multi-label coverage, residual negatives and alternating owners."""
from .guarded_cases import _bag
from .guarded_graph import fixture
from .guarded_window_cases import _proof


def padded(n, k):
    """One broad hub and k cyclic companions held on a common narrow shore."""
    if n < 4 or not 1 <= k < n:
        raise ValueError("invalid number of rows or companions")
    d = 3*n
    # Inbound distractors precede the private source neighbors.
    u, v = range(1, d+1), range(d+1, 2*d+1)
    first = 2*d+1
    h = first+2*d
    x, y, s, t = [range(h+k+1+j*n, h+k+1+(j+1)*n) for j in range(4)]
    edges = []
    for i in range(d):
        # Distinct nonempty continuations retain these steps under Marks.
        edges.extend(((h, first+i), (first+i, first+d+i),
                      (u[i], h), (v[i], h+1),
                      (first+d+i, u[i]), (first+d+i, v[i])))
    for i in range(n):
        edges.extend(((s[i], x[i]), (x[i], h), (x[i], h+1+i%k), (y[i], t[i])))
        if i <= n//2:
            edges.append((h, y[i]))
        else:
            edges.extend((h+j, y[i]) for j in range(1, k+1))
    return fixture(edges, _bag(s), _bag(t))


def panels(n, k, tail=0, *, alias=None, negative=False):
    """Optional exceptional slots have a third hub or only one true source."""
    x, y, s, t = [range(k+3+j*n, k+3+(j+1)*n) for j in range(4)]
    edges = [*zip(s, x), *zip(y, t)]
    for i in range(n):
        edges.extend(((x[i], 1), (x[i], 2+i%k)))
        if tail and not negative:
            edges.append((x[i], k+2))
        if i < (n+1)//2:
            edges.append((1, y[i]))
        elif i < n-tail:
            edges.extend((h, y[i]) for h in range(2, k+2))
        else:
            edges.append((s[0] if negative else k+2, y[i]))
    if not alias:
        return fixture(edges, _bag(s), _bag(t))
    edges.extend([*zip(t, x), *zip(y, s)])
    return fixture(edges, _bag([*s, *t]), _bag(s if alias == "source" else [*s, *t]))


def native():
    for n in (32, 127, 256):
        for k in (1, 2, 7):
            yield f"padded-{n}-{k}", padded(n, k), _proof()
        for k in (1, 2):
            for j in range(4):
                yield f"third-{n}-{k}-{j}", panels(n, k, j), _proof()
        for j in (1, 2, 3):
            yield f"except-{n}-{j}", panels(n, 1, j, negative=True), _proof()
    for alias in ("source", "target"):
        for n in (32, 127):
            yield f"alias-{alias}-{n}", panels(n, 2, 1, alias=alias), _proof(True)
