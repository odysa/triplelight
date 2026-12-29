"""Exercise source pins, the HTTPS bijection and safe driver restoration."""

import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore
from verify import REGISTRATIONS, recover


class RestoreTests(unittest.TestCase):
    def test_only_specified_files_change(self):
        for pair in restore.KITS:
            old = restore.original(results, pair)
            new = restore.update(pair, old)
            changed = {key for key in old if old[key] != new[key]}
            profile = "fan" if pair == "KG" else "nested"
            self.assertEqual(changed, set(restore.edits(profile)))
            self.assertNotIn(b"urn:", b"".join(new.values()))

    def test_forecast_and_arm_mutations(self):
        files = restore.original(results, "GH")
        for name in ("binding.py", "predictions.json", "report.py"):
            altered = files | {name: files[name] + b" "}
            with self.assertRaisesRegex(ValueError, "historical"):
                restore.update("GH", altered)
        with self.assertRaisesRegex(ValueError, "historical"):
            restore.update("GE", files)

    def test_inverse(self):
        raw = b"<urn:a:a> <urn:b:01:p> <urn:b:01:0042> .\n"
        rules = restore.prefixes("nested")
        updated = restore.rewrite(raw, rules)
        self.assertEqual(recover(updated * 4096, "nested"), restore.digest(raw * 4096))
        with self.assertRaisesRegex(ValueError, "collision"):
            recover(raw + updated, "nested")
        with self.assertRaisesRegex(ValueError, "colliding"):
            restore.rewrite(raw + updated, rules)

    def test_measurement_links(self):
        root = results / "path-union-https-01"
        if not root.exists():
            self.skipTest("optional measurement packet absent")
        pins = json.loads(restore.checked(restore.HERE / "registrations.json", REGISTRATIONS))
        for pair, item in pins.items():
            rec = json.loads((root / pair / "record.json").read_bytes())
            self.assertEqual(rec["kit"], restore.KITS[pair][1])
            for name in ("seal", "receipt", "report"):
                self.assertEqual(rec[name], item[name])
            for key in ("plan", "portable"):
                self.assertEqual({k: v[key] for k, v in rec["profiles"].items()}, item[key])

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "trial"
            restore.restore(results, out)
            with self.assertRaises(FileExistsError):
                restore.restore(results, out)
            for pair, pins in restore.KITS.items():
                restore.checked(out / pair / "SHA256SUMS", pins[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=restore.HERE.parent)
    parser.add_argument("--tests", action="store_true", help="handled by verify.py")
    results = parser.parse_args().results
    unittest.main(argv=[sys.argv[0]])
