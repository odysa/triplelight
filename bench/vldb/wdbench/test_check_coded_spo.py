"""Small synthetic receipts for a full-size WD import. No HDT or stores needed."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_coded_spo as check


def trace(role, width=24, reason=None):
    regular = check.ordinary(width)
    stages = {k: regular.copy() for k in ("spo", "pso", "osp")}
    stages["terms"] = dict(read_bytes=100, write_bytes=100, peak_bytes=100, runs=3, peak_runs=3,
                           merges=1, active_runs=0, live_bytes=0)
    merge = dict.fromkeys(("spo", "pso", "osp"), 12)
    plan = {}
    if role == "candidate":
        if reason:
            plan = {reason: 1}
            if reason == "large_bucket":
                plan["plan_ns"] = 1
        else:
            del stages["spo"], merge["spo"]
            meta, buffer = 8192 + (4 << 20), width * 4_000_000
            plan = dict(used=1, spans=3000, buckets=1800, plan_ns=1, gather_ns=3,
                        metadata_bytes=meta, buffer_bytes=buffer, charged_bytes=meta + buffer + width * 4096,
                        budget_bytes=128 << 20, avoided_read_bytes=regular["read_bytes"],
                        avoided_write_bytes=regular["write_bytes"])
    total = {k: (max if k.startswith("peak_") else sum)(r[k] for r in stages.values()) for k in check.COUNTERS}
    return dict(version=1, complete=True, direct_map=True, triples=check.ROWS, quads=0, dictionary_terms=350_000_000,
                phase_ns=dict.fromkeys(check.PHASES, 500), staged_bytes=dict(triples=check.ROWS * width),
                sort_ns=dict(spo=8), merge_write_ns=merge, coded_spo=plan, by_sort=stages, spill=total,
                order_ns=dict.fromkeys(("pso", "spo", "osp", "pos_projection"), 40))


class OfflineEvidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def fixture(self, role, width=24, reason=None):
        folder = self.root / role
        folder.mkdir(exist_ok=True)
        paths = tuple(folder / name for name in ("build.json", "build.log", "store.sha256"))
        old = role == "baseline"
        names = check.PUBLISHED - ({"values"} if old or width == 12 else set())
        paths[2].write_text("".join(f"{i:064x}  {role}/{name}\n" for i, name in enumerate(sorted(names))))
        lines = list(check.IMPORT)
        if not old:
            lines.append(check.TRACE + json.dumps(trace(role, width, reason)))
        paths[1].write_text("\n".join(lines) + "\n")
        sizes = dict.fromkeys(names, 130 if old else 100)
        sample = dict(logical=sum(sizes.values()), allocated=4096 * len(names), temp=0, temp_allocated=0,
                      files=len(names))
        rec = dict(stage="build", status=0, schema=1, wall_ns=10**9, triples_s=check.ROWS,
                   samples=[[0, dict.fromkeys(sample, 0)], [10**9, sample]], peak=sample,
                   revision="a" * 40, sha256="1" * 64,
                   command=["bin/triplelight-import-hdt", "wdbench.hdt", role, "1", str(check.ROWS),
                            "--wdbench-13741626"])
        if not old:
            rec["build_env"] = {"TL_BUILD_TRACE": "stages"}
            if width == 24:
                rec["build_env"]["TL_VALUE_IDS"] = "source"
            if role == "candidate":
                rec["build_env"]["TL_CODED_SPO"] = "segments"
            rec["published_bytes"] = sizes
        paths[0].write_text(json.dumps(rec))
        return paths

    def test_balanced_run_io_and_odd_final_group(self):
        for width, count, merges, written, peak in (
            (12, 117, 4, 30_085_627_152, 19_302_725_640),
            (24, 232, 7, 60_037_543_440, 34_364_472_336),
        ):
            self.assertEqual(check.ordinary(width), dict(runs=count, merges=merges, read_bytes=written,
                             write_bytes=written, peak_bytes=peak, peak_runs=count - merges + 1,
                             active_runs=0, live_bytes=0))

    def test_compare_three_roles_and_verify(self):
        paths = self.fixture("candidate")
        verify = self.root / "verify.json", self.root / "verify.log"
        receipt = json.loads(paths[0].read_text())
        receipt.update(stage="verify", command=["bin/triplelight", "verify", "candidate", "--scratch=x", "--cache-mb=128"])
        verify[0].write_text(json.dumps(receipt))
        verify[1].write_text("snapshot verified\n")
        result = check.compare(paths, control=self.fixture("control"), baseline=self.fixture("baseline"),
                               verification={"candidate": verify})
        self.assertEqual(result["candidate"]["decision"], "used")
        self.assertEqual(result["vs_control"]["avoided_spill"]["read_bytes"], 60_037_543_440)
        self.assertEqual(result["vs_baseline"]["saved_store_bytes"], 80)
        receipt["command"][2] = "control"
        verify[0].write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "verification target"):
            check.compare(paths, verification={"candidate": verify})

    def test_fallback_is_never_reported_as_use(self):
        for reason in ("large_bucket", "span_limit", "metadata_budget"):
            args = ["--candidate", *map(str, self.fixture("candidate", 12, reason)),
                    "--control", *map(str, self.fixture("control", 12))]
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(check.main(args), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["candidate"]["decision"], reason)
            self.assertEqual(result["vs_control"]["avoided_spill"]["runs"], 0)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check.main(args + ["--allow-fallback"]), 0)

    def test_reject_missing_duplicate_and_forged_trace(self):
        paths = self.fixture("candidate")
        header = "\n".join(check.IMPORT) + "\n"
        line = paths[1].read_text().splitlines()[-1] + "\n"
        for invalid in ("", line * 2, line.replace('"used": 1', '"used": 1, "used": 1')):
            paths[1].write_text(header + invalid)
            with self.assertRaises(ValueError):
                check.compare(paths)
        for field, key in (("coded_spo", "avoided_read_bytes"), ("coded_spo", "charged_bytes"),
                           ("coded_spo", "used"), ("spill", "peak_bytes"), ("spill", "active_runs"),
                           ("spill", "merges"), ("staged_bytes", "triples")):
            changed = trace("candidate")
            changed[field][key] += 1
            with self.assertRaises(ValueError, msg=key):
                check.ingest(changed, "candidate", 10**9)
        changed = trace("candidate")
        changed["by_sort"]["spo"] = check.ordinary(24)
        with self.assertRaisesRegex(ValueError, "spill stage"):
            check.ingest(changed, "candidate", 10**9)

    def test_reject_hash_drift_and_storage_increase(self):
        paths = self.fixture("candidate")
        control = self.fixture("control")
        log = paths[2].read_text()
        paths[2].write_text("f" + log[1:])
        with self.assertRaisesRegex(ValueError, "store_hashes"):
            check.compare(paths, control=control)
        paths[2].write_text(log + log.splitlines()[0] + "\n")
        with self.assertRaisesRegex(ValueError, "duplicate store"):
            check.compare(paths)
        paths[2].write_text(log)
        baseline = self.fixture("baseline")
        rec = json.loads(baseline[0].read_text())
        rec["samples"][-1][1]["logical"] = rec["peak"]["logical"] = 699
        baseline[0].write_text(json.dumps(rec))
        with self.assertRaisesRegex(ValueError, "store increased"):
            check.compare(paths, baseline=baseline)

    def test_reject_inconsistent_collector_evidence(self):
        paths = self.fixture("candidate")
        original = paths[0].read_text()
        for key, field, changed in (
            ("build_env", "TL_CODED_SPO", "off"),
            ("published_bytes", "values", 99),
            ("peak", "logical", 888),
        ):
            rec = json.loads(original)
            rec[key][field] = changed
            paths[0].write_text(json.dumps(rec))
            with self.assertRaises(ValueError, msg=key):
                check.compare(paths)
        rec = json.loads(original)
        rec["published_bytes"].update(spo=110, pos=90)
        paths[0].write_text(json.dumps(rec))
        with self.assertRaisesRegex(ValueError, "per-file sizes"):
            check.compare(paths, control=self.fixture("control"))

    def test_verify_inventory_and_optional_unlinked_peaks(self):
        paths = self.fixture("baseline")
        verify = self.root / "verify.json", self.root / "verify.log"
        receipt = json.loads(paths[0].read_text())
        zero = dict.fromkeys(check.DISK, 0)
        receipt.update(stage="verify", command=["bin/triplelight", "verify", "baseline", "--scratch=x", "--cache-mb=128"],
                       samples=[[0, zero], [10**9, zero]], peak=zero, inblock=50, oublock=20)
        verify[0].write_text(json.dumps(receipt))
        inventory = "snapshot verified\n" + "".join(f"{k} 130 bytes\n" for k in sorted(check.PUBLISHED - {"values"}))
        verify[1].write_text(inventory)
        original = check.build(paths, "baseline", verify)[0]["verified"]
        self.assertEqual(sum(original["store_sizes"].values()), 780)
        self.assertIsNone(original["disk"]["unlinked"])
        self.assertEqual(original["disk"]["rusage_blocks"]["oublock"], 20)
        verify[1].write_text(inventory.replace("spo 130", "spo 131"))
        with self.assertRaisesRegex(ValueError, "verified store sizes"):
            check.build(paths, "baseline", verify)
        verify[1].write_text(inventory)
        receipt["unlinked"] = check.unlinked_summary(receipt["samples"], [
            dict(files=1, logical=81, allocated=512), dict(files=0, logical=0, allocated=0)])
        verify[0].write_text(json.dumps(receipt))
        with_fds = check.build(paths, "baseline", verify)[0]["verified"]["disk"]
        self.assertEqual(with_fds["unlinked"]["peak_with_named"]["temp"], 81)
        self.assertEqual(with_fds["named_peak"]["temp"], 0)
        receipt["unlinked"]["peak"]["logical"] += 1
        verify[0].write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "inconsistent unlinked"):
            check.build(paths, "baseline", verify)
