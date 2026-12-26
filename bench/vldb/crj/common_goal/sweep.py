"""Price every opposite prefix by the expiry of each required delivery."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Prefix:
    events: int
    opposite: int
    solo: int


@dataclass(frozen=True)
class Prices:
    fixed: Prefix
    reordered: Prefix
    distinct: Prefix
    closure_events: int


def _minimum(expiring):
    solo = remaining = sum(expiring)
    best, first = solo, 0
    for r, removed in enumerate(expiring):
        remaining -= removed
        if r + remaining < best:
            best, first = r + remaining, r
    return Prefix(best, first, solo)


def _deliveries(graph, source, goal=None, covered=()):
    """Yield every paid edge and list end until direct success or exhaustion."""
    queue, reached = [source], {source}
    for u in queue:
        if u in covered:
            continue
        for v in graph.get(u, ()):
            yield u, v
            if v == goal:
                return
            if v not in reached:
                reached.add(v)
                queue.append(v)
        yield u, None


def _opposite(graph, goal):
    # Seeding the goal gives no free nonempty return to itself.
    arrival, end = {}, 0
    for end, (_, v) in enumerate(_deliveries(graph, goal), 1):
        if v is not None:
            arrival.setdefault(v, end)
    return arrival, end


def sweep(batch, meeting):
    """Return all optima and the direct opposite truth set for nontrivial roots."""
    arrival, end = _opposite(batch.opposite, batch.goal) if batch.roots else ({}, 0)
    winners = set(batch.roots).intersection(arrival)
    publishers = set(batch.roots) - winners - {batch.goal}
    entire = set(publishers)
    queue = list(publishers)
    for u in queue:
        for v in batch.forward.get(u, ()):
            if v not in entire:
                entire.add(v)
                queue.append(v)

    fixed = [0] * (end + 1)
    reordered = [0] * (end + 1)
    last = {}
    covered = set()
    for x in batch.roots:
        expiry = arrival.get(x, end)
        completed = set()
        publish = x in publishers
        for u, v in _deliveries(batch.forward, x, batch.goal, covered):
            # Charge the witness itself. Only later deliveries can benefit
            # from a newly discovered meeting at an earlier opposite rank.
            fixed[expiry] += 1
            if publish or u not in entire:
                reordered[expiry] += 1
            if publish and v is None:
                completed.add(u)
            last[u, v] = max(last.get((u, v), 0), expiry)
            if meeting and v in arrival:
                expiry = min(expiry, arrival[v])
        covered.update(completed)
    if covered != entire:
        raise ArithmeticError("incomplete negative union")

    distinct = [0] * (end + 1)
    for expiry in last.values():
        distinct[expiry] += 1
    closure = sum(1 + len(batch.forward.get(x, ())) for x in entire)
    return Prices(_minimum(fixed), _minimum(reordered), _minimum(distinct), closure), winners
