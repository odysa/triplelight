"""Synthetic public-stage archives only. No benchmark engines or data files."""
from contextlib import redirect_stdout
from copy import deepcopy
import gzip
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import linux_stage_pack as pack
from test_check_coded_spo import trace


EPOCH = 1_798_251_483_163_124_606
WALL = 500_000_000
BIN = {name: pack.digest(name.encode()) for name in pack.BINARIES}
ZERO = dict(files=0, logical=0, allocated=0, temp=0, temp_allocated=0)


def cgroup(n):
    return {
        "memory.max": str(12 << 30), "memory.peak": str(n * (2 << 20)),
        "memory.events": f"low 0\nhigh 0\nmax {n}\noom 0\noom_kill 0\noom_group_kill 0",
        "cpu.stat": f"usage_usec {300 * n}\nuser_usec {200 * n}\nsystem_usec {100 * n}",
        "io.stat": f"259:241 rbytes={1000 * n} wbytes=200 rios=1 wios=2",
    }


def stage(name, role, sizes):
    build = name == "build"
    start = EPOCH + 2_000_000_000 * pack.ROLES.index(role) + (0 if build else 700_000_000)
    command = ([pack.IMPORTER, "/private/operator-sentinel/wdbench.hdt", "/private/operator-sentinel/store", "1", str(pack.ROWS),
                "--wdbench-13741626"] if build else
               ["triplelight", "verify", "/private/operator-sentinel/store", "--scratch=/private/operator-sentinel/check", "--cache-mb=128"])
    final = (dict(files=len(sizes), logical=sum(sizes.values()), allocated=len(sizes) * 4096, temp=0, temp_allocated=0)
             if build else ZERO)
    active = dict(files=8, logical=9000, allocated=16384, temp=8000, temp_allocated=8192) if build else ZERO
    samples = [[1, ZERO], [250_000_001, active], [WALL, final]]
    rec = dict(schema=1, stage=name, sha256=BIN[command[0]], command=command, revision="a" * 40,
               boot_sha256="b" * 64, kernel="linux-private-operator-sentinel", arch="x86_64", cpus=8, rayon="4",
               status=0, started_ns=start, wall_ns=WALL, interval_s=0.25, samples=samples,
               peak={k: max(s[k] for _, s in samples) for k in ZERO}, cgroup_before=cgroup(1), cgroup_after=cgroup(3),
               user_s=0.1, system_s=0.05, inblock=12, oublock=17, maxrss_bytes=65536, minflt=1, majflt=2)
    if build:
        rec["triples_s"] = 2 * pack.ROWS
    if role != "baseline":
        if build:
            rec["published_bytes"] = sizes
            rec["build_env"] = {"TL_VALUE_IDS": "source", "TL_BUILD_TRACE": "stages"}
            if role == "candidate":
                rec["build_env"]["TL_CODED_SPO"] = "segments"
        empty = dict(logical=0, allocated=0, files=0)
        extra = [dict(logical=16000, allocated=20480, files=1), None if not build else empty, empty]
        rec["unlinked"] = pack.audit.unlinked_summary(samples, extra)
    return rec


def evidence(root, role, fallback=None):
    path = root / role
    path.mkdir(exist_ok=True)

    def hashes(file, rows):
        (path / file).write_text("".join(f"{v}  /private/operator-sentinel/{k}\n" for k, v in rows.items()))

    old = role == "baseline"
    manifest = (b"RDFSNAP6\x1d\0" + bytes(160)) if old else (b"RDFSNAP8\x1d\0" + bytes(192))
    (path / "MANIFEST").write_bytes(manifest)
    for key in ("worker.sha", "importer.sha"):
        (path / key).write_text("a" * 40 + "\n")
    files = pack.PUBLISHED - ({"values"} if old else set())
    hashes("store.sha256", {k: pack.digest(manifest if k == "MANIFEST" else k.encode()) for k in files})
    hashes("bin.sha256", BIN)
    hashes("hdt.sha256", {"wdbench.hdt": pack.protocol()["hdt_sha256"]})
    sizes = {name: len(manifest) if name == "MANIFEST" else 100 for name in files}
    lines = [*pack.coded.IMPORT, f"{pack.GROUPS} predicate groups, {pack.ROWS} triples", "<urn:private-rdf>"]
    if old:
        hashes("sample100.sha256", {"sample100.spo": "d" * 64})
        (root / "sample100.log").write_text(json.dumps(pack.FEED | dict(sha256="c" * 64, sample_sha256="d" * 64)))
    else:
        lines.append(pack.coded.TRACE + json.dumps(trace(role, reason=fallback)))
    (path / "build.log").write_text("\n".join(lines) + "\n")
    (path / "verify.log").write_text("snapshot verified\n" + "".join(f"{k} {v} bytes\n" for k, v in sizes.items()))
    for name in pack.STAGES:
        (path / (name + ".json")).write_text(json.dumps(stage(name, role, sizes)))
    return path


