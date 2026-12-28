"""Row receipts and two optional, separately disclosed sources of side information."""
from collections import defaultdict


def index(edges, roles):
    adjacency = defaultdict(set)
    for a in roles:
        adjacency[a] = set()
    for x, y in edges:
        adjacency[0, x].add(y)
        adjacency[1, y].add(x)
        adjacency[0, y]
        adjacency[1, x]
    return {a: tuple(sorted(b)) + (None,) for a, b in adjacency.items()}


def walk(key, prefix, budget):
    """FIFO over partial postings. Stop on the first unavailable event."""
    side, seed = key
    queue = [seed]
    seen = {seed}
    used = 0
    for x in queue:
        events = prefix.get((side, x), ())
        for i, y in enumerate(events):
            if used == budget:
                return
            used += 1
            yield (side, x), i, y
            if y is None:
                assert i + 1 == len(events)
                break
            if y not in seen:
                queue.append(y)
                seen.add(y)
        else:
            return


def recorded(full_rows, caps):
    """Record exactly the original purchases, keeping the longest prefix per row."""
    evidence = defaultdict(list)
    n = edges = 0
    for key, budget in caps.items():
        for label, i, hit in walk(key, full_rows, budget):
            n += 1
            edges += hit is not None
            posting = evidence[label]
            if len(posting) == i:
                posting.append(hit)
            else:
                assert posting[i] == hit
    assert n == sum(caps.values())
    return dict(evidence), edges


def side_info(evidence, degree, dual):
    """If a degree is known, all distinct witnessed neighbors can complete a row."""
    found = defaultdict(set)
    for (side, x), row in evidence.items():
        for y in row:
            if y is not None:
                found[side, x].add(y)
                if dual:
                    found[1-side, y].add(x)
    extended = dict(evidence)
    for label, count in degree.items():
        advertised = found.get(label, ())
        assert len(advertised) <= count
        if len(advertised) == count:
            all_hits = sorted(advertised) + [None]
            assert all_hits[:len(evidence.get(label, ()))] == evidence.get(label, [])
            extended[label] = all_hits
    return extended


def rebuild(evidence, caps):
    out = {}
    for key in caps:
        states = [(0, False)]
        mask = ended = 0
        for _, _, y in walk(key, evidence, None):
            if y is not None:
                mask |= 1 << y
            else:
                ended += 1
            states.append((mask, False))
        # A last row end alone is insufficient. Every queued row needs
        # an observed end. Seeds can occur again on a real cycle.
        distinct = mask | (1 << key[1])
        assert ended <= distinct.bit_count()
        states[-1] = mask, ended == distinct.bit_count()
        out[key] = states
    return out
