"""Exercise the independent release checker without any physical worker."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_seed_native as seed
from . import role_worker
from .role_prices import digest


class WorkerControls(unittest.TestCase):
    def test_provenance(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "launch").write_bytes(b"worker")
            (root / "source").write_text("revision\n")
            self.assertEqual(role_worker.load(root, "revision", digest(b"worker"), (), (), ()), root)
            with self.assertRaises(ValueError):
                role_worker.load(root, "revision", digest(b"different"), (), (), ())

    def test_live_prices(self):
        actual = seed.ledger()
        case = seed.role_seed.decode(actual["stress"]["role-separation"])["Marks"]
        common, prices = case
        self.assertEqual(common["mass"], 1)
        first = common["canonical"] + common["exceptions"]
        choice = prices["minlate"]
        counters = dict(inserted=first, decreased=0, payment_probes=0, meeting_probes=0,
                        peak_bytes=choice["bytes"], peak_capacity_bytes=choice["capacity_ideal"])
        row = dict(search={"peak_records": choice["peak"]}, tables=counters,
                   residual={"prepaid_pairs": 0, "releases": [1, 0, 0]})
        reference = dict(first=first, decreases=0)
        self.assertEqual(seed.tables(row, "minlate", case, reference, 1)["verified"], 1)
        for name in ("inserted", "decreased", "payment_probes", "peak_bytes", "peak_capacity_bytes"):
            altered = dict(row, tables=dict(counters, **{name: counters[name]+1}))
            with self.subTest(name=name), self.assertRaises(ValueError):
                seed.tables(altered, "minlate", case, reference, 1)


if __name__ == "__main__":
    unittest.main()
