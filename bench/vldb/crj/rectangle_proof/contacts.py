"""A linear first-contact eligibility and bag-count test on an ordered product."""


def representatives(right):
    """Two columns from each of at most three distinct first-neighbor groups."""
    sample = {}
    for t, neighbor in right.items():
        if neighbor in sample or len(sample) < 3:
            group = sample.setdefault(neighbor, [])
            if len(group) < 2:
                group.append(t)
    return [(t, v) for v, group in sample.items() for t in group]


def anchor(sample, s, plus):
    return next((t for t, v in sample if v != s and (plus or t != s)), None)


def covered(left, right, freq, plus, model, domain):
    """Check all live/live contacts from their first neighbors."""
    for s, f in left.items():
        contacts = {s}
        if model == "meeting" or model == "first" and f not in domain:
            contacts.add(f)
        count = sum(freq[v] for v in contacts)
        singletons = {f} if plus else {s, f}
        count += sum(t in right and right[t] not in contacts for t in singletons)
        if count != len(right):
            return False
    return True


def credit(total, weight, mass):
    if mass > ((1 << 64) - 1 - total) // weight:
        raise OverflowError
    return total + weight * mass


def scalar(graph, sources, targets, left, right, plus):
    """All live/live non-free pairs true, plus any free identities."""
    total = 0
    live_mass = sum(targets[t] for t in right)
    for s, weight in sources.items():
        contribution = live_mass if s in left else 0
        if not plus and s in targets:
            if s in left and s in right:
                contribution -= targets[s]
            if s in graph.nodes:
                contribution += targets[s]
        total = credit(total, weight, contribution)
    return total
