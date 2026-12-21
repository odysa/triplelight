"""Tests for the peer-panel protocol without Docker, credentials or network access."""
from contextlib import ExitStack, nullcontext, redirect_stdout
import io
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import peers
import peers_audit
import peers_http
import peers_report
import peers_run
import peers_store
from test_verify_frames import write_index
from verify_frames import REFERENCE, crc32c


def body(names, rows):
    return peers.line(dict(head=dict(vars=names), results=dict(bindings=rows)))


class Contract(unittest.TestCase):
    def test_schedule(self):
        with TemporaryDirectory() as root:
            plan = peers.fixed(peers.inputs(Path(root)))
            self.assertEqual(peers.digest(peers.encoded(plan)),
                             "ef054518316626ae05d875790f6f4b1087104dea53134948ff038d71f385cf3b")
            legacy = peers.fixed(plan["graphs"], legacy=True)
            self.assertEqual(peers.digest(peers.encoded(legacy)),
                             "389d436d22245ceb2950e8e898a24534bbe6bd83113910cdfe027ee581738b55")
            self.assertEqual(len(plan["schedule"]), 84)
            for i in range(0, 84, 12):
                self.assertEqual(plan["schedule"][i:i+6], list(reversed(plan["schedule"][i+6:i+12])))
            first = list(peers.slots(plan, 0))
            last = list(peers.slots(plan, 11))
            self.assertEqual(len(first), 37)
            for offset in range(1, 37, 9):
                self.assertEqual(first[offset:offset+9], list(reversed(last[offset:offset+9])))

    def test_scoped_policy(self):
        flags = dict(build=dict(TL_SHARED_POS="share"), query=dict(TL_PACKED_TAIL="full"))
        raw = peers.encoded(flags)
        self.assertEqual(peers.policy(raw, peers.digest(raw)), flags)
        with self.assertRaisesRegex(ValueError, "policy hash"):
            peers.policy(raw, "f"*64)
        with self.assertRaisesRegex(ValueError, "policy hash"):
            peers.policy(raw.strip(), peers.digest(raw.strip()))
        flags["query"]["TL_SHARED_POS"] = "share"
        with self.assertRaisesRegex(ValueError, "unregistered"):
            peers.policy(peers.encoded(flags), peers.digest(peers.encoded(flags)))

    def test_builder_settings_do_not_reach_reads(self):
        args = SimpleNamespace(candidate=Path("candidate"), base=Path("base"), output=Path("."))
        plan = dict(policy=dict(build=dict(TL_SHARED_POS="share"), query=dict(TL_CRJ="paired")),
                    triplelight=dict(cache_mib=12288))
        observed = []
        with patch.dict(os.environ, {}, clear=True), patch.object(peers_run.measure, "load") as build, \
                patch.object(peers_run, "store_identity"), patch.object(peers_run, "server") as server:
            for arm in ("candidate", "base"):
                server.return_value = nullcontext(("http://127.0.0.1:1111", 99))
                peers_run.start(arm, args, dict(build={}), Path("."), Path("graph.nt"), None,
                                lambda url: observed.append(dict(os.environ)), plan)
                env = build.call_args.kwargs["env"]
                self.assertEqual("TL_SHARED_POS" in env, arm == "candidate")
                self.assertNotIn("TL_CRJ", env)
                self.assertEqual(dict(os.environ), {})
        self.assertNotIn("TL_SHARED_POS", observed[0])
        self.assertEqual(observed[0]["TL_CRJ"], "paired")
        self.assertNotIn("TL_CRJ", observed[1])

    def test_virtuoso_metadata_only_on_registered_profile(self):
        rows = [dict(s=dict(type="uri", value="urn:tl:1"))] * 2
        data = peers.parse(body(["s"], rows))
        expected = peers.bag(peers.line(data))
        data["results"].update(ordered=True, distinct=False)
        wire = peers.line(data)
        self.assertEqual(peers.bag(wire, virtuoso=True), expected)
        self.assertEqual(expected.count(b"\n"), 2)
        with self.assertRaises(ValueError):
            peers.bag(wire)
        with self.assertRaises(ValueError):
            peers.bag(wire, virtuoso=True, qlever=True)
        for change in [{"ordered": 1}, {"distinct": 0}, {"ordered": False},
                       {"extra": True}, {"distinct": True}, {"bindings": {}}]:
            wrong = dict(data, results=dict(data["results"], **change))
            with self.assertRaises(ValueError):
                peers.bag(peers.line(wrong), virtuoso=True)
        del data["results"]["distinct"]
        with self.assertRaises(ValueError):
            peers.bag(peers.line(data), virtuoso=True)

    def test_transport_and_replay_do_not_share_profiles(self):
        spec = dict(variables=["s"], query_sha256="c" * 64, typed=[0, peers.digest(peers.bag(body(["s"], [])))])
        payload = peers.line(dict(head=dict(vars=["s"]), results=dict(bindings=[], ordered=True, distinct=False)))
        wire = peers.digest(payload)
        reply = dict(ns=1, bytes=len(payload), code=200, wire_sha256=wire, cache=None, status="complete")
        with TemporaryDirectory() as root, patch.object(peers_http, "exchange") as send:
            send.side_effect = lambda *a, **kw: (reply.copy(), payload)
            capture = peers_http.Capture(Path(root))
            result = capture.ask("host", "virtuoso", spec, b"x")
            self.assertEqual(result["status"], "ok")
            send.assert_called_once_with("host", b"x", False, send_close=False)
            other = capture.ask("host", "base", spec, b"x")
            self.assertEqual(other["status"], "invalid_answer")
            archives = {wire: (Path(root) / "answers" / (wire + ".gz")).read_bytes()}
            memo = {}
            row = dict(index=0, id="q", iteration=1, **result)
            spec["id"] = "q"
            peers_audit.sample(row, 0, 1, spec, "virtuoso", archives, memo)
            with self.assertRaises(ValueError):
                peers_audit.sample(row, 0, 1, spec, "virtuoso", archives, memo, legacy=True)
            with self.assertRaises(ValueError):
                peers_audit.sample(row, 0, 1, spec, "base", archives, memo)

    def test_select_terms_and_multiplicity(self):
        term = dict(type="uri", value="urn:a")
        a = peers.bag(body(["s", "t"], [dict(s=term), dict(t=term)]))
        b = peers.bag(body(["t", "s"], [dict(t=term), dict(s=term)]))
        self.assertEqual(a, b)
        self.assertNotEqual(a, peers.bag(body(["s", "t"], [dict(s=term), dict(s=term)])))
        self.assertNotEqual(peers.bag(body(["s"], [])), peers.bag(body(["t"], [])))
        for invalid in (b'{"head": {}, "head": {}}', body(["s", "s"], []), body(["s"], [dict(t=term)])):
            self.assertEqual(peers_http.verify(invalid, {}, False), dict(status="invalid_answer"))

    def test_count_diagnosis_retains_datatype(self):
        def count(value, kind):
            term = dict(type="literal", value=value, datatype="http://www.w3.org/2001/XMLSchema#" + kind)
            return peers.bag(body(["count"], [dict(count=term)]))

        expected = count("0", "integer")
        spec = dict(variables=["count"], typed=[1, peers.digest(expected)])
        self.assertEqual(peers.classify(spec, expected)["status"], "ok")
        self.assertEqual(peers.classify(spec, count("0", "int"))["status"], "count_representation")
        self.assertEqual(peers.classify(spec, count("1", "int"))["status"], "mismatch")
        self.assertEqual(peers.classify(spec, count("00", "integer"))["status"], "mismatch")

    def test_transport_aborts_before_uncleared_request(self):
        target = urlsplit("http://127.0.0.1:7777/")
        with patch.object(peers_http, "clear_cache", side_effect=RuntimeError), \
                patch.object(peers_http.http.client, "HTTPConnection") as request:
            self.assertEqual(peers_http.exchange(target, b"x", True), ({"status": "cache_error"}, None))
            request.assert_not_called()

    def test_cache_attestation_required(self):
        row = dict(index=0, iteration=-1, id="graph", status="timeout", ns=100,
                   cache={"num-results-unpinned": 1})
        with self.assertRaisesRegex(ValueError, "cache"):
            peers_audit.sample(row, 0, -1, dict(id="graph"), "qlever", {}, {})
        row["cache"]["num-results-unpinned"] = 0
        peers_audit.sample(row, 0, -1, dict(id="graph"), "qlever", {}, {})


