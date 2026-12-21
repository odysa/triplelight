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


def scalar(graph, sources, targets, left, right, plus, excluded=None):
    """Aggregate live/live positives, correcting negative exceptions and identities."""
    total = 0
    live_mass = sum(targets[t] for t in right)
    for s, weight in sources.items():
        contribution = live_mass if s in left else 0
        if excluded is not None:
            contribution -= excluded.get(s, 0)
        if not plus and s in targets:
            if s in left and s in right:
                contribution -= targets[s]
            if s in graph.nodes:
                contribution += targets[s]
        total = credit(total, weight, contribution)
    return total


class Buckets:
    """Iterate only unresolved cells after excluding known classes and singleton hits."""

    def __init__(self, right, domain, plus, model):
        self._classes = {}
        for t, reached in right.items():
            self._classes.setdefault(reached, []).append(t)
        self._domain = domain
        self._plus = plus
        self._model = model

    def exceptions(self, s, first):
        meeting = self._model == "meeting" or self._model == "first" and first not in self._domain
        for reached, members in self._classes.items():
            if reached == s or meeting and reached == first:
                continue
            for t in members:
                if t != first and (self._plus or s != t):
                    yield t
