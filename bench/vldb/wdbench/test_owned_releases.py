"""Two-release driver, manifest and launch checks on synthetic receipts."""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
import io
import os
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import owned_audit as receipt
import owned_bench as driver
import owned_install as installer
import owned_protocol as protocol
import owned_releases as pair
import owned_report as report
from prepare import digest
from test_owned_campaign import fixture, seal

SETTINGS = dict(build=dict(TL_SHARED_POS="share", TL_ADAPTIVE="all", TL_TERM_PACK="iri", TL_POS_CALL_BYTES="64",
                           TL_BUILD_RUNS="packed"),
                query=dict(TL_CRJ="paired", TL_CRJ_FACTOR="two_matched", TL_CRJ_FRAME="project-carry",
                           TL_CRJ_SWEEP="auto", TL_REPR_INTERSECT="packed", TL_FACTOR_COUNT="factor",
                           TL_PACKED_TAIL="full", TL_PACKED_SOURCE="all", TL_PACKED_GAPS="words",
                           TL_PACKED_LAYOUT="adaptive", TL_PACKED_BORROW="1"))


def declaration(root=None):
    artifacts = {}
    for arm, label in (("base", "sysref1"), ("integrated", "sys1")):
        workers = {}
        for mode, name in protocol.BINARY.items():
            raw = (label + "/" + name).encode()
            workers[mode] = dict(archive_sha256=digest(label.encode()), binary_sha256=digest(raw))
            if root:
                folder = root / label
                folder.mkdir(exist_ok=True)
                (folder / name).write_bytes(raw)
        artifacts[arm] = dict(label=label, revision=digest(label.encode())[:40], workers=workers)
    return dict(releases=artifacts, releases_sha256=pair.checksum(artifacts),
                settings=deepcopy(SETTINGS), settings_sha256=pair.checksum(SETTINGS))


def prepare(root):
    values = declaration(root)
    for name in ("releases", "settings"):
        p = root / (name + ".json")
        p.write_bytes(pair.canonical(values[name]))
        values[name] = p
    return SimpleNamespace(revision=None, binary=None, binary_sha256=None, **values)


def as_panel(mode="owned", time=1):
    job = fixture(mode=mode, time=time)
    manifest = job["manifest"]
    for key in ("revision", "binary_sha256"):
        del manifest[key]
    m = job["manifest"] = pair.bind(manifest, declaration())
    for row in job["samples"]:
        if "startup_ns" in row:
            row["settings_sha256"] = pair.checksum(m["settings"][row["arm"]])
    seal(job)
    return job


