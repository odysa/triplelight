"""Exercise the runner's anchor option with no processes or external inputs."""

from contextlib import contextmanager, redirect_stdout
from io import StringIO
import json
from types import SimpleNamespace
from unittest.mock import patch

from paired_metrics import analyze
from prepare import Case, digest, manifest
from test_paired_metrics import fixture
from test_protocol import Fixture
from worker import ANCHOR_POLICIES, worker_env
import run


class AnchorOptions(Fixture):
    def test_only_explicit_experiment_controls_survive(self):
        inherited = dict(TL_CRJ="paired", TL_CRJ_LOG="old", TL_CRJ_TRACE="old",
                         TL_CRJ_ANCHOR="early", TRIPLELIGHT_TRACE_PLAN="1")
        with patch.dict("os.environ", inherited, clear=True):
            self.assertEqual(worker_env(SimpleNamespace()), {})
            for anchor in ANCHOR_POLICIES:
                self.assertEqual(worker_env(SimpleNamespace(anchor=anchor)), {"TL_CRJ_ANCHOR": anchor})
            combined = SimpleNamespace(anchor="resume", crj="meeting", dispatch_path="diag", trace_path="trace")
            self.assertEqual(worker_env(combined),
                             dict(TL_CRJ_ANCHOR="resume", TL_CRJ="meeting", TL_CRJ_LOG="diag", TL_CRJ_TRACE="trace"))
            with self.assertRaises(ValueError):
                worker_env(SimpleNamespace(anchor="unknown"))

    def test_runner_passes_the_flag_to_both_interfaces_and_binds_optional_reference(self):
        (self.root / "MANIFEST").write_bytes(b"fake store")
        worker = self.root / "fake-worker"
        worker.write_bytes(b"fake worker")
        case = Case("paths", 1, b"SELECT * WHERE { ?x1 <urn:p> <urn:t> }")
        body = b'{"head":{"vars":["x1"]},"results":{"bindings":[{"x1":{"type":"bnode","value":"a"}}]}}'
        answer = run.check_body(body, {"x1"}, 10, 1, run.ISOLATED_BNODES)
        reference = self.root / "reference.json"
        reference.write_text(json.dumps(dict(
            manifest([case], "gate"), dataset="fixture", blank_node_check=run.ISOLATED_BNODES,
            answers={case.key: answer["typed"]},
        )))

        @contextmanager
        def session(mode, binary, args):
            observed[mode] = worker_env(args).get("TL_CRJ_ANCHOR")
            reply = dict(status="ok", start=1, wall_ns=100)
            if mode == "ids":
                reply.update(ids_ns=5, id_rows=1)
            else:
                reply.update(http_ns=50)
            yield SimpleNamespace(ask=lambda query: (reply, body))

        for policy in (None, *ANCHOR_POLICIES):
            observed = {}
            target = self.root / (policy or "baseline")
            command = [str(self.root), str(self.root), str(target), "--fixture-triples", "1",
                       "--ids", str(worker), "--http", str(worker), "--isolated-bnodes",
                       "--reference", str(reference), "--require-complete"]
            if policy:
                command += ["--anchor", policy]
            with patch.object(run, "session", session), patch.object(run, "cases", return_value=[case]), \
                    redirect_stdout(StringIO()):
                self.assertEqual(run.main(command), 0)
            receipt = json.loads((target / "receipt.json").read_bytes())
            self.assertEqual(observed, dict(ids=policy, http=policy))
            self.assertEqual(receipt["reference_sha256"], digest(reference.read_bytes()))
            self.assertEqual(receipt["blank_node_check"], run.ISOLATED_BNODES)
            self.assertNotIn("crj", receipt)
            self.assertNotIn("dispatch_log", receipt)
            if policy:
                self.assertEqual(receipt["crj_anchor"], policy)
            else:
                self.assertNotIn("crj_anchor", receipt)

    def test_pairing_records_policies_and_rejects_cross_arm_misattribution(self):
        base = fixture(self.root / "base", ["match"])
        next_ids = fixture(self.root / "next", ["match"], crj_anchor="frontier")
        http = fixture(self.root / "http", ["match"], ("http",), crj_anchor="resume")
        log = fixture(self.root / "log", ["match"], diagnostic=True, crj_anchor="early")
        paths = [("a", base), ("b", next_ids)]
        report = analyze(paths)
        self.assertEqual(report["runs"]["b/ids"]["inputs"]["strategy"]["crj_anchor"], "frontier")
        with self.assertRaisesRegex(ValueError, "anchor policies differ"):
            analyze([*paths, ("b", http)])
        with self.assertRaisesRegex(ValueError, "diagnostic anchor"):
            analyze(paths, [("b", log)])
