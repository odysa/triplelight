"""Check coupled prices against complete layout and reset enumeration."""
from itertools import product
from random import Random
import unittest

from carry_cuts import Trace, regions
from reset_coupled import Coupled, fewest_savings
from reset_dual import Dual, Outside, components, separated
from reset_whole import observe
from sweep_budget import local
from sweep_keys import active
from test_carry_cuts import packed
from test_reset_whole import schedule
from test_wd_carry import keys, requests


def exhaustive(intervals, widths, donors, mask, call, cap):
    """Return the worst total excess and the lexicographic maximum before primary charges."""
    previous = None
    choices = []
    for ranks in intervals:
        pairs = set()
        for held in range(1+int(ranks[0] == previous)):
            fresh = ranks[held:]
            original = tuple(widths[i] for i in fresh)
            shared = tuple(22 if mask[i] else widths[i] for i in fresh)
            debit = sum(shared)-sum(original) + sum(mask[i]*(donors[i]+call) for i in fresh)
            increase = requests(shared, cap)-requests(original, cap)
            pairs.add((debit, increase))
        choices.append(pairs)
        previous = ranks[-1]
    outcomes = []
    for pattern in product(*choices):
        debit, increase = zip(*pattern, strict=True)
        outcomes.append((sum(debit), sum(increase)))
    return max(d+call*c for d, c in outcomes), max(outcomes)


class CoupledCredits(unittest.TestCase):
    def test_hinge_identity(self):
        for h, x, a, g, fewest in product((-1, 0, 1), (0, 1), (0, 3), (1, 80), (True, False)):
            c = 13
            for v in range(-3*c, 3*c+1):
                d = a*x*v
                cold = v > 0 if not fewest or x*v else h > 0
                shift = 0 if fewest and x*v == 0 else g*c*(1 if v > 0 else -1)
                probed = max(0, d+shift+(a+g)*c*h)-max(0, d+shift)
                actual = max(0, d+a*c*h)-max(0, d)+g*c*h*cold
                self.assertEqual(probed, actual)

    def test_all_layouts_and_resets(self):
        rng = Random(19371)
        changed = tied = 0
        for _ in range(300):
            n, cap = rng.randint(3, 6), 160
            counts = [rng.choice((1, 1, 1, 2, 3)) for _ in range(n)]
            links = [rng.choice((0, 1, 1, 1, 1, 1)) for _ in range(n-1)]
            call = rng.choice((1, 3, 7, 16))
            widths = [rng.randint(58, 80) for _ in counts]
            donors = [rng.choice((0, 27, 47, 71, w-22-call)) for w in widths]
            words = packed(counts, links, widths, donors)
            masks = [(0, 1) if d else (0,) for d in donors]
            spans = regions(words, cap)[0]
            intervals = active(words, cap)
            paths = keys(counts, links)
            a, b, g = rng.randrange(16), rng.randint(1, 13), rng.randint(1, 300)
            price = Dual(call, a, b)
            best = [None, None]
            for bits in product(*masks):
                raw = schedule(paths, widths, donors, bits, cap, price)
                self.assertEqual(raw, observe(words, bits, intervals, call, cap))
                worst, (w, debt) = exhaustive(paths, widths, donors, bits, call, cap)
                smallest = fewest_savings(words, bits, intervals, call, cap)
                self.assertEqual((raw["weight"], -smallest), (w, debt))
                self.assertLessEqual(w-call*smallest, worst)
                self.assertLessEqual(smallest, raw["calls"])
                tied += smallest != raw["calls"]
                for i, p in enumerate((raw["calls"], smallest)):
                    value = a*worst - b*raw["saved"] - g*call*p
                    best[i] = value if best[i] is None else min(value, best[i])
            self.assertLessEqual(best[0], best[1])
            changed += best[0] != best[1]
            outer, fixed = separated(Outside(words, spans), price)
            for i in (0, 1):
                mask = bytearray(n)
                local(words, mask, call)
                inner, _ = components(words, spans, Coupled(price, g, bool(i)), mask, Trace(), cap)
                self.assertEqual(inner+outer, best[i])
                raw = schedule(paths, widths, donors, mask, cap, price)
                worst, (_, debt) = exhaustive(paths, widths, donors, mask, call, cap)
                count = -debt if i else raw["calls"]
                self.assertEqual(inner+fixed, a*worst-b*raw["saved"]-g*call*count)
        self.assertGreater(tied, 0)
        self.assertGreater(changed, 0)

    def test_controls(self):
        import gzip
        import json
        import frame_transfer
        from reset_coupled_worker import ROOT, Scratch, evaluate
        first = json.loads((ROOT/"sweep-controls.json").read_bytes())
        prices = json.loads(gzip.decompress((ROOT/"reset-controls.json.gz").read_bytes()))
        self.assertEqual(len(first), 6)
        for name, info in first.items():
            path = ROOT.parent/"vldb-pos-journal-v1"/name/"frames.gz"
            words, order, _, source = frame_transfer.load(path, info["rows"])
            self.assertEqual(info["journal"], source)
            spans = regions(words)[0]
            intervals = active(words)
            scratch = Scratch(order)
            prior = prices[name]["priced"]["64"]
            paired = [evaluate(words, spans, intervals, scratch, prior, 1, 80, flag)
                      for flag in (False, True)]
            self.assertLessEqual(paired[0]["score"], paired[1]["score"])
            self.assertLessEqual(paired[1]["score"], prior["minimax"])


if __name__ == "__main__":
    unittest.main()
