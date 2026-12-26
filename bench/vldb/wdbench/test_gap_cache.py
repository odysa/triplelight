"""Small deterministic Linux residency fixtures for full-run replay."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bench.vldb.wdbench import gap_cache as cache
from audit_pack import encoded
from prepare import digest

UUID = "5964d812-71ec-4246-b465-74a78547badb"
BOOT = digest(UUID.encode())
MANIFEST = digest(b"synthetic")
FILES = {k: dict(bytes=170 if k == "MANIFEST" else 4097, pages=1 if k == "MANIFEST" else 2, resident=0)
         for k in sorted(cache.STORE)}


def observation(start, before):
    f = dict(FILES)
    if not before:
        f["spo"] = dict(f["spo"], resident=1)
    return dict(advise_requested=before, boot=digest((UUID + "\n").encode()), bytes_after_advice=0 if before else None,
                end_ns=start + 20, files=f, manifest_sha256=MANIFEST, observed_cold=before, observed_resident=False,
                page_size=4096, start_ns=start)


def fixture(start):
    pair = dict(before=observation(start, True), after=observation(start + 320, False), boot_sha256=BOOT, exit_code=0)
    return dict(config=dict(boot_sha256=BOOT, manifest_sha256=MANIFEST), samples=[dict(wall_ns=300)], residency=pair)


class Residency(unittest.TestCase):
    def test_private_binding_and_public_replay(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "run"
            root.mkdir()
            expected = fixture(10)
            (root / "receipt.json").write_bytes(encoded(dict(boot=UUID)))
            for event in ("before", "after"):
                root.with_suffix(f".{event}.json").write_bytes(encoded(expected["residency"][event]))
            root.with_suffix(".status").write_text("0\n")
            observed = cache.collect(root)
            self.assertNotIn(UUID.encode(), encoded(observed))
            self.assertEqual(observed, expected["residency"])
            self.assertEqual(cache.replay(expected), dict(
                exit_code=0, requested_cold=True, observed_cold=True, before_pages=0, after_pages=1, total_pages=11,
                page_size=4096, store_bytes=170 + 5 * 4097, interval_ns=300,
            ))
            (root / "receipt.json").write_bytes(encoded(dict(boot=UUID.upper())))
            with self.assertRaisesRegex(ValueError, "boot"):
                cache.collect(root)

    def test_malformed_page_observations(self):
        for fields in (
            dict(boot=BOOT), dict(manifest_sha256="f" * 64), dict(files={}), dict(page_size=100),
            dict(files=dict(FILES, spo=dict(FILES["spo"], resident=3))),
            dict(files=dict(FILES, spo=dict(FILES["spo"], resident=True))), dict(observed_cold=True),
            dict(observed_resident=True), dict(bytes_after_advice=0), dict(start_ns=329), dict(path="private"),
        ):
            data = fixture(10)
            data["residency"]["after"].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                cache.replay(data)

    def test_missing_incompatible_and_overlapping_cohorts(self):
        def run(start):
            record = fixture(start)
            record["summary"] = {"residency": cache.replay(record)}
            return record

        a, b = run(10), run(400)
        self.assertEqual(len(cache.cohort({"a": a, "b": b})), 2)
        self.assertEqual(cache.cohort({"a": {}, "b": {}}), {})
        for changed in ({}, a, run(20)):
            with self.assertRaises(ValueError):
                cache.cohort({"a": a, "b": changed})
        b["residency"]["before"].update(advise_requested=False, bytes_after_advice=None)
        with self.assertRaisesRegex(ValueError, "incompatible"):
            cache.cohort({"a": a, "b": b})
