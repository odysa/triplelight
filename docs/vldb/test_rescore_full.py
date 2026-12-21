"""Published receipt checks and synthetic boundary cases for the full WDBench replay."""

from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest

from . import full_logs as logs
from . import rescore_full as replay
from .rescore import RESULTS, anchor_inputs, reference

from prepare import digest
from test_owned_campaign import fixture, seal


class FullReplay(unittest.TestCase):
    def test_published(self):
        jena = reference("full")
        earlier = anchor_inputs()[0]["answers"]
        lookup = {k: ("jena" if k in jena else "hdt", v) for k, v in (jena | earlier).items()}
        catalog = dict(ordinary=["jena", "hdt"], blank_526={"rows": 1193507})
        runs = {k: (i, rows) for k, i, rows in logs.runs(RESULTS / "crj-corpus", False)}
        for tag in ("full-crjmain-http-base", "full-crj1-ids-meeting", "full-crjobserve-ids-observe"):
            info, attempts = runs[tag]
            self.assertEqual(info["diagnostic"], "observe" in tag)
            result = replay.score(attempts, lookup, catalog)
            self.assertEqual(result["attempts"], 2658)
            self.assertEqual(result["typed"]["queries"], 1211)
            self.assertEqual(result["matched"]["queries"], 1073)
            self.assertEqual(result["matched"]["rows"], 8223793)
            self.assertEqual(len(result["no_reference"]), 138)
            self.assertEqual(result["incomplete"]["unsupported_bnode"], 44)
            self.assertEqual(result["challenges"][replay.BLANK]["bag"], "unchecked")
            self.assertEqual(result["count_only"]["agree"].get(replay.BLANK), None if "http" in tag else 1193507)
            self.assertFalse(result["count_only"]["disagree"] or result["mismatches"])

    def test_score_retains_disagreements(self):
        lookup = {replay.WEIGHTED: ("tail", [3, "x"]), "k": ("tail", [2, "y"])}
        inventory = dict(ordinary=["tail"], blank_526={"rows": 1193507})
        rows = [logs.Attempt(replay.WEIGHTED, [3, "x"], 3, 20, 9),
                logs.Attempt("k", [2, "z"], 2, 50, 40),
                logs.Attempt(replay.BLANK, "oversized_rows", 1193506, 2, None),
                logs.Attempt("other", [1, "z"], 1, 40, 30)]
        r = replay.score(rows, lookup, inventory)
        self.assertEqual(r["assigned_wall_ns"], 112)
        self.assertEqual(r["matched"]["clock_ns"]["p95"], 9)
        self.assertEqual(r["typed"]["clock_ns"]["p95"], 40)
        self.assertEqual(r["matched_by_source"]["tail"], dict(queries=1, rows=3))
        self.assertEqual(set(r["no_reference"]), {"other"})
        self.assertEqual(set(r["mismatches"]), {"k"})
        self.assertEqual(set(r["count_only"]["disagree"]), {replay.BLANK})
        self.assertEqual(r["challenges"][replay.WEIGHTED]["bag"], "match")

    def test_size_requires_completed_embedded_response(self):
        row = dict(owned_rows=1193507, status="oversized_rows")
        self.assertIsNone(logs.completed_size("http", row, 100000))
        self.assertEqual(logs.completed_size("owned", row, 100000), row["owned_rows"])
        self.assertIsNone(logs.completed_size("owned", dict(row, aborted=True), 100000))
        with self.assertRaises(ValueError):
            logs.completed_size("ids", dict(id_rows=7, status="oversized_rows"), 100000)
        blanks = dict(status="unsupported_bnode", owned_rows=2, bytes=29)
        self.assertEqual(logs.completed_size("owned", blanks, 100000), 2)

    def test_selection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            main = root / "crj"
            release = root / "wd1" / ("wdrel-" + "b" * 24)
            main.mkdir()
            release.mkdir(parents=True)
            for name in ("gate-crj1-both-meeting.verified", "full-crj1-ids-reverse.tar.gz",
                         "labels-crj467-domain3-ids.verified", "timing-crjmain-crj1-http.verified",
                         "full-crj1-ids-paired.verified"):
                (main / name).touch()
            (release / "full-owned-integrated.verified").touch()
            (release / "bound7-http-mirror.verified").touch()
            (release.parent / "owned1-full-owned-base.verified").touch()
            (release.parent / "full-fresh1-http-base.verified").touch()
            self.assertEqual({tag for _, tag, _ in logs.candidates(root, True)},
                             {"full-owned-integrated", "owned1-full-owned-base", "full-fresh1-http-base",
                              "full-crj1-ids-paired"})
            for policy in ("base", "integrated"):
                logs.crj.identity("full-fresh1-ids-" + policy)
            with self.assertRaises(ValueError):
                logs.crj.identity("full-fresh1-ids-paired")

    def test_transfer_binds_nested_files(self):
        job = fixture()
        tag = "test"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            tagdir = root / tag
            for name, value in seal(job).items():
                file = tagdir / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(value)
            marker = root / f"{tag}.verified"

            def pack():
                archive = marker.with_suffix(".tar.gz")
                with tarfile.open(archive, "w:gz") as out:
                    out.add(tagdir, arcname=tag)
                marker.write_text(digest(archive.read_bytes()) + "\n")

            pack()
            logs.transfer(marker, job)
            marker.write_text("0" * 64 + "\n")
            with self.assertRaisesRegex(ValueError, "transfer digest"):
                logs.transfer(marker, job)
            (tagdir / "worker-0" / "cgroups.jsonl").write_text("{}\n")
            pack()
            with self.assertRaisesRegex(ValueError, "unexpected member"):
                logs.transfer(marker, job)

    def test_local_worker_identities(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp)
            root = source / "large" / "wd1"
            root.mkdir(parents=True)
            build = source / "fresh1"
            build.mkdir()
            (build / "triplelight").write_bytes(b"http")
            (build / "wdbench-ids").write_bytes(b"ids")
            archive = source / "fresh1.tar.gz"
            with tarfile.open(archive, "w:gz") as out:
                out.add(build, arcname="fresh1")
            (source / "wd1-install").write_bytes(b"script")
            (source / "fresh1.ready").write_text("a" * 40 + " " + digest(archive.read_bytes()))
            ready = root / "fresh1.ready"
            ready.write_text(" ".join(map(digest, (b"script", b"http", b"ids"))))
            build = logs.local_install(root, "fresh1")
            self.assertEqual(build["workers"], {"ids": digest(b"ids"), "http": digest(b"http")})
            ready.write_text(" ".join(map(digest, (b"script", b"ids", b"http"))))
            with self.assertRaisesRegex(ValueError, "changed local worker"):
                logs.local_install(root, "fresh1")


if __name__ == "__main__":
    unittest.main()
