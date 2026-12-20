"""The recorded planner configuration must match both actual servers."""
import argparse
from contextlib import nullcontext, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import modes, path_producers
else:
    import modes
    import path_producers


class StatsSwitch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = base = Path(temp.name)
        for directory in ["queries", "store", "examples"]:
            (base / directory).mkdir()
        for path in ["triplelight", "store/MANIFEST", "examples/embedded_bench"]:
            (base / path).write_text(path)
        self.path = base / "queries/q.rq"
        self.path.write_text("SELECT * WHERE { ?s ?p ?o }")
        self.output = base / "report.json"
        self.base = [str(base / "queries"), str(base / "store"), str(self.output),
                     "--release", str(base), "--baseline", str(base)]
        self.answer = [0, "a" * 64]

    def test_comparison(self):
        def sample(*_):
            return {"q": {"rows_sha256": self.answer, "median_ms": 1}}

        def write(_url, _pid, _queries, path, _runs):
            path.write_text(json.dumps(sample()))

        for args, stats, embedded in [
            ([], True, 8), (["--modes", "http"], True, 0),
            (["--modes", "http", "--no-stats"], False, 0),
        ]:
            with patch.object(modes, "server", return_value=nullcontext(("url", 1))) as serve, \
                    patch.object(modes, "run", side_effect=write), \
                    patch.object(modes, "embedded", side_effect=sample) as local, redirect_stdout(io.StringIO()):
                modes.main(self.base + args)
            self.assertEqual(json.loads(self.output.read_text())["stats"], stats)
            self.assertEqual([call.args[2] for call in serve.call_args_list], [stats] * 4)
            self.assertEqual(local.call_count, embedded)

    def test_no_stats_requires_http_only(self):
        for args in [[], ["ids"], ["owned", "http"], ["http", "ids"]]:
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                modes.main(self.base + ["--no-stats"] + (["--modes", *args] if args else []))
        self.assertFalse(self.output.exists())

    def test_pressure(self):
        parser = argparse.ArgumentParser()
        path_producers.pressure_options(parser.add_subparsers())
        oracle = dict(manifest_sha256=modes.sha256(self.root / "store/MANIFEST"),
                      query_sha256={"q": modes.sha256(self.path)}, answers={"q": self.answer})
        (self.root / "oracle.json").write_text(json.dumps(oracle))
        binary = str(self.root / "triplelight")
        request = ["pressure", str(self.root), str(self.output), "--binary", binary, "--baseline", binary]
        ok = {"status": 200, "answer": self.answer}
        for flags, stats in [([], True), (["--no-stats"], False)]:
            args = parser.parse_args(request + flags)
            replies = [ok, {"status": 503, "answer": None}, ok] * 2
            with patch.object(path_producers, "server", return_value=nullcontext(("url", 1))) as serve, \
                    patch.object(path_producers, "request", side_effect=replies), redirect_stdout(io.StringIO()):
                path_producers.pressure(args, guard="guard", recovery="q", guard_bytes=lambda _: 2**21,
                                        coverage=lambda _: None)
            self.assertEqual(json.loads(self.output.read_text())["stats"], stats)
            self.assertEqual([call.args[2] for call in serve.call_args_list], [stats] * 2)


if __name__ == "__main__":
    unittest.main()
