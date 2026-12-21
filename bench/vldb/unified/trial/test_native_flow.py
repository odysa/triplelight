"""Audit refusals, the registered comparison and a real two-input pipeline."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import flow_checks as verify
import flow_replay
import native_flow as n


class Native(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_frozen_schedule(self):
        launch = n.design()["launches"]
        self.assertEqual(len(launch), 14)
        self.assertEqual(len(set(x["name"] for x in launch)), 14)
        for key in ("cold", "warm"):
            self.assertEqual(
                [
                    x["arm"]
                    for x in launch
                    if x["state"] == key and x["action"] == "probe"
                ],
                list("AEEA") if key == "cold" else list("EAAE"),
            )
        self.assertEqual(launch[-3]["orders"], ["spo", "pos"])
        self.assertEqual(launch[-1]["name"], "E-pos")
        self.assertEqual(launch[-1]["cache_files"], ["pos", "image"])

    def test_cache_is_measured_not_requested(self):
        data = dict(
            verified=True, state="cold", pages=[dict(file="spo", pages=2, resident=0)]
        )
        verify.cache_start(data, ["spo"], "cold", {"spo": 4097}, 4096)
        for mutation in (dict(resident=1), dict(file="pos"), dict(pages=1)):
            altered = dict(data, pages=[dict(data["pages"][0], **mutation)])
            with self.assertRaises(ValueError):
                verify.cache_start(altered, ["spo"], "cold", {"spo": 4097}, 4096)

    def test_stream_length_and_digest(self):
        meta = dict(
            schema="native-feed-v1",
            encoding="u64le[3]",
            order="spo",
            rows=10,
            sha256="a" * 64,
            sample=0,
            sample_sha256=None,
        )
        self.assertEqual(verify.reader(meta, "spo", 10), "a" * 64)
        for bad in (
            dict(encoding="big"),
            dict(rows=9),
            dict(order="pos"),
            dict(sha256="b" * 64),
            dict(sample=True),
            dict(rows=10.0),
        ):
            with self.assertRaises(ValueError):
                verify.reader(dict(meta, **bad), "spo", 10, "a" * 64)

    def test_duplicates_and_missing_probes(self):
        tape = self.root / "out"
        data = [
            dict(order=o, sample=i, kind=k, rows=int(k != "miss"), hash=30)
            for o in range(6)
            for i in range(4)
            for k in n.field.KINDS
        ]

        def write(lines):
            tape.write_text("".join(json.dumps(x) + "\n" for x in lines))

        write(data)
        self.assertEqual(len(verify.answers(tape, "truth")), 120)
        for altered in (
            data[1:],
            data[::-1],
            data + [data[0]],
            [dict(data[0], order=False), *data[1:]],
            [dict(data[0], rows=2), *data[1:]],
        ):
            write(altered)
            with self.assertRaises(ValueError):
                verify.answers(tape, "truth")
        tape.write_text('{"order":1,"order":0}')
        with self.assertRaisesRegex(ValueError, "duplicate field"):
            verify.answers(tape, "truth")

    def test_serialized_size_and_reconstruction(self):
        path = self.root / "stdout"
        f = dict(
            bytes=123,
            payload=97,
            navigation=4,
            replicas=2,
            framing=20,
            source=5,
            pos_source=5,
            rows=5,
            spill=0,
            write_ns=7,
            build_ns=1,
        )

        def emit(row):
            path.write_text(" ".join(f"{k}={v}" for k, v in row.items()))

        emit(f)
        verify.build(self.root, "F", 5, dict(bytes=123))
        for bad in (
            dict(pos_source=3),
            dict(spill=1),
            dict(framing=17),
            dict(navigation=-1, replicas=7),
        ):
            emit(dict(f, **bad))
            with self.assertRaises(ValueError):
                verify.build(self.root, "F", 5, dict(bytes=123))
        result = dict(
            rows=5, distinct=5, verified=1, complete=1, input_bytes=123, walk=1
        )
        emit(result)
        verify.reconstruction(self.root, "F", "spo", 5, dict(bytes=123))
        for k in result:
            emit(dict(result, **{k: 0}))
            with self.assertRaises(ValueError):
                verify.reconstruction(self.root, "F", "spo", 5, dict(bytes=123))

    def test_missing_trace_does_not_erase_independent_arms(self):
        images = {}
        stages = {s.name: s for s in n.schedule()}
        for name in ("E-build", "F-build"):
            n.prerequisites(stages[name], images, None, None)
        for name in ("truth", "0-A-cold", "E-pos"):
            with self.assertRaises(ValueError):
                n.prerequisites(stages[name], images, None, None)

    @unittest.skipUnless(
        os.getenv("FLOW_CLI") and os.getenv("FLOW_SUITE"), "four separate workers"
    )
    def test_snapshot_end_to_end(self):
        suite = Path(os.environ["FLOW_SUITE"]).resolve()
        store = self.root / "store"
        graph = self.root / "input.nt"
        with graph.open("x") as out:
            for i in range(257):
                for j in range(21):
                    print(
                        f"<urn:x{i}> <urn:p{j % 4}> <urn:x{(i + j) % 257}> .", file=out
                    )
                print(f"<urn:x{i}> <urn:p0> <urn:x{i}> .", file=out)
        subprocess.run(
            [
                os.environ["FLOW_CLI"],
                "build-disk",
                graph,
                store,
                "--orders=4",
                "--parallel-load=1",
                "--build-memory-mb=64",
            ],
            check=True,
            capture_output=True,
        )
        projection = self.root / "rows"
        data = subprocess.run(
            [suite / "production-feed", "spo", store, "1000", projection],
            check=True,
            capture_output=True,
        )
        receipt = json.loads(data.stderr)
        self.assertEqual(receipt["rows"], 5397)
        output = self.root / "panel"
        output.mkdir()
        trace = output / "trace"
        trace.write_bytes(
            b"".join(
                n.field.PROBE.pack(*row) for row in n.field.sample(projection, 1000)
            )
        )

        def cache(paths, state):
            def page(f):
                count = (f.stat().st_size + 4095) // 4096
                return dict(
                    file=f.name, pages=count, resident=count if state == "warm" else 0
                )

            return dict(verified=True, state=state, pages=[page(f) for f in paths])

        with (
            patch.object(n.p, "boot", return_value="fixture"),
            patch.object(n, "cache", side_effect=cache),
        ):
            trial = n.Trial(suite, store, output, 5397, "fixture")
            self.assertEqual(
                trial.execute(n.identity(trace), {"spo": receipt["sha256"]}), 0
            )
        for s in n.schedule():
            self.assertEqual(n.read(output / s.name / "verdict.json"), {"status": "ok"})
        self.assertEqual(
            n.read(output / "F-build/resources.json")["temporary_end_bytes"], 0
        )

        protocol = self.root / "protocol.json"
        tools = n.tool_info(suite)
        n.save(protocol, dict(boot="fixture", design=n.design(), tools=tools))
        metadata = {k: n.identity(store / k) for k in n.STORE}
        with (
            patch.dict(n.STORE, {k: v["sha256"] for k, v in metadata.items()}),
            patch.object(n.p, "SOURCE_ROWS", 5397),
        ):
            snapshot = n.store_info(metadata)
        pin = n.identity(trace)
        n.save(
            output / "projection.json",
            dict(
                trace=pin, anchors=list(n.field.PROBE.iter_unpack(trace.read_bytes()))
            ),
        )
        n.save(
            output / "binding.json",
            dict(
                boot="fixture",
                store=snapshot,
                trace=pin,
                tools=tools,
                initial={"spo": receipt["sha256"]},
                protocol=n.identity(protocol),
            ),
        )
        n.save(output / "finished.json", dict(boot="fixture", status=0))
        with patch.object(n, "store_info", return_value=snapshot):
            report = flow_replay.replay(output, protocol, None)
            self.assertEqual(len(report["attempts"]), 14)
            self.assertEqual(report["attempts"]["1-E-warm"]["requests"], 120)
            actual = output / "E-pos" / "pos.log"
            altered = n.read(actual)
            altered["sha256"] = "1" * 64
            actual.write_text(json.dumps(altered))
            with self.assertRaisesRegex(ValueError, "source digest drift"):
                flow_replay.replay(output, protocol, None)


if __name__ == "__main__":
    unittest.main()
