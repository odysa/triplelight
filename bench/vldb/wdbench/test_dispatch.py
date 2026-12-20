"""CRJ attribution must cover even the rows that fail before a path operator."""
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import dispatch
from worker import worker_env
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

    def test_private_replay_controls_are_isolated_per_worker(self):
        inherited = {"TL_CRJ": "forward", "TL_CRJ_TRACE": "old", "TL_CRJ_STRIP": "60",
                     "TL_CRJ_STRIP_RETIRE": "1", "TRIPLELIGHT_PORT": "5000", "RAYON_NUM_THREADS": "2"}
        args = SimpleNamespace(crj="paired", factor="two", strip=3, trace_factor_path=self.root / "weights")
        with patch.dict("os.environ", inherited, clear=True):
            baseline = {"RAYON_NUM_THREADS": "2"}
            self.assertEqual(worker_env(SimpleNamespace()), baseline)
            timed = dict(baseline, TL_CRJ="paired", TL_CRJ_FACTOR="two", TL_CRJ_STRIP="3")
            self.assertEqual(worker_env(args), timed)
            args.trace_path = self.root / "trace"
            args.strip_retire = True
            self.assertEqual(worker_env(args), dict(timed, TL_CRJ_TRACE=str(args.trace_path),
                                                    TL_CRJ_TRACE_FACTORS=str(args.trace_factor_path),
                                                    TL_CRJ_STRIP_RETIRE="1"))
            for slots in (0, 1, True, "4"):
                args.strip = slots
                with self.assertRaises(ValueError):
                    worker_env(args)

    def test_open_controls_cannot_leak_between_workers(self):
        with patch.dict("os.environ", {"TL_CRJ_OPEN": "old", "TL_CRJ_OPEN_LOG": "old"}, clear=True):
            self.assertEqual(worker_env(SimpleNamespace()), {})
            args = SimpleNamespace(crj="meeting", open="lazy")
            timed = dict(TL_CRJ="meeting", TL_CRJ_OPEN="lazy")
            self.assertEqual(worker_env(args), timed)
            args.open_path = self.root / "open"
            self.assertEqual(worker_env(args), dict(timed, TL_CRJ_OPEN_LOG=str(args.open_path)))
            args.open = None
            self.assertEqual(worker_env(args), dict(TL_CRJ="meeting"))

    def test_timed_run_creates_no_sidecar(self):
        args = SimpleNamespace(output=self.root, crj="paired", dispatch_log=False)
        with dispatch.capture(args) as done:
            self.assertIsNone(done)
        self.assertFalse(hasattr(args, "dispatch_path"))
        self.assertFalse((self.root / "crj.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
