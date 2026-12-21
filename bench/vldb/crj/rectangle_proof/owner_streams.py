"""Enumerate short promotion histories and adversarial ties on shared arrival clocks."""
from collections import Counter
from itertools import product
from random import Random

from .owner_history import History, Ownership


def _verify(n, stream, counts):
    """A direct eager implementation stores every assignment when it happens."""
    reverse = {t: {} for t in range(n)}
    live = set(range(n))
    owners, ranks = {}, {}
    clock = 0
    history = History(paid_only=False)
    for action, t, v in stream:
        if t not in live:
            raise ValueError("inactive column")
        if action == "arrival":
            if v in reverse[t]:
                raise ValueError("arrival repeated")
            reverse[t][v] = clock
            clock += 1
            if v in ranks:
                owners.setdefault(t, ranks[v])
        elif action == "nominate":
            if v not in reverse[t]:
                raise ValueError("unexposed witness")
            history.offer(t, v, clock)
            if t not in owners:
                if v in ranks:
                    raise ArithmeticError("missed prior assignment")
                ranks[v] = len(ranks) + 1
                for u in live:
                    if v in reverse[u]:
                        owners.setdefault(u, ranks[v])
        elif action == "retire":
            live.remove(t)
            owners.pop(t, None)
        else:
            raise ValueError("unknown action")
    observed = history.recover(reverse, live)
    if observed.state != Ownership(ranks, owners):
        raise ArithmeticError(f"incorrect history recovery on {stream}")
    if max(observed.validation_reads, observed.assignment_reads) > clock:
        raise ArithmeticError("a replay pass reread a reverse exposure")
    counts["streams"] += 1
    counts["retired_candidate"] += observed.retired_candidates > 0
    counts["surplus_ranks"] += len(ranks) > len(live)
    counts["repeated_offer"] += len(history) < sum(a == "nominate" for a, _, _ in stream)


def _small():
    """All distinct actions on 2×2. Offer any available label at most once per column."""
    def recurse(events, active, arrivals, proposed):
        yield events
        for t, v in product(sorted(active), range(2)):
            if (t, v) not in arrivals:
                yield from recurse(events + [("arrival", t, v)], active, arrivals | {(t, v)}, proposed)
            elif (t, v) not in proposed:
                yield from recurse(events + [("nominate", t, v)], active, arrivals, proposed | {(t, v)})
        for t in sorted(active):
            yield from recurse(events + [("retire", t, None)], active - {t}, arrivals, proposed)

    return recurse([], {0, 1}, set(), set())


def _large():
    rng = Random(271828)
    for _ in range(512):
        n = rng.choice((3, 7, 32, 64))
        width = rng.choice((3, 7, 31, 33, 64))
        stream = []
        # Repeated proposals, arbitrary interleavings and abrupt retirements.
        remaining = [list(range(width)) for _ in range(n)]
        arrivals = [[] for _ in range(n)]
        active = list(range(n))
        for _ in range(8 * n):
            if not active:
                break
            t = rng.choice(active)
            if rng.randrange(16) == 0:
                active.remove(t)
                stream.append(("retire", t, None))
            elif remaining[t] and (not arrivals[t] or rng.randrange(2)):
                v = remaining[t].pop(rng.randrange(len(remaining[t])))
                stream.append(("arrival", t, v))
                arrivals[t].append(v)
            else:
                stream.append(("nominate", t, rng.choice(arrivals[t])))
        yield n, stream


def checks():
    small, large = Counter(), Counter()
    for events in _small():
        _verify(2, events, small)
    for n, events in _large():
        _verify(n, events, large)
    return dict(exhaustive=small, sampled=large)


if __name__ == "__main__":
    import json
    print(json.dumps(checks(), sort_keys=True))
