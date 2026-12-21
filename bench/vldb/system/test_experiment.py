"""Audit the deployment and accounting boundaries without a live worker."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock

from audit import Replay, grouped, memory_by_request, verify_components
from bursts import frames
from experiment import freeze
from observation import condition, signature
from system_plan import BUILD, CROSS, MODES, PANEL, POLICIES, PRIMARY, campaign, requests
from system_report import completion, contrasts, distributions, quantiles, usage


class Registration(TestCase):
    def test_mirror_and_disjoint_diagnostics(self):
        schedule = list(campaign(list(PANEL), MODES, 2, CROSS, (1, 4), 3, True))
        for builds in (False, True):
            halves = [[dict(t, half=0) for t in schedule if t["half"] == half and
                       t["kind"] != "probe" and (t["kind"] == "build") == builds] for half in (0, 1)]
            self.assertEqual(halves[0], halves[1][::-1])
            if builds:
                self.assertEqual(len(halves[0]), len(BUILD))
        treatments = set()
        probes = set()
        for job in schedule:
            if job["kind"] == "build":
                continue
            key = job["layout"], job["policy"]
            self.assertIn(key[1], POLICIES)
            if job["kind"] == "probe":
                self.assertEqual(job["mode"], "ids")
                self.assertNotIn(key, probes)
                probes.add(key)
            elif job["kind"] == "latency":
                if key[0] != "main":
                    treatments.add(key)
                self.assertFalse(probes)
                slots = list(requests(job))
                self.assertEqual(slots[0], dict(query=PRIMARY, repeat=0, cache="cold-open"))
                expected = job["queries"][::-1] if job["half"] else job["queries"]
                self.assertEqual([s["query"] for s in slots[1:]], expected * 2)
        self.assertEqual(probes, treatments)

    def test_unused_components_are_identical_across_layouts_and_halves(self):
        builds = {(0, "main"): dict(files={"osp": 10, "pos": 12}),
                  (1, "runs"): dict(files={"osp": 10, "pos": 12}),
                  (0, "shared"): dict(files={"osp": 10, "pos": 9})}
        verify_components(builds)
        for name, column in (("runs", "pos"), ("shared", "osp"), ("main", "pos")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, column):
                verify_components(builds | {(1 if name != "runs" else 0, name): dict(files={column: 11})})

    def test_held_registration_precedes_generation(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            args = SimpleNamespace(panels=["reference"], modes=["ids"], main=root / "a", candidate=root / "b",
                                   runs=3, smoke=False, salt=None, family="clustered", freeze=None,
                                   diagnostics=True, size=257)
            for path, flag in ((args.main, "a"), (args.candidate, "b")):
                path.mkdir()
                (path / "revision").write_text(flag * 40)
                for name in ("triplelight", "wdbench-ids", "wdbench-probe"):
                    (path / name).write_text(flag + name)
            training = freeze(args)
            args.family, args.salt = "braid", "mock-salt-for-hash-only"
            with self.assertRaisesRegex(ValueError, "registered"):
                freeze(args)
            args.freeze = training["fingerprint"]
            self.assertEqual(freeze(args), training)
            args.runs += 1
            with self.assertRaises(ValueError):
                freeze(args)
            args.runs -= 1
            (args.candidate / "wdbench-probe").write_bytes(b"new")
            with self.assertRaises(ValueError):
                freeze(args)

    def test_failed_process_preserves_assignment(self):
        options = dict(smoke=True)
        replay = Replay(None, dict(cases=[]), options)
        plan = dict(kind="throughput", mode="http", half=1, clients=4, repeats=3)
        result = list(replay.calls(plan, dict(status="startup_failed"), []))
        self.assertEqual(len(result), 12)
        self.assertEqual(completion(result), dict(assigned=12, statuses={"missed": 12}, fraction=0))
        with self.assertRaisesRegex(ValueError, "missing calls"):
            list(replay.calls(plan, dict(status="complete"), []))


class Transport(TestCase):
    def test_burst_keeps_each_client_and_non_success(self):
        header = b"burst 2 110\n"
        first = b"0 0 ok 13 1 3\nabc"
        second = b"1 0 timeout 100 0 0\n"
        ns, rows = frames(io.BytesIO(header + first + second), "owned", 2, 1, 10)
        self.assertEqual((ns, rows[0][0]["owned_rows"], rows[0][1], rows[1][0]["status"]),
                         (110, 1, b"abc", "timeout"))
        for data in (header + second + first, header + first[:-1],
                     header + first + second.replace(b"100", b"111")):
            with self.assertRaises((ValueError, EOFError)):
                frames(io.BytesIO(data), "ids", 2, 1, 10)

    def test_memory_is_by_request_even_when_pipe_wins_the_race(self):
        actual = [dict(slot=i, status="ok", start_bytes={"memory": 0}, end_bytes={"memory": 0})
                  for i in range(2)]
        with TemporaryDirectory() as d:
            file = Path(d) / "memory"
            first, second = (json.dumps(dict(v=1, request=i)) + "\n" for i in (1, 2))
            file.write_text(first + second)
            self.assertEqual(set(memory_by_request(file, actual)), {1, 2})
            for data in (second + first, first, first + second + second, first + second.rstrip()):
                file.write_text(data)
                with self.assertRaises(ValueError):
                    memory_by_request(file, actual)

    def test_cold_condition_must_observe_complete_eviction(self):
        with mock.patch("observation.layout.evict") as evict, mock.patch(
            "observation.residency", return_value=dict(resident=1, pages=2)
        ):
            with self.assertRaises(RuntimeError):
                condition(None, True, False)
            self.assertEqual(evict.call_count, 3)

    def test_signature_preserves_missing_and_duplicate_values(self):
        binding = dict(x={"type": "uri", "value": "urn:x"})
        def body(rows):
            return json.dumps(dict(head=dict(vars=["x"]), results=dict(bindings=rows))).encode()
        self.assertNotEqual(signature(body([binding])), signature(body([binding, binding])))
        self.assertNotEqual(signature(body([{}])), signature(body([])))
        self.assertEqual(signature(body([{}, binding])), signature(body([binding, {}])))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            signature(b'{"head": {}, "head": {}}')

    def test_missing_end_and_crossed_workers_are_rejected(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "log"
            begin = dict(index=0, event="start", t_ns=1)
            for suffix in ([], [dict(index=1, event="end", t_ns=2)]):
                path.write_text("".join(json.dumps(x) + "\n" for x in [begin] + suffix))
                with self.assertRaises(ValueError):
                    list(grouped(path, [{}]))


class Statistics(TestCase):
    def test_no_geomean_when_a_paired_run_fails(self):
        result = []
        for layout in ("main", "compact"):
            for half in (0, 1):
                query = dict(query=PRIMARY, cache="warm", ids_ns=100, status="ok")
                if layout == "compact" and half:
                    query["status"] = "timeout"
                result.append(dict(index=len(result), requests=[query], receipt=dict(status="complete"),
                                   launch=dict(kind="latency", mode="ids", half=half,
                                               layout=layout, policy="default")))
        _, samples = distributions(result, False)
        self.assertIsNone(samples[-1]["paired_medians_ns"])
        self.assertTrue(all(c["all_assigned_geomean"] is None
                            for c in contrasts(samples) if c["layout"] == "compact"))
        _, samples = distributions(result, True)
        self.assertTrue(all(s["successful_ns"] is None for s in samples))

    def test_quantiles_and_counter_reversal(self):
        self.assertEqual(quantiles(range(1, 101)), dict(p50=50, p95=95, p99=99))
        values = dict(read_bytes=1, write_bytes=2, minor=3, major=1, user_ticks=20, system_ticks=4,
                      ticks_per_s=100, hwm_bytes=64)
        self.assertEqual(usage(values)["cpu_s"], 0.24)
        with self.assertRaisesRegex(ValueError, "counter reversal"):
            usage(values, dict(major=2))
