"""CRJ attribution must cover even the rows that fail before a path operator."""
import io
import json
from types import SimpleNamespace
import unittest

import dispatch
from test_protocol import Fixture


def record(**fields):
    item = dict.fromkeys(dispatch.COUNTERS, 0)
    item.update(v=1, strategy="observe", reason="fixed", eligible=False, plus=True,
                inverse=False, fallback=False)
    item.update(fields)
    return json.dumps(item).encode() + b"\n"


class Dispatch(Fixture):
    def test_bind_both_receipts_and_skip_earlier_failures(self):
        args = SimpleNamespace(output=self.root, crj="observe", dispatch_log=True)
        for name in ("receipt.json", "samples.jsonl"):
            (self.root / name).write_text("{}\n")
        with dispatch.capture(args) as done:
            done("fixture/1")
            path = args.dispatch_path
            with path.open("ab") as stream:
                stream.write(record(rows=2) + record(rows=3))
            done("fixture/2")
            done("fixture/3")
            with path.open("ab") as stream:
                stream.write(record(rows=1))
            done("fixture/4")
        self.assertFalse(path.exists())
        items = list(map(json.loads, (self.root / "crj.jsonl").read_bytes().splitlines()))
        self.assertEqual([row["id"] for row in items], [f"fixture/{i}" for i in range(1, 5)])
        self.assertEqual([[b["rows"] for b in row["batches"]] for row in items], [[], [2, 3], [], [1]])
        summed = json.loads((self.root / "crj-checksums.json").read_text())
        self.assertEqual(set(summed), {"receipt.json", "samples.jsonl", "crj.jsonl"})
        for name, digest in summed.items():
            self.assertEqual(digest, dispatch.checksum(self.root / name))

    def test_bad_counters_policy_and_truncated_log(self):
        for value in [record(events=-1), record(events=True), record(eligible=1),
                      record(strategy="paired"), record()[:-1]]:
            with self.assertRaises(ValueError):
                list(dispatch.batches(io.BytesIO(value), "observe"))

    def test_timed_run_creates_no_sidecar(self):
        args = SimpleNamespace(output=self.root, crj="paired", dispatch_log=False)
        with dispatch.capture(args) as done:
            self.assertIsNone(done)
        self.assertFalse(hasattr(args, "dispatch_path"))
        self.assertFalse((self.root / "crj.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
