"""Synthetic receipts and frames only. No Linux service, private corpus, binary or store."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import gzip
from io import StringIO
import os
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bench.vldb.wdbench import expanded_pack as pack, expanded_run as runner
from audit_pack import LIMITS, encoded, ordered, parse
from cgroup_v2 import COUNTERS
from owned_audit import lines
from prepare import Case, digest, manifest
from worker import worker_env


def config(mode, suite="gate", **extras):
    policy = {**runner.BASE, **dict.fromkeys(runner.EXTRAS), **extras}
    return dict(runner.registration(mode, suite, policy, runner.collector()),
                timestamp="2026-12-22T00:00:00Z", boot_sha256="a" * 64,
                kernel_sha256="b" * 64, residency_boot_sha256="c" * 64)


def frames(mode):
    key = ordered("gate")[0].key
    gauges = dict(peak_bytes=123, current_bytes=0, anon_bytes=0, file_bytes=0)
    delta = {**gauges, **{k + "_delta": 0 for k in COUNTERS}}
    observation = {**gauges, **dict.fromkeys(COUNTERS, 0)}
    row = dict(mode=mode, case=key, status="ok", start=1, wall_ns=9, bytes=90,
               typed=[1, "d" * 64], reference="match", cgroup=delta)
    row[mode + "_ns"] = 7
    if mode == "ids":
        row["id_rows"] = 1
    cfg = config(mode)
    worker = dict(mode=mode, start=1, worker_exit=0, reason="complete",
                  controls=cfg["cgroup_v2"], ready=observation, final=observation)
    return cfg, [row], [worker], {key: row["typed"]}, {key: 1}, {}


def mock_gate(mode):
    """Exercise authentic import commitments with synthetic attempts and a stub oracle."""
    cfg, rows, workers, *_ = frames(mode)
    source = parse(gzip.decompress(pack.BASELINE.read_bytes()))["arms"]["baseline"]
    binaries = dict(source["binaries"])
    binaries.update({name: runner.BINARIES[mode] for mode, name in pack.gap_provenance.WORKERS.items()})
    proof = dict(
        importer_revision=source["importer_revision"], store=source["store"], manifest_hex=source["manifest_hex"],
        hdt={"wdbench.hdt": cfg["source_hdt_sha256"]}, binaries=binaries,
        build_sha256=source["build"]["log_sha256"], verify_sha256=source["verify"]["log_sha256"],
        build_markers=list(pack.gap_provenance.IMPORT), verify_marker=pack.gap_provenance.VERIFY,
    )
    rows = [dict(rows[0], case=c.key) for c in ordered("gate")]
    reference = ({r["case"]: r["typed"] for r in rows}, {r["case"]: 1 for r in rows}, {})
    _, coverage = pack.review(cfg, rows, workers, *reference)
    files = {k: dict(bytes=n, pages=(n + 4095) // 4096, resident=0) for k, n in source["verified_bytes"].items()}
    before = dict(boot=cfg["residency_boot_sha256"], manifest_sha256=cfg["manifest_sha256"],
                  files=files, start_ns=10, end_ns=20, page_size=4096, advise_requested=True,
                  bytes_after_advice=0, observed_cold=True, observed_resident=False)
    after = dict(before, start_ns=500, end_ns=520, advise_requested=False, bytes_after_advice=None)
    return dict(
        format=pack.FORMAT, config=cfg, receipt_sha256=digest(encoded(cfg)), provenance=proof,
        samples=rows, samples_sha256=digest(lines(rows)), workers=workers, cgroups_sha256=digest(lines(workers)),
        coverage_sha256=coverage, residency=dict(boot_sha256=cfg["boot_sha256"], before=before, after=after, exit_code=0),
    ), reference


class Expanded(unittest.TestCase):
    def test_launcher_to_ledger(self):
        driver = Path(__file__).with_name("expanded_full.sh").read_text().splitlines()
        switches = []
        for name in ("base", "extra"):
            line, = [s for s in driver if s.startswith(name + "=(")]
            switches.extend(shlex.split(line.split("(", 1)[1][:-1].replace("$9", "loop-guards")))
        self.assertEqual([s for s in driver if s.startswith("measure ")],
                         ["measure P ids", 'measure X ids "${extra[@]}"', 'measure X http "${extra[@]}"', "measure P http"])
        selected = [Case("single_bgps", 1, b"SELECT * WHERE { ?x0 <urn:p> <urn:o> }")]
        schedule = manifest(selected, "gate")
        graph = runner.run.graph(False)
        body = b'{"head":{"vars":["x0"]},"results":{"bindings":[{"x0":{"type":"uri","value":"urn:s"}}]}}'
        expected = runner.run.canonical(body, False)
        reference = encoded(dict(schedule, **graph, hdt_sha256=graph["source_hdt_sha256"],
                                 blank_node_check=runner.run.ISOLATED_BNODES, answers={selected[0].key: expected}))
        original = Path.read_bytes

        def read(path):
            if str(path) == "/proc/sys/kernel/random/boot_id":
                return b"5964d812-71ec-4246-b465-74a78547badb\n"
            return original(path)

        for mode in runner.BINARIES:
            with TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "V3").write_bytes(reference)
                (root / "BIN").write_bytes(b"worker")
                base = parse(gzip.decompress(pack.BASELINE.read_bytes()))["arms"]["baseline"]
                (root / "MANIFEST").write_bytes(bytes.fromhex(base["manifest_hex"]))
                args = [folder, folder, str(root / "run"), "--collector-sha256", runner.collector(),
                        "--suite", "gate", "--reference", str(root / "V3"), "--cgroup-parent", folder,
                        "--" + mode, str(root / "BIN"), *switches]
                with (
                    patch.object(Path, "read_bytes", read), patch.object(runner.platform, "system", return_value="Linux"),
                    patch.dict(os.environ, RAYON_NUM_THREADS="4"), patch.object(runner.run, "Budget") as budget,
                    patch.object(runner, "cases", return_value=selected), patch.object(runner, "session") as session,
                    patch.dict(runner.SCHEDULE, gate=digest(encoded(schedule))),
                    patch.dict(runner.BINARIES, {mode: digest(b"worker")}),
                    patch.object(runner, "V3", digest(reference)), redirect_stdout(StringIO()),
                ):
                    budget.return_value.controls = config(mode)["cgroup_v2"]
                    worker = session.return_value.__enter__.return_value
                    worker.mode = mode
                    worker.ask.return_value = ({"id_rows": 1} if mode == "ids" else {}, body)
                    self.assertEqual(runner.main(args), 0)
                    worker.ask.assert_called_once_with(selected[0].query)
                    record = parse((root / "run/samples.jsonl").read_bytes())
                    self.assertEqual((record["mode"], record["reference"], record["typed"]), (mode, "match", expected))
                    receipt = parse((root / "run/receipt.json").read_bytes())
                    # Even a correctly collected synthetic schedule must fail the official gate registration.
                    with self.assertRaisesRegex(ValueError, "schedule registration"):
                        pack.settings(receipt, runner.collector())
                    self.assertTrue(all(receipt["requested"][key] for key in runner.EXTRAS))
                    self.assertEqual(receipt["requested"]["disjoint"], "loop-guards")

    def test_replay_checks_commitments_and_inventory(self):
        for mode in runner.BINARIES:
            report, reference = mock_gate(mode)
            pin = runner.collector()
            self.assertTrue(all(report["config"][k] == value for k, value in LIMITS.items()))
            with patch.object(pack.gap_provenance, "reference_data", return_value=reference):
                summary = pack.replay(report, pin)
                self.assertEqual(summary["issues"], [])
                self.assertEqual(summary["scores"]["typed_match"], 30)
                raw = gzip.compress(encoded(dict(report, summary=summary)), mtime=0)
                self.assertEqual(pack.check(raw, pin, digest(raw)), summary)
                summary["scores"]["typed_match"] = 29
                raw = gzip.compress(encoded(dict(report, summary=summary)), mtime=0)
                with self.assertRaisesRegex(ValueError, "incorrect summary"):
                    pack.check(raw, pin, digest(raw))
                for field in ("receipt_sha256", "samples_sha256", "coverage_sha256", "cgroups_sha256"):
                    with self.assertRaises(ValueError):
                        pack.replay(dict(report, **{field: "1" * 64}), pin)
                for keys in (("build_sha256",), ("store", "pso"), ("binaries", "triplelight-import-hdt"),
                             ("binaries", "wdbench-ids"), ("binaries", "triplelight")):
                    bad = deepcopy(report)
                    target = bad["provenance"]
                    for key in keys[:-1]:
                        target = target[key]
                    target[keys[-1]] = "e" * 64
                    with self.assertRaises(ValueError):
                        pack.replay(bad, pin)
                report["residency"]["before"]["files"]["spo"]["bytes"] -= 1
                with self.assertRaisesRegex(ValueError, "store sizes"):
                    pack.replay(report, pin)

    def test_worker_overrides_are_explicit_and_isolated(self):
        for extras in ({}, {"support": "bits"}, {"closed": "components"}, {"bridge": "bits"},
                       {"crj_select": "bound"}, {"path_factor": "both"}, {"disjoint": "loop-guards"},
                       {k: choices[0] for k, (_, choices) in runner.EXTRAS.items()}):
            cfg = config("ids", **extras)
            args = argparse.Namespace(**cfg["requested"], isolate_policies=True)
            with patch.dict(os.environ, {"TL_CRJ_LOG": "/unused", "TRIPLELIGHT_X": "unexpected"}, clear=True):
                self.assertEqual(worker_env(args), cfg["environment"])
        with self.assertRaisesRegex(ValueError, "unsupported"):
            config("ids", disjoint=1)

    def test_no_hidden_overrides(self):
        args = "SOURCE STORE RUN --suite gate --reference V3 --collector-sha256 PIN --cgroup-parent P --ids BIN".split()
        for key, value in runner.BASE.items():
            args += ["--" + key, value]
        self.assertEqual(runner.options(args + ["--disjoint", "1"]).disjoint, "1")
        for more in (["--disjoint", "1", "--disjoint=loop-guards"], ["--http", "HTTP"],
                     ["--crj-s", "bound"], ["--dispatch-log"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                runner.options(args + more)

    def test_registration_binds_every_control(self):
        for mode in runner.BINARIES:
            original = config(mode, "full", disjoint="1", path_factor="both")
            pin = runner.collector()
            self.assertEqual(pack.settings(original, pin), mode)
            for mutation in (dict(environment={}), dict(binaries={mode: "a" * 64}), dict(phase="diagnostic"),
                             dict(suite="gate"), dict(dispatch_log=0), dict(max_rows=99999), dict(extra=True)):
                with self.assertRaises(ValueError):
                    pack.settings(dict(original, **mutation), pin)
            with self.assertRaises(ValueError):
                pack.settings(original, "0" * 64)

    def test_prefix_coverage_and_reference_labels(self):
        for mode in runner.BINARIES:
            inputs = frames(mode)
            summary, _ = pack.review(*inputs)
            self.assertEqual(summary["issues"], ["missing"])
            self.assertEqual(summary["scores"]["missing"], 29)
            self.assertEqual(summary["scores"]["typed_match"], 1)
            for change in (dict(case=ordered("gate")[1].key), dict(reference="unverified"),
                           dict(wall_ns=1), dict(bytes=0), dict(cross_mode="agree"),
                           dict(id_rows=2), dict(start=True)):
                mutated = deepcopy(inputs)
                mutated[1][0].update(change)
                with self.assertRaises(ValueError):
                    pack.review(*mutated)
            inputs[1][0].update(reference="mismatch", typed=[1, "e" * 64])
            summary, _ = pack.review(*inputs)
            self.assertEqual(summary["issues"], ["missing", "typed_wrong"])


if __name__ == "__main__":
    unittest.main()
