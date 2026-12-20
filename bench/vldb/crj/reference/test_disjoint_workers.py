"""Keep the original refusals and reject partial rows or malformed controls."""
from copy import deepcopy
import json
import unittest

from disjoint_workers import EVIDENCE, digest, unique_object, validate


class Workers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = EVIDENCE.with_name("disjoint-workers.json")
        cls.raw = path.read_bytes()
        cls.record = json.loads(cls.raw, object_pairs_hook=unique_object)

    def test_every_cell_includes_the_control_or_a_complete_empty_bag(self):
        self.assertEqual(digest(self.raw), "a7e3684626595afec0c2f5db8d94ec6f427f51a75b9dee0f439c1c45f5a3c62b")
        validate(self.record)

    def test_false_success_failure_loss_and_control_drift_are_rejected(self):
        for path, bad in [
            (("attempts", 0, "response", "status"), "ok"),
            (("attempts", 1, "response", "id_rows"), 1),
            (("attempts", 1, "response", "answer", "typed", 1), "0" * 64),
            (("attempts", 3, "response", "stream", "typed", 1), "0" * 64),
            (("attempts", 3, "response", "stream", "wire_sha256"), "0" * 64),
            (("attempts", 4, "enabled"), True),
            (("attempts", 7, "response", "start"), 2),
            (("attempts", 2, "response", "http_status"), 500),
            (("limits", "standard", "max_rows"), 1_000_000),
            (("attempts",), self.record["attempts"][:-1]),
            (("workers", "http"), "private path"),
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                data = deepcopy(self.record)
                node = data
                for part in path[:-1]:
                    node = node[part]
                node[path[-1]] = bad
                validate(data)
