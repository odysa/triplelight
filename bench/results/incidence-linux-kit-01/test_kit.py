"""Offline tests. No compiler, large input, real cache manipulation or engine required."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compile as builder
import fixture
import kit
import report
import run


def synthetic(root, mode):
    """Shrink only test copies of the drivers. Production has no size override."""
    kit.restore(root)
    shutil.copyfile(kit.HERE / "fixture.py", root / "packet/mock_trial.py")
    with (root / kit.RESOURCE).open("a") as f:
        f.write("\nfrom mock_trial import cache, run\n")
    for name in (*kit.PHASES.values(), "steps.py"):
        target = root / name
        text = target.read_text().replace("os.sched_getaffinity(0)", "[0]")
        if "def health():" in text:
            text = (
                text[: text.index("def health():")]
                + "from mock_trial import health\n\n"
                + text[text.index("def start(") :]
            )
        text = (
            text.replace("100_000_000", "4")
            .replace("100000000", "4")
            .replace("2_400_000_000", "96")
            .replace("2400000000", "96")
        )
        text = text.replace("resource.setrlimit(resource.RLIMIT_AS,(cap,cap))", "pass")
        target.write_text(text.replace("time.sleep(.25)", "pass"))
    for binary in kit.BINARIES.values():
        target = root / binary
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"unexecutable synthetic input")
    (root / "mode").write_text(mode)
    src = root / "test.spo"
    src.write_bytes(fixture.stream("SPO"))
    expected = dict(
        source=kit.identity(src),
        images={a: dict(bytes=len(a), sha256=sha256(a.encode()).hexdigest()) for a in kit.ARMS},
        orders={o: sha256(fixture.stream(o)).hexdigest() for o in kit.ORDERS},
    )
    if mode == "drift":
        expected["orders"]["PSO"] = "1" * 64
    env = dict(
        PATH=os.environ["PATH"],
        I=str(src),
        Z=str(root),
        S=str(root / "native/src"),
        SOURCE_HASH=kit.sha(src),
        boot="synthetic",
    )
    with redirect_stdout(io.StringIO()):
        run.experiment(root, env)
        code = run.finish(root, expected)
    summary, producers, children = report.collect(root, expected)
    if summary != kit.read(root / "summary.json"):
        raise ValueError("replay drift")
    return code, summary, producers, children


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="fixture with spaces ")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve()

    def test_anchors(self):
        expected = kit.restore(self.out)
        self.assertEqual(len(expected), 7)
        for name, digest in expected.items():
            self.assertEqual(kit.sha(self.out / name), digest)
        with self.assertRaises(FileExistsError):
            kit.restore(self.out)
        self.assertEqual(kit.history()["orders"]["SPO"], kit.history()["source"]["sha256"])
        self.assertEqual(len(set(kit.history()["orders"].values())), 6)

    def test_build_recipe(self):
        cmds = list(builder.commands(self.out, self.out / "new"))
        self.assertEqual(len(cmds), 8)
        self.assertTrue(
            all("-Dwarnings" in cmd and "-Copt-level=3" in cmd for cmd in cmds if cmd[0] == "rustc")
        )
        self.assertEqual(cmds[-1][-1], str(self.out / "new/compare"))
        compiler = "release: 1.100.0\ncommit-hash: " + kit.history()["compiler_commit"] + "\n"
        kit.compiler(compiler)
        with self.assertRaises(ValueError):
            kit.compiler(compiler.replace("1.100.0", "1.99.0"))
        with (
            patch.object(kit, "verify_sources", return_value={}),
            patch.object(subprocess, "check_output", return_value=compiler),
            patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(cmds[0], 1)),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                builder.build(self.out, self.out / "new")
        self.assertEqual(kit.read(self.out / "new/0.rc"), 1)
        self.assertFalse((self.out / "new/built.json").exists())

    def test_local_binary_binding(self):
        tools = self.out / "tools"
        readers = self.out / "readers"
        (readers / "build").mkdir(parents=True)
        record = kit.history()
        compiler = "release: 1.100.0\ncommit-hash: " + record["compiler_commit"] + "\n"
        libraries = readers / "build/libraries.json"
        kit.save(libraries, {})
        for name, pin in (("base", "native_build_adapter"), ("scan", "native_scan_adapter")):
            folder = readers / name
            (folder / "src").mkdir(parents=True)
            (folder / "src/cycle.rs").write_text(name)
            (folder / "src/pair.rs").write_text("fixture")
            (folder / "cycle").write_text("no executable")
            dig = kit.sha(folder / "src/cycle.rs")
            record["pins"][pin] = dig
            consumer = sha256((dig + kit.sha(folder / "src/pair.rs")).encode("ascii")).hexdigest()
            record["consumers"][name] = consumer
            kit.save(
                folder / "built.json",
                dict(
                    history="fixture",
                    variant=name,
                    consumer=consumer,
                    rustc=compiler,
                    libraries=kit.sha(libraries),
                    resources=record["pins"]["resources_py"],
                    binary=kit.sha(folder / "cycle"),
                ),
            )
        kit.save(
            readers / "restored.json",
            dict(history="fixture", consumers=record["consumers"], revision=record["commit"]),
        )

        def fake_compile(command, **_):
            if "-o" in command:
                Path(command[-1]).write_text("mock compiler")
            return subprocess.CompletedProcess(command, 0)

        with (
            patch.object(kit, "history", return_value=record),
            patch.object(kit, "verify_sources", return_value=kit.manifests()),
            patch.object(subprocess, "check_output", return_value=compiler),
            patch.object(subprocess, "run", side_effect=fake_compile),
        ):
            builder.build(self.out, tools)
            hashes = kit.stage_tools(self.out / "copies", readers, tools)
            self.assertEqual(set(hashes), set(kit.BINARIES.values()))
            (tools / "rect10").write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "wrong local binary"):
                kit.local_tools(readers, tools)

    def test_ordinary(self):
        code, summary, producers, children = synthetic(self.out, "clean")
        self.assertEqual((code, summary["primary_matched"], summary["posthoc_matched"]), (0, 36, 0))
        self.assertEqual(summary["historical_outputs_matched"], 52)
        self.assertEqual((len(producers), len(children)), (52, 58))
        self.assertTrue(all(row["cache_attempts"] == 1 for row in children))
        self.assertEqual(
            [r["trial"] for r in children if r["role"] == "reference"],
            ["SPO-2", "PSO-1", "POS-5", "OSP-4", "SOP-6", "OPS-3"],
        )
        self.assertFalse((self.out / "held01").exists())
        target = self.out / "order01/SPO-2/read/stdout"
        target.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "output changed"):
            report.collect(self.out, kit.history())

    def test_historical_drift(self):
        code, summary, _, _ = synthetic(self.out, "drift")
        self.assertEqual(
            (code, summary["primary_matched"], summary["historical_outputs_matched"]), (2, 36, 46)
        )

    def test_preserve_held(self):
        code, summary, producers, children = synthetic(self.out, "historical")
        self.assertEqual((code, summary["primary_matched"], summary["posthoc_matched"]), (1, 34, 2))
        self.assertEqual(summary["primary_bytes"], 34 * 96)
        self.assertEqual(summary["posthoc_bytes"], 2 * 96)
        self.assertEqual(summary["stage_exit"], dict(layout01=0, align01=0, order01=1, held01=0))
        self.assertEqual(len(children), 60)
        self.assertEqual(
            [r["trial"] for r in producers if r["primary"] != "ok"], ["SOP-1", "OPS-1"]
        )
        for order in ("SOP", "OPS"):
            self.assertEqual(
                (self.out / "order01" / (order + "-1") / "rows.bin").read_bytes(),
                fixture.stream(order),
            )

    def test_posthoc_failure(self):
        code, summary, _, children = synthetic(self.out, "posthoc")
        self.assertEqual((code, summary["primary_matched"], summary["posthoc_matched"]), (1, 34, 0))
        self.assertEqual(summary["stage_exit"]["held01"], 1)
        self.assertEqual([c["process"] for c in children[-2:]], ["ok", "failed"])

    def test_unexpected_stderr(self):
        code, summary, _, children = synthetic(self.out, "warning")
        self.assertEqual((code, summary["primary_matched"], summary["posthoc_matched"]), (1, 34, 0))
        self.assertEqual(len(children), 58)
        self.assertIn("unexpected messages", (self.out / "held01.err").read_text())

    def test_bad_first_stream(self):
        code, summary, _, children = synthetic(self.out, "anchor")
        self.assertEqual(
            (code, summary["primary_matched"], summary["independent_attempts"]), (1, 35, 7)
        )
        self.assertEqual(
            [r["process"] for r in children if r["role"] == "reference"][:2], ["failed", "ok"]
        )
        self.assertTrue((self.out / "order01/SPO-2/rows.bin").exists())

    def test_unequal_stream(self):
        code, summary, _, _ = synthetic(self.out, "mismatch")
        self.assertEqual((code, summary["historical_outputs_matched"]), (1, 51))
        self.assertTrue((self.out / "order01/PSO-3/rows.bin").exists())
        self.assertIn(
            "unequal order stream", kit.read(self.out / "order01/PSO-3/verdict.json")["reason"]
        )

    def test_timeout(self):
        code, summary, _, _ = synthetic(self.out, "timeout")
        self.assertEqual((code, summary["primary_matched"]), (1, 35))
        self.assertEqual(summary["producer_gates"]["order01"]["timeout"], 1)
        self.assertIsNone(summary["stage_exit"]["held01"])

    def test_cache_rejection(self):
        code, summary, _, _ = synthetic(self.out, "cache")
        self.assertEqual((code, summary["primary_matched"]), (1, 30))
        self.assertEqual(summary["processes"]["invalid"], 6)
        self.assertIn(
            "unverified file start", kit.read(self.out / "order01/SPO-1/read/run.json")["trace"]
        )

    def test_duplicate_disagreement(self):
        code, summary, _, children = synthetic(self.out, "pair")
        self.assertEqual((code, len(children)), (1, 12))
        self.assertEqual(summary["producer_gates"]["order01"], {"not_run": 36})
        self.assertFalse(summary["build_pair_match"]["A"])
        self.assertEqual(len(list((self.out / "layout01").glob("*/index.bin"))), 12)
        self.assertFalse((self.out / "redundancy.json").exists())

    def test_alignment_disagreement(self):
        code, summary, _, children = synthetic(self.out, "aligned")
        self.assertEqual((code, len(children)), (1, 16))
        self.assertEqual(summary["producer_gates"]["align01"]["unequal"], 1)
        self.assertTrue((self.out / "align01/1/index.bin").exists())


if __name__ == "__main__":
    unittest.main()
