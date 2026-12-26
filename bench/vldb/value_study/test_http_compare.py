"""Exercise HTTP scheduling, evidence and failure handling without launching either server."""
from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
from itertools import count
from urllib.error import HTTPError
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import clients
import http_compare
import http_fuseki
import http_oxigraph
import http_virtuoso
from audit import read
from http_audit import summary
from http_captures import compare
from inputs import CAPTURED, canonical, texts
from prep import MANIFEST, expected_answers


class HttpPeers(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(StringIO()))

    def test_full_drains_and_stop_on_timeout(self):
        body = b'{"head":{"vars":["s"]},"results":{"bindings":[{"s":{"type":"uri","value":"urn:a"}}]}}'
        wrong = body.replace(b"urn:a", b"urn:b")
        ref = dict(ordered=True, status="ok", typed=canonical(body, True))
        plan = dict(warm=2, timeout_s=180, references={"a": ref, "b": ref})
        session = nullcontext(("http://127.0.0.1:1/sparql", 1))
        responses = [BytesIO(body), BytesIO(wrong), TimeoutError("timed out")]
        with patch("clients.urllib.request.urlopen", side_effect=responses) as calls, \
             patch("clients.time.perf_counter_ns", side_effect=count(1)), patch("clients.rss", return_value=1):
            result = clients.drain_http(session, self.root, {"a": "SELECT A", "b": "SELECT B"}, plan)
        self.assertEqual(calls.call_count, 3)
        self.assertEqual(calls.call_args.args[0].data, b"query=SELECT+B")
        self.assertEqual(calls.call_args.args[0].get_header("Accept"), "application/sparql-results+json")
        self.assertEqual((self.root / "a-1.json").read_bytes(), wrong)
        self.assertEqual([c["status"] for c in result["queries"]["a"]], ["completed", "wrong", "blocked", "blocked"])
        self.assertEqual([c["status"] for c in result["queries"]["b"]], ["timeout"] + ["blocked"] * 3)

    def test_virtuoso_accept_still_requires_json(self):
        body = b'{"head":{"vars":["s"]},"results":{"bindings":[{"s":{"type":"uri","value":"urn:a"}}]}}'
        ref = dict(ordered=True, status="ok", typed=canonical(body, True))
        plan = dict(warm=0, timeout_s=180, references={"a": ref})
        session = nullcontext(("http://127.0.0.1:1/sparql", 1))
        responses = [BytesIO(body), BytesIO(b"<html>page</html>")]
        with patch("clients.urllib.request.urlopen", side_effect=responses) as calls, patch("clients.rss", return_value=1):
            result = clients.drain_http(session, self.root, {"a": "SELECT A"}, plan,
                                        accept=http_virtuoso.PROFILE["accept"])
        for call in calls.call_args_list:
            self.assertEqual(call.args[0].get_header("Accept"), "application/sparql-results+json, text/html;q=0.1")
        self.assertEqual([c["status"] for c in result["queries"]["a"]], ["completed", "error"])

    def test_gateway_timeout_with_empty_body(self):
        error = HTTPError("http://127.0.0.1", 504, "Gateway", {}, BytesIO(b""))
        self.assertEqual(clients.http_failure(error, BytesIO()), "timeout")

    def panel(self, suite="bsbm", *, failed_load=True, start=1, native=False):
        out = self.root / suite
        (self.root / "triplelight").write_bytes(b"mock")
        peer = "--virtuoso" if native == "virtuoso" else "--oxigraph" if native else "--classpath"
        argv = ["http_compare.py", suite, str(out), "--data", str(self.root), "--release", str(self.root),
                peer, "mock", "--commit", "1" * 40, "--warm", "2"]
        queries = texts(suite)
        refs = {r["key"]: dict(query=r["query_sha256"], wire=r["wire_sha256"],
                               ordered="ORDER BY" in queries[r["key"]].upper(),
                               status="ok", typed=[int(r["rows"]), r["typed_sha256"]])
                for r in expected_answers(suite, queries)}
        build = dict(status="ok", ns=1, rc=0, bytes=1, peak_rss=1, manifest="a" * 64, files={"spo": 1})
        tool = dict(version="5.4.0", java="mock", flags=["-XX:ActiveProcessorCount=4", "-Xmx14336m"],
                    jars_sha256=http_fuseki.JARS, jar_count=86, loader="phased", heap_mib=14336)

        def drain(session, directory, queries, config, *, accept=clients.SPARQL_JSON):
            expected = http_virtuoso.PROFILE["accept"] if directory.name.endswith("-virtuoso") else clients.SPARQL_JSON
            self.assertEqual(accept, expected)
            groups = clients.grid(config)
            for key, calls in groups.items():
                for c in calls:
                    c.update(status="completed", ns=1, raw=refs[key]["wire"], size=1, typed=refs[key]["typed"])
            return dict(ready_ns=1, queries=groups)

        self.enterContext(patch.dict(os.environ))
        self.enterContext(patch("sys.argv", argv))
        for target, value in [
            ("http_compare.os.umask", None), ("http_compare.urllib.request.install_opener", None),
            ("http_compare.host", {"boot": "b" * 64}), ("http_compare.boot", "b" * 64), ("run.boot", "b" * 64),
            ("http_compare.check_source", None), ("http_compare.references", (refs, MANIFEST["fixtures"][suite]["distinct"])),
            ("http_fuseki.toolchain", ([], tool)), ("run.build", build), ("run.run", dict(status="ok", rc=0)),
            ("clients.server", None), ("http_compare.serve", None),
        ]:
            self.enterContext(patch(target, return_value=value))
        self.enterContext(patch("time.monotonic_ns", side_effect=count(start)))
        first = dict(status="oom", ns=1) if failed_load else build
        self.enterContext(patch("http_fuseki.load", side_effect=[first, build]))
        if native == "virtuoso":
            identity = dict(version="7.2.17", release="7.2.17.3243-pthreads", client="07.20.3243", threads=4,
                            profile=http_virtuoso.PROFILE, binary_sha256="d" * 64, client_sha256="e" * 64)
            self.enterContext(patch("http_virtuoso.toolchain", return_value=(None, identity)))
            spec = MANIFEST["fixtures"][suite]
            loaded = dict(build, graph="http://bench/" + suite, select_only=True, triples=spec["distinct"],
                          staged_bytes=spec["source_bytes"], staging_ns=1, loader_rss=1)
            self.enterContext(patch("http_virtuoso.load", side_effect=[first if failed_load else loaded, loaded]))
        elif native:
            ox = dict(version=http_oxigraph.VERSION, binary_sha256="c" * 64, loader="load",
                      optimization="optimize", server="serve-read-only")
            self.enterContext(patch("http_oxigraph.toolchain", return_value=(Path("oxigraph"), ox)))
        self.enterContext(patch("clients.drain_http", side_effect=drain))
        http_compare.main()
        return read(out)

    def test_virtuoso_build_gate_and_pins(self):
        packet = self.panel("watdiv-sf100", native="virtuoso")
        peer = summary(packet)["virtuoso"]
        self.assertEqual(peer["builds"], {"ok": 1, "oom": 1})
        self.assertEqual(peer["http"]["all"]["outcomes"], {"blocked": 80, "completed": 80})
        for mutate in [
            lambda d: d["plan"]["virtuoso"].update(client="07.20.9999"),
            lambda d: d["plan"]["virtuoso"]["profile"].update(buffers=12),
            lambda d: d["plan"]["virtuoso"]["profile"].update(accept="*/*"),
            lambda d: d["records"][2]["build"].update(graph="http://bench/wrong"),
            lambda d: d["records"][2]["build"].update(select_only=False),
            lambda d: d["records"][2]["build"].update(triples=1),
        ]:
            bad = deepcopy(packet)
            mutate(bad)
            with self.assertRaisesRegex(ValueError, "Virtuoso"):
                summary(bad)

    def test_native_oxigraph_and_failed_compaction(self):
        calls = []

        def writer(command, prefix, timeout, *, watch):
            calls.append(command)
            if command[1] == "optimize":
                if len(calls) == 2:
                    return dict(status="timeout", ns=3, peak_rss=2, rc=-9)
                watch.mkdir()
                (watch / "CURRENT").write_text("MANIFEST-01\n")
                (watch / "MANIFEST-01").write_bytes(b"fixture")
            return dict(status="ok", ns=2, peak_rss=1, rc=0)

        with patch("http_oxigraph.run", side_effect=writer):
            data = self.panel(native=True)
        outcome = summary(data)["oxigraph"]
        self.assertEqual(outcome["builds"], {"ok": 1, "timeout": 1})
        self.assertEqual(outcome["http"]["all"]["outcomes"], {"completed": 12, "blocked": 12})
        self.assertEqual([cmd[1] for cmd in calls], ["load", "optimize"] * 2)
        self.assertEqual(calls[0][4:], ["--file", self.root / "bsbm.nt"])
        self.assertEqual(data["records"][1]["build"]["ns"], 5)
        data["plan"]["oxigraph"]["server"] = "serve"
        with self.assertRaisesRegex(ValueError, "Oxigraph identity"):
            summary(data)
        data["plan"]["oxigraph"]["server"] = "serve-read-only"
        data["records"][1]["build"]["ns"] = 2
        with self.assertRaisesRegex(ValueError, "accounting"):
            summary(data)

    def test_fuseki_command(self):
        command, endpoint = http_fuseki.server(["java"], "db", 7612, 180)
        self.assertEqual(command, ["java", http_fuseki.MAIN, "--localhost", "--tdb2", "--loc=db",
                                   "--port=7612", "--timeout=180000", "/ds"])
        self.assertEqual(endpoint, "/ds/sparql")

    def test_native_oxigraph_commands(self):
        command, endpoint = http_oxigraph.server("oxigraph", "db", 7612, 180)
        self.assertEqual(command, ["oxigraph", "serve-read-only", "--location", "db", "--bind",
                                   "127.0.0.1:7612", "--timeout-s", "180"])
        self.assertEqual(endpoint, "/query")
        with patch("http_oxigraph.run", return_value=dict(status="error", rc=1, ns=2, peak_rss=1)) as load:
            result = http_oxigraph.load("oxigraph", "in.nt", self.root, self.root, 30)
        self.assertEqual(load.call_count, 1)
        self.assertEqual(result["status"], "error")
        wrapper = self.root / "wrapper"
        wrapper.write_bytes(b"#!")
        with self.assertRaisesRegex(ValueError, "native executable"):
            http_oxigraph.toolchain(wrapper)

    def test_captured_panel(self):
        panels = {s: self.panel(s, failed_load=s == "lubm100", start=i * 100 + 1)
                  for i, s in enumerate(CAPTURED)}
        bad = panels["watdiv-sf100"]["records"][1]["modes"]["http"]["queries"]["C3"][2]
        bad.update(status="wrong", typed=[1, "0" * 64])
        report = compare(panels.values())
        self.assertEqual(report["queries"], 74)
        self.assertEqual(report["paired_queries"], 59)
        self.assertEqual(report["attempts_per_arm"], 592)
        self.assertEqual(report["outcomes"]["fuseki"], {"blocked": 56, "completed": 535, "wrong": 1})
        watdiv = report["suites"]["watdiv-sf100"]["queries"]
        self.assertEqual(sum(q["rows"] == 0 for q in watdiv.values()), 7)
        self.assertIsNone(watdiv["C3"]["paired_ms"])
        self.assertEqual(len(watdiv["C2"]["paired_ms"]), 2)
        with self.assertRaisesRegex(ValueError, "four captured"):
            compare([panels["watdiv-sf100"]])
        bad["status"] = "completed"
        with self.assertRaisesRegex(ValueError, "strict ARQ verdict"):
            compare(panels.values())
        bad["status"] = "wrong"
        panels["bsbm100m"]["plan"]["release"]["server"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "controls"):
            compare(panels.values())

    def test_failed_load_keeps_all_calls(self):
        result = summary(self.panel())
        self.assertEqual(result["fuseki"]["http"]["all"]["outcomes"], {"blocked": 12, "completed": 12})
        self.assertEqual(result["fuseki"]["http"]["warm"]["attempts"], 12)
        self.assertEqual(result["stratified-source"]["http"]["first"]["attempts"], 6)

    def test_reject_incomplete_or_mismatched_schedule(self):
        panel = self.panel()
        key = panel["plan"]["order"][0]
        for mutate in (
            lambda d: d["records"].pop(),
            lambda d: d["records"][0].update(slot=1),
            lambda d: d["plan"]["fuseki"].update(jars_sha256="0" * 64),
            lambda d: d["plan"]["references"][key].update(typed=[0, "0" * 64]),
            lambda d: d["records"][0]["modes"]["http"]["queries"][key].pop(),
            lambda d: d["records"][0]["modes"]["http"]["queries"][key][0].update(status="wrong"),
            lambda d: d["records"][0]["modes"]["http"]["queries"][key].__setitem__(
                0, dict(status="timeout", elapsed_ns=1)),
        ):
            broken = deepcopy(panel)
            mutate(broken)
            with self.assertRaises(ValueError):
                summary(broken)


if __name__ == "__main__":
    unittest.main()
