"""Failed or inconsistent results must stay in the assigned denominator."""

import unittest

from . import three_results as replay
from .full_logs import Attempt


def attempts(*outcomes):
    return {
        str(i): Attempt(
            str(i),
            value,
            value[0] if isinstance(value, list) else None,
            19 + i,
            11 + i if isinstance(value, list) else None,
        )
        for i, value in enumerate(outcomes)
    }


class Contracts(unittest.TestCase):
    def test_equal_wrong_and_absent_answers_receive_no_timing_credit(self):
        x, y = [2, "x"], [2, "y"]
        a = attempts(x, y, x, "timeout", x, y)
        b = attempts(x, y, y, y, "oversized_rows", y)
        refs = {str(i): ("jena", x) for i in range(5)}
        result = replay.paired(a, b, refs, ["2", "3"], {"0", "1", "2", "3", "4", "5"})
        self.assertEqual(
            result["transitions"],
            {"ok->ok": 4, "timeout->ok": 1, "ok->oversized_rows": 1},
        )
        self.assertEqual(result["unequal_bags"], ["2"])
        self.assertEqual(result["groups"]["all"]["assigned_wall"]["n"], 6)
        self.assertEqual(result["groups"]["all"]["matched"]["n"], 1)
        self.assertIsNone(result["groups"]["all"]["matched"]["omit_one"])
        self.assertEqual(result["groups"]["earlier_active"]["matched"], dict(n=0))
        self.assertEqual(result["groups"]["remainder"]["all_six"]["n"], 1)

    def test_panels_align_independently_of_typed_coverage(self):
        x = [1, "x"]
        a, b = attempts(x, x), attempts(x, "worker_oom")
        refs = {k: ("hdt", x) for k in a}
        common = replay.intersection([a] * 5 + [b], refs)
        self.assertEqual(common, {"0"})
        rows = replay.paired(a, a, refs, [], common)["groups"]["all"]
        self.assertEqual(rows["matched"]["n"], 2)
        self.assertEqual(rows["all_six"]["n"], 1)
        for wrong in ({"0": a["0"]}, dict(reversed(list(a.items())))):
            with self.assertRaisesRegex(ValueError, "schedules"):
                replay.intersection([a, wrong], refs)

    def test_reads_preserve_unknown_and_missing_results(self):
        x = [1, "x"]
        a, b = attempts(x, x, x, x), attempts(x, x, x, "timeout")

        def job(counts):
            return dict(
                samples=[
                    dict(
                        case=str(i), cgroup=dict(read_bytes_delta=v, pgmajfault_delta=0)
                    )
                    for i, v in enumerate(counts)
                ]
            )

        jobs = {"base": job([None, 2, 0, 0]), "integrated": job([0, 0, 1, 2])}
        io = replay.reads(jobs, (a, b), {k: ("hdt", x) for k in a}, ["1"])
        self.assertEqual(set(io), {"unknown->zero", "io->zero", "zero->io"})
        self.assertEqual(io["io->zero"]["remainder"]["n"], 0)
        self.assertEqual(sum(r["all"]["n"] for r in io.values()), 3)