class Snapshot(unittest.TestCase):
    @staticmethod
    def dictionary(root):
        # Synthetic tag and directory. The independent reader checks envelope and hashes only.
        header, block, text = b"RDFDID04", bytes([0, 1, 0]), b"<urn:s>"
        entry = struct.pack("<IQII", 1, 8, len(block), 8) + (1).to_bytes(8, "big")
        directory = entry + struct.pack("<I", len(text)) + text + bytes.fromhex(peers.digest(block))
        footer = struct.pack("<Q", len(directory)) + bytes.fromhex(peers.digest(header + directory))
        (root / "dictionary.unified").write_bytes(header + block + directory + footer)

    def test_references_and_checksums(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.dictionary(root)

            def write(name, row):
                payload = struct.pack("<QQQBBB", *row, 0, 0, 0)
                write_index(root / name, b"RDFIDX06", 1, [(0, row, payload)])
                return payload

            write("spo", (1, 2, 3))
            write("pso", (2, 1, 3))
            osp = write("osp", (3, 1, 2))
            ref = REFERENCE.pack(24, 0, 0, len(osp), crc32c(osp), 0, 0)
            write_index(root / "pos", b"RDFPOS02", 1, [(0, (2, 3, 1), ref)])
            result = peers_store.inspect(root)
            self.assertEqual(result["reference_rows"], 1)
            self.assertEqual(result["dictionary"], dict(blocks=1, zstd=0))
            write("pso", (2, 1, 4))
            with self.assertRaisesRegex(ValueError, "inconsistent permutations"):
                peers_store.inspect(root)
            data = bytearray((root / "dictionary.unified").read_bytes())
            data[8] = 1
            with self.assertRaisesRegex(ValueError, "payload hash"):
                peers_store.tags(data)


class Replay(unittest.TestCase):
    def test_mirrors_and_probe_exclusion(self):
        records, rows = [], []
        for i in range(2):
            records.append(dict(index=i, end=dict(oom=0, oom_kill=0, peak_bytes=33), build={},
                                outcomes={"ok": 37}, window_ns=10000, cause="engine_error"))
            rows.append(("f", dict(index=i, id="graph", iteration=-1, status="ok")))
            for n in range(4):
                rows.append(("f", dict(index=i, id="q", iteration=n, status="ok", ns=[9, 3, 2, 99][n] + 4*i)))
        self.assertFalse(peers_report.observed(records, rows)[1])
        for r in records:
            del r["cause"]
            r["warmed"] = dict.fromkeys(("cpu_usec", "read_bytes", "pgmajfault"), 0)
            r["end"].update(r["warmed"])
        summary, stats = peers_report.observed(records, rows)
        self.assertEqual(stats, {("f", "q"): [3, 7]})
        self.assertEqual(summary["strict_timed"]["samples"], 6)
        rows[0][1]["status"] = "mismatch"
        self.assertFalse(peers_report.observed(records, rows)[1])
        rows[0][1]["status"] = "ok"
        rows[1][1]["status"] = "mismatch"
        self.assertFalse(peers_report.observed(records, rows)[1])

    def test_balanced_geometric_mean(self):
        a = {("x", "q"): [1, 2], ("y", "q"): [4, 8]}
        b = {("x", "q"): [2, 4], ("y", "q"): [2, 4]}
        result = peers_report.contrast(a, b, a.keys())
        self.assertEqual(result["geomean"], 1)
        self.assertEqual(result["slower"], ["x/q"])
        self.assertEqual(result["leave_one_family_out"], {"x": 2, "y": .5})
        self.assertIsNone(peers_report.contrast(a, b, set()))

    def test_partial_execution_survives_audit(self):
        release = dict(binary_sha256="e"*64, archive_sha256="d"*64, revision="a"*40)
        flags = dict(build={}, query={})
        pin = dict(releases={"base": dict(release, label="sysref1"), "candidate": dict(release, label="sys1")},
                   driver="b"*40, boot_sha256="a"*64, kernel="6.0", arch="x86_64", cpus=list(range(4)),
                   policy=flags, policy_sha256=peers.digest(peers.encoded(flags)))
        # The first launch fails before its first request. The second hits the space guard.
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            args = SimpleNamespace(output=root/"raw", scratch=root/"stores", parent=root)
            stack.enter_context(patch.object(peers_run, "preflight", return_value=pin))
            budget = stack.enter_context(patch.object(peers_run, "Budget"))
            budget.return_value.create.side_effect = OSError("test failure")
            free = iter([2 << 30, 2 << 30])
            stack.enter_context(patch.object(peers_run, "available", side_effect=lambda _: next(free, 0)))
            stack.enter_context(patch.object(peers, "SIZE", 1))
            stack.enter_context(redirect_stdout(io.StringIO()))
            peers_run.run(args)
            job = peers_audit.load(args.output)
            self.assertEqual(len(job["samples"]), 3108)
            self.assertEqual(job["samples"][0]["cause"], "engine_error")
            self.assertEqual(job["samples"][37]["cause"], "disk_guard")
            self.assertEqual(peers_report.report(job)["all_six_cases"], 0)
            job["samples"][37]["cause"] = "time_guard"
            with self.assertRaisesRegex(ValueError, "raw file"):
                peers_audit.verify(job)
            job["complete"]["files"]["samples.jsonl"] = peers.digest(b"".join(map(peers.line, job["samples"])))
            with self.assertRaisesRegex(ValueError, "unbound omission"):
                peers_audit.verify(job)

    def test_archive_matches_response_bytes(self):
        payload = body(["s"], [dict(s=dict(type="uri", value="urn:1"))])
        wire = peers.digest(payload)
        spec = dict(id="intersection-select", variables=["s"], query_sha256="b"*64,
                    typed=[1, peers.digest(peers.bag(payload))])
        reply = dict(ns=500, bytes=len(payload), code=200, wire_sha256=wire, cache=None, status="complete")
        with TemporaryDirectory() as root, patch.object(peers_http, "exchange", return_value=(reply, payload)):
            capture = peers_http.Capture(Path(root))
            row = dict(index=2, id=spec["id"], iteration=0, **capture.ask(Mock(), "base", spec, b""))
            archives = {wire: (Path(root)/"answers"/(wire+".gz")).read_bytes()}
            peers_audit.sample(row, 2, 0, spec, "base", archives, {})
            row["typed"][1] = "a"*64
            with self.assertRaisesRegex(ValueError, "response classification"):
                peers_audit.sample(row, 2, 0, spec, "base", archives, {})


if __name__ == "__main__":
    unittest.main()
