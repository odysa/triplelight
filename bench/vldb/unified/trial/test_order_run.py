"""Protocol mutation and executable smoke tests. Fixtures never provide timings."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from matrix import save
import order_policy as plan
import order_receipts as audit
import order_run
from order_register import registration
from questions import SPO, Reference
from resources import identity


def fake_cache(paths, state):
    pages = []
    for path in paths:
        n = (path.stat().st_size + 4095) // 4096
        pages.append(
            dict(file=path.name, pages=n, resident=n if state == "warm" else 0)
        )
    return dict(state=state, verified=True, pages=pages)


class Protocol(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.study = order_run.Study(self.root, self.root, self.root, self.root)

    def test_registration_binds_parent_and_executables(self):
        for name in plan.TOOLS:
            (self.root / name).write_bytes(name.encode())
        parent = self.root / "protocol.json"
        boot = "abcd1234-1020-4330-8901-111111112222"
        save(parent, dict(boot=boot))
        params = (self.root, "a" * 40, boot, parent)
        before = registration(*params)
        self.assertEqual(before["primary"], identity(parent))
        (self.root / "checked-stream").write_bytes(b"new")
        self.assertNotEqual(before["tools"], registration(*params)["tools"])
        parent.write_text(json.dumps(dict(boot=boot.replace("1", "8"))))
        with self.assertRaises(ValueError):
            registration(*params)

    def test_launch_sequence(self):
        batch = plan.schedule("projection")
        self.assertEqual(len(set(s.name for s in batch)), 24)
        self.assertEqual(
            [s.arm for s in batch if s.action == "build"],
            ["0-batch", "1-stream", "2-stream", "3-batch"],
        )
        self.assertEqual([s.action for s in batch if s.orders], list(plan.ORDERS))
        self.assertEqual([s.arm for s in batch if s.orders], ["1-stream"] * 6)
        for s in batch + plan.schedule("native"):
            command, _ = self.study.command(s)
            self.assertEqual(command.count("@second"), max(0, len(s.orders) - 1))
            self.assertEqual(tuple(self.study.producers(s)), s.orders)
        build, verify, spo, pos = plan.schedule("native")
        self.assertEqual(build.inputs(), ("pos", "spo"))
        self.assertEqual(verify.inputs(), ("image",))
        self.assertEqual(spo.inputs(), ("spo", "image"))
        self.assertEqual(pos.inputs(), ("pos", "image"))
        self.assertEqual(self.study.command(build)[0][-3:-1], ["-", "@second"])

    def test_stream_denominator_and_image(self):
        phase = plan.schedule("native")[0]
        n = phase.rows
        save(self.root / "image.json", dict(bytes=400, sha256="f" * 64))
        header = dict(
            action="build",
            distinct=n,
            pos_records=n,
            spo_records=n,
            alphabet=[8, 4, 7],
            projected=True,
            groups=32,
            grant=plan.GRANT,
            array_bytes=[1, 2, 3],
            stamp="0102030405060708",
            payload=240,
            navigation=80,
            replicas=0,
            framing=80,
            total=400,
        )
        path = self.root / "stdout"
        save(path, header)
        self.assertEqual(audit.construction(self.root, phase)["image"]["bytes"], 400)
        for change in (
            dict(total=399),
            dict(payload=239),
            dict(pos_records=n - 1),
            dict(spo_records=n + 1),
            dict(navigation=79, replicas=1),
            dict(grant=0),
            dict(array_bytes=[0, 1, 2]),
            dict(alphabet=[0, 1, 2]),
            dict(distinct=9),
        ):
            path.write_text(json.dumps(dict(header, **change)))
            with self.assertRaises(ValueError):
                audit.construction(self.root, phase)

    def test_wrong_physical_feed(self):
        path = self.root / "pos.log"
        item = dict(
            order="pos", rows=9, capacity=9, bytes=216, load_sort_ns=8, emit_ns=2
        )
        save(path, item)
        self.assertEqual(audit.sorted_feed(path, "pos", 9), item)
        with self.assertRaises(ValueError):
            audit.sorted_feed(path, "pso", 9)
        path.write_text(path.read_text().replace("{", '{"rows":9,'))
        with self.assertRaises(ValueError):
            audit.sorted_feed(path, "pos", 9)

    def test_sort_failure_and_wait4(self):
        phase = plan.Phase("1-stream", "pos")
        use = dict(
            processes=dict(
                worker=dict(exit_code=0, max_rss_bytes=20),
                pos=dict(exit_code=1, max_rss_bytes=40),
            ),
            rss_largest_process=40,
            rss_sum_of_maxima=60,
        )
        with self.assertRaises(ValueError):
            audit.pipe(self.root, phase, {}, use)
        use["processes"]["pos"]["exit_code"] = 0
        use["rss_sum_of_maxima"] = 40
        with self.assertRaises(ValueError):
            audit.pipe(self.root, phase, {}, use)

    def test_wrong_order_rejected(self):
        phase = plan.Phase("1-stream", "pso")
        loc = self.root / "stdout"
        counter = f"verified=1 order=2 rows={phase.rows} bytes=16 grant={plan.GRANT} open_ns=1 scan_ns=2 read_bytes=3 decoded=4 sorted=5 buffered=6"
        loc.write_text(counter)
        self.assertEqual(
            audit.ordered(self.root, phase, dict(bytes=16))["rows"], phase.rows
        )
        for alter in (
            counter.replace("order=2", "order=3"),
            counter + " rows=0",
            counter.replace("verified=1", "verified=0"),
            counter.replace("sorted=5", "sorted=-5"),
        ):
            loc.write_text(alter)
            with self.assertRaises(ValueError):
                audit.ordered(self.root, phase, dict(bytes=16))

    @unittest.skipUnless(os.getenv("TL_ORDER_SUITE"), "requires pinned executables")
    def test_executable_projection(self):
        rows = [
            (s, p, o)
            for s in range(1, 84)
            for p in range(1, 4)
            for o in (1, p + 1, s + 4, s | (1 << 60))
        ]
        rows = sorted(set(rows))
        source = self.root / "source/rows.bin"
        source.parent.mkdir()
        source.write_bytes(b"".join(SPO.pack(*r) for r in rows))
        ref = Reference(source, 17, 21764, 3_000_000)
        ref.generate(self.root / "packet")
        self.assertEqual(len(ref.answers), 697)
        suite = Path(os.environ["TL_ORDER_SUITE"]).resolve()
        study = order_run.Study(suite, self.root, self.root, self.root)
        earlier = {}
        with (
            patch.object(plan, "SAMPLE", len(rows)),
            patch.object(plan, "SUBJECTS", 83),
            patch.object(order_run, "cache", fake_cache),
            patch.object(plan, "RESERVE", 0),
            patch.object(
                order_run.shutil,
                "disk_usage",
                return_value=type("Usage", (), dict(free=64 << 30)),
            ),
        ):
            for phase in plan.schedule("projection"):
                folder = self.root / phase.name
                folder.mkdir()
                sizes = study.measure(phase, folder, earlier)
                self.assertEqual(
                    audit.strict(folder / "resources.json")["status"],
                    "ok",
                    (phase.name, (folder / "stderr").read_text()),
                )
                earlier[phase.name] = audit.assess(
                    folder, phase, sizes, {}, earlier, ref.answers
                )
            images = [r["image"]["sha256"] for r in earlier.values() if "image" in r]
            self.assertEqual(len(images), 4)
            self.assertEqual(len(set(images)), 1)
            self.assertEqual(len(earlier), 24)
            self.assertEqual(
                earlier["1-stream-sort"]["file"],
                identity(self.root / "1-stream-sort/pos.bin"),
            )
            self.assertGreater(
                earlier["2-stream-build"]["wall_tps"],
                earlier["2-stream-build"]["including_sort_tps"],
            )
            self.assertEqual(earlier["2-stream-build"]["temporary_pos"], 24 * len(rows))

    @unittest.skipUnless(os.getenv("TL_ORDER_SUITE"), "requires pinned executables")
    def test_native_pipe_and_independent_reconstruction(self):
        # The synthetic producers deliver different physical orders, projected
        # independently using Python. They exercise both pipes in the real
        # transport, including producer EOF and telemetry.
        import sys

        rows = sorted(
            {
                (s, p, o)
                for s in range(1, 77)
                for p in range(1, 9)
                for o in (s, s + 1, p, 1 << 63)
            }
        )
        feeds = {}
        for name, data in (
            ("spo", rows),
            ("pos", sorted((p, o, s) for s, p, o in rows)),
        ):
            path = self.root / name
            path.write_bytes(b"".join(SPO.pack(*r) for r in data))
            feeds[name] = identity(path)["sha256"]

        def producers(phase):
            jobs = {}
            for order in phase.orders:
                status = dict(
                    schema="native-feed-v1",
                    order=order,
                    encoding="u64le[3]",
                    rows=len(rows),
                    sample=0,
                    sample_sha256=None,
                    sha256=feeds[order],
                )
                jobs[order] = [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    "import sys,shutil;shutil.copyfileobj(open(sys.argv[1],'rb'),sys.stdout.buffer);print(sys.argv[2],file=sys.stderr)",
                    self.root / order,
                    json.dumps(status),
                ]
            return jobs

        study = order_run.Study(
            Path(os.environ["TL_ORDER_SUITE"]).resolve(),
            self.root,
            self.root,
            self.root,
        )
        earlier = {}
        with (
            patch.object(plan, "SOURCE_ROWS", len(rows)),
            patch.object(plan, "SUBJECTS", 76),
            patch.object(order_run, "cache", fake_cache),
            patch.object(plan, "RESERVE", 0),
            patch.object(order_run.Study, "producers", side_effect=producers),
            patch.object(
                order_run.shutil,
                "disk_usage",
                return_value=type("Usage", (), dict(free=64 << 30)),
            ),
        ):
            for phase in plan.schedule("native"):
                folder = self.root / phase.name
                folder.mkdir()
                sizes = study.measure(phase, folder, earlier)
                self.assertEqual(
                    audit.strict(folder / "resources.json")["status"],
                    "ok",
                    (phase.name, (folder / "stderr").read_text()),
                )
                earlier[phase.name] = audit.assess(
                    folder, phase, sizes, feeds, earlier, None
                )
            self.assertEqual(len(earlier), 4)
            with self.assertRaises(ValueError):
                audit.assess(
                    folder, phase, sizes, dict(feeds, pos="a" * 64), earlier, None
                )


if __name__ == "__main__":
    unittest.main()
