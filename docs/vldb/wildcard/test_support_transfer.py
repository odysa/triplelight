"""Check transfer across disjoint assignments and partial traversal counters."""

from dataclasses import dataclass
from unittest import TestCase

from . import chain_report, support_transfer as transfer


@dataclass(frozen=True)
class Item:
    key: str


def record(n, seen=0, heavy=0, complete=False):
    return dict(selection="accepted", shutdown="complete", status="ok", answer="consistent",
                number=12, support="unit_counts",
                logical=dict(tail=n, owners=seen, heavy=heavy, reverse_finished=int(complete)))


def cases():
    jobs = [Item("a"), Item("b")]
    left, right = ("q", True), ("r", False)
    singles = {"a": left, "b": right}
    targets = [((left, right), (4, 3), (11, 8))]
    totals = {"q": 11, "r": 8}
    lookup = {(job, mode): dict(status="timeout") for job in jobs for mode in chain_report.MODES}
    return jobs, singles, targets, totals, lookup


class Transfer(TestCase):
    def test_complete_and_prefix_contributions_are_separated(self):
        jobs, singles, targets, totals, lookup = cases()
        a, b = jobs
        lookup[a, "chain-reverse"] = record(11, 5, 3, True)
        lookup[a, "chain-race"] = record(11, 3, 2)
        lookup[b, "chain-race"] = record(8, 2, 1)
        lookup[b, "packed"] = record(8, 4, 2, True)
        lookup[b, "chain"] = record(8)
        result = transfer.transfer(jobs, singles, targets, totals, lookup)
        for values in result["events"].values():
            self.assertEqual(sum(values.values()), 2)
        self.assertEqual(result["events"]["chain-race"]["prefix"], 2)
        self.assertEqual(result["events"]["chain"]["no_exposure"], 1)
        groups = result["layers"]
        self.assertEqual(groups["all_finished"], groups["combined"])
        self.assertEqual(groups["prefix_only"], groups["race_only"])
        self.assertEqual(groups["packed_only"]["directions"], 1)
        self.assertEqual(groups["forced_finished"]["directions"], 1)
        self.assertEqual(groups["combined"]["directions"], 2)
        self.assertEqual(groups["combined"]["groups"]["stronger_upper"], 1)

    def test_no_reusable_counters_gives_no_improvement(self):
        jobs, singles, targets, totals, lookup = cases()
        result = transfer.transfer(jobs, singles, targets, totals, lookup)
        for group in result["layers"].values():
            self.assertEqual(group["groups"]["unchanged_upper"], 1)
            self.assertEqual(group["directions"], 0)

    def test_disagreement_aborts_transfer(self):
        for mutation in (dict(number=13), dict(answer="contradiction"), dict(support="different_tail"),
                         dict(selection="off", number=13), dict(selection="off", answer="wrong_scalar")):
            jobs, singles, targets, totals, lookup = cases()
            lookup[jobs[0], "chain-reverse"] = record(11, 5, 3, True)
            lookup[jobs[0], "chain-race"] = {**record(11, 1, 0), **mutation}
            with self.assertRaises(ValueError):
                transfer.transfer(jobs, singles, targets, totals, lookup)
        for wrong in (record(11, 6, 2), record(11, 6, 2, True), record(12, 5, 3), record(11, 2, 3)):
            jobs, singles, targets, totals, lookup = cases()
            lookup[jobs[0], "chain-reverse"] = record(11, 5, 3, True)
            lookup[jobs[0], "chain-race"] = wrong
            with self.assertRaises(ValueError):
                transfer.transfer(jobs, singles, targets, totals, lookup)

    def test_skipped_jobs_and_failed_shutdown_do_not_create_support(self):
        rows = [{**record(11, 5, 3, True), **change}
                for change in (dict(status="window"), dict(shutdown="failed"), dict(selection="unreported"))]
        self.assertEqual(transfer.eligible(rows), [])
        self.assertEqual(transfer.history(("q", False), {"q": 11}, [record(11, 5, 3)["logical"]]), (5, 8))
