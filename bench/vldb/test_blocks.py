"""Exercise the block audit with fabricated receipts, including invalid ones."""
from copy import deepcopy
import math
import unittest

from block_report import layout_interval, order, reduce_starts, reference

HASH = "b" * 64
ANSWER = [3, HASH]


class QLeverMetadata(unittest.TestCase):
    def test_only_the_pinned_extension_is_accepted(self):
        from blocks import checked, Rejected

        plain = b'{"head":{"vars":["x"]},"results":{"bindings":[{}]}}'
        meta = b'"meta":{"query-time-ms":32,"result-size-total":1,"warnings":[]}'
        body = plain[:-1] + b"," + meta + b"}"
        expected = checked(plain, False)
        self.assertEqual(checked(body, False, qlever=True), expected)
        self.assertEqual(checked(b"{" + meta + b"," + plain[1:], False, qlever=True), expected)
        with self.assertRaises(Rejected):
            checked(body, False)
        for bad in (plain, body + b"{}", body.replace(meta, meta + b"," + meta),
                    body.replace(b":32", b":true"), body.replace(b":32", b":-1"),
                    body.replace(b":1,", b":2,"), body.replace(b":1,", b":true,"),
                    body.replace(b":[]", b':["partial"]'), body.replace(b'"warnings"', b'"extra"'),
                    body.replace(b'[{}]', b'[{"y":{"type":"literal","value":"x"}}]')):
            with self.subTest(body=bad), self.assertRaises(Rejected):
                checked(bad, False, qlever=True)