class PublicStages(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.roots = {role: evidence(self.root, role) for role in pack.ROLES}
        self.sample = self.root / "sample100.log"

    def test_cli_exports_only_observations_and_replays_legacy_receipts(self):
        target = self.root / "public.json.gz"
        args = [str(target), "--baseline", str(self.roots["baseline"]), "--sample-log", str(self.sample)]
        with redirect_stdout(StringIO()) as log:
            pack.main(args)
        exported = json.loads(log.getvalue())
        raw = target.read_bytes()
        archive = gzip.decompress(raw)
        for private in (str(EPOCH), "started_ns", "operator-sentinel", "private-rdf", "259:241", "summary", "triples_s"):
            self.assertNotIn(private.encode(), archive)
        with redirect_stdout(StringIO()) as log:
            pack.main(["--check", str(target), "--sha256", pack.digest(raw)])
        self.assertEqual(json.loads(log.getvalue()), exported)
        summary = exported["summary"]["baseline"]
        self.assertEqual(summary["store"]["logical_bytes"], 670)
        self.assertEqual(summary["build"]["triples_s"], 2 * pack.ROWS)
        self.assertEqual(summary["verify"]["sampled_named_peak"], ZERO)
        self.assertIsNone(summary["verify"]["sampled_joint_peak"])
        self.assertEqual(summary["verify"]["rusage_output_bytes"], 17 * 512)
        self.assertEqual(summary["build"]["cgroup"]["memory_events_delta"]["max"], 2)
        with self.assertRaises(FileExistsError):
            pack.main(args)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            pack.check(raw, "0" * 64)
        with self.assertRaisesRegex(ValueError, "concatenated"):
            pack.check(raw + raw)

    def test_multiarm_recomputes_deltas_and_keeps_negative_results(self):
        report = pack.replay(pack.collect(self.roots, self.sample))
        self.assertEqual(report["candidate"]["ingestion"]["route"], "used")
        self.assertEqual(report["vs_control"]["avoided_spill"]["write_bytes"], 60_037_543_440)
        self.assertEqual(report["vs_baseline"]["candidate"]["saved_store_bytes"], -132)
        self.assertEqual(report["candidate"]["build"]["sampled_joint_peak"]["logical"], 16000)
        self.assertEqual(report["candidate"]["verify"]["unlinked_scans_missed"], 1)
        evidence(self.root, "candidate", "large_bucket")
        fallback = pack.replay(pack.collect(self.roots))
        self.assertEqual(fallback["candidate"]["ingestion"]["route"], "large_bucket")
        self.assertEqual(fallback["vs_control"]["avoided_spill"]["read_bytes"], 0)

    def test_replay_rejects_forged_claims_and_private_fields(self):
        valid = pack.collect(self.roots, self.sample)
        changes = [
            ("summary", {"passed": True}),
            ("protocol/index_workers", True),
            ("sample100/sample_sha256", "e" * 64),
            ("arms/baseline/source_sha256", "c" * 64),
            ("arms/baseline/store/MANIFEST", "f" * 64),
            ("arms/baseline/build/command", "/private/operator-sentinel"),
            ("arms/baseline/verify/started_ns", EPOCH),
            ("arms/baseline/build/offset_ns", 1),
            ("arms/control/build/boot_sha256", "a" * 64),
            ("arms/control/build/receipt_sha256", valid["arms"]["baseline"]["build"]["receipt_sha256"]),
            ("arms/control/build/sha256", "d" * 64),
            ("arms/control/build/usage/majflt", False),
            ("arms/control/build/cgroup_after/limit", 1),
            ("arms/control/build/cgroup_after/events/max", 0),
            ("arms/control/build/cgroup_before/cpu/hostname", 1),
            ("arms/control/verify/offset_ns", 0),
            ("arms/candidate/verify/revision", "b" * 40),
            ("arms/candidate/verify/status", 1),
            ("arms/candidate/published_bytes/values", 999),
            ("arms/candidate/trace/coded_spo/avoided_write_bytes", 1),
            ("arms/candidate/trace/sort_ns/private-path", 1),
            ("arms/candidate/build_env/TL_ADAPTIVE", "/private/operator-sentinel"),
            ("arms/candidate/build/unlinked", []),
        ]
        for path, value in changes:
            with self.subTest(path=path), self.assertRaises(ValueError):
                changed = deepcopy(valid)
                parent = changed
                *keys, last = path.split("/")
                for key in keys:
                    parent = parent[key]
                parent[last] = value
                pack.replay(changed)

    def test_bad_private_input_is_never_written(self):
        root = self.roots["baseline"]
        for file, text in (("hdt.sha256", "0" * 64 + "  wdbench.hdt\n"),
                           ("worker.sha", "c" * 40 + "\n"), ("build.log", "incomplete\n"),
                           ("store.sha256", "0" * 64 + "  spo\n")):
            target = self.root / "invalid.json.gz"
            before = (root / file).read_bytes()
            (root / file).write_text(text)
            with self.subTest(file=file), self.assertRaises(ValueError):
                pack.main([str(target), "--baseline", str(root)])
            self.assertFalse(target.exists())
            (root / file).write_bytes(before)
