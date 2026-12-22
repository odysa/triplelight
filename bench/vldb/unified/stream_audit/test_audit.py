"""Adversarial checks exercise semantic validation behind the independent byte pins."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from . import archive, audit, reference, relation, run


def changed(value, **fields):
    row = json.loads(value)
    row.update(fields)
    return json.dumps(row)


class Supplement(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files, cls.index = archive.read_packet(archive.RELEASE / "receipts.json.gz")
        cls.primary = archive.primary()
        cls.journal = run.replay(cls.files, cls.index, cls.primary)
        cls.full, cls.gold, _ = reference.read(cls.files, cls.primary)

    def reject(self, name, value, reason):
        files = {**self.files, name: value}
        with self.assertRaisesRegex(ValueError, reason):
            audit.replay(files, self.index, self.primary)

    def alter(self, name, reason, **fields):
        self.reject(name, changed(self.files[name], **fields), reason)

    def test_report(self):
        expected = (archive.RELEASE / "report.json").read_bytes()
        bill = audit.replay(self.files, self.index, self.primary)
        self.assertEqual(
            (json.dumps(bill, sort_keys=True, indent=2) + "\n").encode(), expected
        )
        self.assertEqual(
            bill["summary"],
            dict(
                child_processes=36,
                cold_files=35,
                failed=["pages/smaller"],
                equal_complete_scans=24,
                equal_samples=480,
                sample_rows=23_874_104,
                scan_rows=2_400_000_000,
            ),
        )
        self.assertEqual(bill["sort"]["directly_recomputed"], 108)
        self.assertEqual(bill["grammar"]["all_wall_ns"], 2_176_067_393_875)
        self.assertEqual(bill["run"]["child_wall_ns"], 3_962_161_018_415)

    def test_pins(self):
        with TemporaryDirectory() as directory:
            candidate = Path(directory) / "changed.gz"
            data = gzip.decompress((archive.RELEASE / "receipts.json.gz").read_bytes())
            candidate.write_bytes(gzip.compress(data + b"\n"))
            with self.assertRaisesRegex(ValueError, "publication"):
                archive.read_packet(candidate)
            with self.assertRaisesRegex(ValueError, "private capture"):
                archive.publish(candidate, candidate)
        with self.assertRaisesRegex(ValueError, "inventory"):
            archive.inventory(b"{}")
        with self.assertRaisesRegex(ValueError, "identity"):
            archive.verify_member(b"changed", "kernel", self.index["kernel"])

    def test_starts_and_design(self):
        self.reject("extra.status", "1\n", "phase order")
        self.reject(
            "extra.log",
            self.files["extra.log"].replace("online", "rolling"),
            "phase order",
        )
        self.alter("extra/status.json", "outcomes", pages="ok")
        self.alter("extra/pages.json", "arm result", status="ok-smaller")
        for key, value in dict(
            rows=1, source={}, tools={}, boot="boot", timeout=3600, arms=[]
        ).items():
            with self.subTest(field=key):
                self.alter("extra/design.json", "design", **{key: value})
        self.reject("protocol.json", "{}", "primary host")
        self.reject("extra.end", self.files["extra.start"], "overlapping")

    def test_provenance(self):
        trace = self.files["extra/trace"]
        for offset, reason in ((0, "positive"), (120, "negative object")):
            sample = bytearray(trace)
            sample[offset] ^= 1
            self.reject("extra/trace", bytes(sample), reason)
        pri = {**self.primary, "result/scans/ranks.json": "[0, 1, 2, 3]"}
        with self.assertRaisesRegex(ValueError, "primary draws"):
            reference.read(self.files, pri)
        expected = json.loads(pri["result/packet/expected.json"])
        expected[0]["scalar"] = "2"
        with self.assertRaisesRegex(ValueError, "probe length"):
            reference.read(
                self.files,
                {**self.primary, "result/packet/expected.json": json.dumps(expected)},
            )

    def test_images_and_spills(self):
        self.alter("extra/auto/image.json", "drift", sha256="0" * 64)
        self.alter("extra/online/build/stdout", "accounting", framing=0)
        self.alter("extra/rolling/build/stdout", "source or spill", checked=run.N - 1)
        self.alter("extra/auto/build/stdout", "phase clocks", verify_ns=10**15)
        self.alter("extra/monge/build/stdout", "parameters", mode="online")
        for path, reason in (
            ("extra/pages/build/scratch/runs", "grammar build"),
            ("extra/online/build/scratch/spill", "strip spill"),
        ):
            ledger = deepcopy(self.index)
            ledger[path]["bytes"] += 1
            with self.assertRaisesRegex(ValueError, reason):
                audit.replay(self.files, ledger, self.primary)
        ledger = deepcopy(self.index)
        ledger["extra/rolling/image"]["included"] = True
        with self.assertRaisesRegex(ValueError, "image drift"):
            run.inventory(ledger, self.files)

    def test_process_boundaries(self):
        self.alter("extra/truth/cache.json", "truth page scope", state="cold")
        for key in (
            "auto/build",
            "monge/peek",
            "pages/point",
            "rolling/disk-5",
            "pages/smaller",
        ):
            path = f"extra/{key}/cache.json"
            record = json.loads(self.files[path])
            record["pages"][0]["resident"] = 1
            self.reject(path, json.dumps(record), "page residency")
            self.alter(path, "page residency", verified=1)
        target = "extra/online/disk-0/resources.json"
        for field, value, reason in (
            ("max_rss_bytes", run.LIMIT + 1, "ceiling"),
            ("exit_code", False, "unsigned"),
            ("in_blocks", 0, "missing file reads"),
            ("wall_ns", 10**13, "ceiling"),
            ("user_s", float("nan"), "CPU"),
            ("temporary_samples", 0, "resource evidence"),
            ("temporary_peak_sampled_bytes", 1, "temporary bytes"),
        ):
            self.alter(target, reason, **{field: value})
        self.alter(
            "extra/pages/build/resources.json",
            "runs allocation",
            temporary_peak_sampled_bytes=0,
        )

    def test_refusal_only(self):
        path = "extra/pages/smaller/"
        self.reject(path + "stderr", run.REFUSAL + "wrong SPO\n", "child diagnostic")
        self.reject(path + "stderr", "", "child diagnostic")
        self.alter(path + "resources.json", "child status", status="timeout")
        self.alter(path + "resources.json", "child status", status="ok", exit_code=0)
        self.reject(
            path + "stdout",
            self.files[path + "stdout"] + " verified=1",
            "refusal footprint",
        )
        self.reject(
            "extra/pages/point/stdout",
            "verified=0 distinct=100000000 read_bytes=1",
            "point answers",
        )
        self.reject(
            "extra/pages/point/stdout", "verified=1 verified=0", "grammar counter"
        )

    def test_all_ordered_outputs(self):
        for arm in run.GRIDS:
            for j in range(6):
                phase = f"{arm}/disk-{j}"
                r = json.loads(self.files[f"extra/{phase}/stdout"])
                s = json.loads(self.files[f"extra/{arm}/build/stdout"])
                clock = self.journal["processes"][phase]
                for key in (
                    "hash",
                    "rows",
                    "order",
                    "file_read_bytes",
                    "window_reads",
                    "repeat_bytes",
                    "reopened",
                    "storage_bytes",
                    "file_reads",
                ):
                    with (
                        self.subTest(phase=phase, field=key),
                        self.assertRaises(ValueError),
                    ):
                        relation.full_scan(
                            {**r, key: r[key] ^ 1}, clock, s, self.full, j
                        )
        self.alter("extra/auto/disk-3/stdout", "unsigned", hash=True)
        self.alter("extra/monge/disk-0/stdout", "unsigned", hash=1 << 64)

    def test_all_selective_outputs(self):
        bad = 0
        for arm in run.GRIDS:
            phase = f"{arm}/peek"
            raw = self.files[f"extra/{phase}/stdout"]
            rows = raw.splitlines()
            clock = self.journal["processes"][phase]
            size = self.journal["images"][arm]["image"]["bytes"]
            for i, row in enumerate(rows):
                answer = json.loads(row)
                key = "rows" if answer["kind"] == "miss" else "hash"
                rows[i] = changed(row, **{key: answer[key] ^ 1})
                with (
                    self.subTest(arm=arm, slot=i),
                    self.assertRaisesRegex(ValueError, "selective answer"),
                ):
                    relation.samples("\n".join(rows), clock, size, self.gold)
                rows[i] = row
                bad += 1
            self.reject(
                f"extra/{phase}/stdout", "\n".join(rows[:-1]), "selective coverage"
            )
            rows[1] = rows[0]
            self.reject(f"extra/{phase}/stdout", "\n".join(rows), "probe identity")
        self.assertEqual(bad, 480)

    def test_incomplete_or_shared_wrong_reference(self):
        path = "extra/truth/stdout"
        rows = self.files[path].splitlines()
        self.reject(path, "\n".join(rows[1:]), "sort coverage")
        for slot, reason in (
            (1, "direct probe fold"),
            (21 * 3 + 3, "reversed prefix mismatch"),
        ):
            replacement = rows.copy()
            replacement[slot] = changed(replacement[slot], hash=0)
            self.reject(path, "\n".join(replacement), reason)
        # A changed full-sort fold still has to agree with four separately measured scans.
        rows[0] = changed(rows[0], hash=0)
        self.reject(path, "\n".join(rows), "complete sorted answer")

    def test_double_header(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            run.text('{"rows":0,"rows":100000000}')
