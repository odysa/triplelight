"""Check the per-worker counter envelopes and rederive each paired I/O split from the exported slots."""
from copy import deepcopy
import csv
import gzip
import io
import unittest

import corpus
import corpus_io as audit
from corpus_pack import RESULTS, digest, encoded, parse


class Meter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = RESULTS / "crj-corpus"
        cls.runs, cls.hashes = corpus.load(cls.folder)
        cls.tag = corpus.BASE.format("http")
        path = cls.folder / "io" / (cls.tag + ".json.gz")
        cls.control = parse(gzip.decompress(path.read_bytes()))

    def test_full_control_and_ready_counts(self):
        totals = audit.validate(self.control, self.runs[self.tag])["read_bytes"]
        self.assertEqual(totals, dict(final=3756150784, ready=454778880, requests=3301302272,
                                      positive_slots=646, unassigned=69632))

    def test_invalid_values_and_swapped_campaign(self):
        for key, value in (("read_bytes", None), ("oom", -1), ("max_events", False), ("pgmajfault", 1.0)):
            changed = deepcopy(self.control)
            changed["requests"][key][0] = value
            with self.assertRaisesRegex(ValueError, "invalid counters"):
                audit.validate(changed, self.runs[self.tag])
        with self.assertRaisesRegex(ValueError, "binding"):
            audit.validate(self.control, self.runs["full-crj1-http-meeting"])

    def test_charge_moved_across_worker_boundaries(self):
        changed = deepcopy(self.control)
        values = changed["requests"]["read_bytes"]
        start = next(i for i, n in enumerate(values) if n > 0)
        values[-1] += values[start]
        values[start] = 0
        self.assertEqual(sum(values), sum(self.control["requests"]["read_bytes"]))
        with self.assertRaisesRegex(ValueError, "worker envelope"):
            audit.validate(changed, self.runs[self.tag])

    def test_replay_published_counters(self):
        for policy in audit.POLICIES:
            path = self.folder / "io" / f"{policy}.json"
            if not path.exists():
                continue
            report, tables = audit.report(self.folder, self.runs, self.hashes, policy)
            self.assertEqual(encoded(report), path.read_bytes())
            for mode, raw in tables.items():
                self.assertEqual(digest(raw), report["ledger_tsv_sha256"][mode])
                rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
                self.assertEqual(len(rows), 2658)
                for label, group in report["comparisons"][mode].items():
                    for metric in ("read_bytes", "max_events"):
                        for code, split in group[metric].items():
                            slots = [r for r in rows if label == "all" or (r["active"] == "1") == (label == "active")]
                            slots = [r for r in slots if all((r[a + "_" + metric] != "0") == (c == "1")
                                                           for a, c in zip(("control", "candidate"), code))]
                            typed = [r for r in slots if r["control_status"] == r["candidate_status"] == "ok"]
                            self.assertEqual(len(slots), split["attempts"])
                            self.assertEqual(len(typed), split["matched"])
                            for role in ("control", "candidate"):
                                self.assertEqual(sum(int(r[role + "_typed_ns"]) for r in typed), split[role + "_ns"])


if __name__ == "__main__":
    unittest.main()
