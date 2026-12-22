import gzip
import json
import os
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import hdt_layout as h
import hdt_layout_check as c

MAIN = "1"*40
TEST_MANIFEST = h.digest_bytes(b"RDFSNAP6\x1d\x00" + b"\x77" * 160).hexdigest()


def sample_trace():
    # Independent mock receipt from the WDBench input dimensions.
    orders = [f"[build runs] perm={p} rows=1253567798 bytes=9000000000 runs=113 "
              "chains=113 capacity=512 packed=true fallback=false" for p in ("Spo", "Pso", "Osp")]
    return [
        "derived WDBench 13741626: 1 language tag and 54 IRI substitutions",
        "Domains { shared: 33580954, subjects: 92498623, predicates: 8604, objects: 305877616 }",
        "825288511 predicate groups, 1253567798 triples",
        "[build codes] count=364803889 width=4 bitmap=45600488 budget=10000000000",
        "[build terms] bytes=5000000000 runs=171 max_chains=33 merge_bytes=5000000 fallback=false",
        *orders,
    ]


def mock_import(root, arm, serial):
    """A receipt fixture with modelled sizes and clocks, never a measurement."""
    root.mkdir()
    phase = sample_trace()[:3]
    if arm != "main":
        phase += sample_trace()[3:] + [sample_trace()[-1].replace("Osp", "Pos")]
    variant = h.HERE / "wdbench/variant.json"
    files = {name: dict(sha256=digest, bytes=n) for (name, digest), n in zip(
        h.SOURCE.items(), (3086177252, 170, 7716328826, 4723253938, 5695211725, 5230626183), strict=True)}
    orders = []
    for name, magic in h.formats(arm).items():
        files[name]["magic"] = magic
        orders.append(dict(order=name, rows=h.TRIPLES, full=False, checked_blocks=1024, checked_rows=262144,
                           checked_sha256="a"*64, formats=[magic, magic], identities=["7"*64]*2))
    data = dict(format="wdbench-hdt-layout-v2", complete=True, arm=arm, workers=1, verify_cache_mib=128,
                boot="test", kernel="test", architecture="test", revision=MAIN if arm == "main" else "b"*40,
                build_env=h.env_for(arm), sampling_columns=list(h.COLUMNS), soft_cap=h.SOFT_CAP, low_space=h.LOW_SPACE,
                free_before=69_000_000_000, variant_sha256=h.sha256(variant), variant="derived-55-v1",
                source_sha256=json.loads(variant.read_text())["hdt_sha256"], original=h.REFERENCE, triples=h.TRIPLES,
                binaries={"triplelight": "d"*64, "triplelight-import-hdt": ("c" if arm == "main" else "b")*64},
                scripts={n: "9"*64 for n in ("hdt_layout.py", "storage.py", "check_packed.py",
                                              "layout_trials.py", "verify_frames.py")},
                pos_fallback=False, files=files, bytes=sum(v["bytes"] for v in files.values()),
                dictionary_ids=["7"*64]*2,
                orders=orders, ordinal_selection=c.PICKS, source_resident=[0], verify_resident=[12, 0],
                pos_traffic=dict(frames=4896750, pos_bytes=4723253938 - 56 - 36*4896750, osp_calls=0,
                                 osp_bytes=0, osp_frame_decodes=0, borrowed_rows=0, v5_bytes=4546970882,
                                 debit_per_read=64, over_budget=0, total_excess=0, largest_excess=0))
    for i, (name, lines) in enumerate([("build", phase), ("verify", ["snapshot verified"])]):
        log = root / f"{name}.log"
        log.write_text("\n".join(lines) + "\n")
        samples = root / f"{name}.jsonl.gz"
        peaks = h.Peaks()
        with gzip.open(samples, "wt") as out:
            for row in [[1, 0, 1, 0, 1, 69_000_000_000, 10, 0, 0],
                        [100_000_000, data["bytes"], 0, 0, data["bytes"], 42_000_000_000, 0, 0, 0]]:
                peaks.observe(row)
                out.write(json.dumps(row) + "\n")
        data[name] = dict(status=0, wall_ns=99_000_000, user_s=0.01, sys_s=0.01, peak_rss=100,
                          pid=100 + serial, start_ns=serial * 1_000_000_000 + i * 200_000_000,
                          low_space=False, timed_out=False, timeout_s=h.TIMEOUT[name], sample_interval_ms=100,
                          input_blocks=0, output_blocks=0, over_soft_cap=False,
                          process_io=dict(read_bytes=0, write_bytes=0, rchar=0, wchar=0, syscr=0, syscw=0),
                          samples_sha256=h.sha256(samples), log_sha256=h.sha256(log), **peaks.report())
    data["trace"] = h.build_trace(root / "build.log")
    h.save(root / "receipt.json", data)
    return root


