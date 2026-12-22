"""Finite deterministic witnesses for the posting-pass games."""


def seed_chain(q, descending, bridge=False, leaves=0):
    graph = [[] for _ in range(q + 1)]
    for i in range(q):
        graph[i].append(i + 1)
    seeds = list(range(q))
    if not descending:
        seeds.reverse()
    return finish(graph, seeds, q, bridge, leaves)


def finish(graph, seeds, target, bridge, leaves):
    if bridge:
        starts = list(range(len(graph), len(graph) + len(seeds)))
        graph.extend([[s] for s in seeds])
        seeds = starts
    graph[target].extend(range(len(graph), len(graph) + leaves))
    graph.extend([[] for _ in range(leaves)])
    return tuple(tuple(sorted(row)) for row in graph), tuple(seeds), target


def shared(q, phase, leaves=0):
    """All three worlds expose identical ordered seed postings. Only tails vary."""
    assert q >= 3
    g = [[] for _ in range(q)]

    def allocate(count):
        labels = list(range(len(g), len(g) + count))
        g.extend([[] for _ in labels])
        return labels

    A, D = 0, q - 1
    m = q - 2
    x = allocate(m)
    p = allocate(m)
    y = allocate(m)
    chain = allocate(q - 1)
    (v,) = allocate(1)
    paths = [allocate(q) for _ in range(q - 1)]
    g[A].extend(x)
    for j in range(m):
        g[m - j].append(p[j])
    for i in range(q - 1):
        g[i].extend([chain[i], paths[i][0]])
    g[D].extend((A, v))
    for i, path in enumerate(paths, 2):
        g[D].extend(path[1 : q + 2 - i])
    if phase == "fan":
        for path in paths:
            for a, b in zip(path, path[1:] + [v], strict=True):
                g[a].append(b)
    elif phase == "chain":
        for a, b in zip(chain, chain[1:] + [v], strict=True):
            g[a].append(b)
    elif phase == "split":
        for j in range(m):
            g[p[j]].append(y[j])
            g[y[j]].append(x[j])
            g[x[j]].append(x[j + 1] if j < m - 1 else v)
    else:
        raise ValueError(phase)
    # Once the first q postings are known, neither the vertex count nor
    # the global edge count reveals which suffix is active. Self loops
    # keep even unused private vertices active in all three graphs.
    hidden = sum(len(row) for row in g[q:])
    budget = q * (q - 1) - hidden
    padding = allocate(q)
    for u in range(len(g)):
        g[u].append(u)
    spare = [(u, w) for u in padding for w in padding if u != w]
    assert 0 <= budget <= len(spare)
    for u, w in spare[:budget]:
        g[u].append(w)
    return finish(g, list(range(q)), v, False, leaves)


def earliest(q, leaves=0, *, failed=False):
    # A long increasing path piggybacks on D; each other source has
    # both an edge to A and a private path of distinct shorter length.
    g = [[] for _ in range(q)]
    A, D = 0, q - 1
    width = q - int(failed)
    x = list(range(q, q + width))
    v = q + width
    g.extend([[] for _ in range(width + 1)])
    for a, b in zip([A] + x, x + [v], strict=True):
        g[a].append(b)
    g[D].extend([A] + x[1:] + [v])
    for i in range(2, q):
        g[i - 1].append(A)
        path = list(range(len(g), len(g) + i - int(failed)))
        g.extend([[] for _ in path])
        for a, b in zip([i - 1] + path, path + [v], strict=True):
            g[a].append(b)
    return finish(g, list(range(q)), v, False, leaves)


def panel(q, leaves):
    for phase in ("fan", "chain", "split"):
        yield phase, shared(q, phase, leaves)
    yield "earliest", earliest(q, leaves)
    yield "reverse", seed_chain(q, False, leaves=leaves)
