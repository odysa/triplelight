"""Synthetic runner frames. No engine, store, large source file or network is used."""

from contextlib import redirect_stdout
import gzip
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bench.vldb.wdbench import gap_attempts as attempts, gap_pack as pack, gap_provenance as proof, gap_reference
from audit_pack import encoded, ordered, parse
from owned_audit import lines
from prepare import digest, manifest, cases
import run

MANIFEST = b"RDFSNAP6\x1d\0" + bytes(range(160))
BIN = {name: digest(name.encode()) for name in proof.BINARIES}
STORE = {name: digest(name.encode()) for name in proof.STORE} | {"MANIFEST": digest(MANIFEST)}
CONFIG = dict(
    proof.FIXED,
    manifest_sha256=digest(MANIFEST),
    binaries={"ids": BIN["wdbench-ids"]},
    max_bytes=1 << 25,
    max_rows=100000,
    timeout_s=1.5,
    grace_s=0,
    memory_mib=1024,
    cache_mib=6144,
    timestamp="2026-12-19T03:00:00Z",
    rayon_num_threads="2",
    crj_anchor="resume",
)
GROUP = {"memory.max": 2 << 30, "memory.swap.max": 0, "memory.oom.group": 1}


def evidence(root):
    for name, mapping in [("store", STORE), ("bin", BIN), ("hdt", {"wdbench.hdt": CONFIG["source_hdt_sha256"]})]:
        (root / (name + ".sha256")).write_text(
            "".join(f"{value}  /private/path/{k}\n" for k, value in mapping.items())
        )
    for file, letter in [("worker.sha", "a"), ("importer.sha", "b")]:
        (root / file).write_text(letter * 40 + "\n")
    (root / "MANIFEST").write_bytes(MANIFEST)
    (root / "build.log").write_text("\n".join(proof.IMPORT) + "\nprivate note\n")
    (root / "verify.log").write_text("snapshot verified\nMANIFEST 170 bytes\n")


def frame(key, mode="ids", status="timeout", **fields):
    values = dict(mode=mode, case=key, start=1, wall_ns=12, status=status, reference="incomplete")
    values[mode + "_ns"] = 10
    values.update(fields)
    return values