class Deployment(unittest.TestCase):
    def test_pinned_bundles_and_owned_fallback(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = root / "settings"
            settings.write_bytes(pair.canonical(SETTINGS))
            for label in ("fresh1", "sysref1", "owned1", "sys1"):
                path = root / (label + ".tar.gz")
                with tarfile.open(path, "w:gz") as tar:
                    for mode, name in protocol.BINARY.items():
                        if label == "owned1" and mode != "owned" or label == "fresh1" and mode == "owned":
                            continue
                        data = b"\x7fELF" + (label + name).encode()
                        entry = tarfile.TarInfo(name if label == "owned1" else label + "/" + name)
                        entry.size = len(data)
                        tar.addfile(entry, io.BytesIO(data))
                (root / (label + ".ready")).write_text("b"*40 + " " + digest(path.read_bytes()))
            for base in ("fresh1", "sysref1", "sys1"):
                out = root / base
                sha = installer.prepare(root, out, base, settings, pair.checksum(SETTINGS))
                raw = (out / "releases.json").read_bytes()
                self.assertEqual(digest(raw), sha)
                self.assertTrue((out / base / "wdbench-owned").is_file())
                if base == "fresh1":
                    self.assertIn(b"owned1", (out / base / "wdbench-owned").read_bytes())
            ready = root / "owned1.ready"
            ready.write_text("a"*40 + ready.read_text()[40:])
            with self.assertRaisesRegex(ValueError, "different owned"):
                installer.prepare(root, root / "bad", "fresh1", settings, pair.checksum(SETTINGS))
            (root / "sys1.tar.gz").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "archive changed"):
                installer.prepare(root, root / "drift", "sysref1", settings, pair.checksum(SETTINGS))

    def test_three_interfaces_share_policy_and_build_pins(self):
        jobs = [receipt.audit(as_panel(mode, 1 + i * 200_000)) for i, mode in enumerate(protocol.BINARY)]
        result = report.analyze(jobs)
        self.assertEqual(result["format"], "wdbench-releases-report-v1")
        self.assertEqual(len(result["interface_pairs"]), 12)
        self.assertEqual(result["inconsistent_ids"], [])
        for mode in protocol.BINARY:
            self.assertEqual(result["workers"][mode]["integrated"],
                             digest(("sys1/" + protocol.BINARY[mode]).encode()))
        with self.assertRaisesRegex(ValueError, "pin drift"):
            report.analyze([jobs[0], receipt.audit(fixture("http", time=300_000))])

    def test_reject_modified_policy_and_attempts(self):
        for target, value in (("settings", {}), ("releases_sha256", "a"*64)):
            job = as_panel()
            job["manifest"]["panel"][target] = value
            seal(job)
            with self.assertRaises(ValueError):
                receipt.audit(job)
        job = as_panel()
        job["samples"][2]["settings_sha256"] = pair.checksum({})
        seal(job)
        with self.assertRaisesRegex(ValueError, "settings changed"):
            receipt.audit(job)
        job = as_panel()
        job["samples"][1]["settings_sha256"] = pair.checksum({})
        seal(job)
        with self.assertRaisesRegex(ValueError, "invalid record"):
            receipt.audit(job)

    def test_reject_wrong_worker_and_missing_artifact(self):
        with TemporaryDirectory() as tmp:
            args = prepare(Path(tmp))
            installed = pair.deployment(args)
            pair.bind(fixture()["manifest"], installed.panel)
            installed.verify()
            for arm in protocol.ARMS:
                worker = installed.binary(arm, "owned")
                self.assertEqual(worker.name, "wdbench-owned")
                self.assertEqual(worker.parent.name, "sysref1" if arm == "base" else "sys1")
            installed.binary("integrated", "ids").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "changed worker"):
                installed.verify()
            args.binary = Path("unexpected")
            with self.assertRaisesRegex(ValueError, "mixed"):
                pair.deployment(args)
            args.binary = args.settings = None
            with self.assertRaisesRegex(ValueError, "mixed"):
                pair.deployment(args)

    def test_optional_same_release_and_fallback(self):
        panel = declaration()
        data = panel["releases"]
        data["base"]["label"] = "fresh1"
        pair.releases(data)
        data["base"]["label"] = "sys1"
        with self.assertRaisesRegex(ValueError, "baseline drift"):
            pair.releases(data)
        data["base"] = deepcopy(data["integrated"])
        pair.releases(data)

    def test_controls_exclude_writer_options_and_traces(self):
        self.assertEqual(pair.checksum(SETTINGS), "92c30ff07eb84c1937552f11475d077c91842e78e1bb545f41e8b95729da1640")
        with patch.dict(os.environ, {"TL_MEMORY_LOG": "ignored", "TL_PACKED_FETCH": "twice",
                                    "TRIPLELIGHT_TRACE_PLAN": "1", "RAYON_NUM_THREADS": "4"}, clear=True):
            self.assertEqual(pair.environment({}), {"RAYON_NUM_THREADS": "4"})
            query = pair.options(SETTINGS)
            self.assertEqual(pair.environment(query), dict(SETTINGS["query"], RAYON_NUM_THREADS="4"))
        for key, value in (("TL_SHARED_POS", "share"), ("TL_CRJ_TRACE", "enable"), ("TL_CRJ_FRAME", "bad\n"),
                           ("TL_CRJ_STRIP", "1"), ("TL_PACKED_MIN_ROWS", "12")):
            with self.assertRaises(ValueError):
                pair.options(dict(build={}, query={key: value}))

    def test_attest_each_process_after_exec(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "123"
            proc.mkdir()
            binary = root / "worker"
            binary.touch()
            (proc / "exe").symlink_to(binary)
            env = proc / "environ"
            env.write_bytes(b"TL_CRJ=paired\0RAYON_NUM_THREADS=4\0PATH=hidden\0"
                            b"TRIPLELIGHT_HOST=127.0.0.1\0TRIPLELIGHT_SCRATCH_DIR=spill\0")
            with patch.object(pair, "Path", return_value=root):
                self.assertEqual(pair.child_hash(123, binary, {"TL_CRJ": "paired"}, scratch="spill"),
                                 pair.checksum({"TL_CRJ": "paired"}))
                with self.assertRaisesRegex(ValueError, "different controls"):
                    pair.child_hash(123, binary, {}, scratch="spill")
                with self.assertRaisesRegex(ValueError, "executable changed"):
                    pair.child_hash(123, env, {"TL_CRJ": "paired"}, scratch="spill")

    def test_launch_selection_and_journal(self):
        expected = as_panel()
        m = expected["manifest"]
        identity = receipt.IDENTITY - {"revision", "binary_sha256", "started_ns"}
        metadata = {k: v for k, v in m.items() if k in identity}
        original = fixture()["manifest"]
        contract = {k: v for k, v in original.items() if k not in receipt.IDENTITY}
        key = next(iter(contract["query_sha256"]))
        case = SimpleNamespace(key=key, query=b"fixture")
        answers = protocol.Design("cold125", "owned", "mirror").questions(contract["query_sha256"])
        calls = []

        @contextmanager
        def isolated(mode, binary, settings, worker_type):
            calls.append((binary.parent.name, settings.release_settings))
            samples = iter(expected["samples"][2*len(calls)-2:2*len(calls)])

            def query(_):
                sample = next(samples).copy()
                for k in ("typed", "bytes", "owned_rows", "owned_ns"):
                    del sample[k]
                sample.update(status="memory_limit")
                return sample, None

            yield SimpleNamespace(ask=query)
            (settings.output / "cgroups.jsonl").write_bytes(receipt.lines(expected["workers"][0]["cgroups"]))

        with (
            TemporaryDirectory() as tmp,
            redirect_stdout(io.StringIO()),
            patch.object(driver, "controls", return_value=metadata),
            patch.object(driver, "assignments", return_value=(contract, [case], answers)),
            patch.object(driver, "ObservedBudget", return_value=SimpleNamespace(controls=protocol.CGROUP)),
            patch.object(driver, "evict", return_value=0),
            patch.object(driver, "session", isolated),
        ):
            args = prepare(Path(tmp))
            args.deployment = pair.deployment(args)
            args.suite, args.mode, args.policy = "cold125", "owned", "mirror"
            args.source = args.store = args.cgroup_parent = None
            args.output = Path(tmp) / "result"
            driver.run(args)
            job = receipt.read(args.output)
        self.assertEqual(len(job["samples"]), 16)
        self.assertEqual(calls, [("sysref1", {}) if a == "base" else ("sys1", SETTINGS["query"])
                                 for a in protocol.MIRROR])


if __name__ == "__main__":
    unittest.main()
