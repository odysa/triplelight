"""Synthetic receipts only. These tests never run a benchmark or touch graph data."""

import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit as a
import prepare as p


def stage(base, order, files, console):
    source = a.REORDER.get(order, order)
    obj = order.replace("P", "")[0] == "O"
    fixed = order in a.FOLDED
    last = order.endswith("P")
    label = "verify-" + order
    suite = Path("/synthetic/box/check655")
    graph = Path("/synthetic/machine/v5")
    roles = a.roles(order)
    files[label + ".plan"] = a.wire(dict(label=label, cache=base.cache(order), deadline=3450,
                                         commands=p.commands(suite, graph, order)))
    checksum = base.streams[order] if fixed else a.sha(order.encode())
    match = dict(bytes=a.EMITTED, sha256=checksum)
    witness = dict(order=order, match=match, input_order=source, duration_ns=11_000_000_000,
                   reference="hash of verified V5 stream" if fixed else "bytewise")
    files[label + ".verification"] = a.wire(witness)
    processes = [dict(arm=i, returncode=0, rss=4096, user=0.2, sys=0.1, min=1, maj=0,
                      inblk=1, outblk=0) for i in range(len(roles))]
    files[label + ".usage"] = a.wire(dict(arm=label, elapsed_ns=witness["duration_ns"],
                                         processes=processes, match=match, samples=1,
                                         scratch_sampled=0, scratch_end=0))
    if not fixed:
        feed = dict(order=source, ok=True, graph_rows=a.N, rows=a.N, bytes=a.EMITTED, cache_mib=64,
                    batches=300_000, elapsed_ns=400, predicates={}, predicate_checksum_rows=0,
                    largest_predicate=None, predicate_count=0, scanned_rows=a.N, checksum_rows=a.N,
                    sha256=a.sha(source.encode()), manifest_sha256=base.files["MANIFEST"]["sha256"],
                    version="v5-fullfeed-01", scope="full", **base.selected, **base.canonical)
        files[label + "-0.err"] = a.wire(feed)
    if order in a.REORDER:
        spill = 40_000_000 * 16 if obj else 0
        sorter = dict(ok=True, version="reorder-01", source_order=source, order=order,
                      rows=a.N, checksum_rows=a.N, bytes=a.EMITTED, elapsed_ns=200,
                      groups=80_000_000 if obj else 200_000_000, ordered_groups=50,
                      max_degree=40_000_000 if obj else 12500, spilled_groups=int(obj),
                      peak_buffer_bytes=(512 << 20) if obj else 16 * 16384,
                      spill_bytes=spill, peak_spill_bytes=spill, **base.canonical)
        files[label + "-1.err"] = a.wire(sorter)
    anchors = 369686747 if obj else 825288511
    peak = (400 if last else 1) if obj else (12500 if last else 8307)
    reader = dict(ok=True, command="all", order=order, mode="winner", aligned=True, rows=a.N,
                  predicates=a.P, bytes=a.EMITTED, container_bytes=a.CONTAINER, open_ns=100,
                  scan_ns=200, elapsed_ns=300, work_bytes=8100000000, peak_unresolved=peak,
                  peak_cursors=1 if fixed else a.P, runs=anchors if obj else a.N,
                  pushes=0 if fixed else anchors, moves=0, bypass=anchors if last else 0)
    files[f"{label}-{len(roles)-1}.err"] = a.wire(reader)
    console.extend([f"{label} cold verified True 22:57:11",
                    f"{label} 11.0 {[(0,4096)]*len(roles)}",
                    f"verified {order} {a.EMITTED} {checksum} 100 200"])
    return witness


def seal(root, files):
    directory = root / "six01"
    for name, data in files.items():
        (directory / name).write_bytes(data)
    manifest = a.manifest({name: a.sha(v) for name, v in files.items()})
    (root / "six01-CAPTURE").write_bytes(manifest)
    return a.sha(manifest)


