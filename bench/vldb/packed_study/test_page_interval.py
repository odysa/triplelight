"""Check the irregular vacancy bound against explicit physically simultaneous partitions."""
from itertools import permutations, product
from pathlib import Path
from random import Random
import subprocess
import unittest

from output_schedule import Trace
from page_forecast import parse
from page_interval import SCALE, direct, verify


def schedules(trace, budget):
    links = sorted(trace.edges())
    n = len(trace.sizes)
    for yes in product((0, 1), repeat=len(links)):
        joined = set(i for i, use in zip(links, yes) if use)
        before = [0]*n
        append = [0]*n
        staged = [0]*n
        bodies = count = pages = 0
        for i, (t, size) in enumerate(zip(trace.arrival, trace.sizes)):
            count += 1
            bodies += size-36
            after = (36*count+511)//512+(bodies+511)//512
            if i in joined:
                append[t] = after-pages
                for time in range(t+1, trace.arrival[i+1]+1):
                    before[time] += after
                pages = after
            else:
                staged[t] = after-pages if count > 1 else 0
                bodies = count = pages = 0
        peak = max(x+y for x, y in zip(before, append))
        extra = max(x+y for x, y in zip(before, staged))
        for rule, need in ((0, peak), (1, max(peak, extra))):
            if 512*need <= budget:
                yield rule, n-len(joined)


class Pages(unittest.TestCase):
    def test_simultaneous(self):
        budget = 3*512
        seen = 0
        for arrival in permutations(range(5)):
            for sizes in product((58, 509, 652), repeat=5):
                trace = Trace(arrival, sizes)
                exact = [5, 5]
                for rule, runs in schedules(trace, budget):
                    exact[rule] = min(exact[rule], runs)
                for tax, rule in product((0, 512), (0, 1)):
                    cap, virtual, _, values = direct(trace, tax, rule, (1, 10**7, 10**8), budget)
                    self.assertLessEqual(virtual, cap)
                    self.assertLessEqual(cap, exact[rule])
                    self.assertLessEqual(max(values.values()), SCALE*exact[rule])
                    seen += 1
        self.assertEqual(seen, 116640)


def differential(exe):
    """Run signed, expiry-sensitive and long uniform cases against independent intervals."""
    rng = Random(334991)
    samples = 0
    for n, width, chains in [(0, 27, 1), (1, 6171, 1), (42, 6171, 1),
                             (183, 6171, 2), (515, 512, 1), (993, 512, 23)] + [
                                 (rng.randrange(2, 512), 0, rng.choice((1, 2, 3, 6, 29, 193)))
                                 for _ in range(64)]:
        order = sorted(range(n), key=lambda i: (i % chains, i//chains))
        payloads = [width or rng.choice((27, 28, 512, 6120, rng.randrange(27, 6172)))
                    for _ in range(n)]
        incoming = sorted(range(n), key=order.__getitem__)
        raw = b"".join((i | payloads[i] << 23).to_bytes(8, "little") for i in incoming)
        result = subprocess.run([exe, str(256*n), "--page-prices-inline"], input=raw,
                                stdout=subprocess.PIPE, check=True)
        model = parse(result.stdout.decode("ascii"), 256*n, True)["inline"]
        verify(Trace(tuple(order), tuple(x+36 for x in payloads)), model)
        samples += len(model)
    return samples


if __name__ == "__main__":
    import sys
    print("verified models", differential(Path(sys.argv[1]).resolve()))