class Audit(unittest.TestCase):
    def test_public_bags(self):
        bags, counts = proof.answers(None)
        self.assertEqual(len(bags), 1220)
        self.assertEqual(bags["multiple_bgps/139"][0], 0)
        self.assertNotIn("c2rpqs/526", bags)
        isolated, _ = proof.answers("isolated-v1")
        self.assertEqual(len(isolated), 1221)
        self.assertEqual(isolated["c2rpqs/526"][0], counts["c2rpqs/526"])

    def test_derived_import(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence(root)
            audit = proof.evidence(root)
            proof.bind_store(audit, CONFIG)
            (root / "verify.log").write_text("snapshot verified\nvalues 128 bytes\n")
            with self.assertRaisesRegex(ValueError, "six-file A store"):
                proof.evidence(root)
            evidence(root)
            for change in (
                dict(hdt={"wdbench.hdt": "a" * 64}),
                dict(manifest_hex=(MANIFEST[:-1] + b"x").hex()),
                dict(binaries=dict(BIN, **{"wdbench-ids": "c" * 64})),
                dict(verify_marker="unchecked"),
            ):
                with self.assertRaises(ValueError):
                    proof.bind_store(audit | change, CONFIG)
            for name in ("build.log", "verify.log", "importer.sha", "store.sha256", "bin.sha256"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    evidence(root)
                    (root / name).write_text("failed\n")
                    proof.evidence(root)

    def test_controls_and_sample_allowlist(self):
        cfg = dict(
            CONFIG,
            query_manifest_sha256=proof.SUPPORT["full_manifest_sha256"],
            boot_sha256="1" * 64,
            kernel_sha256="2" * 64,
            cgroup_v2=GROUP,
        )
        proof.check_controls(cfg)
        proof.check_controls(dict(cfg, physical={"chain": "paid-pivots", "product": "anchors", "sip": "auto"}))
        proof.check_controls(dict(cfg, physical={"sip": "off"}))
        for bad in (
            dict(dataset="fixture"),
            dict(cross_variant=0),
            dict(crj_anchor="bogus"),
            dict(physical={}),
            dict(physical=[]),
            dict(physical={"chain": "anchors"}),
            dict(physical={"product": "unknown"}),
            dict(physical={"sip": True}),
            dict(physical={"bogus": "auto"}),
            dict(cgroup_v2={**GROUP, "memory.swap.max": 1}),
            dict(query="x"),
            dict(max_rows=True),
        ):
            with self.assertRaises(ValueError):
                proof.check_controls(cfg | bad)
        row = frame("x", status="ok", reference="match", id_rows=2, typed=[2, "a" * 64], bytes=100)
        attempts.check_sample(row, CONFIG, row["typed"])
        for bad in (
            dict(wall_ns=9),
            dict(id_rows=True),
            dict(id_rows=3),
            dict(bytes=1 << 26),
            dict(typed=[True, "a" * 64]),
            dict(reference="mismatch"),
            dict(blank_nodes=1),
            dict(query="private"),
            dict(status="timeout"),
            dict(start=False),
        ):
            with self.assertRaises(ValueError):
                attempts.check_sample(row | bad, CONFIG, row["typed"])

    def test_missing_wrong_invalid_and_count_only(self):
        keys = [c.key for c in ordered("full")[:7]]
        bags = {k: [1, "a" * 64] for k in keys[:-1]}
        rows = [
            frame(keys[0], status="ok", reference="match", typed=bags[keys[0]], bytes=50, id_rows=1),
            frame(keys[1], status="ok", reference="mismatch", typed=[1, "b" * 64], bytes=50, id_rows=1),
            frame(keys[2], status="oversized_bytes", id_rows=1),
            frame(keys[3], status="oversized_rows", id_rows=100001),
            frame(keys[4], status="invalid_answer", id_rows=1, bytes=12),
            frame(keys[6], status="ok", reference="unverified", typed=[1, "c" * 64], bytes=50, id_rows=1),
        ]
        selected, modes = attempts.records(CONFIG, rows, bags)
        result = attempts.summary(modes["ids"], selected, bags, {k: 1 for k in bags})
        self.assertEqual(result["missing"], 2652)
        self.assertEqual(result["count_only"], {"agree": 1, "disagree": 1})
        self.assertEqual(result["typed_match"], 1)
        self.assertEqual(result["typed_unverified"], 1)
        self.assertEqual(result["wrong_cases"], [keys[1]])
        self.assertEqual(result["invalid_cases"], [keys[4]])
        for bad in (rows + rows[-1:], rows[::-1], [rows[0] | {"start": 2}], [rows[3] | {"id_rows": 10}]):
            with self.assertRaises(ValueError):
                attempts.records(CONFIG, bad, bags)

    def test_worker_ledger(self):
        key = ordered("full")[0].key
        gauges = dict.fromkeys(attempts.GAUGES, 1)
        delta = gauges | {k + "_delta": 0 for k in attempts.COUNTERS}
        snap = gauges | dict.fromkeys(attempts.COUNTERS, 0)
        config = dict(CONFIG, cgroup_v2=GROUP)
        row = frame(key, cgroup=delta)
        _, modes = attempts.records(config, [row], {})
        leaf = dict(
            mode="ids", start=1, reason="complete", worker_exit=-15, controls=GROUP, ready=snap, final=snap
        )
        self.assertTrue(attempts.workers(config, modes, [leaf]))
        self.assertFalse(attempts.workers(config, modes, []))
        with self.assertRaises(ValueError):
            attempts.workers(config, modes, [dict(leaf, final=dict(snap, oom_kill=1))])
        with self.assertRaises(ValueError):
            attempts.workers(config, modes, [dict(leaf, ready=dict(snap, peak_bytes=5))])

    def test_cross_mode(self):
        config = dict(CONFIG, binaries={"http": BIN["triplelight"], **CONFIG["binaries"]})
        key = ordered("full")[0].key
        rows = [frame(key, "http", http_status=503), frame(key, cross_mode="incomplete")]
        attempts.records(config, rows, {})
        rows[1]["cross_mode"] = "agree"
        with self.assertRaisesRegex(ValueError, "cross-mode"):
            attempts.records(config, rows, {})


@unittest.skipUnless(os.environ.get("WDBENCH"), "requires the pinned Queries/ checkout")
class Publication(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ref = self.root / "answers.json"
        self.output = self.root / "audit.json.gz"
        self.source = Path(os.environ["WDBENCH"])
        evidence(self.root)

    def fixture(self, isolated=False, exporter=gap_reference):
        if exporter is not None:
            exporter.export(self.source, self.ref, isolated)
        selected = cases(self.source, "full")
        receipt = dict(
            manifest(selected, "full"),
            **CONFIG,
            kernel="private kernel",
            boot="private boot",
            physical={"chain": "paid-pivots", "product": "anchors", "sip": "auto"},
        )
        if isolated:
            receipt.update(blank_node_check="isolated-v1", max_rows=2000000, max_bytes=1 << 29)
        bags = run.reference(self.ref, receipt)
        _, _, blanks = proof.reference_data(receipt.get("blank_node_check"), receipt["reference_sha256"])
        (self.root / "receipt.json").write_bytes(encoded(receipt))
        rows = {}
        for case in selected:
            key = case.key
            bag = bags.get(key)
            row = frame(key)
            if bag and bag[0] <= receipt["max_rows"]:
                row.update(status="ok", id_rows=bag[0], typed=bag, bytes=100 + bag[0], reference="match")
                if key in blanks:
                    row["blank_nodes"] = blanks[key]
            elif bag:
                row.update(status="oversized_rows", id_rows=bag[0])
            rows[key] = row
        (self.root / "samples.jsonl").write_bytes(lines(rows.values()))
        (self.root / "coverage.json").write_bytes(encoded(run.coverage(selected, {"ids": rows})))
        return list(rows.values())

    def publish(self):
        with redirect_stdout(StringIO()):
            return pack.main([str(self.root), str(self.ref), str(self.output), "--evidence", str(self.root)])

    def test_full_and_public_replay(self):
        self.fixture()
        self.assertEqual(self.publish(), 0)
        raw = self.output.read_bytes()
        public = gzip.decompress(raw)
        self.assertNotIn(b"private", public)
        self.assertNotIn(b"query_sha256", public)
        self.assertEqual(parse(public)["config"]["physical"]["chain"], "paid-pivots")
        self.assertEqual(pack.check(raw, digest(raw))["modes"]["ids"]["typed_match"], 1219)
        with self.assertRaises(FileExistsError):
            self.publish()
        with self.assertRaisesRegex(ValueError, "archive digest"):
            pack.check(raw, "0" * 64)
        for field in ("samples", "summary", "reference_sha256"):
            data = parse(public)
            if field == "summary":
                data[field]["modes"]["ids"]["typed_match"] += 1
            elif field == "samples":
                data[field][0]["wall_ns"] += 1
            else:
                data[field] = "a" * 64
            with self.assertRaises(ValueError):
                pack.check(gzip.compress(encoded(data)))

    def test_projected_reference(self):
        from bench.vldb.wdbench import gap_bindings

        self.fixture(exporter=gap_bindings)
        self.assertEqual(self.publish(), 0)
        summary = pack.check(self.output.read_bytes())["modes"]["ids"]
        self.assertEqual((summary["reference_cases"], summary["typed_match"]), (1223, 1222))

    @unittest.skipUnless(os.environ.get("WDBENCH_BLANK_PRIMARY"), "requires the sealed primary")
    def test_isolated_v3(self):
        from bench.vldb.wdbench import gap_bindings, gap_isolated

        base = self.root / "v2.json"
        gap_bindings.export(self.source, base, True)
        gap_isolated.export(self.source, Path(os.environ["WDBENCH_BLANK_PRIMARY"]), base, self.ref)
        rows = self.fixture(True, exporter=None)
        self.assertEqual(self.publish(), 0)
        summary = pack.check(self.output.read_bytes())["modes"]["ids"]
        self.assertEqual((summary["reference_cases"], summary["typed_match"]), (1249, 1249))
        next(r for r in rows if r["case"] == "multiple_bgps/450")["blank_nodes"] += 1
        (self.root / "samples.jsonl").write_bytes(lines(rows))
        with self.assertRaisesRegex(ValueError, "contradictory blank count"):
            pack.collect(self.root, self.ref, self.root)

    def test_isolated_and_interrupted(self):
        rows = self.fixture(True)
        report = pack.collect(self.root, self.ref, self.root)
        self.assertEqual(report["summary"]["modes"]["ids"]["typed_match"], 1221)
        (self.root / "samples.jsonl").write_bytes(lines(rows[:4]))
        self.assertEqual(self.publish(), 1)
        result = pack.check(self.output.read_bytes())
        self.assertEqual(result["modes"]["ids"]["missing"], 2654)
        self.assertEqual(result["issues"], ["ids.missing", "coverage"])

    def test_receipt_and_dispatch(self):
        rows = self.fixture()
        path = self.root / "receipt.json"
        receipt = parse(path.read_bytes())
        receipt.update(crj="auto", dispatch_log=True)
        path.write_bytes(encoded(receipt))
        (self.root / "crj.jsonl").write_bytes(lines(dict(id=r["case"], batches=[]) for r in rows))
        bound = {
            name: digest((self.root / name).read_bytes())
            for name in ("receipt.json", "samples.jsonl", "crj.jsonl")
        }
        (self.root / "crj-checksums.json").write_bytes(encoded(bound))
        report = pack.collect(self.root, self.ref, self.root)
        self.assertEqual(report["crj_sha256"], bound["crj.jsonl"])
        (self.root / "crj-checksums.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "diagnostic checksums"):
            pack.collect(self.root, self.ref, self.root)
        receipt["query_sha256"][rows[0]["case"]] = "1" * 64
        path.write_bytes(encoded(receipt))
        with self.assertRaises(ValueError):
            pack.collect(self.root, self.ref, self.root)
