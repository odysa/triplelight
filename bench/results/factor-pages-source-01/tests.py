"""Offline kit checks. The full history check is a separate, explicit command."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore as r


class SourceKit(unittest.TestCase):
    def test_patch_chain(self):
        catalog = r.catalog()
        versions = catalog["versions"]
        self.assertEqual(versions["mac-stock"]["manifest"], versions["base"]["manifest"])
        self.assertNotEqual(versions["mac-stock"]["tree"], versions["base"]["tree"])
        previous = versions["base"]["files"]
        for i, name in enumerate(r.STAGES[2:], 3):
            stage = versions[name]
            self.assertEqual(stage["patches"], list(r.STAGES[2:i]))
            diff = r.patch(name, versions)
            meta = stage["patch"]
            for prefix, count in [(b"diff --git ", "touched"), (b"new file mode ", "added"),
                                  (b"deleted file mode ", "removed")]:
                self.assertEqual(sum(s.startswith(prefix) for s in diff.splitlines()), meta[count])
            # Parse the patch without a repository, compiler or original source.
            with tempfile.TemporaryDirectory() as temp:
                names = r.git(temp, "apply", "--unidiff-zero", "--numstat", "-z", "-",
                              data=diff).split(b"\0")[:-1]
            self.assertEqual(len(names), meta["touched"])
            # The CLI regression test is in the full tree but outside the Linux export.
            previous += meta["added"] - meta["removed"]
            self.assertEqual(stage["files"], previous)
            self.assertFalse(any(s.startswith(b" ") for s in diff.splitlines()))

    def test_build_bindings(self):
        data = json.loads(r.pinned(r.HERE / "builds.json",
            "3379183a56678727df0f9e0d6aeacc49529dfc41c859fa194403ad5bef21c41b"))
        builds, runs = data["executables"], data["acquisitions"]
        self.assertEqual(len(builds), 7)
        for build in builds.values():
            self.assertIn(build["version"], r.STAGES)
            self.assertEqual(set(build["executables"]), {"http", "ids", "owned"})
            for h in build["executables"].values():
                self.assertRegex(h, r"^[0-9a-f]{64}$")
        layout = {
            "mac": ("mac-candidate", "mac-stock", 5),
            "linux-pilot": ("linux-candidate", "linux-base", 5),
            "linux-seven": ("linux-profile", "linux-base", 7),
            "linux-ten-pilot": ("linux-duo", None, 10),
            "linux-ten": ("linux-duo", None, 10),
        }
        self.assertEqual(set(runs), set(layout))
        for key, (trial, stock, n) in layout.items():
            expected = {"candidate": trial}
            if stock:
                expected["stock"] = stock
            self.assertEqual(runs[key]["builds"], expected)
            self.assertEqual(len(set(runs[key]["arms"])), n)
            self.assertTrue(set(expected.values()) <= set(builds))

    def test_source_mutations(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            file = root / "example"
            file.write_bytes(b"example\n")
            data = (r.digest(file.read_bytes()) + "  example\n").encode()
            spec = {"files": 1, "manifest": r.digest(data)}
            self.assertEqual(r.manifest(root, ["example"], spec), data)
            for names in ([], ["example", "example"]):
                with self.assertRaises(ValueError):
                    r.manifest(root, names, spec)
            file.write_bytes(b"modified\n")
            with self.assertRaises(ValueError):
                r.manifest(root, ["example"], spec)
            with self.assertRaises(ValueError):
                r.pinned(file, r.digest(b"example\n"))

    def test_mislabeled_receipt(self):
        book = r.catalog()
        item = book["versions"]["candidate"]
        parent = book["parents"][item["parent"]]
        with self.assertRaises(ValueError):
            r.receipts("candidate", item, parent, b"wrong inventory\n")
        versions = book["versions"]
        versions["candidate"]["patch"]["sha256"] = versions["duo"]["patch"]["sha256"]
        with self.assertRaises(ValueError):
            r.patch("candidate", versions)


if __name__ == "__main__":
    unittest.main()
