"""Independent subset enumeration for the time-price certificate and physical study."""
import gzip
from hashlib import sha256
from itertools import permutations, product
import json
import unittest

from check_output import RESULTS
from check_pool import check
from output_schedule import Trace
from pool_alternatives import replay
from pool_bound import SCALE, certify, dual


def enumerate_runs(trace, prices, budget):
    """Brute-force every forward cut. Count each pending byte at every cut."""
    n = len(trace.sizes)
    edges = sorted(trace.edges())
    exact, relaxed = n, None
    for mask in range(1 << len(edges)):
        retained = {i for j, i in enumerate(edges) if mask & (1 << j)}
        runs = n-len(retained)
        live = [0]*n
        fits = True
        for i, width in enumerate(trace.sizes):
            last = i
            while last in retained:
                last += 1
            for cut in range(trace.arrival[i], trace.arrival[last]):
                live[cut] += width
            fits &= sum(trace.sizes[i:last+1]) <= budget
        if fits and max(live, default=0) <= budget:
            exact = min(exact, runs)
        score = runs*SCALE + sum(p*(b-budget) for p, b in zip(prices, live))
        relaxed = score if relaxed is None else min(score, relaxed)
    return exact, relaxed


class Bound(unittest.TestCase):
    def test_integer_envelope_against_independent_cuts(self):
        checked = 0
        for arrivals in permutations(range(5)):
            for sizes in product((1, 3), repeat=5):
                trace = Trace(arrivals, sizes)
                for prices in ([0]*5, [SCALE//4]*5, [0, SCALE//2, 1, SCALE, 0]):
                    exact, relaxed = enumerate_runs(trace, prices, 4)
                    predicted, _ = dual(trace, prices, 4)
                    self.assertEqual(relaxed, predicted)
                    self.assertLessEqual(predicted, exact*SCALE)
                    checked += 1
                bound = certify(trace, exact, rounds=5, budget=4)
                self.assertLessEqual(bound["lower"], exact)
        self.assertEqual(checked, 11520)

    def test_negative_prices_refused_and_empty_supported(self):
        with self.assertRaises(ValueError):
            dual(Trace((0,), (40,)), [-1])
        self.assertEqual(certify(Trace((), ()), 0)["lower"], 0)

    def test_physical_counters_and_certificates(self):
        folder = RESULTS / "vldb-pos-pool-v1"
        path = folder / "events.jsonl.gz"
        self.assertEqual(sha256(gzip.decompress(path.read_bytes())).hexdigest(),
                         "0278c4af1be94ce3b5f9945cda1fc9bdf4dcf737ba9bcacfc7fd5f8634595551")
        report = check(path)
        self.assertEqual(report, json.loads((folder / "certificate.json").read_bytes()))
        self.assertEqual(report["summary"], json.loads((folder / "summary.json").read_bytes()))
        self.assertEqual(report["summary"]["bounds"], dict(capacity=388, lower=472, observed=520))

    def test_separate_staging_and_static_budget_forecasts(self):
        folder = RESULTS / "vldb-pos-pool-v1"
        self.assertEqual(replay(folder / "events.jsonl.gz"),
                         json.loads((folder / "alternatives.json").read_bytes()))
