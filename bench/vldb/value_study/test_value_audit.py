"""Negative checks for the mixed-arm value-study audit. No engine, network or datasets."""
from contextlib import redirect_stdout
from copy import deepcopy
import gzip
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from audit import check, decode, latency, reverse_budget
from inputs import ARMS, MODES, digest, pos_magic, texts
from prep import MANIFEST, expected_answers
from process import reverse_trace
from register import add
from report import aligned, campaign, paired


class ReverseBudget(unittest.TestCase):
    def test_allowlisted_reserve_and_consistent_byte_totals(self):
        line = "pos_reverse bp=400 baseline=1000 cap=40 eligible=4 retained=2 extra=40 donor_removed=77"
        capture = reverse_trace(["private message", line])
        arm = "reverse-400"
        ok = dict(reverse=capture, files={"pos": 1040})
        reverse_budget(arm, ok)
        for changed in (dict(bp=0), dict(bp=True), dict(retained=5), dict(donor_removed=40),
                        dict(extra=41), dict(cap=400), dict(extra=0), dict(extra_path="raw")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                reverse_budget(arm, dict(ok, reverse=capture | changed))
        with self.assertRaises(ValueError):
            reverse_budget(arm, dict(ok, files={"pos": 999}))
        with self.assertRaises(ValueError):
            reverse_budget("dense-radix-share", ok)
        zero = dict(capture, bp=0, cap=0, retained=0, extra=0, donor_removed=0)
        reverse_budget("reverse-0", dict(reverse=zero, files={"pos": 1000}))
        self.assertIsNone(reverse_trace([line, line]))
        self.assertIsNone(reverse_trace([line + " path=private"]))
        self.assertIsNone(reverse_trace([line.replace("cap=", "untrusted=")]))


class MatchedTimings(unittest.TestCase):
    def test_entire_query_excluded_on_one_unverified_repetition(self):
        def group(first, warm):
            return [{"status": state, "ns": ns} for state, ns in (
                ("completed", first), ("completed", 9999), ("completed", warm), ("completed", warm))]

        left = dict(q=group(2, 10), gained=group(20, 500), lost=group(20, 500), neither=group(1, 5))
        right = dict(q=group(4, 5), gained=group(10, 5), lost=group(10, 5), neither=group(1, 5))
        left["gained"][-1]["status"] = "wrong"
        right["lost"][2]["status"] = "timeout"
        left["neither"][2]["status"] = right["neither"][2]["status"] = "blocked"
        refs = {key: {"query": key} for key in left}
        result = aligned([left], [right], "warm", refs)
        self.assertEqual(result["matched_calls"], 2)
        self.assertEqual(result["time_ratio"], .5)
        self.assertEqual(result["control_sum_ms"], 20 / 1e6)
        for field in ("matched", "candidate_only", "control_only", "neither"):
            self.assertEqual(result[field], 1)
        self.assertEqual(aligned([left], [right], "first", refs)["matched"], 4)
        refs["gained"] = refs["lost"]
        first = aligned([left], [right], "first", refs)
        self.assertEqual(first["assigned_texts"], 3)
        self.assertEqual(first["matched_texts"], 3)
        self.assertEqual(first["text_weighted_time_ratio"], 15 / 23)
        refs["q"] = refs["lost"]
        self.assertIsNone(aligned([left], [right], "warm", refs)["text_weighted_time_ratio"])
        right["q"][2]["status"] = "error"
        self.assertIsNone(aligned([left], [right], "warm", refs)["time_ratio"])


def schedule(suite="watdiv", start=0):
    # Tiny mocked records bind the real archived query, graph and answer signatures.
    spec = MANIFEST["fixtures"][suite]
    queries = texts(suite)
    refs = {r["key"]: dict(status="ok", query=r["query_sha256"], wire=r["wire_sha256"],
                           typed=[int(r["rows"]), r["typed_sha256"]], ordered="ORDER BY" in queries[r["key"]].upper())
            for r in expected_answers(suite, queries)}
    arms = ["main", "stratified-source"]
    if suite == "bsbm":
        arms.insert(1, "plain")
    binary = dict(commit="a" * 40, server="b" * 64, embedded="c" * 64)
    plan = dict(version=4, suite=suite, host=dict(boot="f" * 64), main=binary, candidate=binary,
                arms=arms, modes=list(MODES), threads=1, cache_mib=1, build_mib=1, timeout_s=2,
                batch_timeout_s=5, warm=2, trials=2, plan={a: list(ARMS[a]) for a in arms},
                policy={a: None for a in arms}, build_env={a: {} for a in arms},
                order=list(refs), references=refs, **{k: spec[k] for k in ("lines", "distinct", "source_bytes", "source")})
    records = []
    for trial in range(2):
        for slot, arm in enumerate(arms if not trial else reversed(arms)):
            files = dict.fromkeys(("spo", "pso", "pos", "osp", "MANIFEST", "dictionary.unified"), 1)
            if ARMS[arm][0]:
                files["values"] = 1
            build = dict(status="ok", rc=0, ns=50, samples=1, peak_rss=1, scratch_bytes=1, visible_bytes=1,
                         snapshot="RDFSNAP8" if "values" in files else "RDFSNAP6", manifest="1" * 64,
                         files=files, bytes=len(files), index=pos_magic(arm), pos_magic=pos_magic(arm))
            modes = {}
            for mode in MODES:
                calls = {}
                for key, ref in refs.items():
                    answer = dict(status="completed", size=4, ns=10, raw=digest(key.encode()), typed=ref["typed"])
                    if mode != "http":
                        answer["rows"] = ref["typed"][0]
                    calls[key] = [deepcopy(answer) for _ in range(4)]
                modes[mode] = (dict(queries=calls, ready_ns=10) if mode == "http" else
                               dict(queries=calls, status="ok", rc=0, peak_rss=1, side_files=dict(CURRENT=7)))
            records.append(dict(arm=arm, trial=trial, slot=slot, boot=plan["host"]["boot"],
                                start_ns=start, end_ns=start + 4000, build=build,
                                verify=dict(status="ok", rc=0, ns=10), modes=modes))
            start += 4000
    return dict(plan=plan, records=records)


class ReceiptChecks(unittest.TestCase):
    def setUp(self):
        self.data = schedule()
        self.first = self.data["records"][0]
        self.calls = self.first["modes"]["ids"]["queries"]["watdiv_c3_star_center"]

    def reject(self, field, key, value, why):
        old = field.get(key)
        field[key] = value
        with self.assertRaisesRegex(ValueError, why):
            check(self.data)
        if old is None:
            del field[key]
        else:
            field[key] = old

    def test_evidence_and_repetitions(self):
        check(self.data)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            decode('{"status":"wrong","status":"completed"}')
        self.reject(self.calls[2], "status", "wrong", "strict ARQ")
        self.reject(self.calls[2], "repeated", True, "repetition")
        self.reject(self.calls[2], "typed", [0, "0" * 64, 0], "typed answer")
        self.reject(self.calls[2], "size", 7, "response size")
        self.reject(self.calls[2], "ns", 5000, "serial")
        self.calls[2].update(status="wrong", typed=[0, "0" * 64], rows=0)
        with self.assertRaisesRegex(ValueError, "response digest"):
            check(self.data)
        self.calls[2]["raw"] = "4" * 64
        check(self.data)  # A genuine disagreement is kept.
        self.assertEqual(paired([self.calls], [self.calls]), (None, None, None))

    def test_legacy_repeated_exports_are_marked(self):
        self.data["plan"]["version"] = 1
        for start in self.data["records"]:
            for mode in ("owned", "ids"):
                for group in start["modes"][mode]["queries"].values():
                    for sample in group[1:]:
                        sample["repeated"] = True
        check(self.data)
        self.reject(self.calls[1], "repeated", False, "repetition")
        self.reject(self.calls[1], "raw", "0" * 64, "fingerprint")

    def test_side_files_and_source(self):
        self.reject(self.first["modes"]["ids"]["side_files"], "wal.log", -1, "side files")
        self.reject(self.data["plan"]["plan"], "stratified-source", [True, "stratified"], "arms")
        self.reject(self.first["build"], "status", "error", "verification")
        self.reject(self.data["records"][1]["build"], "pos_magic", "RDFIDX05", "POS")

    def test_http_stop_and_completed_rate(self):
        calls = self.first["modes"]["http"]["queries"]["watdiv_c3_star_center"]
        calls[1] = dict(status="timeout", elapsed_ns=20)
        with self.assertRaisesRegex(ValueError, "after stop"):
            check(self.data)
        calls[2:] = [dict(status="blocked"), dict(status="blocked")]
        check(self.data)
        result = latency(calls)
        self.assertEqual(result["outcomes"], dict(completed=1, timeout=1, blocked=2))
        self.assertEqual(result["attempts"], 4)
        self.assertEqual(result["query_qps"], 1e9 / 10)


class Registration(unittest.TestCase):
    def test_family_and_atomic_rejection(self):
        self.enterContext(redirect_stdout(StringIO()))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        panel = root / "panel"
        paths = []
        for i, suite in enumerate(MANIFEST["fixtures"]):
            data = schedule(suite, i * 30000)
            path = root / (suite + ".json.gz")
            path.write_bytes(gzip.compress(json.dumps(data).encode()))
            paths.append(path)
        with self.assertRaisesRegex(ValueError, "eight-suite coverage"):
            add(panel, "sample", "timing", paths[:-1], "main", eight=True)
        original = path.read_bytes()
        data["plan"]["source_bytes"] += 1
        path.write_bytes(gzip.compress(json.dumps(data).encode()))
        with self.assertRaisesRegex(ValueError, "receipt source"):
            add(panel, "sample", "timing", paths, "main", eight=True)
        data["plan"]["source_bytes"] -= 1
        next(iter(data["plan"]["references"].values()))["wire"] = "2" * 64
        path.write_bytes(gzip.compress(json.dumps(data).encode()))
        with self.assertRaisesRegex(ValueError, "ARQ drift"):
            add(panel, "sample", "timing", paths, "main", eight=True)
        self.assertFalse(panel.exists())
        path.write_bytes(original)
        add(panel, "sample", "timing", paths[::-1], "main", eight=True)
        totals, _ = campaign(panel, eight=["sample"])
        self.assertEqual(totals["sample"], {"completed": (84 * 2 + 3) * 2 * 3 * 4})
        with self.assertRaisesRegex(ValueError, "campaign overlap"):
            add(panel, "duplicate", "timing", paths, "main")
        self.assertFalse((panel / "duplicate").exists())
        manifest = panel / "campaign.json"
        obj = json.loads(manifest.read_bytes())
        del obj["panels"]["sample"]["settings"]["warm"]
        manifest.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "panel schedule"):
            campaign(panel)


if __name__ == "__main__":
    unittest.main()