def fixture(root, base):
    (root / "six01").mkdir()
    (root / "whole01").mkdir()
    build = {}
    for program, count in (("all", 64), ("reorder", 5)):
        build[program] = a.sha(program.encode())
        for step in ("build", "suite", "test"):
            build[program + "-" + step + ".rc"] = a.sha(b"0\n")
            build[program + "-" + step + ".err"] = a.sha(b"")
        key = program + "-test.log"
        data = ("test sample ... ok\n" * count +
                f"test result: ok. {count} passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;\n")
        build[key] = a.sha(data.encode())
        (root / key).write_text(data)
    record = "".join(f"{v}  {k}\n" for k, v in build.items()).encode()
    (root / "RECORD").write_bytes(record)
    inputs = dict(snapshot={k: [v["size"], 1, 2, 3, 4] for k, v in base.files.items()},
                  boot={"sha256": a.sha(b"synthetic machine")}, feed={"sha256": base.provenance["feed_binary"]},
                  verify={"sha256": a.DEPENDENCIES["feed/verify.py"]},
                  proof={"sha256": base.provenance["calibration"]})
    previous = a.wire(dict(inputs=inputs))
    listing = f"{a.sha(previous)}  ./plan.json\n".encode()
    (root / "whole01/plan.json").write_bytes(previous)
    (root / "whole01-CAPTURE").write_bytes(listing)
    base.previous = a.sha(listing)
    code = (a.ROOT / "capture.py").read_bytes()
    inputs.update(rect=dict(sha256=build["all"], bytes=1),
                  sort=dict(sha256=build["reorder"], bytes=1),
                  bench=dict(sha256=a.DRIVER, bytes=len(code)))
    files = {"capture.py": code, "exp.err": b"", "exp.rc": b"0\n",
             "plan.json": a.wire(dict(inputs=inputs, n=a.N, scope="whole", limits=a.LIMITS,
                                      mem=[a.AS, a.AS]))}
    console = []
    entries = [stage(base, order, files, console) for order in a.ORDERS]
    files["summary.json"] = a.wire(dict(input_sha=a.IMAGE, rows=a.N, streams=entries))
    files["exp.log"] = ("\n".join(console) + "\n").encode()
    return files, a.sha(record)


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = a.Baseline(PRIOR)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.files, self.record = fixture(self.root, self.base)
        self.out = self.root / "public"

    def run_capture(self, digest=None):
        return p.project(self.root, self.root, self.base, self.record,
                         digest or seal(self.root, self.files), self.out, historical=False)

    def test_roundtrip(self):
        self.assertTrue(self.run_capture())
        summary = a.verify(self.base, self.out, historical=False)
        with self.assertRaisesRegex(ValueError, "foreign release"):
            a.verify(self.base, self.out)
        self.assertEqual([x["order"] for x in summary["streams"]], list(a.ORDERS))
        data = (self.out / "receipts.json").read_bytes()
        self.assertNotIn(b"synthetic", data)
        self.assertNotIn(a.sha(b"synthetic machine").encode(), data)
        self.assertEqual(len((self.out / "streams.csv").read_bytes().splitlines()), 7)
        self.assertEqual(len((self.out / "resources.csv").read_bytes().splitlines()), 13)
        self.assertEqual(len((self.out / "reader.csv").read_bytes().splitlines()), 7)
        (self.out / "resources.csv").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "table mismatch"):
            a.verify(self.base, self.out, historical=False)

    def test_archive(self):
        path = self.root / "sample.tar.gz"
        names = ["receipt", "directory/second"]
        expected = {name: a.sha(name.encode()) for name in names}
        for case in ("valid", "duplicate", "missing", "extra", "symlink", "content", "order"):
            with self.subTest(case=case):
                listed = {"duplicate": [names[0]] * 2, "missing": names[:1],
                          "extra": names + ["third"], "order": names[::-1]}.get(case, names)
                with tarfile.open(path, "w:gz") as bundle:
                    for name in listed:
                        item = tarfile.TarInfo(name)
                        if case == "symlink":
                            item.type = tarfile.SYMTYPE
                            item.linkname = "untrusted"
                            bundle.addfile(item)
                        else:
                            payload = b"wrong" if case == "content" else name.encode()
                            item.size = len(payload)
                            bundle.addfile(item, io.BytesIO(payload))
                if case == "valid":
                    p.archive_members(path, expected)
                else:
                    with self.assertRaises(ValueError):
                        p.archive_members(path, expected)

    def test_corruption(self):
        capture = seal(self.root, self.files)
        (self.root / "six01/verify-SPO.usage").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.run_capture(capture)
        self.assertFalse(self.out.exists())

    def test_semantics(self):
        changes = (
            ("verify-SOP.plan", b'"--as=2147483648:2147483648"', b'"--as=1:1"'),
            ("verify-PSO.plan", b'"resident":0', b'"resident":1'),
            ("verify-OPS-0.err", b'"order":"OSP"', b'"order":"SPO"'),
            ("verify-SOP-0.err", a.sha(b"SPO").encode(), a.sha(b"alias").encode()),
            ("verify-OPS-1.err", b'"spill_bytes":640000000', b'"spill_bytes":0'),
            ("verify-SOP-1.err", b'"max_degree":12500', b'"max_degree":12501'),
            ("verify-SOP-2.err", b'"mode":"winner"', b'"mode":"heap"'),
            ("verify-OPS-2.err", b'"aligned":true', b'"aligned":1'),
            ("verify-OPS-2.err", b'"runs":369686747', b'"runs":369686746'),
            ("verify-POS-0.err", b'"open_ns":100', b'"open_ns":101'),
            ("verify-POS.usage", b'"returncode":0', b'"returncode":false'),
            ("verify-SPO.usage", b'"bytes":30085627152', b'"bytes":30085627151'),
            ("verify-SOP.usage", b'"rss":4096', b'"rss":4097'),
            ("verify-OSP.usage", b'"user":0.2', b'"user":NaN'),
            ("verify-SPO.usage", b'"maj":0', b'"maj":0,"maj":0'),
            ("verify-POS.usage", self.base.streams["POS"].encode(), self.base.streams["PSO"].encode()),
            ("verify-POS.verification", b"hash of verified V5 stream", b"bytewise"),
            ("summary.json", b'"order":"OPS"', b'"order":"OSP"'),
            ("exp.log", b"11.0", b"11.1"),
            ("plan.json", b'"scope":"whole"', b'"scope":"smoke"'),
        )
        for key, old, new in changes:
            with self.subTest(key=key, changed=old):
                content = self.files[key]
                self.assertIn(old, content)
                self.files[key] = content.replace(old, new, 1)
                with self.assertRaises(ValueError):
                    self.run_capture()
                self.assertFalse(self.out.exists())
                self.files[key] = content

    def test_missing(self):
        del self.files["verify-OPS.verification"]
        with self.assertRaises(ValueError):
            self.run_capture()

    def test_unsafe(self):
        outside = b"0" * 64 + b"  ../identity\n"
        (self.root / "bad").write_bytes(outside)
        with self.assertRaises(ValueError):
            p.index(self.root / "bad", a.sha(outside))

    def test_partial(self):
        self.files = {k: v for k, v in self.files.items()
                      if not k.startswith(("summary", "verify-P", "verify-OPS."))}
        self.files["exp.rc"] = b"1\n"
        self.files["exp.err"] = b"/private/machine/hidden\nRuntimeError: output mismatch near 42\n"
        self.assertFalse(self.run_capture())
        packet = a.read(self.out / "failure.json")
        self.assertEqual(packet["matching_prefix_bytes"], 42)
        self.assertNotIn(b"private", a.wire(packet))
        self.assertEqual(packet["usage"]["SOP"]["codes"], [0, 0, 0])
        self.assertFalse((self.out / "streams.csv").exists())


if __name__ == "__main__":
    PRIOR = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else a.PRIOR
    unittest.main()
