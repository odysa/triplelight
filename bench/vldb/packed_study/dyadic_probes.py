"""Recompute the exploratory alignment and delayed-allocation sweeps offline."""
from collections import Counter
from functools import cache
import gzip
import json

from check_output import RESULTS
from check_pool import reference
from dyadic_model import Aligned, stalled
from pool_model import PAGES, pages, pooled
from pos_stream import CONTROLS
from stream_certificate import require


@cache
def aligned(width):
    return sum(1 << x for x in range(0, PAGES-width+1, width))


class Probe(Aligned):
    def __init__(self, width, policy, delay=0, ramp=False):
        super().__init__("dyadic")
        self.width = width
        self.policy = policy
        self.delay = delay
        self.ramp = ramp
        self.body = False
        self.narrow = 0
        self.open = (1 << PAGES) - 1

    def grow(self, chain, before, after):
        self.body = not self.body
        for _ in range(pages(after) - pages(before)):
            page = self.choose(chain)
            self.open ^= 1 << page
            self.free.remove(page)
            chain.append(page)
            self.granted += 1
        self.inserted += after-before

    def choose(self, chain):
        if chain and chain[-1]+1 in self.free:
            return chain[-1]+1
        width = self.width
        if len(chain) < self.delay:
            width = min(width, 1 << ((len(chain)+1).bit_length()-1)) if self.ramp else 1
        while True:
            choices = self.open
            for k in range(width.bit_length()-1):
                choices &= choices >> (1 << k)
            choices &= aligned(width)
            if choices:
                break
            width = 1 if self.policy == "plain" else width//2
        self.narrow += int(width < self.width)
        if self.policy == "head-tail" and not self.body:
            return choices.bit_length()-1
        if self.policy == "nearest" and chain:
            choices = (choices & -(1 << chain[-1])) or choices
        return (choices & -choices).bit_length()-1

    def recycle(self, chain):
        super().recycle(chain)
        self.open |= sum(1 << p for p in chain)


def evaluate(controls, args):
    sums = Counter()
    for trace, base in controls:
        meter = Probe(*args)
        observed, _ = pooled(trace, store=meter)
        require(observed == base, "changed schedule")
        sums.update(writes=meter.requests+2*base["direct"]+2, views=meter.segments,
                    narrow=meter.narrow, splits=int(meter.requests > meter.still))
        sums["longest"] = max(sums["longest"], meter.longest)
    return sums


def sweep(folder):
    with gzip.open(folder / "controls.jsonl.gz") as stream:
        header = json.loads(next(stream))
    controls = [(trace, model[0]) for graph in CONTROLS
                for _, files, _, _, trace, model, _ in reference(graph, header["snapshots"][graph])
                if files]
    for policy in ("basic", "plain", "head-tail", "nearest"):
        for width in (1, 2, 4, 8, 16, 32, 64, 128):
            x = evaluate(controls, (width, policy))
            yield (policy, width, x["writes"], x["views"], x["narrow"], x["longest"], x["splits"])
    for ramp in (False, True):
        for delay in (0, 1, 2, 3, 4, 7, 8, 12, 16, 20, 32, 64):
            args = (8, "basic", delay, ramp)
            x = evaluate(controls, args)
            longest = 0
            for n in range(96):
                meter = Probe(*args)
                pooled(stalled(n)[1], store=meter)
                longest = max(longest, meter.longest)
            yield (ramp, delay, x["writes"], x["views"], x["longest"], x["splits"], longest)


if __name__ == "__main__":
    for row in sweep(RESULTS / "vldb-pos-dyadic-v1"):
        print(*row)
