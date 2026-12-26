"""Graph-free validation of the historical-transcript join using synthetic receipts."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .capture import LARGE, MANIFEST, reference
from .stages import require_prefix_only
from .subset import COUNTS, PANEL, PIN, PRODUCT_PANELS, audit, certified, classify, digest, verify_bytes


def sign(row):
    trace = row["trace"]
    body = {k: v for k, v in trace.items() if k not in ("error", "signature_sha256")}
    trace["signature_sha256"] = digest(json.dumps(body, sort_keys=True, separators=(",", ":")).encode())


def product(rows):
    counts = dict(out=rows, components=2, leaves=1, passes=2, keys=5, links=5, counts=4,
                  witnesses=4, leaf_ids=2, cells=3 * rows, bits=rows.bit_length())
    return dict(axis="product", mode="anchors", consumer="select", outcome="accepted", counters=counts)


class Subset(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        panel = json.loads(PANEL.read_bytes())
        ref = reference()
        self.meta = {k: ref[k] for k in ("source_commit", "source_sha256", "dataset",
                                         "graph_variant", "expected_triples")}
        self.meta.update(format="wdbench-subset-v1", panel="crj", suite="subset", phase="diagnostic",
                         dispatch_log=True, crj="paired", mapping_sha256=ref["mapping_sha256"],
                         source_hdt_sha256=ref["hdt_sha256"],
                         crj_tape="private-events-v1", binaries={"ids": "a" * 64}, case_list_sha256=PIN,
                         full_manifest_sha256=panel["full_manifest_sha256"], manifest_sha256=MANIFEST,
                         query_sha256=panel["query_sha256"], max_rows=1000000, max_bytes=32 << 20,
                         memory_mib=1024, cache_mib=6144)
        old = certified("paired")
        self.rows = []
        # These are synthetic collectors claiming historical SHA-256s,
        # never substitute their fabricated lengths for real private bytes.
        for i, key in enumerate(self.meta["query_sha256"]):
            batch = {k: old[key][k] for k in COUNTS}
            batch.update(strategy="paired", eligible=True, fallback=False, reason="eligible",
                         seeks=batch["events"], counts=0, peak_bytes=10, inverse=False, plus=key != "c2rpqs/234")
            clocks = dict(scheduler_ns=20+i, probe_ns=30+i, trace_omitted=False, predicate_known=True)
            tape = dict(offset=i, bytes=1, records=1, sha256=old[key]["trace_sha256"], batches=[clocks])
            self.rows.append(dict(case=key, mode="ids", status="ok", typed=old[key]["typed"],
                                  id_rows=old[key]["typed"][0], bytes=100,
                                  trace=dict(error=None, batches=[batch], plans={}, handoffs=[]), crj_tape=tape))
            sign(self.rows[-1])

    def write(self):
        files = {"samples.jsonl": b"".join(json.dumps(row).encode() + b"\n" for row in self.rows),
                 "receipt.json": json.dumps(self.meta).encode(), "coverage.json": b"{}"}
        for name, data in files.items():
            (self.path / name).write_bytes(data)
        manifest = dict(all_attempted=True, inputs_sha256={name: digest(data) for name, data in files.items()})
        (self.path / "summary.json").write_text(json.dumps(manifest))

    def test_answer_and_operator_coverage_are_distinct(self):
        large = next(r for r in self.rows if r["case"] == LARGE)
        self.meta["max_rows"] = 100000
        large["status"] = "oversized_rows"
        del large["typed"]
        del large["bytes"]
        self.write()
        result = audit(self.path)
        self.assertFalse(result["private_bytes_checked"])
        self.assertEqual(result["all_eligible"]["scheduler_ns"], 245)
        self.assertEqual(result["all_eligible"]["probe_ns"], 345)
        self.assertEqual(result["identical_batches"]["opt"], 410929)
        self.assertEqual(result["identical_batches"]["events"], 668034)
        self.assertEqual(result["ratio"], "668034/410929")
        self.assertEqual(sum(row["list_ends"] + row["edges"] for row in result["requests"]), 668034)
        self.assertEqual(result["identical_with_verified_answer"]["opt"], 12179)
        self.assertEqual(result["identical_with_verified_answer"]["requests"], 9)

    def test_meeting_prices_its_own_closure_and_preserves_multiplicity(self):
        old = certified("meeting")
        self.meta["crj"] = "meeting"
        for row in self.rows:
            record = old[row["case"]]
            batch = row["trace"]["batches"][0]
            batch.update({k: record[k] for k in COUNTS}, strategy="meeting")
            row["crj_tape"]["sha256"] = record["trace_sha256"]
            sign(row)
        self.write()
        result = audit(self.path)
        self.assertEqual(result["ratio"], "666578/409593")
        totals = result["identical_batches"]
        self.assertEqual(totals["positive_pairs"], 9047)
        self.assertEqual(totals["pairs"], 416443)
        self.assertEqual(totals["rows"], 27227058)
        self.assertEqual(totals["repeated_demands"], totals["rows"] - totals["pairs"])
        self.assertEqual(totals["edges"] + totals["list_ends"], totals["events"])
        self.rows[0]["crj_tape"]["sha256"] = certified("paired")[self.rows[0]["case"]]["trace_sha256"]
        self.write()
        self.assertIsNone(audit(self.path)["ratio"])

    def test_identical_counters_without_trace_are_never_enough(self):
        old = certified("paired")
        for row in self.rows:
            row["crj_tape"]["sha256"] = "0" * 64
        self.rows[0]["crj_tape"]["batches"][0]["trace_omitted"] = True
        self.rows[1]["trace"]["batches"][0].update(fallback=True, reason="capacity")
        sign(self.rows[1])
        self.rows[2]["crj_tape"]["records"] = 0
        self.write()
        result = audit(self.path)
        self.assertIsNone(result["identical_batches"]["opt"])
        self.assertEqual(result["evidence"], dict(different_transcript=7, omitted=1, declined=1,
                                                  missing_or_multiple=1))
        sample = self.rows[-1]
        sample["crj_tape"]["sha256"] = old[sample["case"]]["trace_sha256"]
        sample["trace"]["batches"][0]["edges"] += 1
        sign(sample)
        with self.assertRaisesRegex(ValueError, "dispatch disagree"):
            classify(sample, old[sample["case"]])

    def test_expanded_profile_reports_and_validates_completion(self):
        row = self.rows[0]
        old = certified("paired")[row["case"]]
        tape = row["crj_tape"]
        clocks = tape["batches"][0]
        clocks.update(trace_profile="expanded-v1", trace_status="complete")
        self.assertEqual(classify(row, old)["trace_status"], "complete")
        clocks["trace_status"] = "incomplete"
        with self.assertRaisesRegex(ValueError, "expanded trace status"):
            classify(row, old)
        clocks["trace_omitted"] = True
        with self.assertRaisesRegex(ValueError, "record count"):
            classify(row, old)
        tape.update(records=0, bytes=0, sha256=digest(b""))
        result = classify(row, old)
        self.assertEqual(result["trace_status"], "incomplete")
        self.assertNotIn("opt", result)

    def test_private_byte_verification(self):
        raw = b'{"v":1}\n'
        item = dict(bytes=len(raw), records=1, sha256=digest(raw))
        verify_bytes(BytesIO(raw), item)
        for other in (b"", raw.replace(b"1", b"2")):
            with self.assertRaises(ValueError):
                verify_bytes(BytesIO(other), item)
        self.write()
        with self.assertRaisesRegex(ValueError, "private tape changed"):
            audit(self.path, BytesIO(b"x"*10))

    def test_reject_changed_inputs_and_timing(self):
        self.write()
        (self.path / "coverage.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "changed ledger"):
            audit(self.path)
        for key, value in (("phase", "timing"), ("manifest_sha256", "a"*64)):
            prior = self.meta[key]
            self.meta[key] = value
            self.write()
            with self.assertRaises(ValueError):
                audit(self.path)
            self.meta[key] = prior
        self.rows[0]["typed"][0] += 1
        self.write()
        with self.assertRaisesRegex(ValueError, "HDT mismatch"):
            audit(self.path)

    def test_unchanged_digest_does_not_excuse_changed_site_or_wrong_cut(self):
        row = self.rows[0]
        old = certified("paired")[row["case"]]
        batch = row["trace"]["batches"][0]
        batch["inverse"] = True
        with self.assertRaisesRegex(ValueError, "signature"):
            classify(row, old)
        for item, key in ((batch, "inverse"), (batch, "plus"), (row["crj_tape"]["batches"][0], "predicate_known")):
            batch["inverse"] = False
            item[key] = not item[key]
            sign(row)
            with self.assertRaisesRegex(ValueError, "path flags"):
                classify(row, old)
            item[key] = not item[key]
        sign(row)
        old["bound"]["ratio"] = "1"
        with self.assertRaisesRegex(ValueError, "paid work ratio"):
            classify(row, old)
        old["bound"]["exact"] = False
        with self.assertRaisesRegex(ValueError, "open cut"):
            classify(row, old)

    def test_complete_expanded_record_needs_exact_count_even_without_one_active_batch(self):
        row = self.rows[0]
        old = certified("paired")[row["case"]]
        clocks = row["crj_tape"]["batches"][0]
        clocks.update(trace_profile="expanded-v1", trace_status="complete")
        row["trace"]["batches"].append(row["trace"]["batches"][0].copy())
        row["crj_tape"]["batches"].append(clocks.copy())
        sign(row)
        with self.assertRaisesRegex(ValueError, "record count"):
            classify(row, old)

    def test_no_ratio_for_mixed_or_unpriced_product_work(self):
        self.meta["physical"] = {"product": "anchors"}
        for row in self.rows:
            row["trace"]["physical"] = []
            sign(row)
        row = self.rows[0]
        row["trace"].update(plans={"anchor-product": 1}, physical=[product(row["id_rows"])])
        sign(row)
        self.write()
        result = audit(self.path)
        self.assertIsNone(result["ratio"])
        self.assertEqual(result["identical_batches"]["requests"], 9)
        self.assertEqual(result["requests"][0]["evidence"], "outside_prefix_model")
        self.assertNotIn("opt", result["requests"][0])
        self.assertEqual(result["stages"]["products"], {"accepted": 1})
        del self.rows[1]["trace"]["physical"]
        sign(self.rows[1])
        self.write()
        with self.assertRaisesRegex(ValueError, "physical observations"):
            audit(self.path)
        self.rows[1]["trace"]["physical"] = []
        sign(self.rows[1])
        row["trace"]["physical"][0]["counters"]["cells"] += 1
        sign(row)
        self.write()
        with self.assertRaisesRegex(ValueError, "product expansion"):
            audit(self.path)

    def test_private_cut_guard_refuses_missing_or_unpriced_anchor_counters(self):
        row = self.rows[0]
        self.assertEqual(require_prefix_only(row)["products"], [])
        trace = row["trace"]
        trace["plans"] = {"anchor-product": 1}
        sign(row)
        with self.assertRaisesRegex(ValueError, "anchor markers"):
            require_prefix_only(row)
        event = product(row["id_rows"])
        trace["physical"] = [event]
        sign(row)
        with self.assertRaisesRegex(ValueError, "no role/root"):
            require_prefix_only(row)
        del event["counters"]
        sign(row)
        with self.assertRaisesRegex(ValueError, "invalid product"):
            require_prefix_only(row)
        trace.update(plans={"anchor-reuse": 1}, physical=[], handoffs=[dict(
            observed="resume", outcome="work", stopped="edges", seeds=5, pending=2, slots=10,
            proof_steps=80, scanned=6, staged=1, out=0)])
        sign(row)
        with self.assertRaisesRegex(ValueError, "no role/root"):
            require_prefix_only(row)

    def test_product_panel_retains_missing_paths_and_refusals(self):
        for key in ("crj", "crj_tape", "dispatch_log"):
            del self.meta[key]
        for name, sha in PRODUCT_PANELS.items():
            queries = json.loads(PANEL.with_name(name + ".json").read_bytes())["query_sha256"]
            self.meta.update(panel=name, case_list_sha256=sha, query_sha256=queries, physical={"product": "anchors"})
            self.rows = []
            for index, key in enumerate(queries):
                events = []
                if index < 2:
                    event = product(3)
                    if index == 1:
                        event["outcome"] = "budget"
                        event["counters"]["out"] = 0
                    events.append(event)
                trace = dict(error=None, plans={"anchor-product": 1} if events else {},
                             physical=events, batches=[], handoffs=[])
                row = dict(mode="ids", case=key, trace=trace, status="memory_limit")
                if not index:
                    row.update(status="ok", id_rows=3, typed=[3, "b" * 64], bytes=42)
                sign(row)
                self.rows.append(row)
            self.write()
            result = audit(self.path)
            self.assertIsNone(result["ratio"])
            self.assertIsNone(result["objective"])
            self.assertEqual(result["stages"]["products"], {"accepted": 1, "budget": 1})
            self.assertEqual(result["evidence"]["no_product_marker"], len(queries) - 2)
            self.assertTrue(all(r["ratio"] is None for r in result["requests"]))
            with self.assertRaisesRegex(ValueError, "no paired"):
                audit(self.path, BytesIO())
