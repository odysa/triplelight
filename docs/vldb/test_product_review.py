"""Scalar correctness is independent of both operator activation and agreement between arms."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import product_reference as ref, product_review as review
from factor_diagnostic import encoded, write
from factor_scope import digest


def result(number, route="ordinary"):
    return dict(number=number, status="ok", shutdown="complete", route=route)


class Audit(unittest.TestCase):
    def test_equal_arms_may_be_wrong_or_lack_a_reference(self):
        jobs = [ref.Claim(str(i), bytes([i]), "sample", 0, False) for i in range(4)]
        modes = ("off", "wide")
        rows = {(p.query, m): result(77) for p in jobs for m in modes}
        rows[jobs[2].query, "off"] = dict(status="timeout", route="unconfirmed")
        rows[jobs[3].query, "wide"] = result(1 << 73, "wide")
        checked = review.assess(jobs, rows, modes, {"0": 5}, {"0": 5, "2": 77, "3": 1 << 73})
        panel = checked["all"]
        self.assertEqual(panel["paired_scalars"], dict(same=2, incomplete=1, different=1))
        self.assertEqual(panel["outcomes"]["wide"], dict(mismatch=1, match=2, unverified=1))
        self.assertEqual(panel["outcomes"]["off"], dict(mismatch=2, timeout=1, unverified=1))
        self.assertEqual(panel["routes"]["wide"], dict(wide=1, ordinary=3))
        self.assertEqual(checked["bands"]["wide"]["transitions"], {"mismatch to match": 1})
        self.assertEqual(checked["origins"]["unknown"]["transitions"], {"unverified to unverified": 1})
        self.assertEqual(checked["origins"]["prior"]["transitions"], {"mismatch to mismatch": 1})
        with self.assertRaises(ValueError):
            review.assess(jobs, rows, modes, {"2": 0}, {"2": 77})

    def test_empty_and_unreported_are_not_conflated(self):
        self.assertEqual(review.verdict(result(0), 0), "match")
        self.assertEqual(review.verdict(dict(status="window"), None), "window")
        for invalid in [dict(status="ok"), dict(number=0, shutdown="failed", status="ok")]:
            with self.assertRaises(ValueError):
                review.verdict(invalid, 0)

    def test_both_old_report_and_ordered_attempts_must_replay_exactly(self):
        jobs = [ref.Claim("one", b"q", "control", 0, True)]
        modes = ("a", "b")
        old = dict(receipts=digest(encoded([result(0), result(0)])), archive="toy")
        source = dict(evidence="sample")

        def score(_path, packet, _job, _mode):
            return result(packet["n"])

        with TemporaryDirectory() as folder:
            path = Path(folder)
            report = path / "report"
            write(report, dict(old, independent_sources=source))
            for i in range(2):
                write(path / f"{i:03}.json", dict(reply=dict(id_rows=1), n=0))

            def run():
                return review.checked(path, old, report, jobs, modes, score, {}, source, {"one": 0})

            self.assertEqual(run()["all"]["transitions"], {"match to match": 1})
            prior = report.read_bytes()
            report.write_bytes(prior + b" ")
            with self.assertRaises(ValueError):
                run()
            report.write_bytes(prior)
            target = path / "001.json"
            for entry in [dict(reply=dict(id_rows=1), n=1), dict(reply=dict(id_rows=True), n=0)]:
                target.write_bytes(encoded(entry))
                with self.assertRaises(ValueError):
                    run()
