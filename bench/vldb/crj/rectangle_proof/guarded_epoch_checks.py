"""Exhaustive and seeded service checks independent of any reachability input."""
from collections import Counter, defaultdict
from itertools import permutations, product
import json
from random import Random
from types import SimpleNamespace

from .guarded_graph import Slot
from .guarded_rebase import _Book, _All, _Lease
from .guarded_scan import Tape
from .guarded_window_checks import price


def _streams(queues):
    if not any(queues):
        yield ()
        return
    for i, tail in enumerate(queues):
        if tail:
            for rest in _streams(queues[:i]+(tail[1:],)+queues[i+1:]):
                yield ((i, tail[0]), *rest)


def _tiny():
    for q, labels in ((2, 2), (3, 1)):
        single = [(*p, None) for size in range(labels+1)
                  for p in permutations(range(1, labels+1), size)]
        for tails in product(single, repeat=q):
            for actions in _streams(tails):
                yield [*range(q), *reversed(range(q))], actions


def _random():
    rng = Random(1979)
    for q in (4, 7, 8, 9, 16, 31, 63, 64, 65, 127):
        for rate in (1, 3, 5):
            slots = [i for i in range(q) for _ in range(1+rng.randrange(2))]
            rng.shuffle(slots)
            jobs = []
            for i in range(q):
                limit = rng.randrange(1, 2000)
                for v in range(1, 11):
                    if rng.randrange(6) < rate:
                        jobs.append((rng.randrange(limit), i, v))
                jobs.append((limit, i, None))
            yield slots, [(k, v) for _, k, v in sorted(jobs)]


def _run(index, owners, stream, totals):
    slots = [Slot(i+1, key, i) for i, key in enumerate(owners)]
    by_owner = defaultdict(list)
    for slot in slots:
        by_owner[slot.owner].append(slot)
    live = set(owners)
    seen = defaultdict(set)
    tapes = {k: Tape(k) for k in live}
    axis = SimpleNamespace(slots=slots, by_owner=by_owner, mass=dict.fromkeys(live, 1))
    q = len(live)
    s = Counter()
    book = index(tapes, axis, s, q//2, "auto")
    for k, v in stream:
        tape = tapes[k]
        if v is None:
            tape.done = True
            live.remove(k)
            book.retire(tape)
        else:
            seen[v].add(k)
            tape.seen[v] = None
            book.insert(tape, v)
        if book.width != len(live):
            raise ArithmeticError("wrong active width")
        for label, support in seen.items():
            mask = book.witness(label)
            active = support & live
            qualifies = bool(live) and 2*len(active) >= len(live)
            totals["thresholds"] += 1
            if (mask is not None) != qualifies:
                raise ArithmeticError(("wrong qualification", label, k, v, live, stream))
            if qualifies:
                expected = [i for i, key in enumerate(owners) if key in live and key not in active]
                if mask.count != len(expected) or list(_Lease(book, mask)) != expected:
                    raise ArithmeticError(("wrong current mask", expected, stream))
                totals["masks"] += 1
            if label in book.exact and book.exact[label][0] != len(active):
                raise ArithmeticError("wrong live support count")
    price(s, q, index is _Book)
    totals.update(instances=1, transitions=len(stream))
    for name in ("resume_entries", "replayed_entries", "epoch_classes",
                 "promotion_headers", "anchor_tests", "nonanchor", "closed_classes"):
        totals[name] += s[name]


def audit(streams):
    out = dict(full=Counter(), light=Counter())
    for owners, stream in streams:
        _run(_Book, owners, stream, out["light"])
        _run(_All, owners, stream, out["full"])
    return out


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=audit(_tiny()), seed1979=audit(_random())),
                     sort_keys=True, indent=2))
