"""Engine-free tests of provenance, Cargo discovery, and both observed schedules."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compile_readers as compiler
import panel
import prepare
import rank_panel as pages
import test_panel
from reference import BASE, WIDTH, generate, identity, read
from receipt import NATIVE

REPOSITORY = None


def segment(script, start, end):
    source = (BASE / script).read_text()
    i = source.index(start)
    return sha256(source[i:source.index(end, i)].encode()).hexdigest()


def stub_build(folder, variant):
    return dict(binary=prepare.sha(folder/"cycle"), variant=variant, history=prepare.HISTORY,
                consumer=prepare.history()["variants"][variant]["consumer"])


class Temporary(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()


class Protocol(Temporary):
    def test_sources_and_exact_driver_sections(self):
        prepare.verify_materials()
        self.assertEqual(len(prepare.inventory()), 577)
        data = prepare.history()
        for variant, source in data["variants"].items():
            self.assertEqual(prepare.consumer(source["files"]), source["consumer"])
            if "adapter.patch" in source["files"]:
                patch_bytes = prepare.diff_bytes(variant+"-reader")
                self.assertEqual(sha256(patch_bytes).hexdigest(), source["files"]["adapter.patch"])
        baseline = data["protocol"]["baseline"]
        rank = data["protocol"]["pages"]
        self.assertEqual(segment("panel.py", "def schedule(", "def plan("), baseline["schedule"])
        self.assertEqual(segment("panel.py", "def stamp(", "def main("), baseline["execution"])
        self.assertEqual(segment("rank_panel.py", "def order(", "def run("),
                         rank["validation_and_dispatch"])
        self.assertEqual(segment("rank_panel.py", "    panel = list(", '    save(out/"plan.json"'),
                         rank["schedule"])
        self.assertEqual(segment("rank_panel.py", "    checks, processes, pages =", "if __name__"),
                         rank["execution"])

    def arguments(self):
        (self.root/"cycle").write_bytes(b"test reader placeholder")
        return SimpleNamespace(output=self.root/"pages", build=self.root, design="williams",
                               case=None, arm=None, images=None, prior=None, trace=False,
                               watchdog=180, certify=False, fixture=None)

    def test_real_schedule_digests_and_predecessors(self):
        record = prepare.history()["protocol"]
        baseline = panel.schedule(panel.ARMS, ["155", "158"], "latin")
        self.assertEqual(len(baseline), 50)
        self.assertEqual(prepare.jobs_digest(baseline), record["baseline"]["jobs_sha256"])
        args = self.arguments()
        args.prior = self.root
        fake = {(k, arm): dict(path="unused") for k in ("155", "158") for arm in ("A", "B")}
        with patch.object(pages, "reuse", return_value=fake), patch.object(prepare, "checked_build", stub_build), \
             patch.object(pages, "launch", side_effect=StopIteration), \
             self.assertRaises(StopIteration):
            pages.run(args)
        jobs = read(args.output/"plan.json")["jobs"]
        self.assertEqual(len(jobs), 64)
        self.assertEqual(prepare.jobs_digest(jobs), record["pages"]["jobs_sha256"])
        for i in range(4):
            orders = pages.order("williams", i)
            counts = Counter((a,b) for row in orders for a,b in zip(row,row[1:]))
            self.assertEqual(len(counts), 12)
            self.assertEqual(set(counts.values()), {1})
            for position in range(4):
                self.assertEqual({r[position] for r in orders}, set(pages.MODES))

    def test_unrecognized_external_image(self):
        args = self.arguments()
        args.images = self.root
        args.case, args.arm = ["155"], ["A"]
        (self.root/"155-A.image").write_bytes(b"changed")
        with patch.object(prepare, "checked_build", stub_build), patch.object(pages, "launch") as runner:
            with self.assertRaisesRegex(ValueError, "external image digest"):
                pages.run(args)
            runner.assert_not_called()

    def test_bad_input_refused_before_execution(self):
        path = self.root/"image"
        path.write_bytes(b"original")
        ref = dict(path=str(path), file=identity(path))
        path.write_bytes(b"modified")
        with patch.object(pages.resources, "run") as runner:
            r = pages.launch(self.root/"attempt", [], {}, {}, "A", "pages", ref, False, 1)
            runner.assert_not_called()
        self.assertEqual(r["status"], "invalid")
        self.assertEqual(read(self.root/"attempt/result.json"), r)

    def test_fixtures(self):
        for name in ("toy", "hub", "needles"):
            out = self.root/name
            out.mkdir()
            case, src = pages.fixture(out, name)
            self.assertEqual(identity(src), case["source"])
            self.assertEqual(case["source"]["bytes"], 24*case["rows"])
            self.assertEqual(case["offsets"][-2:], [case["count"], 2**64-1])
            self.assertEqual([p["bytes"] for p in case["pages"][-2:]], [0, 0])

    def test_toy_baseline_to_williams_with_mock_processes(self):
        args = self.arguments()
        args.prior = self.root/"prior"
        args.case = ["toy"]
        baseline = SimpleNamespace(output=args.prior, build=self.root, rect=None, toy=True,
                                   source_155=None, source_158=None, watchdog=180,
                                   reserve_mib=768, design="single", orders=True)
        with patch.object(prepare, "checked_build", stub_build), patch("builtins.print"), \
             patch.object(panel.shutil, "disk_usage", return_value=SimpleNamespace(free=10**10)):
            with patch.object(panel.resources, "run", test_panel.Fake().run):
                p = panel.plan(baseline)
                self.assertEqual(panel.run(args.prior, p), 0)
            with patch.object(pages.resources, "run", mocked_pages):
                self.assertEqual(pages.run(args), 0)
        qa = read(args.output/"qa.json")
        self.assertTrue(qa["complete"])
        self.assertEqual((qa["matched_quartets"], qa["page_calls"]), (56, 224))
        stage = next(args.output.glob("toy-A-*-pages-adaptive"))
        records = read(stage/"result.json")["records"]
        records[2]["rank"]["lookups"] += 1
        with self.assertRaises(ValueError):
            pages.validate_pages(records, stage, "A", generate()[0], "pages-adaptive", False)
        (args.prior/"plan.json").write_text("{}")
        with self.assertRaises(ValueError):
            pages.reuse(args.prior, ["toy"], ["A"])


def mocked_pages(folder, cmd, env, seconds, *, sample):
    # Test the validator with a small, internally consistent synthetic receipt.
    case, _, _, blocks = generate()
    mode = cmd[7]
    arm = cmd[1]
    view = dict(stage="pair", strategy="view", trial=0, answer=case["count"],
                centers=case["centers"], largest=case["largest"], steps=2,
                covered=case["entries"], used=48, allocated=48, scratch=0,
                probes=0, batch_rows=0, total_ns=3)
    rows = [dict(stage="open", engine=NATIVE[arm], open_ns=1), view]
    for i, block in enumerate(blocks):
        n = len(block)//24
        (folder/f"{i}.le").write_bytes(block)
        row = dict(stage="page", index=i, offset=case["offsets"][i], limit=WIDTH,
                   rows=n, batch_rows=2*n, scratch=0, ns=1)
        if mode != "pages":
            k = int(n != 0)
            row["rank"] = dict(strategy=mode, logical_ids=2*n, requested_ids=2*n, blocks=k,
                               intervals=2*k, lookups=2*k, span_probes=0, accepted_spans=0,
                               grouped_centers=0)
        rows.append(row)
    (folder/"stdout").write_text("".join(json.dumps(x)+"\n" for x in rows))
    return dict(status="ok")


def fake_log(root, phase, per_crate):
    release = phase/"target/release"
    rows = []
    for name in ("production", *compiler.DEPS):
        directory = release/("build/"+name+"/hash/out" if per_crate else "deps")
        directory.mkdir(parents=True, exist_ok=True)
        rlib = directory/f"lib{name}-hash.rlib"
        meta = directory/f"lib{name}-hash.rmeta"
        for path in (rlib, meta):
            path.write_bytes(name.encode())
        if name == "production":
            rlib = release/"libproduction.rlib"
            rlib.write_bytes(name.encode())
        rows.append(dict(reason="compiler-artifact", profile=dict(opt_level="3", test=False,
                         debug_assertions=False), target=dict(name=name, kind=["lib"]),
                         manifest_path=str(root/compiler.MANIFEST), features=[],
                         filenames=[str(rlib), str(meta)]))
    rows += [dict(reason="build-script-executed", linked_paths=["native="+str(directory)]),
             dict(reason="build-finished", success=True)]
    return "".join(json.dumps(row)+"\n" for row in rows).encode()


class Linker(Temporary):
    def test_locations_and_bad_cargo_logs(self):
        for per_crate in (True, False):
            phase = self.root/str(per_crate)
            raw = fake_log(self.root, phase, per_crate)
            stream = phase/"cargo.jsonl"
            stream.write_bytes(raw)
            plan = compiler.artifacts(self.root, phase)
            self.assertEqual(set(compiler.dependencies(phase, plan)), set(compiler.DEPS))
            self.assertIn("target/release/libproduction.rlib", plan.files)
            for variant in prepare.VARIANTS:
                commands = compiler.commands(phase, self.root/variant, plan)
                self.assertEqual(len(commands), 3 if variant in ("rank", "adaptive") else 2)
                self.assertIn("--test", commands[-2])
                self.assertNotIn("--test", commands[-1])
                self.assertIn("--extern", commands[-1])
            for bad in (raw+raw, raw.replace(b'true}', b'false}'), raw.splitlines(True)[0],
                        raw.replace(b'"features": []', b'"features": ["unexpected"]')):
                stream.write_bytes(bad)
                with self.assertRaises(ValueError):
                    compiler.artifacts(self.root, phase)

    def test_real_snapshot_and_mocked_linker(self):
        if REPOSITORY is None:
            self.skipTest("provide --repository to check the full source snapshot")
        out = self.root/"restored"
        record = prepare.restore(REPOSITORY, out)
        self.assertEqual(set(record["consumers"]), set(prepare.VARIANTS))
        self.assertEqual(record, prepare.validate(out))
        with self.assertRaises(FileExistsError):
            prepare.restore(REPOSITORY, out)
        calls = []
        def launch(cmd, **kw):
            calls.append(cmd)
            if cmd[0] == "cargo":
                self.assertIn("--locked", cmd)
                self.assertIn("--offline", cmd)
                kw["stdout"].write(fake_log(out/"source", out/"build", True))
            elif cmd[0] == "rustc":
                Path(cmd[cmd.index("-o")+1]).write_bytes(b"stub")
            else:
                self.assertEqual(Path(cmd[0]).name, "tests")
                self.assertIn("--test-threads=1", cmd)
        data = prepare.history()
        def version(cmd, **kw):
            if cmd[0] == "cargo":
                return "cargo " + data["toolchain"]
            return "release: "+data["toolchain"]+"\ncommit-hash: "+data["rustc_commit"]
        with patch.object(compiler.subprocess, "run", launch), \
             patch.object(compiler.subprocess, "check_output", version), patch("builtins.print"):
            compiler.build(out)
        self.assertEqual(len(calls), 1+10+8)
        for name in prepare.VARIANTS:
            self.assertEqual(prepare.checked_build(out/name, name)["consumer"],
                             record["consumers"][name])
        (out/"scan/cycle").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            prepare.checked_build(out/"scan", "scan")
        (out/"adaptive/src/pair/rank.rs").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            prepare.validate(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path)
    options, rest = parser.parse_known_args()
    if options.repository:
        REPOSITORY = options.repository.resolve(strict=True)
    unittest.main(argv=[sys.argv[0], *rest])
