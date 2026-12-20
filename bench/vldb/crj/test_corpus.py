"""Exercise private projection, replay of published campaigns and refusal of invalid comparisons."""
from copy import deepcopy
import tarfile
import unittest
from unittest.mock import patch

import corpus
import corpus_pack as cp
from test_audit import Campaign, SECRET, SHA, write


class PrivateCampaign(Campaign):
    def test_archive_replay_and_privacy(self):
        tag = "gate-crj1-both-meeting"
        folder = self.root / tag
        folder.mkdir()
        write(self.java, self.receipts(jena=True, mapped=True))
        ref = cp.wd.pack(self.java)
        files = self.receipts(prior=ref)
        boot = "00000000-0000-4000-8000-123456789abc"
        files["receipt.json"].update(cp.BUDGETS, **cp.flags("meeting"), system="Linux",
                                     kernel="7.0.0-1010-gcp", timestamp="2026-12-20T12:00:01Z", boot=boot)
        for row in files["samples.jsonl"]:
            if row["status"] == "unsupported_bnode":
                row.update(bytes=10, id_rows=1)
        for item in files["cgroups.jsonl"]:
            item["controls"] = cp.BUDGETS["cgroup_v2"]
        write(folder, files)
        checks = "".join(f"{cp.digest((folder / name).read_bytes())}  {name}\n" for name in sorted(files))
        (folder / "checksums").write_text(checks)
        package = self.root / f"{tag}.tar.gz"
        with tarfile.open(package, "w:gz") as archive:
            archive.add(folder, arcname=tag)
        h = cp.digest(package.read_bytes())
        (self.root / "crj1.installed").write_text(f"{'a'*40} {SHA}\n")
        (self.root / "crj1.install").write_text(f"{SECRET}\n{SHA}  crj1/triplelight\n{SHA}  crj1/wdbench-ids\n")
        (self.root / f"{tag}.log").write_text(f"{SECRET}\n{tag} started Sun Dec 20 12:00:00 UTC 2026\n"
                                            f"{h}  {tag}.tar.gz\n{tag} complete Sun Dec 20 12:00:20 UTC 2026\n")
        (self.root / f"{tag}.verified").write_text(h + "\n")
        with patch.object(cp, "pinned", return_value=ref):
            projected = cp.encoded(cp.pack(self.root, tag))
        for sensitive in (SECRET, boot):
            self.assertNotIn(sensitive.encode(), projected)
        (folder / "coverage.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "file digests"):
            cp.pack(self.root, tag)
        (folder / "coverage.json").write_bytes(cp.encoded(files["coverage.json"]))
        (self.root / f"{tag}.verified").write_text("0" * 64 + "\n")
        with self.assertRaisesRegex(ValueError, "transfer"):
            cp.pack(self.root, tag)


class Corpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = cp.RESULTS / "crj-corpus"
        cls.runs, cls.hashes = corpus.load(cls.folder)
        cls.ids, cls.http = (corpus.BASE.format(m) for m in ("ids", "http"))
        cls.gate = "gate-crj1-both-meeting"

    def test_complete_replay(self):
        result = corpus.report(self.runs, self.hashes)
        self.assertEqual(result["conflicts"], dict(typed={}, known_rows={}))
        self.assertEqual(cp.encoded(result), (self.folder / "summary.json").read_bytes())
        self.assertEqual(result["observation"]["unexpected"], [])
        self.assertEqual(len(result["observation"]["active"]), 10)
        for tag, seconds, starts in ((self.ids, 2796, 1), (self.http, 5547, 532)):
            run = result["full"][tag]
            self.assertEqual(run["elapsed_s"], seconds)
            self.assertEqual(run["typed_per_s"], round(1211 / seconds, 6))
            self.assertEqual(run["submitted_per_s"], round(2658 / seconds, 6))
            self.assertEqual(run["resources"]["starts"], starts)
            self.assertEqual(run["references"]["link_hdt"]["counts"]["match"], 9)
            self.assertEqual(run["all"]["typed_clock"]["n"], 1211)
            self.assertEqual(run["all"]["attempt_wall"]["n"], 2658)

    def test_sensitivity_uses_distinct_denominators(self):
        result = corpus.report(self.runs, self.hashes)
        scopes = result["full"][self.http]["sensitivity"]
        self.assertEqual(scopes["job"]["total_ns"], 5547 * 10**9)
        self.assertAlmostEqual(scopes["job"]["fixed_rest_ceiling"], 1.01955568)
        self.assertAlmostEqual(scopes["typed"]["fixed_rest_ceiling"], 1.15101763)
        self.assertEqual(corpus.sensitivity(24, 12)["fixed_rest_ceiling"], 2)
        self.assertIsNone(corpus.sensitivity(24, 24)["fixed_rest_ceiling"])

    def test_clock_boundaries(self):
        self.assertEqual(corpus.distribution([])["p99_ns"], None)
        report = corpus.distribution(range(100, 0, -1))
        self.assertEqual([report[f"p{p}_ns"] for p in (50, 95, 99)], [50, 95, 99])
        stamps = dict(started=100, receipt=101, complete=102)
        cp.check_windows(stamps, 1_999_999_999)
        with self.assertRaises(ValueError):
            cp.check_windows(stamps, 2_000_000_000)
        worker = {"outcomes": {"a": [1, SHA], "b": "memory_limit"}}
        for measured in [{"a": [5, 10], "b": [5, None]}, {"a": [10, 1], "b": [5, 1]},
                         {"b": [5, None], "a": [10, 1]}, {"a": [10, True], "b": [5, None]}]:
            with self.assertRaises(ValueError):
                cp.check_measurements(worker, measured)

    def test_reject_mislabeled_workers(self):
        for invalid in ("gate-crjmain-both-paired", "full-crj1-both-forward", "gate-crj1-http-paired",
                        "full-crjobserve-http-observe", "full-crj1-ids-base", "../full-crj1-ids-paired"):
            with self.assertRaises(ValueError):
                cp.identity(invalid)
        for change in ({"boot_sha256": "1" * 64}, {"utc_seconds": self.runs[self.ids]["utc_seconds"]},
                       {"build": self.runs[self.gate]["build"]}):
            altered = {**self.runs, self.http: {**self.runs[self.http], **change}}
            with self.assertRaises(ValueError):
                corpus.schedule(altered)
        altered = dict(self.runs)
        del altered["gate-crjmain-both-base"]
        with self.assertRaisesRegex(ValueError, "matching gate"):
            corpus.schedule(altered)

    def test_recheck_gate_and_worker_accounting(self):
        gate = deepcopy(self.runs[self.gate])
        for change in ({"flags": cp.flags("paired")}, {"query": SECRET}):
            with self.assertRaises(ValueError):
                cp.validate({**gate, **change}, self.gate)
        altered = deepcopy(gate)
        altered["evidence"]["budgets"]["cache_mib"] += 1
        with self.assertRaises(ValueError):
            cp.validate(altered, self.gate)
        altered = deepcopy(gate)
        altered["counts"]["ids"]["sampled_peak_bytes"][0] = 0
        with self.assertRaises(ValueError):
            cp.validate(altered, self.gate)
        gate["evidence"]["modes"]["http"]["worker_sha256"] = SHA
        with self.assertRaises(ValueError):
            cp.validate(gate, self.gate)

    def test_observer_order_and_privacy(self):
        data = deepcopy(self.runs[corpus.OBSERVER]["observations"])
        keys = list(data)
        with self.assertRaises(ValueError):
            cp.check_dispatch(data, reversed(keys))
        batch = next(b[0] for b in data.values() if b and b[0]["eligible"])
        for change in ({"edges": 1}, {"uri": SECRET}, {"pairs": batch["rows"] + 1}):
            original = dict(batch)
            batch.update(change)
            with self.assertRaises(ValueError):
                cp.check_dispatch(data, keys)
            batch.clear()
            batch.update(original)

    def test_conflicts_even_when_control_did_not_complete(self):
        def fake(answer):
            return {"evidence": {"modes": {"ids": {"outcomes": {"x": answer}}}},
                    "counts": {"ids": {"row_counts": [answer[0] if isinstance(answer, list) else None]}}}
        runs = {"control": fake("timeout"), "a": fake([1, SHA]), "b": fake([1, "f" * 64])}
        diff = corpus.discrepancies(runs, {})
        self.assertIn("x", diff["typed"])
        self.assertEqual(diff["known_rows"], {})
        diff = corpus.discrepancies({"control": runs["a"]}, {"oracle": {"x": [2, SHA]}})
        self.assertIn("x", diff["known_rows"])

    def test_only_shared_typed_answers_qualify_for_paired_timing(self):
        def fake(records, ns):
            return {"evidence": {"modes": {"ids": {"outcomes": records}}},
                    "clocks": {"ids": {k: [10, v] for k, v in zip(records, ns, strict=True)}}}
        ok = [1, SHA]
        a = fake(dict(a=ok, b="memory_limit", c=ok, d=ok, e=ok), [1, None, 7, 2, 5])
        b = fake(dict(a=ok, b=ok, c="timeout", d=[2, SHA], e=ok), [3, 4, None, 1, 4])
        result = corpus.paired(a, b, "ids", list("abcde"))
        self.assertEqual((result["gained"], result["lost"], result["mismatch_ids"]), (["b"], ["c"], ["d"]))
        self.assertEqual((result["faster"], result["slower"], result["ties"]), (1, 1, 0))
        self.assertEqual(result["largest_losses_ns"], {"a": 2})
        self.assertEqual(result["left_typed_clock"]["sum_ns"], 6)
        self.assertEqual(result["right_typed_clock"]["sum_ns"], 7)
        self.assertEqual(result["left_wall"]["sum_ns"], 20)


if __name__ == "__main__":
    unittest.main()
