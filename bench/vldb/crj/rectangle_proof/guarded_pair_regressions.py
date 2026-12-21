"""Keep every observed failure of stronger claim monotonicity hypotheses."""
from collections import Counter
from hashlib import sha256
import json

from .guarded_acquire_cases import random_cases
from .guarded_checks import sampled
from .guarded_pair_checks import _Light, _Pair, _Single


def audit(samples):
    failures = []
    totals = Counter()
    for i, (data, job) in enumerate(samples):
        run = dict(**job, slack=3 if i % 5 == 1 else 1)
        arms = dict(reserved=_Light(*data, **run), guarded=_Single(*data, **run))
        for k in range(3):
            arms[f"live{k}"] = _Pair(*data, **run, limit=k)
        for engine in arms.values():
            engine.run()
        totals["instances"] += 1
        for before, after in (("reserved", "guarded"), ("live0", "live1"),
                              ("live0", "live2"), ("live1", "live2")):
            left, right = arms[before], arms[after]
            if left.log != right.log or left.s["count"] != right.s["count"]:
                raise ArithmeticError("incorrect paid trace or answer")
            extra = set(right.order)-set(left.order)
            if not extra:
                continue
            totals["different"] += 1
            totals["more"] += int(len(left.order) < len(right.order))
            raw = json.dumps(right.log, separators=(",", ":")).encode("ascii")
            failures.append(dict(index=i, **run, before=before, after=after,
                                 calls=[len(left.order), len(right.order)],
                                 extra=sorted(extra), width=len(left.p.b.slots),
                                 events=len(right.log), chronology=sha256(raw).hexdigest()))
    return dict(totals=totals, failures=failures)


if __name__ == "__main__":
    print(json.dumps(dict(seed17=audit(sampled()), seed1303=audit(random_cases())),
                     sort_keys=True, indent=2))
