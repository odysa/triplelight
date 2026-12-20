"""Exercise the six-block audit with fabricated receipts, including invalid ones."""
from copy import deepcopy
import unittest

from block_report import order, reduce_starts, reference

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

    def test_forbid_id_to_owned_comparison(self):
        self.meta["mode"] = "ids"
        with self.assertRaises(ValueError):
            self.audit()


if __name__ == "__main__":
    unittest.main()
