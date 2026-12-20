import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cache_pairs as cache
from trials import controls
from worker import worker_env


def pair(i, **kw):
    row = dict(worker=i, wall_ns=1_000_000, status="ok", start=1)
    return [dict(row, resident_bytes=[4096, 0], startup_ns=2_000_000, repeat=-1),
            dict(row, repeat=0) | kw]


class CacheTests(unittest.TestCase):
    def test_common_positions_preserve_failures(self):
        m = dict(mode="ids", query_sha256={"q": "digest"}, runs=1, warmups=1, diagnostics=False,
                 cache_pair="evict-before-start-v1")
        a = pair(0) + pair(3) + pair(5) + pair(6, status="timeout")
        b = pair(1) + pair(2) + pair(4, start=2) + pair(7)
        a[2]["resident_bytes"] = [4096] * 3
        result = cache.summarize(m, {"a": a, "b": b})
        self.assertEqual(result["common_positions"], [0])
        self.assertEqual(result["arms"]["b"]["pairs"], {"restarted": 1, "paired": 3})
        sample = result["arms"]["a"]
        self.assertEqual(sample["pairs"], {"still_resident": 1, "incomplete": 1, "paired": 2})
        self.assertEqual(sample["startup_and_first"]["p95_ms"], 3)
        self.assertEqual(sample["warm_request"]["serial_qps"], 1000)
        self.assertEqual(sample["repeat"]["timeout"], 1)
        a[0]["status"] = "aborted"
        report = cache.summarize(m, {"a": a, "b": b})
        self.assertEqual(report["common_positions"], [])
        self.assertNotIn("warm_request", report["arms"]["b"])

    def test_invalid_evidence(self):
        a, b = pair(1)
        for history in ([], [1], [0, 0], [False], [-1, 0], [1, 2, 3, 4]):
            with self.assertRaisesRegex(ValueError, "eviction"):
                cache.classify(dict(a, resident_bytes=history), b)
        for change in ({"worker": 3}, {"start": 3}, {"startup_ns": 1}, {"repeat": 1}):
            with self.assertRaises(ValueError):
                cache.classify(a, b | change)

    def test_guard_needs_no_path_strategy(self):
        with patch.dict(os.environ, TL_CRJ_DISJOINT="stale", TL_CRJ="meeting"):
            for name, flag in (("guard-star", "1"), ("guard-shared", "shared"), ("main", None)):
                env = worker_env(SimpleNamespace(**controls(name)))
                self.assertNotIn("TL_CRJ", env)
                self.assertEqual(env.get("TL_CRJ_DISJOINT"), flag)
        with self.assertRaises(ValueError):
            controls("guard-typo")

    def test_full_runner_measures_before_open_and_resets_guard(self):
        import check_trials
        from contextlib import contextmanager
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import trials

        timeline = []

        class Example:
            def start(self):
                timeline.append("start")

        @contextmanager
        def session(mode, exe, args):
            timeline.append((mode, args.disjoint))
            yield Example()

        def answer(*_):
            timeline.append("ask")
            return dict(id="test", wall_ns=3, ids_ns=2, typed=[0, "a"*64], start=1, status="ok")

        def evict(_):
            timeline.append("evict")
            return 0

        def inputs(args):
            args.expected_triples = 1
            return {}, [("test", b"q", set(), None)]

        with TemporaryDirectory() as tmp, patch.dict(os.environ, RAYON_NUM_THREADS="1"):
            home = Path(tmp)
            for name in ("MANIFEST", "wdbench-ids"):
                (home / name).write_bytes(b'x')
            out = home / "results"
            with (patch.object(trials, "inputs", inputs), patch.object(trials, "attempt", answer),
                  patch.object(trials, "session", session), patch("layout_trials.evict", evict)):
                trials.main([tmp, tmp, str(out), "--main", tmp, "--release", tmp, "--mode", "ids",
                             "--policies", "guard-star", "main", "--blocks", "1",
                             "--cache-pair", "--runs", "1", "--warmups", "1"])
            self.assertEqual(check_trials.summarize(out)["common_positions"], [0, 1])
            self.assertEqual(timeline, [item for flag in ["1", None, None, "1"]
                                       for item in [("ids", flag), "evict", "start", "ask", "ask"]])
