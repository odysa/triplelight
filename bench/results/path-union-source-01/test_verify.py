"""Small offline checks. No Git history or acquired runs are needed."""

import argparse
from copy import deepcopy
import json
import lzma
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import history
import overlay
import verify

BAD = (ValueError, KeyError, IndexError, lzma.LZMAError)


class TestSource(unittest.TestCase):
    def test_stale_final_and_initial_bytes(self):
        key = next(iter(final))
        with self.assertRaisesRegex(ValueError, "final input"):
            verify.rebuild(final | {key: final[key] + b" "}, sources, archive)
        stale = dict(trees["stock"])
        stale.pop(next(iter(stale)))
        with self.assertRaisesRegex(ValueError, "stock reverse"):
            verify.rebuild(final, sources, archive, stale)

    def test_input_and_output_pins(self):
        with self.assertRaisesRegex(ValueError, "source dictionary"):
            verify.rebuild(final, sources, archive + b"!")
        for name, value in (("added", 1), ("changed", 3), ("patch_bytes", 0),
                            ("overlay_sha256", "0" * 64), ("patch_sha256", "0" * 64)):
            bad = deepcopy(sources)
            bad["variants"]["real"][name] = value
            with self.subTest(field=name), self.assertRaises(ValueError):
                verify.rebuild(final, bad, archive)

    def test_dictionary(self):
        data = json.loads(lzma.decompress(archive))
        for token in (False, -1, 10**9, "deleted\n"):
            data["diffs"]["real"][0] = token
            with self.subTest(token=token), self.assertRaises(BAD):
                overlay.decode(final, lzma.compress(json.dumps(data).encode()), sources["variants"])
        for bad in (archive[:-8], archive + archive):
            with self.assertRaises(BAD):
                overlay.decode(final, bad, sources["variants"])

    def test_no_fuzzy_patch(self):
        patch = patches["real"]
        cases = [(b" 100644", b" 100755"), (b"@@ -3,6", b"@@ -4,6"),
                 (b"diff --git a/crates/", b"diff --git a/../../"),
                 (b"index 4304f4535", b"index 0304f4535"),
                 (b"--- /dev/null", b"--- /dev/wrong")]
        for a, b in cases:
            self.assertIn(a, patch)
            with self.subTest(before=a), self.assertRaises(BAD):
                overlay.apply(trees["stock"], patch.replace(a, b, 1), final)
        with self.assertRaises(BAD):
            overlay.apply(trees["stock"], patch + patch, final)
        with self.assertRaises(BAD):
            overlay.apply(trees["stock"], patch, final, reverse=True)

    def test_assignment(self):
        verify.check_builds(ledger["studies"], sources)
        verify.check_selectors(ledger, trees)
        altered = deepcopy(ledger)
        altered["studies"]["adaptive"]["builds"]["stock"]["ids"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "stock programs"):
            verify.check_builds(altered["studies"], sources)
        for role, mode in (("S", "packed"), ("I", "invented"), ("K", "survey")):
            bad = deepcopy(ledger)
            bad["selector"][role] = mode
            with self.subTest(role=role), self.assertRaises(ValueError):
                verify.check_selectors(bad, trees)

    def test_fresh_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                history.write(root / "unsafe", {"../bad": b"x"}, {}, None)
            self.assertFalse((root / "unsafe").exists())
            selected = root / "out"
            new = {"sub/a": b"a\n"}
            history.write(selected, new, {}, b"sample\n")
            self.assertEqual((selected / "inputs.sha256").read_bytes(), overlay.manifest(new))
            with self.assertRaises(FileExistsError):
                history.write(selected, {"sub/a": b"replacement"}, {}, None)
            self.assertEqual((selected / "tree/sub/a").read_bytes(), b"a\n")

    def test_release(self):
        study = ledger["studies"]["span"]
        data = {f"{prefix}/release/{name}": study["builds"][slot][api]
                for prefix, slot in (("base", "stock"), ("patch", "patch"))
                for api, name in evidence.PROGRAMS.items()}
        data["base/release/triplelight"] = data["patch/release/triplelight"]
        bad = "".join(f"{h}  {p}\n" for p, h in data.items()).encode()
        with self.assertRaisesRegex(ValueError, "program digest"):
            evidence.release(bad, study | {"release": overlay.digest(bad)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final", type=Path, required=True)
    args, extra = parser.parse_known_args()
    sources, ledger = verify.packet()
    final = verify.final_files(args.final, sources)
    archive = (verify.HERE / "revisions.xz").read_bytes()
    trees, patches = verify.rebuild(final, sources, archive)
    unittest.main(argv=[sys.argv[0], *extra])
