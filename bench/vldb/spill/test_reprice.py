"""Exact controls, sharp price and guard adversary, receipt corruption."""
import unittest

from .reprice_report import ROOT, SOURCES, bound, extract, jobs, results, verify


class Reprice(unittest.TestCase):
    def test_registered_matrix(self):
        report = results()
        self.assertEqual((len(report["failed"]),len(report["injected"]),report["public"]),(56,28,18))
        expected = {
            "hold":(238,437328,2829895,127156,130016,0,0),
            "pay48":(254,438096,2829805,127132,129992,0,10),
            "pay65535":(1844,517728,2848112,119268,122128,5,5),
        }
        all_rows = report["all_cases"]
        self.assertEqual(all_rows["pay0"],all_rows["hold"])
        for name,fields in expected.items():
            row = all_rows[name]
            self.assertEqual((row["jobs"],row["completed"],row["rewinds"]),(19,13,18))
            self.assertEqual(tuple(row[k] for k in ("kept","committed","admitted",
                "replay_consumed","replay_fetched","peak_up","peak_down")),fields)

    def test_allowance_crossing_and_later_failure(self):
        cells = jobs((ROOT/"reprice.tsv").read_text())
        wide = cells["wide",412,258,287,"back"]
        lower,upper = wide["pay13775"],wide["pay13776"]
        self.assertEqual((lower["kept"],upper["kept"]),(14,264))
        self.assertEqual(upper["committed"]-lower["committed"],13104)
        self.assertEqual(lower["replay_consumed"]-upper["replay_consumed"],2000)
        self.assertEqual(lower["admitted"]-upper["admitted"],552)
        via = cells["via",185,399,249,"back"]
        step = cells["step",48,258,528,"back"]
        self.assertEqual(via["weak"]["kept"],24)
        self.assertEqual(step["pay65535"]["within_probe"],4)
        for array in ("rows","tags"):
            suffix = f"_fail_{array}_second"
            self.assertEqual([via[k+suffix]["status"] for k in ("hold","pay65535","weak")],
                             ["ok","ok","limit"])
            self.assertEqual([step[k+suffix]["status"] for k in ("hold","pay65535")],
                             ["limit","ok"])

    def test_every_finite_cost(self):
        self.assertEqual(bound.verify(),dict(states=46086,budgets=569784,reached=337525,jumps=239))

    def test_corrupt_receipts(self):
        for source,(marker,_,_) in SOURCES.items():
            suffix = "" if source=="joins" else "-"+source
            original = (ROOT/f"reprice{suffix}.tsv").read_text()
            lines = original.splitlines()
            log = "\n".join("test ... "+marker+row for row in lines[1:])
            self.assertEqual(extract(log,source)+"\n",original)
            for bad in (log+" more",log+"\n"+log,""):
                with self.assertRaises(ValueError):
                    extract(bad,source)
            for bad in (original+lines[-1],"\n".join(lines[:-1]),original.rstrip()+"1"):
                with self.assertRaises(ValueError):
                    verify(bad,source)
