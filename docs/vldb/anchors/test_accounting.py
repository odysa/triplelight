"""Independent changes to discovery, work, controls and expansion must fail closed."""

import unittest
from copy import deepcopy

from . import accounting, calibrate, controls, scope, trials
from factor_compressed_receipts import read


class TestAccounting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = read(trials.SCHEDULE.parent / "controls-work.json")
        cls.entries = {record["case"]: record for record in cls.content["records"]}

    def test_parallel_bag(self):
        item = self.entries["parallel"]
        paid = accounting.split(9, 2, item["count"], item["select"])
        self.assertEqual(paid, item["charges"])
        self.assertEqual((paid["bare"], paid["spokes"], paid["witnesses"], paid["cells"]), (6, 0, 6, 18))

    def test_cross_product(self):
        item = self.entries["cross_leaves"]
        paid = accounting.split(64, 4, item["count"], item["select"])
        self.assertEqual((paid["bare"], paid["spokes"], paid["leaf_ids"], paid["cells"]), (0, 6, 16, 256))

    def test_replay_mutations(self):
        item = self.entries["parallel"]
        for key in ("passes", "keys", "witnesses", "cells", "bits", "leaf_ids"):
            trial = deepcopy(item["select"])
            trial[key] += 1
            with self.subTest(key), self.assertRaises(ValueError):
                accounting.split(9, 2, item["count"], trial)
        trial = dict(item["select"], counts=2 * item["count"]["counts"] + 1)
        with self.assertRaises(ValueError):
            accounting.split(9, 2, item["count"], trial)

    def test_empty_discovery(self):
        for label in ("empty", "late_empty"):
            item = self.entries[label]
            width = item["count"]["leaves"] + item["count"]["components"]
            self.assertEqual(accounting.split(0, width, item["count"], item["select"]), item["charges"])
            with self.assertRaises(ValueError):
                accounting.split(0, width, item["count"], dict(item["select"], counts=item["select"]["counts"] + 1))

    def test_public_projection(self):
        """Regenerate the successful assignment digest without the private worker."""
        folder = trials.SCHEDULE.parent
        receipt = read(folder / "controls-native.json")
        reference = read(folder / "controls-arq.json")
        worker = read(trials.SCHEDULE)["worker"]
        cases = list(controls.generated())
        oracle = {job.query: (name, signature) for name, job, signature in calibrate.questions()}
        records = []
        for mode, job in scope.order([c.request for c in cases]):
            label, signature = oracle[job.query]
            consumer = "count" if job.scalar else "select"
            active = mode == "product" and job.family == "eligible"
            records.append(dict(label=label, consumer=consumer, mode=mode, status="ok", verified=True,
                                evidence="scalar" if job.scalar else signature["status"],
                                route="accepted" if active else "ordinary",
                                work=self.entries[label][consumer] if active else {}))
        self.assertEqual(accounting.report(receipt, records, reference, worker), self.content)
        for key in ("graph", "order", "oracle"):
            with self.subTest(key), self.assertRaises(ValueError):
                accounting.report(receipt, records, dict(reference, **{key: "changed"}), worker)
        with self.assertRaises(ValueError):
            accounting.report(receipt, records[::-1], reference, worker)
        with self.assertRaises(ValueError):
            accounting.report(receipt, records, reference, "other")
