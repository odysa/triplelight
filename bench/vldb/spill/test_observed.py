"""Check hidden placement, observed choices and failures."""
import unittest

from .observed_report import ROOT, SOURCES, bound, extract, jobs, results, verify


class Observed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = results()
        cls.cases = jobs((ROOT/"observed.tsv").read_text())

    def test_registered_matrix(self):
        report = self.report
        self.assertEqual((len(report["failed"]),report["public"],report["interrupt"]),(48,18,2))
        expected = {
            "hold":(356,494352,3533040,161972,0,0,0),
            "pay65535":(2166,584544,3551285,139944,0,0,0),
            "value1":(412,497040,3533013,148224,230,26,18),
            "value8":(1204,538368,3531357,141888,1348,266,3),
            "value32":(1857,569712,3531197,140136,1357,1129,0),
            "value128":(2145,583536,3550277,139944,1357,1309,0),
            "all1":(412,497040,3533013,148224,2147,26,0),
            "all128":(2145,583536,3550277,139944,2147,1309,0),
        }
        for mode,fields in expected.items():
            row = report["panel"][mode]
            self.assertEqual((row["jobs"],row["completed"],row["rewinds"]),(24,18,22))
            self.assertEqual(tuple(row[k] for k in ("kept","committed","admitted",
                "replay_consumed","evaluations","selections","certificates")),fields)
        self.assertEqual(report["panel"]["value1"]["evaluations_without_restart"],23)
        earlier = report["earlier"]
        self.assertEqual(earlier["hold"]["committed"],earlier["value1"]["committed"])
        self.assertEqual(earlier["hold"]["replay_consumed"],earlier["value1"]["replay_consumed"])

    def test_one_gap_and_no_more_than_one_position_per_probe(self):
        for gap,kept in [(14,42),(30,90),(31,39)]:
            case = self.cases["compressed",256,258,258,f"gap{gap}"]
            self.assertEqual(case["value1"]["kept"],kept)
            self.assertLessEqual(case["value1"]["evaluations"],18)
        case = self.cases["compressed",256,258,258,"gap14"]
        self.assertEqual(case["hold"]["replay_consumed"]-case["value1"]["replay_consumed"],4428)
        self.assertEqual(case["value1"]["committed"]-case["hold"]["committed"],144)
        self.assertEqual(case["all1"]["evaluations"],52)
        self.assertEqual(case["value1"]["evaluations"],6)

    def test_miss_distribution(self):
        game = self.report["game"]
        self.assertEqual((game["deterministic"],game["numerator"]),(560,392000))
        self.assertEqual(game["mass"],(40,)*14+(440,))
        self.assertEqual(self.report["finite"],{"systems":247,"curves":59704})
        for gap in range(1,16):
            cell = self.cases["wide",412,258,287,f"gap{gap}"]
            self.assertEqual(cell["bounded1"]["kept"],gap if gap<=14 else 0)
        for costs,total in [([],1),([0],0),([0,2,2],3),([0,4],3)]:
            with self.assertRaises(ValueError):
                bound.verify(costs,total)

    def test_corrupt_receipts(self):
        for source,(marker,_,_) in SOURCES.items():
            suffix = "" if source=="joins" else "-"+source
            original = (ROOT/f"observed{suffix}.tsv").read_text()
            lines = original.splitlines()
            log = "\n".join("test ... "+marker+row for row in lines[1:])
            self.assertEqual(extract(log,source)+"\n",original)
            for bad in (log+" more",log+"\n"+log,""):
                with self.assertRaises(ValueError):
                    extract(bad,source)
            for bad in (original+lines[-1],"\n".join(lines[:-1]),original.rstrip()+"1"):
                with self.assertRaises(ValueError):
                    verify(bad,source)
