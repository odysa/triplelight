"""Independent tiny checks of reduced costs, integer traces and boosted primary prices."""
from itertools import product
from random import Random
import unittest
from unittest.mock import patch

from carry_cuts import Trace, regions
from reset_dual import Dual, Outside, components, separated
from reset_integer import Boost, binary, blocks, residues, solve
from sweep_budget import local
from test_carry_cuts import packed
from test_pos_sweep import profile
from test_wd_carry import keys


class Integer(unittest.TestCase):
    def test_physical_controls(self):
        import gzip
        import json
        import frame_transfer
        from reset_integer_worker import ROOT, Scratch, active, complete, fixed_active
        first = json.loads((ROOT/"sweep-controls.json").read_bytes())
        prior = json.loads(gzip.decompress((ROOT/"reset-controls.json.gz").read_bytes()))
        for name, entry in first.items():
            journal = ROOT.parent/"vldb-pos-journal-v1"/name/"frames.gz"
            words, order, _, source = frame_transfer.load(journal, entry["rows"])
            self.assertEqual(source, entry["journal"])
            scratch = Scratch(order)
            keys, spans = active(words), regions(words)[0]
            for price in ("0", "64"):
                endpoint = prior[name]["priced"][price]
                dual = Dual(**endpoint["price"])
                low = entry["robust"][price]["selection"]["saving"]
                if price == "0":
                    result = complete(words, keys, scratch.candidate, entry["base"], dual, 0, low)
                else:
                    result = fixed_active(words, spans, keys, scratch, entry["base"],
                                          dual, endpoint, low)
                expected = (93015 if price == "0" else 80330) if name == "synthetic-v5" else 0
                self.assertEqual(result["upper"], expected)

    def test_multiplicities(self):
        for counts in product(range(1, 5), repeat=3):
            groups = dict(zip(((3, 11), (8, 37), (4, 23)), counts, strict=True))
            for cap in (0, 2, 7, 21, 91):
                best = 0
                for n in product(*(range(c+1) for c in counts)):
                    spent = sum(k*w for k, (w, _) in zip(n, groups, strict=True))
                    if spent <= cap:
                        best = max(best, sum(k*s for k, (_, s) in zip(n, groups, strict=True)))
                table = list(blocks(groups, cap))
                tape = bytearray(((cap+1)*len(table)+7)//8)
                value, selected = binary(table, cap, tape)
                self.assertEqual((best, best), (value, residues(groups, cap)))
                self.assertEqual(best, sum(s*n for (_, s), n in selected.items()))

    def test_relaxation_and_credit(self):
        rng = Random(51515)
        for _ in range(300):
            n = rng.randint(2, 7)
            counts = [rng.choice((1, 2, 3)) for _ in range(n)]
            links = [rng.randint(0, 1) for _ in range(n-1)]
            widths = [rng.randint(27, 95) for _ in range(n)]
            donors = [rng.choice((0, 27, 37, 60, 110)) for _ in range(n)]
            call, g = rng.choice((1, 3, 64)), rng.choice((1, 32, 1471))
            a, b = rng.randint(1, 31), rng.randint(1, 23)
            dual = Dual(call, a, b)
            words = packed(counts, links, widths, donors)
            cap = 192
            spans, _ = regions(words, cap)
            mask = bytearray(n)
            seed, credit = local(words, mask, call)
            active, _ = components(words, spans, Boost(dual, g), mask, Trace(), cap)
            outside, _ = separated(Outside(words, spans), dual)
            expected = None
            optimum = certificate = 0
            for choice in product(*[(0, 1) if d else (0,) for d in donors]):
                saving = sum((w-22)*x for w, x in zip(widths, choice, strict=True))
                total = 0
                for m, x, w, d in zip(counts, choice, widths, donors, strict=True):
                    v = x*(d+call+22-w)
                    total += max(v, m*v)
                observations = profile(keys(counts, links), widths, donors, choice, cap)
                fees = [{d+call*c for d, c in pair} for pair in observations]
                worst = max(map(sum, product(*fees)))
                minimum = a*worst-b*saving-g*(total-worst)
                expected = minimum if expected is None else min(expected, minimum)
                if total <= 0:
                    certificate = max(certificate, saving)
                if worst <= 0:
                    optimum = max(optimum, saving)
            self.assertEqual(active+outside, expected)
            local(words, mask, call)
            result = solve(words, mask, dual, seed, credit, seed)
            self.assertEqual(result["upper"], certificate)
            if optimum > seed:
                upper = (-b*(seed+1)-expected)//g
                local(words, mask, call)
                relaxed = solve(words, mask, dual, seed, credit+upper, seed)
                self.assertGreaterEqual(relaxed["upper"], optimum)

    def test_limits_fail_explicitly(self):
        words = packed([1, 1], [0], [82, 44], [27, 28])
        mask = bytearray(2)
        seed, credit = local(words, mask, 0)
        for name, status in (("TYPES", "type_limit"), ("CAPACITY", "capacity_limit"),
                             ("STEPS", "transition_limit"), ("TRACE", "transition_limit")):
            with patch("reset_integer."+name, 0):
                old = bytes(mask)
                result = solve(words, mask, Dual(0, 1, 1), seed, credit, seed)
                self.assertEqual(result["status"], status)
                self.assertEqual(old, bytes(mask))


if __name__ == "__main__":
    unittest.main()
