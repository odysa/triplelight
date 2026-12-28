"""Exercise the public reader and show why block averages cannot establish a target minimum."""
from math import prod
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


def change(raw, line, **edits):
    rows = [s.split("\t") for s in raw.decode("ascii").splitlines()]
    for key,value in edits.items():
        rows[line][rows[0].index(key)] = str(value)
    return ("\n".join("\t".join(s) for s in rows)+"\n").encode()


class Review(unittest.TestCase):
    def setUp(self):
        self.files = r.read()

    def test_reproduction(self):
        obj = r.compute(self.files)
        self.assertEqual(obj["assignments"],2624)
        self.assertEqual(obj["target_medians_above_three"],6)
        self.assertEqual(r.encode(obj), (r.HERE/"summary.json").read_bytes())

    def test_roster(self):
        for name,data in self.files.items():
            if name.endswith(".tsv"):
                lines = data.splitlines(keepends=True)
                for bad in (data[:-1], data + lines[-1], b"".join(lines[:-1]),
                            b"".join([lines[0], *reversed(lines[1:])]), data.replace(b"\n",b"\r\n"),
                            data.replace(b"api",b"API"), data.replace(b"ids",b"ids\t")):
                    self.refuse(name, bad)
        with self.assertRaises(ValueError):
            r.compute(dict(self.files, extra=b"unexpected"))

    def refuse(self, name, data):
        with self.subTest(name=name), self.assertRaises(ValueError):
            r.compute({**self.files, name:data})

    def test_numbers_and_denominators(self):
        for value in ("", "+1", "12 ", "-1", "0", "028", "NaN", "3.4", "1e2", "1234567890"):
            self.refuse("blocks.tsv",change(self.files["blocks.tsv"],1,target_gc=value))
        for name, row, edits in (
            ("outcomes.tsv", 1, dict(gate_assigned=0)),
            ("outcomes.tsv", 1, dict(trace_assigned=30)),
            ("outcomes.tsv", 8, dict(screen_memory=4)),
            ("outcomes.tsv", 3, dict(screen_match=34,screen_memory=5)),
            ("outcomes.tsv", 1, dict(repeat_match=87)),
            ("outcomes.tsv", 2, dict(repeat_match=120,repeat_memory=12)),
            ("checks.tsv", 2, dict(screen_both=32)),
            ("checks.tsv", 1, dict(repeat_both=129)),
            ("checks.tsv", 2, dict(target_gc_gt3=4)),
            ("checks.tsv", 1, dict(other_c_slower=15)),
            ("checks.tsv", 1, dict(g_work_100k_floor=100)),
            ("checks.tsv", 1, dict(target_over_80_blocks=3)),
            ("checks.tsv", 2, dict(full_robust_blocks=3)),
            ("checks.tsv", 2, dict(c_work_100k_floor=99999)),
        ):
            self.refuse(name, change(self.files[name], row, **edits))

    def test_both_selectors_required(self):
        for arm,key in (("C","TL_PHYSICAL"), ("C","TL_MEMORY_CHAIN"), ("G","TL_MEMORY_CHAIN"),
                        ("N","TL_PATH_REDUCE"), ("H","TL_MEMORY_CHAIN")):
            cfg = json.loads(self.files["controls.json"])
            cfg[arm][key] = "paid-pivots" if arm!="G" else "paid-pivots-short"
            self.refuse("controls.json",r.encode(cfg))

    def test_even_median_uses_exact_half_unit(self):
        blocks = [dict.fromkeys(r.CLOCKS,t) for t in (50000,11001,9000,10000)]
        self.assertEqual(set(r.clock_summary(blocks).values()), {"1.05005"})

    def test_equal_aggregate_ratios_can_have_different_minima(self):
        # Four identical blocks for the example. Set C to 2, N and H to 1 throughout.
        # Holding all other calls constant keeps every pooled sum unchanged.
        first, second = (2,12,12), (4,4,18)
        self.assertEqual(sum(first),sum(second))
        self.assertEqual(prod(first),prod(second))
        self.assertEqual([min(group)>3 for group in (first,second)], [False,True])

    def test_work_rounding_is_conservative(self):
        indicators = r.compute(self.files)["interfaces"]
        for api in r.APIS:
            self.assertEqual(indicators[api]["diagnostic_work_ratio_strictly_above"],538)
        self.assertGreater(12374*100000,538*(23*100000-1))


if __name__ == "__main__":
    unittest.main()