class Layout(unittest.TestCase):
    def test_independent_settings(self):
        expected = dict.fromkeys(("main", "control", "codes", "terms", "plain", "packed", "build"), "RDFIDX05")
        expected.update(dict.fromkeys(("combined", "iri", "priced", "layout", "integrated"), "RDFPOS02"))
        expected.update(adaptive="RDFIDX06", shared="RDFPOS01")
        self.assertEqual(set(h.ARMS), set(expected))
        for name, magic in expected.items():
            flags = h.env_for(name)
            self.assertEqual(h.formats(name)["pos"], magic)
            self.assertEqual("TL_ADAPTIVE" in flags, magic in ("RDFIDX06", "RDFPOS02"))
            self.assertEqual("TL_SHARED_POS" in flags, magic.startswith("RDFPOS"))
            self.assertEqual("TL_TERM_PACK" in flags, name in ("iri", "layout", "integrated"))
            self.assertEqual("TL_POS_CALL_BYTES" in flags, name in ("priced", "layout", "integrated"))
            self.assertEqual(flags["TL_FAST_V5"], "0")
        self.assertEqual(h.env_for("integrated"), h.env_for("layout") | h.env_for("build"))
        self.assertEqual(h.env_for("build"), h.env_for("codes") | h.env_for("terms") | h.env_for("packed"))
        self.assertEqual(h.env_for("main"), h.env_for("control"))
        self.assertEqual(h.env_for("plain") | dict(TL_BUILD_RUNS="packed"), h.env_for("packed"))
        self.assertEqual(h.expected_formats("combined", "RDFIDX06"), h.formats("adaptive"))

    def test_trace_coverage_and_fallbacks(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "build.log"
            lines = sample_trace()
            path.write_text("\n".join(lines))
            report = dict(arm="integrated", build_env=h.env_for("integrated"), trace=h.build_trace(path),
                          files={name: dict(magic=magic) for name, magic in h.formats("integrated").items()})
            self.assertEqual(c.construction(report), [])
            for field in ["width", "count", "bitmap", "budget"]:
                bad = deepcopy(report)
                bad["trace"]["codes"][field] = 0
                with self.assertRaises(ValueError):
                    c.construction(bad)
            bad = deepcopy(report)
            bad["trace"]["terms"]["merge_bytes"] = 129 << 20
            bad["trace"]["spo"]["capacity"] = 100
            with self.assertRaises(ValueError):
                c.construction(bad)
            for stage in ("terms", "spo"):
                bad["trace"][stage]["fallback"] = True
            self.assertEqual(c.construction(bad), ["spo", "terms"])
            bad["trace"]["spo"]["bytes"] = 13 * h.TRIPLES
            with self.assertRaises(ValueError):
                c.construction(bad)
            path.write_text("\n".join(lines + lines[-1:]))
            with self.assertRaisesRegex(ValueError, "duplicate build stage"):
                h.build_trace(path)
            path.write_text("\n".join(lines[1:]))
            with self.assertRaisesRegex(ValueError, "HDT input mismatch"):
                h.build_trace(path)

    def test_physical_identity_and_iri_coverage(self):
        files = {name: dict(sha256=digest) for name, digest in h.SOURCE.items()}
        for name, magic in h.formats("build").items():
            files[name]["magic"] = magic
        h.check_files("build", files)
        for name in h.FILES:
            bad = deepcopy(files)
            bad[name]["sha256"] = "a" * 64
            with self.assertRaisesRegex(ValueError, "source mismatch"):
                h.check_files("build", bad)
        for name, magic in h.formats("integrated").items():
            files[name]["magic"] = magic
        files["dictionary.unified"] = dict(sha256="b" * 64, bytes=3_000_000_000)
        h.check_files("integrated", files)
        with self.assertRaisesRegex(ValueError, "source mismatch"):
            h.check_files("priced", files)
        audit = dict(lean_sha256="a"*64, before=3_086_177_252, after=3_000_000_000, saved_bytes=86_177_252,
                     blocks=2_000_005, terms=364_800_000, iri_changes=55, iri_blocks=300_000, iri_terms=42_000_000)
        report = dict(build_env=h.env_for("integrated"), files=files, term_audit=audit)
        c.dictionary(report)
        for field in ("before", "after", "saved_bytes", "iri_blocks", "terms", "blocks"):
            with self.assertRaises(ValueError):
                c.dictionary(report | {"term_audit": audit | {field: 0}})

    def test_mirrored_panel(self):
        self.assertTrue(c.mirrored(["main", "build", "integrated", "integrated", "build", "main"]))
        for names in (["build", "main"], ["main", "main"], ["main", "build", "main"],
                      ["build", "control", "control", "build"], ["main", "build", "main", "build"]):
            self.assertFalse(c.mirrored(names))

    @patch.object(h, "REFERENCE", TEST_MANIFEST)
    @patch.dict(h.SOURCE, {"MANIFEST": TEST_MANIFEST})
    def test_full_panel_rejects_replays_and_modified_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots = [mock_import(Path(tmp) / str(i), arm, i)
                     for i, arm in enumerate(("main", "build", "build", "main"), 1)]
            self.assertEqual(len(c.compare(roots, panel=True, main_revision=MAIN)), 4)
            with self.assertRaisesRegex(ValueError, "main-revision"):
                c.compare(roots, panel=True)
            with self.assertRaisesRegex(ValueError, "wrong baseline"):
                c.compare(roots, panel=True, main_revision="f"*40)
            with self.assertRaisesRegex(ValueError, "reused"):
                c.compare(roots[:2] * 2)
            path = roots[1] / "receipt.json"
            original = json.loads(path.read_bytes())
            for field, value, error in [
                ("boot", "other", "boot changed"),
                ("source_resident", [4, 4, 4], "cold starts"),
                ("binaries", original["binaries"] | {"triplelight": "9"*64}, "binaries changed"),
                ("build", original["build"] | {"max_temporary": 99}, "sample summary changed"),
                ("trace", {}, "trace changed"),
                ("dictionary_ids", ["2"*64, "7"*64], "manifest identity drift"),
            ]:
                h.save(path, original | {field: value})
                with self.assertRaisesRegex(ValueError, error):
                    c.compare(roots, panel=True, main_revision=MAIN)
            h.save(path, original | {"complete": False, "error": "interrupted"})
            self.assertEqual(c.failure(roots[1])["error"], "interrupted")
            with self.assertRaisesRegex(ValueError, "unfinished import"):
                c.compare(roots)
            h.save(path, original)
            (roots[1] / "build.log").write_text("changed")
            with self.assertRaisesRegex(ValueError, "log changed"):
                c.compare(roots)

    def test_donor_traffic_counts_one_call_for_a_pair_and_clips_the_tail(self):
        from struct import pack
        from test_verify_frames import write_index
        with tempfile.TemporaryDirectory() as work:
            pos = Path(work) / "pos"
            pair = pack("<QBBHIHI", 24, 1, 0, 111, 0, 42, 99)
            tail = pack("<QBBHIHI", 135, 0, 0, 42, 99, 0, 0)
            write_index(pos, b"RDFPOS02", 257, [(1, (2, 1, 1), tail), (0, (1, 1, 256), pair)])
            self.assertEqual(h.pos_traffic(pos), dict(frames=2, pos_bytes=44, osp_calls=2,
                                                     osp_bytes=195, osp_frame_decodes=3, borrowed_rows=257))
            # The physical entries are reversed. Correct logical prices are
            # 239 and 128, despite the reverse order of descriptors.
            base = Path(work) / "before"
            write_index(base, b"RDFIDX05", 257, [(0, (1, 1, 256), bytes(239)), (1, (2, 1, 1), bytes(128))])
            self.assertEqual(h.pos_traffic(pos, base)["over_budget"], 0)
            write_index(base, b"RDFIDX05", 257, [(0, (1, 1, 256), bytes(235)), (1, (2, 1, 1), bytes(133))])
            actual = h.pos_traffic(pos, base)
            self.assertEqual((actual["over_budget"], actual["total_excess"], actual["largest_excess"]), (1, 4, 4))
            write_index(pos, b"RDFIDX05", 1, [(0, (1, 1, 1), pack("<QQQBBB", 1, 1, 1, 0, 0, 0))])
            self.assertEqual(h.pos_traffic(pos), dict(frames=1, pos_bytes=27, osp_calls=0,
                                                     osp_bytes=0, osp_frame_decodes=0, borrowed_rows=0))

            broken = pack("<QBBHIHI", 24, 1, 0, 111, 0, 0, 0)
            write_index(pos, b"RDFPOS01", 257, [(1, (2, 1, 1), tail), (0, (1, 1, 256), broken)])
            with self.assertRaisesRegex(ValueError, "invalid OSP"):
                h.pos_traffic(pos)

    def test_residency_history(self):
        mixed = iter([17, 12, 11, 2])
        success = iter([8, 0])
        self.assertEqual(h.cool(lambda: next(mixed)), [17, 12, 11])
        self.assertEqual(h.cool(lambda: next(success)), [8, 0])

    def test_descriptor_denial_requires_confirmed_exit_and_fresh_final_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            finished = threading.Event()
            with patch.object(Path, "iterdir", side_effect=PermissionError("fd denied")):
                with self.assertRaises(h.DescriptorAccessError):
                    h.sample_disk(root, root / "store", 123, finished)
                finished.set()
                self.assertIsNone(h.sample_disk(root, root / "store", 123, finished))
                f = root / "scratch"
                f.write_bytes(b"x" * 8192)
                self.assertEqual(h.sample_disk(root, root / "store", None, finished),
                                 [0, f.stat().st_blocks * 512, 0])
            with patch.object(os, "scandir", side_effect=PermissionError("tree denied")):
                for pid in (123, None):
                    with self.assertRaisesRegex(PermissionError, "tree denied"):
                        h.sample_disk(root, root / "store", pid, finished)

    def test_absent_io_is_neither_zero_nor_a_successful_build(self):
        with patch.object(Path, "read_text", side_effect=PermissionError):
            self.assertIsNone(h.io_counters(123))
        p = h.Peaks()
        sample = [3, 15, 11, 0, 26, 80, 4]
        p.observe([*sample, None, None])
        self.assertIsNone(p.report()["observed_read"])
        self.assertIsNone(p.report()["observed_write"])
        with self.assertRaisesRegex(ValueError, "sample"):
            p.observe([*sample, 0, None])
        p.observe([*sample, 0, 7])
        p.observe([*sample, None, None])
        self.assertEqual(p.report()["observed_read"], 0)
        self.assertEqual(p.report()["observed_write"], 7)
        with tempfile.TemporaryDirectory() as work:
            root = mock_import(Path(work) / "trial", "main", 1)
            receipt = json.loads((root / "receipt.json").read_bytes())
            c.phase(root, receipt, "build")
            receipt["build"]["process_io"] = None
            with self.assertRaisesRegex(ValueError, "process IO"):
                c.phase(root, receipt, "build")
            failed = c.phase(root, receipt, "build", require_success=False)
            self.assertIsNone(failed["read_bytes"])
            self.assertIsNone(failed["write_bytes"])

    def test_peaks_are_pointwise(self):
        p = h.Peaks()
        p.observe([0, 5, 2, 10, 17, 98, 5, 2, 4])
        p.observe([3, 15, 11, 0, 26, 80, 4, 4, 6])
        p.observe([7, 20, 0, 0, 20, 90, 0, 0, 0])
        r = p.report()
        self.assertEqual((r["max_allocated"], r["max_temporary"], r["max_unlinked"]), (26, 12, 10))
        self.assertEqual((r["min_free"], r["max_gap_ns"]), (80, 4))
        with self.assertRaises(ValueError):
            p.observe([4, 0, 0, 0, 0, 0, 0, 0, 0])
        with self.assertRaises(ValueError):
            p.observe([8, 0, 5, 0, 0, 10, 5, 2, 1])

    def test_store_boundary_and_shared_inodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            store = path / "store"
            store.mkdir()
            runs = store / "sorting"
            runs.mkdir()
            for p in [store, runs]:
                (p / "spo").write_bytes(b"x" * 4100)
            os.link(runs / "spo", runs / "third")
            self.assertEqual(h.disk_usage(path, store, None),
                             [(store / "spo").stat().st_blocks * 512, (runs / "spo").stat().st_blocks * 512, 0])
            (runs / "fourth").symlink_to("spo")
            with self.assertRaises(ValueError):
                h.disk_usage(path, store, None)

    @unittest.skipUnless(sys.platform == "linux", "Linux procfs")
    def test_held_unlinked_and_foreign_inode(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "new"
            d.mkdir()
            with (d / "tmp").open("wb") as first, (d.parent / "outside").open("wb") as other:
                for f in first, other:
                    f.write(b"x" * 8192)
                    f.flush()
                    os.unlink(f.name)
                wanted = os.fstat(first.fileno()).st_blocks * 512
                self.assertGreater(wanted, 0)
                self.assertEqual(h.disk_usage(d, d / "store", os.getpid()), [0, 0, wanted])

    @patch.object(h, "REFERENCE", TEST_MANIFEST)
    @patch.dict(h.SOURCE, {"MANIFEST": TEST_MANIFEST})
    def test_block_contract_on_full_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = mock_import(Path(temp) / "main", "main", 12)
            p = root / "receipt.json"
            report = json.loads(p.read_bytes())
            report.update(format=h.BLOCKS, io_meter=h.METER)
            for key in ("build", "verify"):
                report[key].update(input_blocks=16, output_blocks=8, process_io=None)
            p.write_text(json.dumps(report))
            _, summary = c.inspect(root)
            self.assertEqual(summary["io_meter"], h.METER)
            for key in ("build", "verify"):
                self.assertEqual(summary[key]["read_bytes"], 8192)
                self.assertEqual(summary[key]["write_bytes"], 4096)
            old = mock_import(Path(temp) / "other", "main", 13)
            with self.assertRaisesRegex(ValueError, "format changed"):
                c.compare([old, root])
            for key in ("build", "verify"):
                report[key]["input_blocks"] = 0
                p.write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "missing wait4 traffic"):
                    c.inspect(root)
                report[key]["input_blocks"] = 16

    @unittest.skipUnless(sys.platform == "linux", "Linux waitid and procfs")
    def test_measure_and_replay_success_failure_and_space_interruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            for name, code, low in [("ok", 0, 0), ("err", 2, 0), ("space", 0, 1 << 62)]:
                script = f"import time,sys;time.sleep({1 if low else 0.03});sys.exit({code})"
                item = h.measure([sys.executable, "-c", script], os.environ.copy(), data, data / "store",
                                 root, name, interval=0.003, low=low)
                self.assertEqual(item["status"], -15 if low else code)
                self.assertEqual(item["low_space"], bool(low))
                self.assertFalse(item["timed_out"])
                if item["process_io"] is not None:
                    self.assertTrue(h.measured_io(item["process_io"]))
                self.assertGreater(item["wall_ns"], 0)
                ledger = h.Peaks()
                with gzip.open(root / f"{name}.jsonl.gz", "rt") as stream:
                    for line in stream:
                        ledger.observe(json.loads(line))
                for key, expected in ledger.report().items():
                    self.assertEqual(item[key], expected)
            args = [sys.executable, "-c", "import time;time.sleep(1)"]
            item = h.measure(args, os.environ.copy(), data, data / "store", root, "slow",
                             interval=0.003, low=0, timeout=0.05)
            self.assertEqual(item["status"], -15)
            self.assertTrue(item["timed_out"])
            self.assertFalse(item["low_space"])


if __name__ == "__main__":
    unittest.main()
