import copy
import json
from pathlib import Path
import tempfile
import unittest

import hdt_gates as g
import hdt_mirror as m


def fixture():
    ref = {
        "query_sha256": {str(i): str(i) * 64 for i in range(30)},
        "answers": {str(i): [i, f"{i:064x}"] for i in range(13)},
    }
    rows = []
    for key in ref["query_sha256"]:
        row = dict(case=key, mode="ids", wall_ns=30 - int(key), reference="incomplete", status="memory_limit")
        if key in ref["answers"]:
            row.update(typed=ref["answers"][key], status="ok", reference="match")
        row["cgroup"] = {"oom_kill_delta": 0, "oom_delta": 0}
        rows.append(row)
    return rows, ref


class TestGate(unittest.TestCase):
    def test_coverage_includes_refusals(self):
        rows, ref = fixture()
        result = g.count(rows, "ids", ref)
        self.assertEqual((result["verified"], result["counts"]["memory_limit"]), (13, 17))
        self.assertEqual((result["p50_ok_ns"], result["p95_ok_ns"], result["p99_ok_ns"]), (24, 30, 30))
        rows[0].pop("typed")
        rows[0].update(status="timeout", reference="incomplete")
        self.assertEqual(g.count(rows, "ids", ref)["missing_reference_keys"], ["0"])

    def test_independent_count(self):
        rows, ref = fixture()
        for change in (
            dict(typed=[0, "f" * 64]),
            dict(typed=[1, "0" * 64]),
            dict(status="invalid_answer"),
            dict(reference="unverified"),
            dict(mode="http"),
            dict(case="1"),
            dict(wall_ns=0),
        ):
            bad = [dict(rows[0], **change), *rows[1:]]
            with self.assertRaises(ValueError):
                g.count(bad, "ids", ref)
        with self.assertRaises(ValueError):
            g.count(rows[:-1], "ids", ref)

    def test_cross_physical_with_query(self):
        schedules = [list(g.schedule(arm, i >= 2)) for i, arm in enumerate(m.ORDER)]
        self.assertEqual(list(map(len, schedules)), [12, 8, 8, 12])
        for arm, runs in zip(m.ORDER, schedules):
            self.assertEqual(len({name for name, *_ in runs}), len(runs))
            for a, b in zip(runs[::2], runs[1::2]):
                self.assertEqual(a[1:3], b[1:3])
                self.assertEqual((a[3], b[3]), ("evict", "repeat"))
                self.assertTrue(arm == "main" or a[1] != "main")
        for i in range(2):
            self.assertEqual(schedules[i][::2], schedules[3 - i][-2::-2])


class TestIdentity(unittest.TestCase):
    def test_one_exit_contract_for_both_procfs_outcomes(self):
        h = m.build
        proc = dict(read_bytes=4096, write_bytes=8192, rchar=80, wchar=30, syscr=2, syscw=1)
        billed = dict(input_blocks=8, output_blocks=16, observed_read=4096, observed_write=4096)

        def check(phase="build", meter=h.METER, **fields):
            report = {"format": h.BLOCKS, "io_meter": meter, phase: dict(billed, process_io=None) | fields}
            return h.io_totals(report, phase)

        self.assertEqual(check(), (4096, 8192))
        self.assertEqual(check(process_io=proc), check())
        self.assertEqual(check("verify", output_blocks=0, observed_write=0), (4096, 0))
        for change in (
            dict(observed_write=8193),
            dict(observed_read=None),
            dict(observed_read=False),
            dict(process_io={}),
            dict(process_io=dict(proc, syscr=False)),
            dict(process_io=dict(proc, write_bytes=4096)),
            dict(process_io=dict(proc, read_bytes=4097)),
            dict(input_blocks=8.0),
            dict(output_blocks=True),
            dict(input_blocks=0, observed_read=0),
            dict(output_blocks=0, observed_write=0),
            dict(meter="procfs"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(**change)
        # A previous unsuccessful run cannot be rescued by this meter.
        old = {"format": h.PROCFS, "build": dict(billed, process_io=None)}
        self.assertEqual(h.io_totals(old, "build", complete=False), (None, None))
        with self.assertRaisesRegex(ValueError, "missing process IO"):
            h.io_totals(old, "build")
        with self.assertRaisesRegex(ValueError, "mixed IO"):
            h.io_totals(dict(old, io_meter=h.METER), "build")

    def test_check_frozen_executables(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, arm in enumerate(("main", "integrated")):
                binary = root / "bin" / arm
                binary.mkdir(parents=True)
                for tool in m.TOOLS:
                    (binary / tool).write_text(arm + tool)
                (root / f"{arm}.ready").write_text(str(i) * 40 + " " + str(i) * 64)
            m.register(root, "1" * 36, "a" * 40)
            pin = root / "protocol.json"
            plan = g.read(pin)
            self.assertEqual(plan["order"], list(m.ORDER))
            self.assertEqual(plan["limits"], g.LIMITS)
            name = "integrated"
            rel = plan["releases"][name]
            report = dict(
                arm=name,
                format=m.build.BLOCKS,
                io_meter=plan["io_meter"],
                revision=rel["revision"],
                boot=plan["boot"],
                scripts=plan["protocol"],
                binaries=rel["bins"],
            )
            m.match(report, name, plan)
            for key in ("revision", "boot", "arm", "format", "io_meter"):
                with self.assertRaises(ValueError):
                    m.match(dict(report, **{key: "bad"}), name, plan)
            bad = copy.deepcopy(report)
            bad["binaries"]["triplelight"] = "b" * 64
            with self.assertRaises(ValueError):
                m.match(bad, name, plan)
            digest = m.sha256(pin)
            plan["order"].reverse()
            plan["limits"]["timeout_s"] += 1
            pin.write_text(json.dumps(plan))
            with self.assertRaisesRegex(ValueError, "registration"):
                m.read_policy(root, digest)
            with self.assertRaisesRegex(ValueError, "changed trial"):
                m.read_policy(root, m.sha256(pin))
            with self.assertRaisesRegex(ValueError, "identical"):
                m.policy({"main": rel, "integrated": rel}, plan["boot"], plan["driver"])
