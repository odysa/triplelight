"""Synthetic gate receipts only. Run python3 -B -m unittest memory_ladder_test from this directory."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import memory_ladder as ladder
from audit_pack import encoded, ordered, parse
from prepare import digest
from test_paired_metrics import BOOT, SHA, fixture, write

PAID = digest(b"P worker")
KEYS = [case.key for case in ordered("gate")]
ALL = ["match"] * len(KEYS)


def snapshot(peak, kill=0, request=False):
    gauges = dict(current_bytes=2, peak_bytes=peak, anon_bytes=1, file_bytes=1)
    counters = dict(read_bytes=None, pgmajfault=0, max_events=kill, oom=kill, oom_kill=kill)
    if request:
        counters = {k + "_delta": v for k, v in counters.items()}
    return gauges | counters


class Ladder(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.v3 = self.root / "v3.json"
        self.v3.write_bytes(encoded(dict(answers=dict.fromkeys(KEYS, [2, SHA]))))
        fake = patch.object(ladder, "V3", digest(self.v3.read_bytes()))
        self.addCleanup(fake.stop)
        fake.start()

    def cell(self, cap, arm="A", mode="ids", labels=ALL, *, reprice=None, startup=None, rc=0, **extra):
        name = f"{'repriced' if reprice else 'fixed'}-{cap}-{arm}-{mode}"
        folder = self.root / name
        folder.with_suffix(".exit").write_text(f"{rc}\n")
        controls = {"memory.max": cap << 30, "memory.swap.max": 0, "memory.oom.group": 1}
        policy = dict(ladder.STRATEGY[arm])
        if arm == "P":
            policy.update(dispatch_log=False)
        meta = dict(cgroup_v2=controls, cache_mib=reprice or 6144, memory_mib=1024, timeout_s=60,
                    timestamp="2026-12-25T15:45:00Z",
                    rayon_num_threads="4", blank_node_check=ladder.ISOLATED_BNODES, reference_sha256=ladder.V3,
                    binaries={mode: SHA if arm == "A" else PAID}, **policy)
        fixture(folder, labels, modes=(mode,), **(meta | extra))
        rows = [parse(line) for line in (folder / "samples.jsonl").read_bytes().splitlines()]
        leaves = []
        for i, row in enumerate(rows, 1):
            kill = int(row["status"] == "worker_oom")
            row["cgroup"] = snapshot(45 + i, kill, True)
            if row.get("aborted"):
                row["worker_exit"] = None
            if row.get("aborted") or i == len(rows):
                reason = row["status"] if row.get("aborted") else "complete"
                leaves.append(dict(controls=controls, mode=mode, start=row["start"], ready=snapshot(45),
                                   worker_exit=-9 if kill else -15, final=snapshot(100, kill), reason=reason))
        if startup:
            leaves.append(dict(controls=controls, mode=mode, start=len(leaves) + 1, ready=None,
                               worker_exit=-9, final=snapshot((cap << 30) + 1, int(startup == "startup_oom")),
                               reason=startup))
        write(folder, "samples.jsonl", rows)
        write(folder, "cgroups.jsonl", leaves)
        return folder

    def report(self, *options, mode="ids", code=0):
        out = self.root / "report.json"
        args = [str(self.root), str(out), "--reference", str(self.v3), "--mode", mode,
                "--manifest", SHA, "--stock", SHA, *options]
        self.assertEqual(ladder.main(args), code)
        data = out.read_bytes()
        self.assertNotIn(BOOT.encode(), data)
        self.assertNotIn(str(self.root).encode(), data)
        return parse(data)

    def test_stock_sweep(self):
        for cap in ladder.CAPS:
            self.cell(cap)
        report = self.report()
        self.assertEqual(len(report["fixed_cross_cap"]), 6)
        self.assertEqual(report["fixed_controls"], [])
        self.assertEqual(report["fixed_cross_cap"][0]["right_over_left_verified_rate"], 1)

    def test_pair_and_distinct_secondary(self):
        for arm in ("A", "P"):
            labels = ["memory_limit"] + ALL[1:] if arm == "A" else ALL
            self.cell(4, arm, "http", labels)
            self.cell(4, arm, "http", reprice=2048)
        report = self.report("--paid", PAID, "--caps", "4", "--reprice", "4", "2048", mode="http")
        pair, = report["fixed_controls"]
        self.assertEqual(pair["right_minus_left_outcomes"]["memory_limit"], -1)
        self.assertAlmostEqual(pair["right_over_left_verified_rate"], 30/29)
        self.assertEqual(report["fixed_cross_cap"], [])
        self.assertEqual(len(report["secondary_controls"]), 1)
        self.assertEqual(len(report["secondary_cache"]), 2)

    def test_loss_and_restarts(self):
        self.cell(12)
        prefix = ["match", "memory_limit", "timeout", "oversized_rows", "client_timeout", "worker_oom"]
        self.cell(2, labels=prefix, startup="startup_oom", rc=1)
        report = self.report("--caps", "12", "2", code=1)
        cell = report["cells"]["fixed-2-A-ids"]
        self.assertEqual(cell["summary"]["unattempted"], 24)
        self.assertEqual(cell["summary"]["correct_per_wall_s"], 1e9 / 600)
        self.assertEqual(cell["memory"]["max_worker_peak_bytes"], (2 << 30) + 1)
        self.assertEqual(cell["memory"]["lifetime"]["oom_kill"]["total"], 2)
        self.assertIsNone(cell["summary"]["gate_verified_per_request_s"])
        pair, = report["fixed_cross_cap"]
        self.assertIsNone(pair["right_over_left_verified_rate"])
        self.assertEqual(pair["transitions"]["verified_match"]["worker_oom"], 1)
        self.assertEqual(pair["matches"]["lost"], 29)

    def test_startup_timeout_and_failed_launch(self):
        self.cell(8, labels=[], startup="startup_timeout", rc=1)
        (self.root / "fixed-4-A-ids.exit").write_text("127\n")
        report = self.report("--caps", "8", "4", code=1)
        cell = report["cells"]["fixed-8-A-ids"]
        self.assertEqual(cell["summary"]["outcomes"], {"unattempted": 30})
        self.assertIsNone(cell["summary"]["correct_per_wall_s"])
        self.assertEqual(report["incomplete_receipts"], ["fixed-4-A-ids"])
        self.assertFalse(report["fixed_cross_cap"][0]["available"])

    def test_truncated_receipt_keeps_unscored_failures(self):
        folder = self.cell(2, labels=["memory_limit", "match"], rc=137)
        with (folder / "samples.jsonl").open("ab") as out:
            out.write(b'{"case":')
        cell = self.report("--caps", "2", code=1)["cells"]["fixed-2-A-ids"]
        self.assertEqual(cell["truncated"], ["samples.jsonl"])
        self.assertEqual(cell["unscored_prefix"], {KEYS[0]: "memory_limit", KEYS[1]: "ok"})
        self.assertNotIn("summary", cell)

    def test_deferred_kill_is_preserved_outside_request(self):
        folder = self.cell(4)
        leaf = parse((folder / "cgroups.jsonl").read_bytes())
        leaf.update(reason="worker_oom", worker_exit=-9, final=snapshot(100, 1))
        write(folder, "cgroups.jsonl", [leaf])
        cell = self.report("--caps", "4")["cells"]["fixed-4-A-ids"]
        self.assertEqual(cell["memory"]["stops"], {"worker_oom": 1})
        self.assertEqual(cell["summary"]["outcomes"], {"verified_match": 30})

    def test_mismatch_preserved(self):
        self.cell(2, labels=["mismatch"] + ALL[1:], rc=1)
        cell = self.report("--caps", "2", code=1)["cells"]["fixed-2-A-ids"]
        self.assertEqual(cell["cases"][KEYS[0]]["outcome"], "mismatch")

    def test_changed_controls(self):
        self.cell(12)
        folder = self.cell(2)
        meta = parse((folder / "receipt.json").read_bytes())
        for key, value in dict(cache_mib=1024, memory_mib=256, timeout_s=1, boot="2" + BOOT[1:],
                               binaries={"ids": PAID}, crj_anchor="frontier", reference_sha256=SHA).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                write(folder, "receipt.json", meta | {key: value})
                self.report("--caps", "12", "2")

    def test_forged_match_or_worker_kill(self):
        folder = self.cell(2)
        rows = [parse(line) for line in (folder / "samples.jsonl").read_bytes().splitlines()]
        rows[0]["typed"][1] = PAID
        write(folder, "samples.jsonl", rows)
        with self.assertRaisesRegex(ValueError, "V3 verdict"):
            self.report("--caps", "2")
        rows[0]["typed"][1] = SHA
        rows[0]["cgroup"]["oom_kill_delta"] = 1
        write(folder, "samples.jsonl", rows)
        with self.assertRaisesRegex(ValueError, "unattributed"):
            self.report("--caps", "2")

    def test_scope_must_be_predeclared(self):
        for flags in (["16"], ["2", "2"], ["4", "--reprice", "2", "1024"], ["4", "--reprice", "4", "6144"]):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                self.report("--caps", *flags)

    def test_missing_exit_and_unpinned_reference(self):
        with self.assertRaises(FileNotFoundError):
            self.report("--caps", "12")
        self.v3.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "isolated V3"):
            self.report("--caps", "12")


if __name__ == "__main__":
    unittest.main()
