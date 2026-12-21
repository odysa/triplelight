"""Raw, compressed and altered input cases for the receipt verification interface."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .role_archive import FIELDS
from .role_panels import load, prior
from .role_prices import digest
from .role_support_native import read


class CompressedPanels(unittest.TestCase):
    def test_old_control(self):
        controls = prior()
        panel = controls / "one" / "role-skew"
        self.assertEqual(len(read(panel / "plan.json")["jobs"]), 12)
        self.assertEqual(read(panel / "9" / "stdout")["mass"], "1504")

    def test_checksums_inventory_and_bytes(self):
        files = {"plan.json": json.dumps(dict(jobs=[["Meeting", "Marks"]]))}
        files.update({f"0/{f}": "ok\n" for f in FIELDS})
        body = gzip.compress(json.dumps(dict(schema="role-receipts-v1", files=files)).encode())
        totals = dict(bytes=len(body), files=len(files), jobs=1)
        meta = dict(totals, sha256=digest(body))
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            panel = folder / "one.json.gz"
            panel.write_bytes(body)
            index = folder / "index.json"
            archive = dict(schema="role-index-v1", panels={panel.name: meta}, totals=totals)
            manifest = json.dumps(archive).encode()
            index.write_bytes(manifest)
            pin = digest(manifest)
            view = load(folder, pin, {"one"})
            self.assertEqual((view / "one" / "0" / "stdout").read_bytes(), b"ok\n")
            with self.assertRaisesRegex(ValueError, "unregistered"):
                load(folder, pin, {"one", "two"})
            with self.assertRaisesRegex(ValueError, "checksum"):
                load(folder, digest(body), {"one"})
            panel.write_bytes(body + b"\n")
            with self.assertRaisesRegex(ValueError, "panel bytes"):
                load(folder, pin, {"one"})


if __name__ == "__main__":
    unittest.main()
