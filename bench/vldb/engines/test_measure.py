"""Exercise CLI orchestration and real drain logic with no services or network."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.parse

import measure


class RunnerTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.out = tmp / "run"
        for name in ["boot", "oxigraph", "apache-jena-6.4.0/lib/jena-core-6.4.0.jar",
                     "apache-jena-fuseki-6.4.0/fuseki-server.jar", "lubm100.nt", "watdiv-sf100.nt"]:
            (tmp / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp / name).write_text("test")
        stack.enter_context(patch.object(measure, "BOOT", tmp / "boot"))
        stack.enter_context(patch.dict("os.environ", DOCKER_HOST="unix:///test"))
        stack.enter_context(redirect_stdout(io.StringIO()))
        stack.enter_context(redirect_stderr(io.StringIO()))
        stack.enter_context(patch("urllib.request.install_opener"))
        stack.enter_context(patch("os.killpg"))
        sock = stack.enter_context(patch("socket.socket"))
        sock.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 3456)
        self.http = stack.enter_context(patch("urllib.request.urlopen", side_effect=self.response))
        self.commands = []
        for method in ["check_output", "run", "Popen"]:
            mock = stack.enter_context(patch("subprocess." + method))
            if method == "Popen":
                self.servers = mock
                mock.return_value.poll.return_value = None
            else:
                mock.side_effect = self.command
        self.argv = ["measure.py", str(tmp), str(self.out), "--tools", str(tmp)]
        self.cache = 0
        self.fail_loader = False

    def command(self, cmd, **kwargs):
        cmd = list(map(str, cmd))
        self.commands.append(cmd)
        if cmd[0] == "du":
            return b"1048576\tindex\n"
        if cmd[-1] == "--version":
            return "oxigraph 0.5.14"
        if cmd[0].endswith("tdb2.tdbloader"):
            (Path(cmd[2]) / "Data-0001").mkdir(parents=True)
        if cmd[0].endswith("tdb2.tdbstats"):
            kwargs["stdout"].write(b"(stats)")
        if "-d" in cmd:
            return "a" * 64
        if "port" in cmd:
            return "127.0.0.1:1234"
        if "exec" in cmd:
            if self.fail_loader and cmd[-1] == "exec=rdf_loader_run();":
                return "*** Error loading input"
            return "TL_LOAD_OK\n" if "load_list" in cmd[-1] else "ok"

    def response(self, req, timeout):
        url = req if isinstance(req, str) else req.full_url
        self.assertEqual(urllib.parse.urlsplit(url).hostname, "127.0.0.1")
        if "cmd=cache-stats" in url:
            body = {"num-results-unpinned": self.cache}
        elif "cmd=clear-cache-complete" in url:
            body = {}
        elif b"ASK" in req.data:
            body = {"boolean": True}
        else:
            body = {"head": {"vars": ["s"]}, "results": {"bindings": []}}
        return io.BytesIO(json.dumps(body).encode())

    def invoke(self, *args):
        with patch("sys.argv", self.argv + list(args)):
            return measure.main()

    def test_fixture_callback_borrows_each_server_before_shutdown(self):
        work = self.out.parent
        docker, nt = ["docker"], work / "lubm100.nt"
        limits = ["--memory", "256m"]
        received = []

        def collect(url, **details):
            received.append((urllib.parse.urlsplit(url), details))

        for name in ("qlever", "virtuoso"):
            (work / name).mkdir()
        measure.qlever(docker, nt, work/"qlever", {}, "default", limits=limits, collect=collect)
        measure.virtuoso(docker, nt, work/"virtuoso", {}, limits=limits, collect=collect)
        leaf = Mock()
        leaf.command.side_effect = lambda cmd: ["enter", *cmd]
        for name in ("oxigraph", "fuseki"):
            folder = work / ("native-" + name)
            folder.mkdir()
            measure.native(name, work, nt, folder, {}, True, leaf=leaf, collect=collect)
        self.assertEqual([url.path for url, _ in received], ["/", "/sparql", "/query", "/ds/sparql"])
        self.assertTrue(received[0][1]["clear"])
        self.assertEqual(urllib.parse.parse_qs(received[1][0].query)["default-graph-uri"], ["http://bench/lubm100"])
        self.assertTrue(all(v["cid"] == "a"*64 for _, v in received[:2]))
        self.assertTrue(all(v["proc"] is self.servers.return_value for _, v in received[2:]))
        self.assertEqual(leaf.command.call_count, 2)
        self.assertTrue(all(call.args[0][0] == "enter" for call in self.servers.call_args_list))
        self.assertEqual(sum("stop" in c for c in self.commands), 2)
        self.assertEqual(sum("--memory" in c for c in self.commands), 3)
        self.http.assert_not_called()

    def test_profiles_and_protocol(self):
        self.assertEqual(self.invoke("--qlever-cache", "both", "--optimized"), 0)
        for engine in ("qlever", "qlever-default", "fuseki-optimized", "oxigraph-optimized", "virtuoso"):
            for suite, count in (("lubm100", 14), ("watdiv-sf100", 20)):
                results = json.loads((self.out / f"{engine}-{suite}.json").read_text())
                self.assertEqual(len(results), count)
                for row in results.values():
                    self.assertEqual(len(row["warmup_ms"]), 2)
                    self.assertEqual(len(row["timed_ms"]), 5)
                    self.assertEqual(row["cache_entries_after_clear"], [0] * 7 if engine.startswith("qlever") else [])
        commands = self.commands
        self.assertEqual(sum("optimize" in c for c in commands), 2)
        self.assertEqual(sum(c[0].endswith("tdb2.tdbstats") for c in commands), 2)
        self.assertEqual(sum("exec=rdf_loader_run();" in c for c in commands), 8)
        self.assertEqual(sum("stop" in c for c in commands), 6)
        self.assertEqual(sum(c[-8:] == measure.PRESSURE for c in commands), 2)
        for c in commands:
            if "-d" in c:
                self.assertTrue(c[c.index("-p") + 1].startswith("127.0.0.1::"))
        for call in self.servers.call_args_list:
            cmd = call.args[0]
            self.assertTrue("--localhost" in cmd or "127.0.0.1:3456" in cmd)

    def test_replay_keeps_cache_and_reports_occupancy(self):
        self.cache = 42
        self.assertEqual(self.invoke("--qlever-cache", "replay", "--engines", "qlever"), 0)
        self.assertFalse(any("clear-cache" in str(c) for c in self.http.call_args_list))
        results = json.loads((self.out / "qlever-replay-lubm100.json").read_text())
        self.assertEqual(results["q1"]["cache_after_group"]["num-results-unpinned"], 42)
        self.assertEqual(results["q1"]["cache_entries_after_clear"], [])

    def test_bsbm_queries_use_the_corresponding_scale(self):
        suites = ["bsbm-pc28500", "bsbm100m"]
        for name in suites:
            (self.out.parent / (name + ".nt")).write_text("test")
        self.assertEqual(self.invoke("--engines", "qlever", "--suites", *suites), 0)
        hashes = []
        for name in suites:
            data = json.loads((self.out / f"info-qlever-{name}.json").read_text())
            self.assertEqual(len(data["queries_sha256"]), 20)
            hashes.append(data["queries_sha256"])
        self.assertNotEqual(*hashes)

    def test_dirty_cache_aborts_before_first_select_and_stops_container(self):
        self.cache = 1
        with self.assertRaisesRegex(RuntimeError, "Unexpected cache state"):
            self.invoke("--engines", "qlever")
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(self.commands[-1][-2:], ["stop", "a" * 64])

    def test_existing_directory_is_never_reused(self):
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            self.invoke()
        self.assertFalse(self.commands)

    def test_original_native_profile_has_no_extra_tuning(self):
        self.assertEqual(self.invoke("--engines", "oxigraph", "fuseki", "--suites", "lubm100"), 0)
        self.assertFalse(any("optimize" in c or c[0].endswith("tdb2.tdbstats") for c in self.commands))
        self.assertTrue((self.out / "oxigraph-lubm100.json").is_file())
        self.assertTrue((self.out / "fuseki-lubm100.json").is_file())

    def test_sql_loader_failure_prevents_measurement(self):
        self.fail_loader = True
        with self.assertRaisesRegex(RuntimeError, "loading input"):
            self.invoke("--engines", "virtuoso")
        self.http.assert_not_called()
        self.assertEqual(self.commands[-1][-2:], ["stop", "a" * 64])


if __name__ == "__main__":
    unittest.main()
