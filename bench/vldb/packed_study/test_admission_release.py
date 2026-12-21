"""Keep the negative transfer result, the accepted baselines and traces intact."""
import gzip
from hashlib import sha256
import unittest

from admission_inputs import generate
from admission_replay import STRESS, parse
from check_admission import BASE, PRIMARY, check, receipt
from check_output import RESULTS
from pool_model import SLOTS

ARCHIVE = RESULTS/"vldb-pos-admission-v1"


class Transfer(unittest.TestCase):
    def test_release_and_prior_bindings(self):
        seal = sha256()
        for path in sorted(ARCHIVE.iterdir()):
            seal.update(gzip.decompress(path.read_bytes()))
        self.assertEqual(seal.hexdigest(),
                         "87a91b5dbb290519e50dc9487490f17c52d598124c254ef5e1087a0ed4130339")
        summary = receipt(ARCHIVE/"summary.json.gz")
        self.assertEqual(check(ARCHIVE, replay=False), summary)
        for name, calls in {"measured": (1084, 1117), "extra": (628, 646),
                            "veto": (400, 414), "holdout": (4368, 5910),
                            "stress": (1053118, 1053124)}.items():
            self.assertEqual(tuple(summary["totals"][name][mode]["calls"]
                                   for mode in (BASE, PRIMARY)), calls)
        self.assertEqual(summary["totals"]["holdout"][PRIMARY]["calls_losses"], 2)
        self.assertEqual(summary["totals"]["stress"]["next1"]["bypass"], 2_796_153)
        self.assertEqual(summary["primary_deltas"][STRESS]["inserted"], 3836)

    def test_slot_only_optimum(self):
        row = receipt(ARCHIVE/"slots.json.gz")
        result = parse(row["raw"], row["rows"], inline=True)["inline"]["next1"]
        trace = generate("slots")
        optimum = trace.place(SLOTS, sum(trace.sizes), "deadline")[0]
        self.assertEqual((result["runs"], result["calls"]), (optimum, 2*optimum+2))
        self.assertEqual((optimum, result["peak"]), (841, 355))
