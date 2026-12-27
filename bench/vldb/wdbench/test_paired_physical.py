"""Uniform physical policy controls, without creating workers or reading private inputs."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import argparse
import json
from types import SimpleNamespace
from unittest.mock import patch

import paired_metrics
import paired_runs
import paired_subset
import paired_trace
from prepare import Case
from test_paired_metrics import fixture
from test_protocol import Fixture
from worker import PHYSICAL_AXES, physical_options, worker_env
import run

SETTINGS = dict(chain="paid-pivots", product="anchors", sip="auto")
WIRE = "chain=paid-pivots,product=anchors,sip=auto"


class Physical(Fixture):
    def test_explicit_axes_only_and_legacy_composition(self):
        inherited = dict(TL_PHYSICAL="crj=off,anchor=off", TL_CRJ="meeting", TL_CRJ_ANCHOR="early",
                         TL_PACKED_SOURCE="all", TL_PACKED_TRACE="1", TL_OPTIONAL_MASS="packed", TL_FUTURE="on")
        parser = argparse.ArgumentParser()
        physical_options(parser)
        with patch.dict("os.environ", inherited, clear=True):
            self.assertEqual(worker_env(parser.parse_args([])), {})
            self.assertIn("paid-terminal", PHYSICAL_AXES["chain"])
            self.assertIn("off", PHYSICAL_AXES["chain"])
            for axis, modes in PHYSICAL_AXES.items():
                for mode in modes:
                    env = worker_env(parser.parse_args(["--" + axis, mode]))
                    self.assertEqual(env, {"TL_PHYSICAL": f"{axis}={mode}"})
                with self.assertRaises(ValueError):
                    worker_env(SimpleNamespace(**{axis: "auto,crj=off"}))
            env = worker_env(SimpleNamespace(isolate_policies=True, **SETTINGS, crj="forward", anchor="frontier"))
            self.assertEqual(env, dict(TL_CRJ="forward", TL_CRJ_ANCHOR="frontier", TL_PHYSICAL=WIRE))

    def test_layout_and_sp2_controllers_keep_their_own_registered_settings(self):
        knobs = dict(TL_FAST_V5="1", TL_POS_COALESCE_BYTES="128", TL_OPTIONAL_EXTREMA="trace")
        with patch.dict("os.environ", dict(knobs, TL_PHYSICAL="chain=paid-pivots", TL_CRJ="off"), clear=True):
            self.assertEqual(worker_env(SimpleNamespace()), knobs)

    def test_opt_in_metadata_for_full_and_subset(self):
        worker = self.root / "MANIFEST"
        worker.write_bytes(b"fake worker")
        case = Case("paths", 128, b"SELECT * WHERE { ?x1 <urn:p> <urn:t> }")

        @contextmanager
        def session(mode, binary, args):
            observed.append(worker_env(args).get("TL_PHYSICAL"))
            reply = dict(status="memory_limit", start=1, wall_ns=100)
            yield SimpleNamespace(mode=mode, ask=lambda query: (reply.copy(), None))

        for suite in ("full", "subset"):
            for enabled in (False, True):
                observed = []
                target = self.root / f"{suite}-{enabled}"
                argv = [str(self.root), str(self.root), str(target), "--http", str(worker), "--ids", str(worker)]
                if enabled:
                    argv.extend(["--sip", "auto", "--product", "anchors", "--chain", "paid-pivots"])
                if suite == "subset":
                    argv.extend(["--case-list", "bindings", "--timing"])
                    module = paired_subset
                else:
                    argv.extend(["--suite", "full"])
                    module = run
                with patch.object(run, "cases", return_value=[case]), patch.object(module, "session", session), \
                        patch.object(paired_subset, "select", return_value=("bindings", [case])), \
                        patch.dict("os.environ", {"TL_PHYSICAL": "chain=weighted"}), redirect_stdout(StringIO()):
                    self.assertEqual(module.main(argv), 0)
                meta = json.loads((target / "receipt.json").read_bytes())
                self.assertEqual(observed, [WIRE if enabled else None] * 2)
                self.assertEqual("physical" in meta, enabled)
                if enabled:
                    self.assertEqual(meta["physical"], SETTINGS)
                self.assertNotIn("crj_anchor", meta)
                self.assertNotIn("crj", meta)
                self.assertNotIn("urn:p", json.dumps(meta))

    def test_paid_pivot_activation_is_explicit_and_bound_in_both_modes(self):
        binary = self.root / "MANIFEST"
        binary.write_bytes(b"fake")
        case = Case("paths", 128, b"SELECT * WHERE { ?s <urn:p> ?o }")

        @contextmanager
        def session(mode, _, args):
            env = worker_env(args)
            seen[mode] = env.get("TL_PHYSICAL"), env.get("TL_MEMORY_CHAIN")
            reply = dict(status="memory_limit", start=1, wall_ns=100)
            yield SimpleNamespace(mode=mode, ask=lambda query: (reply.copy(), None))

        for enabled in (False, True):
            seen = {}
            target = self.root / f"chain-{enabled}"
            argv = [str(self.root), str(self.root), str(target), "--http", str(binary), "--ids", str(binary),
                    "--timing", "--case-list", "bindings", "--chain", "paid-pivots"]
            if enabled:
                argv.extend(["--memory-chain", "paid-pivots"])
            with patch.object(paired_subset, "session", session), redirect_stdout(StringIO()), \
                    patch.object(paired_subset, "select", return_value=("bindings", [case])), \
                    patch.dict("os.environ", {"TL_MEMORY_CHAIN": "paid-pivots", "TL_PHYSICAL": "chain=off"}):
                self.assertEqual(paired_subset.main(argv), 0)
            expected = "paid-pivots" if enabled else None
            self.assertEqual(seen, dict.fromkeys(("ids", "http"), ("chain=paid-pivots", expected)))
            meta = json.loads((target / "receipt.json").read_bytes())
            summary = json.loads((target / "summary.json").read_bytes())
            self.assertEqual(meta["physical"], {"chain": "paid-pivots"})
            self.assertEqual("memory_chain" in meta, enabled)
            self.assertEqual("requested_modifiers" in summary, enabled)
            self.assertEqual(paired_runs.strategy(meta, False).get("memory_chain"), expected)
            if enabled:
                self.assertEqual(summary["requested_modifiers"], {"memory_chain": expected})

    def test_reject_missing_or_conflicting_chain_before_start_and_on_replay(self):
        for chain in (None, "off", "weighted", "paid-terminal"):
            controls = {"chain": chain} if chain else {}
            args = SimpleNamespace(memory_chain="paid-pivots", **controls)
            with self.assertRaisesRegex(ValueError, "requires --chain paid-pivots"):
                worker_env(args)
            meta = {"suite": "subset", "memory_chain": "paid-pivots"}
            if chain:
                meta["physical"] = controls
            with self.assertRaisesRegex(ValueError, "requires --chain paid-pivots"):
                paired_runs.strategy(meta, False)
            argv = [".", ".", ".", "--case-list", "bindings", "--memory-chain", "paid-pivots"]
            error = StringIO()
            with redirect_stderr(error), self.assertRaises(SystemExit):
                paired_subset.main(argv + (["--chain", chain] if chain else []))
            self.assertIn("requires --chain paid-pivots", error.getvalue())
        with self.assertRaisesRegex(ValueError, "invalid subset control"):
            paired_runs.strategy({"suite": "full", "memory_chain": "paid-pivots", "physical": SETTINGS}, False)

    def test_arm_agreement_including_dispatch(self):
        a = fixture(self.root / "base", ["match"])
        b = fixture(self.root / "next", ["match"], physical=SETTINGS)
        comparison = [("a", a), ("b", b)]
        report = paired_metrics.analyze(comparison)
        self.assertEqual(report["runs"]["b/ids"]["inputs"]["strategy"]["physical"], SETTINGS)
        http = fixture(self.root / "http", ["match"], ("http",))
        with self.assertRaisesRegex(ValueError, "physical controls differ"):
            paired_metrics.analyze([*comparison, ("b", http)])
        diagnostic = fixture(self.root / "log", ["match"], diagnostic=True, physical={"product": "off"})
        with self.assertRaisesRegex(ValueError, "diagnostic physical"):
            paired_metrics.analyze(comparison, [("b", diagnostic)])
        for i, invalid in enumerate(({}, {"chain": "auto"}, {"anchor": "early"}, {"sip": False})):
            root = fixture(self.root / f"bad{i}", ["match"], physical=invalid)
            with self.assertRaisesRegex(ValueError, "invalid physical"):
                paired_metrics.analyze([("a", a), ("b", root)])


def route(lines, controls=SETTINGS):
    return paired_trace.project(lines.encode(), b"", "baseline", None, controls)


CHAIN = ("plan_trace strategy=anchored-chain patterns=0 in=1 out=2 us=99 mode=paid-pivots outcome=Complete "
         "work=37 seeks=3 probes=5 seeds=2 arrivals=7 transfers=1 staged_rows=2\n")
PRODUCT = ("plan_trace strategy=anchor-product patterns=0 in=1 out=0 us=2 consumer=select "
           "components=2 leaves=1 passes=1 keys=2 links=3 witnesses=4 counts=5 leaf_ids=6 "
           "cells=7 bits=8 outcome=budget\n")


class Observed(Fixture):
    def test_legacy_width_route_does_not_prove_chain_selection(self):
        legacy = "plan_trace strategy=anchored-chain patterns=2 in=1 out=2 us=100 width=2 | #1[private text]\n"
        row = route(legacy)
        self.assertEqual(row["plans"], {"anchored-chain": 1})
        self.assertEqual(row["physical"], [])
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("physical", route(legacy, {}))

    def test_terminal_ceiling_charges_prefix_only_and_does_not_claim_every_attempt(self):
        policy = {"chain": "paid-terminal"}
        raw = CHAIN.replace("paid-pivots", "paid-terminal")
        self.assertNotIn("prefix_work", route(raw, policy)["physical"][0]["counters"])
        priced = raw.replace("work=37", "work=37 prefix_work=6 terminal_rows=8")
        self.assertEqual(route(priced, policy)["physical"][0]["counters"]["prefix_work"], 6)
        self.assertIsNotNone(route(priced)["error"])
        refusal = (priced.replace("Complete", "TerminalLimit").replace("out=2", "out=0")
                   .replace("staged_rows=2", "staged_rows=0").replace("prefix_work=6", "prefix_work=8"))
        record, = route(refusal, policy)["physical"]
        self.assertEqual(record["outcome"], "TerminalLimit")
        for altered in (
            refusal.replace("terminal_rows=8", "terminal_rows=7"),
            refusal.replace("terminal_rows=8", "terminal_rows=9"),
            refusal.replace("terminal_rows=8", ""),
            refusal.replace("prefix_work=8", "").replace("terminal_rows=8", ""),
            refusal.replace("staged_rows=0", "staged_rows=1"),
            priced.replace("prefix_work=6 terminal_rows=8", "prefix_work=37 terminal_rows=37"),
            priced.replace("paid-terminal", "paid-pivots"),
        ):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                route(altered, policy)

    def test_chain_modes_work_and_abort(self):
        with self.assertRaises(ValueError):
            route(CHAIN.replace("paid-pivots", "off"), {"chain": "off"})
        for mode in PHYSICAL_AXES["chain"]:
            if mode == "off":
                continue
            result = route(CHAIN.replace("paid-pivots", mode), {"chain": mode})
            self.assertIsNone(result["error"])
            self.assertEqual(result["physical"][0]["counters"]["staged_rows"], 2)
        failed = CHAIN.replace("Complete", "RowLimit").replace("out=2", "out=0")
        summary = paired_subset.process([dict(status="memory_limit", reference="incomplete", trace=route(failed))])
        self.assertEqual(summary["physical"]["chain"]["outcomes"]["RowLimit"], 1)
        self.assertEqual(summary["physical"]["chain"]["counters"]["probes"], 5)
        with self.assertRaises(ValueError):
            route(CHAIN.replace("Complete", "WorkLimit"))
        with self.assertRaises(ValueError):
            route(CHAIN.replace("work=37", "work=2"))
        self.assertEqual(route(CHAIN, {"chain": "replay"})["error"], "policy_conflict")

    def test_declines_preserve_work_and_native_counters(self):
        accepted = PRODUCT.replace("budget", "accepted").replace("out=0", "out=1")
        summary = paired_trace.physical_summary([route(CHAIN + PRODUCT), route(accepted)])
        self.assertEqual(summary["product"]["outcomes"], {"accepted": 1, "budget": 1})
        self.assertEqual(summary["product"]["counters"]["witnesses"], 8)
        self.assertEqual(summary["product"]["maxima"]["bits"], 8)
        self.assertEqual(summary["chain"]["counters"]["work"], 37)
        self.assertEqual(route(PRODUCT, {"product": "off"})["error"], "policy_conflict")
        self.assertEqual(route(accepted), route(accepted.replace("us=2", "us=1234")))
        with self.assertRaises(ValueError):
            route(PRODUCT.replace("out=0", "out=1"))

    def test_sip_declined_physical_event_is_not_an_executed_strategy(self):
        declined = ("physical_trace operator=triangle_seed event=declined sip_policy=Auto sip_seed_rows=19 "
                    "sip_decision=fallback sip_reason=domain_unavailable\n")
        row = route(declined)
        self.assertFalse(row["plans"])
        self.assertEqual(row["physical"][0]["reason"], "domain_unavailable")
        read = ("plan_trace strategy=triangle-seed-mask patterns=0 in=1 out=4 us=88 sip_policy=Auto "
                "sip_seed_rows=19 sip_filter_rows=20 mask=Bitmap blocks_read=2 blocks_skipped=3 "
                "frame_bytes=50 frame_bytes_skipped=70 sip_decision=admitted\n")
        summary = paired_trace.physical_summary([row, route(read)])["sip"]
        self.assertEqual(summary["outcomes"], {"fallback": 1, "admitted": 1})
        self.assertEqual(summary["mask"], {"bitmap": 1})
        self.assertEqual(summary["counters"]["frame_bytes_skipped"], 70)
        self.assertEqual(summary["counters"]["sip_seed_rows"], 38)
        failed = "physical_trace operator=group_mask event=block_read_failed sip_policy=Auto sip_key_rows=55\n"
        self.assertEqual(route(failed)["physical"][0]["outcome"], "block_read_failed")
        with self.assertRaises(ValueError):
            route(failed.replace("block_read_failed", "private"))

    def test_loop_certificate_distinguishes_admission_from_a_candidate(self):
        plan = (b"plan_trace strategy=disjoint-loop-guards loop_counts=1 loop_rows=7 loop_examined=7 "
                b"loop_hits=0 loop_loaded=7 loop_skipped=0 loop_seeks=0 loop_bytes=128 "
                b"loop_outcome=Exhausted | private step\n")
        record = paired_trace.project(plan, b"", "baseline", None, {"disjoint": "loop-guards"})
        self.assertIsNone(record["error"])
        self.assertEqual(record["physical"][0]["counters"]["loop_examined"], 7)
        self.assertNotIn("private", str(record))
        wrong = paired_trace.project(plan, b"", "baseline", None, {"disjoint": "loop"})
        self.assertEqual(wrong["error"], "policy_conflict")
        with self.assertRaisesRegex(ValueError, "uncertified"):
            paired_trace.project(plan.replace(b"Exhausted", b"Candidate"),
                                 b"", "baseline", None, {"disjoint": "loop-guards"})
