"""Read every reconstructed plan as native ranks, paying for each stripe and each necessary map."""

from collections import Counter
from hashlib import sha256
import struct

from route_layout import require

PLAN = struct.Struct("<QQ?I")
RANK = struct.Struct("<BI")


def charge(design, probe, result, prices, placement):
    layout = design.layout
    read = result.native
    wild = set(probe.wildcard)
    require(not read.intersection(placement.omitted), "read an absent payload")
    if result.wildcard:
        require(wild and all((1, i) in read for i in wild), "incomplete wildcard")
    lookup = 0
    for r, requested in enumerate(probe.requested):
        for i in requested:
            if (r, i) in read or (not r and result.wildcard):
                continue
            require(design.shortcuts and (r, i) in placement.mappings, "missing alternate locator")
            lookup += 1
            needs = layout.offers[r][i]
            if not r and wild:
                needs = [j for j in needs if j in wild]
            require(needs and all((1 - r, j) in read for j in needs), "missing native source")
    payload = calls = 0
    for r, i in read:
        payload += layout.lengths[r][i]
        calls += i in layout.stripes[r] or (r, i - 1) not in read
    actual = payload + prices.call * calls + prices.lookup * lookup
    require(result.price == actual, "physical plan missed the read floor")
    return payload, calls, lookup


class Journal:
    def __init__(self):
        self.hash = sha256()
        self.totals = Counter()

    def add(self, design, probe, result, prices, placement, weight):
        payload, calls, lookups = charge(design, probe, result, prices, placement)
        self.totals["native_bytes"] += weight * payload
        self.totals["calls"] += weight * calls
        self.totals["lookups"] += weight * lookups
        self.totals["wildcard"] += weight * result.wildcard
        self.hash.update(PLAN.pack(weight, result.price, result.wildcard, len(result.native)))
        for key in sorted(result.native):
            self.hash.update(RANK.pack(*key))

    def receipt(self, total, prices):
        t = self.totals
        require(total == t["native_bytes"] + t["calls"] * prices.call + t["lookups"] * prices.lookup,
                "aggregate route charge")
        return dict(t, plans=self.hash.hexdigest())
