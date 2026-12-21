"""An independent scalar oracle for the round-robin stress trace, without a line envelope."""
import json
import unittest

from check_output import RESULTS
from departure_bound import MODES, SCALE
from departure_replay import parse
from output_schedule import POOL
from pos_stream import WD_ROWS

N = (WD_ROWS+255)//256
LONG = (N+95)//96
SHORT = N-95*LONG
WIDTH = 512+36
CAP = POOL//WIDTH


def balanced(n, marginal):
    """For equal gaps and k runs, move one record at a time toward balanced lengths."""
    def value(k):
        q, r = divmod(n, k)
        return k*SCALE + marginal*(k*q*(q-1)+2*q*r)

    lo, hi = (n+CAP-1)//CAP, n
    # For fixed n the quadratic sum is the maximum over j of
    # 2*j*n-j*(j+1)*k. Its first differences never decrease.
    while lo < hi:
        k = (lo+hi)//2
        if value(k) <= value(k+1):
            hi = k
        else:
            lo = k+1
    return value(lo)


def oracle(mode, price):
    """All 95 long chains have the same gaps except in the last terminal round."""
    square, discount = int(mode != "bytes"), int(mode == "terminal")
    unit = price*WIDTH**2
    cost = {k: balanced(k, (96+square)*unit) for k in range(SHORT-CAP, SHORT+1)}

    def finish(end, rank):
        # Number of charged arrivals since the previous record on
        # this chain. Only the very last round depends on rank.
        waiting = 0
        gaps = 0
        best = cost[end-1]+SCALE
        for length in range(2, CAP+1):
            endpoint = end-length+2
            d = 96 if endpoint <= SHORT+1 else 95
            if discount and (endpoint == SHORT+1 or end == endpoint == SHORT):
                d -= 1
            if discount and endpoint == LONG:
                d -= rank+1
            gaps += d
            waiting += gaps
            charge = unit*(2*waiting + square*length*(length-1))
            best = min(best, cost[end-length]+SCALE+charge)
        return best

    for count in range(SHORT+1, LONG):
        cost[count] = finish(count, 0)
    # Only the short chain excludes its own terminal event at SHORT.
    summed = finish(SHORT, 95)+sum(finish(LONG, rank) for rank in range(95))
    return summed - 2*unit*CAP*(N-96*discount)


class Stress(unittest.TestCase):
    def test_sealed_round_robin_stress(self):
        source = RESULTS / "vldb-pos-forecast-v1/synthetic-96x512.json"
        result = RESULTS / "vldb-pos-departure-v1/synthetic-96x512.json"
        prior = json.loads(source.read_bytes())
        probe = json.loads(result.read_bytes())
        self.assertEqual((N, LONG, SHORT), (4_896_750, 51_008, 50_990))
        self.assertEqual(prior["input_sha256"], probe["input_sha256"])
        rows = parse(probe["raw"], prior)
        self.assertTrue(all(x == rows["inline"] for x in rows.values()))
        for mode in MODES:
            cert = rows["inline"][mode]
            p, value = cert["price"], cert["value"]
            self.assertEqual(value, oracle(mode, p))
            self.assertLessEqual(oracle(mode, max(0, p-1)), value)
            self.assertLessEqual(oracle(mode, p+1), value)
