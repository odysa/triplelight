"""Ensure the reproduction harness cannot silently reuse a different storage crate."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from adaptive_builds import fresh_build
from adaptive_report import gated_replay


class RebuildTests(unittest.TestCase):
    def test_rejects_different_or_missing_v5_control(self):
        data = Path(__file__).resolve().parents[2] / "docs/adaptive-frames-v1"
        with (data / "builds.jsonl").open() as source:
            builds = list(map(json.loads, source))
        with gzip.open(data / "gated-builds.jsonl.gz", "rt") as source:
            gated = list(map(json.loads, source))
        receipt = json.loads((data / "gated-build.json").read_bytes())
        self.assertEqual(gated_replay(builds, gated, receipt)["fast_v5"], 12)
        target = next(i for i, r in enumerate(gated) if r["fast_v5"] == 1)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            gated_replay(builds, gated[:target] + gated[target+1:], receipt)
        with self.assertRaisesRegex(ValueError, "missing fresh"):
            gated_replay(builds, gated, dict(receipt, compiled=["triplelight"]))
        gated[target]["files"]["spo"]["sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "V5 controls"):
            gated_replay(builds, gated, receipt)

    def test_requires_compilation_in_this_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "triplelight"
            binary.write_bytes(b"verified candidate")
            storage = dict(name="triplelight_storage", kind=["lib"],
                           src_path=str(root / "crates/triplelight-storage/src/lib.rs"))
            cli = dict(name="triplelight", kind=["bin"], src_path=str(root / "src/bin/triplelight.rs"))
            events = [dict(reason="compiler-artifact", target=storage, fresh=False),
                      dict(reason="compiler-artifact", target=cli, executable=str(binary), fresh=False),
                      dict(reason="build-finished", success=True)]
            info = fresh_build(events, root, binary)
            self.assertEqual(info["compiled"], ["triplelight", "triplelight_storage"])
            for i in (0, 1):
                changed = deepcopy(events)
                changed[i]["fresh"] = True
                with self.assertRaisesRegex(ValueError, "cached"):
                    fresh_build(changed, root, binary)
            with self.assertRaisesRegex(ValueError, "target"):
                fresh_build(events, root / "other", binary)
            with self.assertRaisesRegex(ValueError, "missing storage"):
                fresh_build(events[1:], root, binary)
            with self.assertRaisesRegex(ValueError, "missing storage"):
                fresh_build(events[:-1], root, binary)
            other = root / "substituted"
            other.write_bytes(b"earlier compilation")
            with self.assertRaisesRegex(ValueError, "different release"):
                fresh_build(events, root, other)
