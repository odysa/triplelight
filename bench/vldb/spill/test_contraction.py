"""Check all receipt columns, refusal semantics and the discrete optimizer."""
import unittest

from . import contraction as policy
from .contraction_report import (ROOT, SOURCES, extract, results, score, verify_grid,
                                 verify_joins, verify_public)


class SpillContraction(unittest.TestCase):
    def test_every_byte_and_answer_is_bound_to_the_prediction(self):
        original = (ROOT / "contraction.tsv").read_text()
        rows = original.splitlines()
        for i in range(len(SOURCES["joins"][1])):
            first = rows[1].split("\t")
            first[i] += "0"
            with self.assertRaises(ValueError):
                verify_joins("\n".join([rows[0], "\t".join(first), *rows[2:]]))
        with self.assertRaises(ValueError):
            verify_joins("\n".join([rows[0], rows[2], rows[1], *rows[3:]]))

    def test_all_three_capture_formats_fail_closed(self):
        for source, suffix, verify in (("joins","",verify_joins),
                                       ("public","-public",verify_public),
                                       ("grid","-grid",verify_grid)):
            original = (ROOT / f"contraction{suffix}.tsv").read_text()
            rows = original.splitlines()
            log = "\n".join("test ... "+SOURCES[source][0]+row for row in rows[1:])
            self.assertEqual(extract(log, source)+"\n", original)
            for damaged in (log+" extra", log+"\n"+log, ""):
                with self.assertRaises(ValueError):
                    extract(damaged, source)
            for damaged in ("\n".join(rows[:-1]), original+rows[1], original.rstrip()+"0"):
                with self.assertRaises(ValueError):
                    verify(damaged)

    def test_recoveries_and_lost_completions(self):
        observed = results()
        self.assertEqual(observed["previous"], 42)
        self.assertEqual(observed["public"], 6)
        groups = observed["cohorts"]
        self.assertEqual(sum(len(g["contract"]["lost"]) for g in groups.values()), 0)
        self.assertEqual(groups["primary"]["contract"]["completed"],19)
        self.assertEqual(groups["boundaries"]["contract"]["completed"],15)
        self.assertEqual(groups["exact"]["contract"]["completed"],2)
        self.assertEqual(groups["fan"]["contract"]["completed"],5)
        self.assertEqual(len(groups["primary"]["shrink"]["lost"]),2)
        self.assertEqual(len(groups["boundaries"]["shrink"]["lost"]),8)
        self.assertGreater(observed["faults"]["recovered"],0)

    def test_tight_transaction_and_real_refusal(self):
        cells = verify_joins((ROOT / "contraction.tsv").read_text())
        paid = cells["price",64,507,168]["contract"]
        self.assertEqual((paid["rows"],paid["committed"]), (675,24336))
        for tail in (120,123,162):
            r = cells["price",64,510,tail]["contract"]
            self.assertEqual((r["requested"],r["committed"],r["denied"]), (24480,0,24480))
            self.assertEqual(r["refusals"], 1+(tail>120))
            self.assertEqual(r["status"]=="ok", tail==120)
        for mode in policy.FAULTS:
            r = cells["price",64,507,120][mode]
            self.assertEqual((r["rows"], r["failed"], r["refusals"]), (627,24336,0))

    def test_an_exact_optimum_can_lie_inside_the_interval(self):
        net = policy.TOTAL-policy.ring(185)-24*185
        self.assertEqual(policy.choose("contract",258,514,net),298)
        for c in range(258,515):
            self.assertEqual(score(3, net, c), policy.reach(net, c))
        self.assertEqual([policy.reach(net, c) for c in (258,297,298,513,514)],
                         [694,698,699,536,535])
        self.assertEqual(policy.choose("contract",513,514,net),513)
        self.assertEqual(policy.choose("contract",514,514,net),514)
