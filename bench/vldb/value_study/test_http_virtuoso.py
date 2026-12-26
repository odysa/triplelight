"""Check private native configurations and loader gates without running a service."""

from configparser import ConfigParser
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import http_compare
import http_virtuoso as v


class NativeVirtuoso(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tools = v.Tools(Path("/bin/virtuoso-t"), Path("/bin/isql"), Path("/usr/sbin/lsof"), 4, "watdiv-sf100")

    def read_config(self, **ports):
        cfg = ConfigParser()
        cfg.read_string(v.config(self.tools.threads, **ports))
        self.assertEqual(cfg["Parameters"]["DisableUnixSocket"], "1")
        self.assertEqual(cfg["Parameters"]["AllowOSCalls"], "0")
        self.assertEqual(cfg["Parameters"]["ThreadsPerQuery"], "4")
        self.assertEqual(cfg["Parameters"]["NumberOfBuffers"], "1000000")
        self.assertEqual(cfg["Parameters"]["VADInstallDir"], "./empty")
        self.assertFalse(cfg.has_section("Plugins"))
        for section in ("Database", "TempDatabase"):
            for field, value in cfg[section].items():
                if field.endswith("file"):
                    self.assertEqual(Path(value).name, value)
        return cfg

    def test_three_isolated_phases(self):
        init = self.read_config()
        self.assertNotIn("HTTPServer", init)
        self.assertEqual(init["Parameters"]["DisableTcpSocket"], "1")
        sql = self.read_config(sql=50220)
        self.assertEqual(sql["Parameters"]["ServerPort"], "127.0.0.1:50220")
        self.assertEqual(sql["Parameters"]["DirsAllowed"], "./.import")
        self.assertNotIn("HTTPServer", sql)
        http = self.read_config(http=50221)
        self.assertEqual(http["HTTPServer"]["ServerPort"], "127.0.0.1:50221")
        self.assertEqual(http["HTTPServer"]["ServerRoot"], "./empty")
        self.assertEqual(http["Parameters"]["DisableTcpSocket"], "1")
        self.assertEqual(http["Parameters"]["DirsAllowed"], "./empty")
        self.assertNotIn("ServerPort", http["Parameters"])
        self.assertEqual(http["SPARQL"]["MaxQueryExecutionTime"], "180")
        for invalid in (dict(sql=1111), dict(http=8890), dict(sql=50220, http=50221), dict(sql=0)):
            with self.assertRaises(ValueError):
                self.read_config(**invalid)
        env = v.environment(self.root)
        self.assertEqual(env["HOME"], str(self.root))
        self.assertEqual(set(env), {"HOME", "TMPDIR", "PATH", "LC_ALL"})

    def test_offline_password_rotation(self):
        def command(argv, *, cwd, env, **kwargs):
            self.assertEqual((cwd, env), (self.root, v.environment(self.root)))
            self.assertIn("+configfile", argv)
            return subprocess.CompletedProcess(argv, 0, b"The DBA password is changed. The DAV password is changed.")

        with patch("http_virtuoso.subprocess.run", side_effect=command) as calls:
            password = v.initialize(self.tools, self.root)
        self.assertEqual(len(password), 32)
        self.assertNotIn(password, (self.root / "init.ini").read_text())
        self.assertIn("+checkpoint-only", calls.call_args_list[0].args[0])
        rotate = calls.call_args_list[1].args[0]
        self.assertEqual(rotate[rotate.index("+pwddba") + 1], password)
        self.assertNotEqual(rotate[rotate.index("+pwddav") + 1], password)

    def test_listener_gate(self):
        with patch("http_virtuoso.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, "")
            self.assertFalse(v.bound("lsof", 101, 54000))
            run.return_value = subprocess.CompletedProcess([], 0, "p101\nf12\nn127.0.0.1:54000\n")
            self.assertTrue(v.bound("lsof", 101, 54000))
            for bad in ("p101\nn*:54000", "p101\nn127.0.0.1:54001", "p202\nn127.0.0.1:54000",
                        "p101\nn127.0.0.1:54000\nn*:8890"):
                run.return_value = subprocess.CompletedProcess([], 0, bad)
                with self.assertRaises(RuntimeError):
                    v.bound("lsof", 101, 54000)

    def test_checked_bulk_load(self):
        statements = []

        def execute(cmd, **opts):
            self.assertEqual(cmd[1:4], ["127.0.0.1:50220", "dba", "temporary"])
            self.assertEqual(opts["cwd"], self.root)
            statement = cmd[-1]
            statements.append(statement)
            if "SYS_USERS" in statement:
                answer = b"TL_READ_ONLY\n"
            elif "load_list" in statement:
                answer = b"TL_LOAD_OK\n"
            elif "COUNT(*)" in statement:
                answer = b"n\nINTEGER\n42\n1 Rows.\n"
            else:
                answer = b"OK"
            return subprocess.CompletedProcess(cmd, 0, answer)

        with patch("http_virtuoso.subprocess.run", side_effect=execute):
            self.assertEqual(v.populate(self.tools, self.root, 50220, "temporary"), 42)
        self.assertEqual(statements.count("exec=rdf_loader_run();"), 4)
        self.assertEqual(statements[1], "exec=ld_dir('./.import', 'graph.nt', 'http://bench/watdiv-sf100');")
        self.assertFalse(any("GRANT" in statement.upper() for statement in statements))
        for reply in (b"*** Error", b"no select role"):
            with patch("http_virtuoso.subprocess.run", return_value=subprocess.CompletedProcess([], 0, reply)):
                with self.assertRaises(RuntimeError):
                    v.populate(self.tools, self.root, 50220, "temporary")

    def test_http_route_uses_the_loaded_graph(self):
        with patch("http_virtuoso.fresh_port", return_value=50221), patch("http_virtuoso.active") as active:
            active.return_value.__enter__.return_value.pid = 101
            with http_compare.serve(v, self.tools, self.root, self.root, 180) as (url, pid):
                self.assertEqual(pid, 101)
                target = urlsplit(url)
                self.assertEqual((target.hostname, target.port, target.path), ("127.0.0.1", 50221, "/sparql"))
                self.assertEqual(parse_qs(target.query),
                                 {"default-graph-uri": [self.tools.graph], "format": ["application/sparql-results+json"]})

    def test_wrong_count_blocks_serving(self):
        (self.root / "build.out").write_text('{"triples":1,"loader_rss":50}')
        with patch("http_virtuoso.run", return_value=dict(status="ok", peak_rss=5)):
            result = v.supervised_load(self.tools, self.root / "x.nt", self.root / "store", self.root, 60, 2)
        self.assertEqual(result["status"], "format_error")
        self.assertEqual(result["peak_rss"], 50)


if __name__ == "__main__":
    unittest.main()
