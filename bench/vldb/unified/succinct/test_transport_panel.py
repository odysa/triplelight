"""Mutation checks for packet identity, schedule, work, failures and answers."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import transport_panel as panel


class Audit(unittest.TestCase):
    def reject(self, change):
        rows = [json.loads(line) for line in panel.RESULT.read_text().splitlines()]
        change(rows)
        with TemporaryDirectory() as folder:
            target = Path(folder) / "mutated.jsonl"
            target.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaises(ValueError):
                panel.audit(target)

    def test_only_fixed_predicate_scans(self):
        self.assertEqual(panel.spec(43, {"scan": [None, 0, None]}), "43:3:0")
        with self.assertRaises(ValueError):
            panel.spec(43, {"scan": [1, 3, None]})

    def test_unknown_packet(self):
        self.reject(lambda rows: rows[0]["cases"]["305"][0].update(scan=[None, 9, None]))

    def test_missing_or_swapped_control(self):
        self.reject(lambda rows: rows.pop())
        self.reject(lambda rows: rows.insert(1, rows.pop(2)))

    def test_process_error(self):
        self.reject(lambda rows: rows[-1].update(exit=-9))

    def test_answer_or_work_divergence(self):
        self.reject(lambda rows: rows[1]["rows"][0].update(sha256="0" * 64))
        self.reject(lambda rows: rows[-1]["rows"][2].update(fold="0"))
        self.reject(lambda rows: rows[-1]["rows"][2].update(read_bytes="0"))


if __name__ == "__main__":
    unittest.main()
