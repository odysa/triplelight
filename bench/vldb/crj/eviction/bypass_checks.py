"""Check every purchase, proof and matching on the fixed FIFO workload."""
from dataclasses import asdict
import hashlib
import json
import struct

from .bypass import Family
from .materialize import Cache


class _Controller:
    def __init__(self, capacity):
        self._cap = capacity
        self._paid = 0
        self._resident = set()
        self.cache = Cache(capacity, self._probe, self._resize, "bypass", independent=True)

    def _probe(self, s, t, x, y):
        if x != int((0, s) in self._resident) or y != int((1, t) in self._resident):
            raise ArithmeticError("probe outside the physical cache")
        return False if x or y else None

    def _resize(self, side, key, size):
        token = side, key
        if size not in (0, 1) or size == int(token in self._resident):
            raise ArithmeticError("invalid physical transition")
        if size:
            self._resident.add(token)
            self._paid += 1
            if len(self._resident) > self._cap:
                raise ArithmeticError("record capacity exceeded")
        else:
            self._resident.remove(token)

    def cost(self):
        if self._paid != self.cache.traffic.events:
            raise ArithmeticError("physical purchase count differs")
        return self._paid


class _Comparator:
    def __init__(self, family):
        self._size = family.size
        self._forward = family.anchors[0] | {family.size.dummy}
        self._reverse = family.anchors[1]
        self._group = -1
        self._targets = set()
        self._matching = set(), set()
        self.purchases = 0

    def _match(self, s, t):
        if s in self._matching[0] or t in self._matching[1]:
            raise ArithmeticError("duplicate matching endpoint")
        self._matching[0].add(s)
        self._matching[1].add(t)

    def setup(self, s, t):
        group = t // self._size.r
        if group != self._group:
            if group != self._group + 1:
                raise ArithmeticError("setup is not in group order")
            self._targets.intersection_update(self._reverse)
            self._group = group
        if t not in self._targets:
            self._targets.add(t)
            self.purchases += 1
        if len(self._targets) > self._size.h:
            raise ArithmeticError("setup exceeds comparison cap")
        if s > self._size.dummy:
            self._match(s, t)

    def keep(self):
        self._targets.intersection_update(self._reverse)
        self.purchases += len(self._forward)
        if self._targets != self._reverse or len(self._targets) + len(self._forward) > self._size.h:
            raise ArithmeticError("missing or excessive stationary proof")

    def anchor(self, s, t):
        if s not in self._forward and t not in self._targets:
            raise ArithmeticError("offline service failed")

    def tail(self, s, t):
        self.anchor(s, t)
        self._match(s, t)

    def finish(self, optimum):
        if self.purchases != optimum or any(len(side) != optimum for side in self._matching):
            raise ArithmeticError("matching does not certify calendar cost")


def audit(n):
    from .heights import Budget, serve
    from .height_checks import audit as check_charges

    family = Family(n)
    size = family.size
    k, h, m, r = size.k, size.h, size.m, size.r
    online = _Controller(k)
    offline = _Comparator(family)
    setup = r * m * (m + 1) // 2 + (r - 1) * m + 1
    passes = n * n * ((2 * r - 1) * m - 1) - n * n // 2 * (r - 1) - 1
    report = {}

    def phase(name, stream, verify, expected):
        digest = hashlib.sha256()
        start = online.cost()
        count = 0
        for s, t in stream:
            verify(s, t)
            digest.update(struct.pack("<QQ", s, t))
            count += 1
            yield s, t
        delta = online.cost() - start
        if expected is not None and (delta != expected or online.cache.traffic.wider_answers):
            raise ArithmeticError("wrong physical charge or hidden bypass shortcut")
        report[name] = dict(rows=count, events=delta, sha256=digest.hexdigest())

    def requests():
        yield from phase("setup", family.setup(), offline.setup, setup)
        offline.keep()
        yield from phase("passes", family.passes(), offline.anchor, passes)
        yield from phase("tail", family.tail(), offline.tail, None)
        offline.finish(family.optimum)

    answers, stats = serve(requests(), k, h, online.cache.test, online.cache.resize)
    if stats.refused or len(answers) != sum(v["rows"] for v in report.values()) or any(answers):
        raise ArithmeticError("missing or incorrect reachability decision")
    check_charges(Budget(k, h), stats, family.optimum)
    if online.cost() > stats.events or online.cost() < family.optimum:
        raise ArithmeticError("invalid physical charge")
    return dict(n=n, k=k, h=h, m=m, r=r, g=size.g, optimum=family.optimum,
                phases=report, virtual=asdict(stats), physical=asdict(online.cache.traffic))


if __name__ == "__main__":
    for n in (4, 6, 8):
        print(json.dumps(audit(n), sort_keys=True, separators=(",", ":")), flush=True)
