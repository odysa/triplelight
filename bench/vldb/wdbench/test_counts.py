"""No query texts or answer terms are required to audit result counts."""
from contextlib import redirect_stderr
from io import StringIO
import json
from operator import setitem
import unittest

import audit_pack as evidence
import counts
import run
from test_audit import Campaign, SECRET, write


class Counts(Campaign):
    def cards(self, jena=False):
        data = self.receipts(jena=jena, suite="full")
        records = {}
        for index, row in enumerate(data["samples.jsonl"]):
            i = index % len(self.ids)
            mode = row.get("mode", "jena")
            if row["status"] == "unsupported_bnode":
                row["bytes"] = 123
                if mode != "http":
                    row["jena_rows" if jena else "id_rows"] = 7
            if jena:
                continue
            row["cgroup"]["peak_bytes"] = [10, 10, 20, 48, 8, 8, 13][i]
            if i == 4:
                row.update(status="oversized_rows", reference="incomplete")
                for field in ("typed", "bytes"):
                    row.pop(field)
                if mode == "ids":
                    row.update(id_rows=123456, cross_mode="incomplete")
                else:
                    row.update(observed_rows=123456)
            if i == 5 and mode == "ids":
                row.update(status="oversized_bytes", id_rows=884)
            records.setdefault(mode, {})[row["case"]] = row
        if not jena:
            data["coverage.json"] = run.coverage(self.queries["full"], records)
        return data

    def extract(self, jena=False):
        root = self.java if jena else self.tl
        write(root, self.cards(jena))
        write(self.root, {"pack": evidence.pack(root)})
        p, output = self.root / "pack", self.root / "report"
        self.assertEqual(counts.main(["extract", str(p), str(root), str(output)]), 0)
        self.assertEqual(counts.main(["check", str(p), str(output)]), 0)
        self.assertNotIn(SECRET, output.read_text())
        return json.loads(output.read_bytes())

    def test_distinguish_execution_and_typed_fingerprints(self):
        doc = self.extract()
        ids = doc["modes"]["ids"]
        self.assertEqual(ids["series"]["row_counts"], [1, 0, 7, None, 123456, 884, 1])
        self.assertEqual(ids["totals"]["known_counts"], 6)
        self.assertEqual(ids["totals"]["known_rows"], 124349)
        self.assertEqual(ids["totals"]["typed_rows"], 2)
        self.assertEqual(ids["totals"]["typed_fingerprints"], 3)
        self.assertEqual(doc["modes"]["http"]["series"]["row_counts"], [1, 0, None, None, None, None, 1])
        self.assertEqual(doc["budgets"]["cgroup_v2"]["memory.swap.max"], 0)
        self.assertEqual(ids["totals"]["max_sampled_worker_peak_bytes"], 48)
        self.assertEqual(ids["totals"]["raised_worker_peak"], 5)
        self.assertEqual(ids["by_status"]["oversized_bytes"]["raised_worker_peak"], 0)
        self.assertIsNone(ids["by_status"]["oversized_bytes"]["max_raised_worker_peak_bytes"])
        self.assertEqual(ids["by_status"]["worker_oom"]["known_counts"], 0)
        self.assertIsNone(ids["by_status"]["worker_oom"]["known_rows"])

    def test_jena_limit_is_unknown_even_when_other_workers_return_a_total(self):
        jena = self.extract(jena=True)["modes"]["jena"]
        self.assertEqual(jena["series"], {"row_counts": [1, 0, 7, None, None, 1, 1]})
        self.assertEqual(jena["by_status"]["unsupported_bnode"]["known_rows"], 7)
        self.assertEqual(jena["by_status"]["oversized_rows"]["known_counts"], 0)
        self.assertNotIn("max_sampled_worker_peak_bytes", jena["totals"])

    def test_bad_private_counts_cannot_be_released(self):
        for i, edit in [(2, dict(id_rows=0)), (4, dict(id_rows=100000)),
                        (5, dict(id_rows=100001)), (5, dict(worker_exit=1))]:
            data = self.cards()
            data["samples.jsonl"][len(self.ids) + i].update(edit)
            write(self.tl, data)
            raw = evidence.encoded(evidence.pack(self.tl))
            self.assertRaises(ValueError, counts.build, raw, self.tl)

    def test_resist_published_and_raw_ledger_drift(self):
        data = self.extract()
        pack, report = self.root / "pack", self.root / "report"
        for alter in (
            lambda d: d.update(metadata=SECRET),
            lambda d: d.update(pack_sha256="0"*64),
            lambda d: d["modes"]["ids"]["totals"].update(known_rows=5),
            lambda d: setitem(d["modes"]["ids"]["series"]["row_counts"], 0, True),
            lambda d: setitem(d["modes"]["ids"]["series"]["row_counts"], 3, 123),
            lambda d: setitem(d["modes"]["http"]["series"]["row_counts"], 4, 123456),
            lambda d: setitem(d["modes"]["ids"]["series"]["sampled_peak_bytes"], 2, 9),
            lambda d: setitem(d["modes"]["ids"]["series"]["sampled_peak_bytes"], 6, 100),
            lambda d: d["modes"]["ids"]["series"]["ready_peak_bytes"].pop(),
        ):
            modified = json.loads(evidence.encoded(data))
            alter(modified)
            write(self.root, {"report": modified})
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                counts.main(["check", str(pack), str(report)])
        for name in ("cgroups.jsonl", "samples.jsonl"):
            path = self.tl / name
            raw = path.read_bytes()
            path.write_bytes(raw + b"\n")
            self.assertRaises(ValueError, counts.build, pack.read_bytes(), self.tl)
            path.write_bytes(raw)


if __name__ == "__main__":
    unittest.main()
