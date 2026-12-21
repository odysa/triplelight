"""Independent offline comparison after drops, partial admissions and global resets."""

from collections import Counter
from fractions import Fraction
from functools import cache
from itertools import product
from random import Random
import unittest

from .role_costs import require
from .role_epochs import Epochs, additive
from .test_role_admission import images


@cache
def family(width):
    return images(range(4), width)


def optimum(width, jobs, weights):
    return min(sum(weights[k] for k, values in jobs.items() if not set(values) <= universe)
               for universe in family(width))


def run(width, events, weights, bound):
    model = Epochs(width, bound)
    seen, epoch, encoded = {}, {}, {}
    remaining = Counter(k for k, x in events)
    charged = set()
    spent = 0
    peak = 0
    for k, x in events:
        if k not in seen:
            model.open(k, weights[k])
            seen[k], encoded[k] = [], []
        peak = max(peak, sum(weights[j] for j in seen if remaining[j]))
        old, b = model.resets, model.bound
        if k not in charged:
            epoch.setdefault(k, []).append(x)
        code, convert, decoder = model.visit(k, x)
        if model.resets != old:
            require(optimum(width, epoch, weights) > b, "unproved reset")
            require(convert and k in convert, "triggering cursor escaped reset")
            epoch = {}
        for j in convert:
            require(j not in charged and remaining[j], "charged twice or after retirement")
            require([decoder.decode(c) for c in encoded[j]] == seen[j], "forgotten prefix")
            charged.add(j)
            spent += weights[j]
        if code is None:
            require(k in charged, "missing literal")
        else:
            require(k not in charged and decoder.decode(code) == x, "bad insertion")
            encoded[k].append(code)
        seen[k].append(x)
        remaining[k] -= 1
        if not remaining[k]:
            model.retire(k)
    best = optimum(width, seen, weights)
    require(model.paid == spent and model.peak == peak and not model.live, "arithmetic")
    if bound is None:
        ceiling = 2*(width+2)*best+2*peak
    else:
        ceiling = (width+2+Fraction(peak, bound))*best+(width+2)*bound
    require(spent <= ceiling, "epoch bound")
    return model.resets


def enumerate_streams():
    results = Counter()
    for points, weights in product(product(range(4), repeat=4), product((1, 2), repeat=3)):
        for ids in ((0, 1, 2, 0), (0, 0, 1, 2)):
            stream = list(zip(ids, points, strict=True))
            for width, bound in product((0, 1), (None, 1, Fraction(3, 2))):
                count = run(width, stream, weights, bound)
                results.update(n=1, failures=count, rearmed=int(count>1))
    return results


class EpochChecks(unittest.TestCase):
    def test_tiny(self):
        summary = enumerate_streams()
        self.assertEqual(summary["n"], 24576)
        self.assertGreater(summary["rearmed"], 0)

    def test_many(self):
        rng = Random(8129)
        for _ in range(512):
            weights = [Fraction(rng.randrange(1, 6), rng.randrange(1, 4))
                       for _ in range(rng.randrange(1, 12))]
            stream = [(i, rng.randrange(4)) for i in range(len(weights))
                      for _ in range(rng.randrange(1, 5))]
            rng.shuffle(stream)
            run(rng.randrange(3), stream, weights, rng.choice((None, 1, 2)))

    def test_randomized_charge(self):
        for width in range(1, 64):
            for ratio in (width, width+2, 3*width+6, 1024):
                lower = additive(width, ratio, randomized=True)
                u = 2*lower
                price = u/width
                costs = []
                for narrow in range(width+1):
                    z = Fraction(narrow, width)
                    prefix = price*(width-narrow)
                    extended = z+(1-z)*prefix
                    costs.append((1-u)*prefix+u*(extended-ratio*price))
                self.assertEqual(min(costs), lower)
                self.assertGreaterEqual(lower, Fraction(width, 4*ratio+width))
                t = Fraction(1, ratio+width)
                self.assertEqual(min(width*t, 1-ratio*t), additive(width, ratio, randomized=False))