class Blocks(unittest.TestCase):
    def setUp(self):
        self.hashes = {"q": HASH, "r": "a" * 64, "repeat": HASH}
        schedule = order("oxigraph")
        controls = {"memory.max": 24 << 30, "memory.swap.max": 0, "memory.oom.group": 1}
        self.meta = dict(format="paired-suites-v1", stats=True, mode="owned", peer="oxigraph",
                         boot="test", cpu_affinity=[0, 1], rayon_threads="2", budget=controls,
                         cache_mib=12288, suite=list(self.hashes), query_sha256=self.hashes,
                         manifest_sha256=HASH, peer_store_sha256=HASH, order=schedule,
                         binaries={"triplelight": HASH, "oxigraph": HASH}, reference=None)
        self.rows = []
        for i, arms in enumerate(schedule):
            for arm in arms:
                calls = []
                for j in range(2):
                    for q in self.hashes:
                        # Warm pass is deliberately unrelated to the measured times.
                        ns = (99 if not j else (i + 1) * (2 if arm == "oxigraph" else 1)) * 1_000_000
                        calls.append(dict(sample=j, name=q, answer=ANSWER.copy(), bytes=10, wire_sha256=HASH,
                                          ns=ns, drop_ns=0))
                self.rows.append(dict(block=i, arm=arm, outcome="complete", controls=controls,
                                      cpus=[0, 1], resources=dict(peak_bytes=10, oom=0, oom_kill=0), samples=calls))

    def audit(self):
        return reduce_starts(self.meta, self.rows, self.hashes)

    def test_statistics_use_six_measured_passes(self):
        report = self.audit()
        self.assertTrue(report["complete"])
        self.assertEqual(report["all_labels"]["suite_ms"]["triplelight"]["median"], 10.5)
        self.assertEqual(report["distinct_text"]["suite_ms"]["triplelight"]["median"], 7)
        self.assertEqual(report["queries"]["q"]["ms"]["triplelight"]["iqr"], 2.5)
        self.assertEqual(report["queries"]["r"]["ratio"]["samples"], [2] * 6)
        self.assertAlmostEqual(report["all_labels"]["geomean_ratio"]["median"], 2)
        self.assertEqual(report["all_labels"]["ratio_of_sums"]["samples"], [2] * 6)

    def test_warm_changes_and_process_failures_withhold_ratios(self):
        self.rows[4]["samples"][0]["answer"][0] += 1
        self.rows[11]["outcome"] = "TimeoutExpired"
        self.rows[6]["samples"][5]["answer"] = [4, "1" * 64]
        report = self.audit()
        self.assertFalse(report["complete"])
        self.assertEqual(len(report["failures"]), 3)
        self.assertNotIn("queries", report)
        self.assertNotIn("all_labels", report)
        self.assertNotIn("distinct_text", report)

    def test_empty_cache_required_each_call(self):
        from engines.measure import QLEVER
        self.meta.update(peer="qlever", mode="http", binaries={"triplelight": HASH, "qlever": QLEVER},
                         order=order("qlever"))
        for row in self.rows:
            if row["arm"] == "oxigraph":
                row.update(arm="qlever", controls={"memory.max": 24 << 30, "memory.swap.max": 0})
                for r in row["samples"]:
                    r["cache_after_clear"] = {"num-results-unpinned": 0}
        self.assertTrue(self.audit()["complete"])
        self.rows[1]["samples"][4]["cache_after_clear"]["num-results-unpinned"] = 1
        with self.assertRaises(ValueError):
            self.audit()

    def test_bad_start_invalidates_suite(self):
        for mutation in (dict(cpus=[0]), dict(controls={}), dict(block=4),
                         dict(samples=self.rows[0]["samples"][::-1]),
                         dict(resources={"oom": 1, "oom_kill": 0, "peak_bytes": 10})):
            with self.subTest(mutation=list(mutation)):
                row = self.rows[0]
                self.rows[0] = dict(row, **mutation)
                with self.assertRaises(ValueError):
                    self.audit()
                self.rows[0] = row
        self.rows.pop()
        with self.assertRaises(ValueError):
            self.audit()

    def test_missing_drop_or_zero_time_rejected(self):
        for changes in (dict(drop_ns=-1), dict(ns=0), dict(ns=True), dict(bytes=0),
                        dict(wire_sha256=HASH[:-1]), dict(answer=[-1, HASH])):
            old = self.rows[3]["samples"][1]
            self.rows[3]["samples"][1] = dict(old, **changes)
            with self.assertRaises(ValueError):
                self.audit()
            self.rows[3]["samples"][1] = old

    def test_reference_identity_and_wrong_bag(self):
        source = dict(dataset="test", input_sha256=HASH, manifest_sha256=HASH)
        info = dict(source, queries_sha256=self.hashes)
        data = {name: {"rows_sha256": ANSWER} for name in self.hashes}
        data["r"] = {"rows_sha256": [5, HASH]}
        ref = reference(source, info, data, self.hashes, HASH)
        self.meta["reference"] = deepcopy(ref)
        report = reduce_starts(self.meta, self.rows, self.hashes, ref)
        self.assertEqual(len(report["failures"]), 24)
        self.assertFalse(report["complete"])
        with self.assertRaises(ValueError):
            self.audit()
        for different in (dict(dataset="other"), dict(input_sha256="0" * 64), dict(queries_sha256={})):
            with self.assertRaises(ValueError):
                reference(source, dict(info, **different), data, self.hashes, HASH)
        with self.assertRaises(ValueError):
            reference(source, info, data, self.hashes, "1" * 64)

    def layouts(self):
        files = {k: dict(sha256=HASH, bytes=10) for k in
                 ("MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp")}
        six = deepcopy(files)
        six["MANIFEST"]["sha256"] = "c" * 64
        for k in ("ops", "sop"):
            six[k] = dict(sha256=HASH, bytes=10)
        self.meta.update(peer="six", mode="http", order=order("six"), rechecked=True,
                         layouts=dict(four=files, six=six), peer_store_sha256="c" * 64,
                         binaries={"triplelight": HASH, "six": HASH})
        for row in self.rows:
            if row["arm"] == "oxigraph":
                row["arm"] = "six"
        self.rows.extend([dict(row, block=6 + row["block"]) for row in deepcopy(self.rows)])

    def test_twelve_layout_pairs_are_all_required(self):
        self.layouts()
        report = self.audit()
        self.assertEqual(len(report["all_labels"]["ratio_of_sums"]["samples"]), 12)
        self.assertEqual(report["layout_interval"]["six_over_four"], 2)
        self.assertFalse(report["layout_interval"]["inside_margin"])
        self.rows[-1]["samples"][-1]["answer"] = [1, HASH]
        self.assertNotIn("layout_interval", self.audit())
        self.rows.pop()
        with self.assertRaises(ValueError):
            self.audit()

    def test_layout_identity(self):
        self.layouts()
        for edit in [
            lambda m: m["binaries"].update(six="d" * 64),
            lambda m: m["layouts"]["six"].pop("sop"),
            lambda m: m["layouts"]["six"]["pos"].update(bytes=11),
            lambda m: m["layouts"]["six"]["dictionary.unified"].update(sha256="f" * 64),
            lambda m: m["layouts"]["four"]["MANIFEST"].update(sha256="f" * 64),
            lambda m: m.pop("rechecked"),
            lambda m: m.update(mode="owned"),
        ]:
            meta = deepcopy(self.meta)
            edit(meta)
            with self.assertRaises(ValueError):
                reduce_starts(meta, self.rows, self.hashes)

    def test_layout_log_interval_and_margin(self):
        with self.assertRaises(ValueError):
            layout_interval([1] * 6)
        self.assertTrue(layout_interval([0.99, 1.01] * 6)["inside_margin"])
        self.assertFalse(layout_interval([0.7, 1.3] * 6)["inside_margin"])
        # Logs +/- 1 have zero mean and a standard error of 1/sqrt(11).
        pair = layout_interval([math.exp(-1), math.exp(1)] * 6)
        self.assertAlmostEqual(pair["low90"] * pair["high90"], 1)
        angle = math.atan(math.log(pair["high90"]))

        def integral(theta):
            total = theta
            for n in range(2, 11, 2):
                total = ((n - 1) * total + math.sin(theta) * math.cos(theta) ** (n - 1)) / n
            return total

        self.assertAlmostEqual(integral(angle) / integral(math.pi / 2), 0.90, places=10)

    def test_combined_table_rechecks_answers_and_rejects_mixed_conditions(self):
        import json
        from pathlib import Path
        import tempfile
        from block_report import query_hashes
        from block_table import table

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            queries = [(name, name[0]) for name in self.hashes]
            for name, text in queries:
                (root / (name + ".rq")).write_text(text)
            hashes = query_hashes(queries)
            identity = dict(dataset="tiny", input_sha256=HASH)
            files = [root / name for name in ("load", "info", "answers")]
            files[0].write_text(json.dumps(dict(identity, manifest_sha256=HASH)))
            files[1].write_text(json.dumps(dict(identity, queries_sha256=hashes)))
            answers = {q: dict(rows_sha256=ANSWER) for q in hashes}
            files[2].write_text(json.dumps(answers))
            ref = reference(dict(identity, manifest_sha256=HASH),
                            dict(identity, queries_sha256=hashes), answers, hashes, HASH)
            meta = dict(self.meta, reference=ref, query_sha256=hashes, kernel="test", verifier=None)
            left, right = root / "first", root / "retry"
            refs = [(root, *files)]
            for path in (left, right):
                path.mkdir()
                rows = deepcopy(self.rows)
                if path == left:
                    rows[0]["samples"][0]["answer"] = [5, HASH]
                output = reduce_starts(meta, rows, hashes, ref)
                (path / "manifest.json").write_text(json.dumps(meta))
                (path / "starts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
                (path / "summary.json").write_text(json.dumps(output))
            values = table([left, right], refs)
            self.assertEqual(values["first"]["affected"], ["q"])
            self.assertNotIn("median_ms", values["first"])
            self.assertEqual(values["retry"]["lower_paired_median"], 3)
            self.assertEqual(values["retry"]["texts"], 2)
            self.assertEqual(values["retry"]["median_ms"]["triplelight"], 10.5)
            for change in (dict(boot="other"), dict(peer_store_sha256="7" * 64),
                           dict(binaries=dict(meta["binaries"], triplelight="c" * 64))):
                (right / "manifest.json").write_text(json.dumps(dict(meta, **change)))
                with self.assertRaisesRegex(ValueError, "different"):
                    table([left, right], refs)
            (right / "manifest.json").write_text(json.dumps(meta))
            (right / "summary.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "summary changed"):
                table([left, right], refs)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                table([left, left], refs)

    def test_forbid_id_to_owned_comparison(self):
        self.meta["mode"] = "ids"
        with self.assertRaises(ValueError):
            self.audit()


if __name__ == "__main__":
    unittest.main()
