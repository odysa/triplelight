"""Parser and provenance controls only. No build, release claim or native invocation."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from .build_record import _artifact, _compiler, prepare
from .emit import rust
from .evidence import _pins
from .projection import Invalid
from .release import _historical, _verify_streams, build_identity, canonical, verify
from .release_gate import _check_binary, _check_test_output, _record
from .verify import FILES


def digest(data):
    return sha256(data).hexdigest()


def replace_line(blob, callback, pos=0):
    lines = blob.splitlines(keepends=True)
    value = json.loads(lines[pos])
    callback(value)
    lines[pos] = (json.dumps(value) + "\n").encode()
    return b"".join(lines)


class ReleaseChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins = _pins()
        cls.raw = {k: _historical(k, pins) for k in FILES}
        # Deliberately synthetic descriptor. The tests do not mint a real pin.
        cls.build = {
            "commit": "1" * 40, "tree": "2" * 40, "rustc_commit": "3" * 40,
            "binary_sha256": "4" * 64, "lock_sha256": "5" * 64,
            "driver_sha256": pins["provenance"]["capture_input_sha256"]["composite_oracle.rs"],
            "toolchain": "1.100.0", "target": "x86_64-unknown-linux-gnu",
            "profile": "release", "test": pins["provenance"]["capture_test"],
        }

    def test_reject_build_substitution(self):
        rev = self.build["commit"]
        pin = digest(canonical(self.build))
        build_identity(self.build, rev, pin)
        for change in [dict(profile="debug"), dict(tree="0" * 40),
                       dict(commit=rev[:9]), dict(binary_sha256="7" * 64),
                       dict(target=None), dict(toolchain="nightly"), dict(extra=0)]:
            with self.subTest(change=change), self.assertRaises(Invalid):
                build_identity({**self.build, **change}, rev, pin)
        with self.assertRaises(Invalid):
            build_identity(self.build, "7" * 40, pin)

    def test_driver_and_binary_pin(self):
        bad = {**self.build, "driver_sha256": "6" * 64}
        with self.assertRaises(Invalid):
            build_identity(bad, bad["commit"], digest(canonical(bad)))
        with self.assertRaises(Invalid):
            _check_binary(Path(__file__), self.build)

    def test_parse_built_artifact_without_execution(self):
        compiler = "host: x86_64-unknown-linux-gnu\ncommit-hash: " + "3"*40 + "\nrelease: 1.100.0"
        self.assertEqual(_compiler(compiler)["host"], self.build["target"])
        with self.assertRaises(Invalid):
            _compiler(compiler + "\nrelease: 1.100.0")
        with TemporaryDirectory() as scratch:
            source = Path(scratch)
            manifest = source / "crates/triplelight-exec/Cargo.toml"
            manifest.parent.mkdir(parents=True)
            manifest.touch()
            target = source / "target" / self.build["target"] / "release"
            target.mkdir(parents=True)
            fake = target / "inert"
            fake.write_text("synthetic control")
            item = {"reason": "compiler-artifact", "manifest_path": str(manifest),
                    "target": {"name": "triplelight_exec", "kind": ["lib"]},
                    "profile": {"test": True, "opt_level": "3"}, "executable": str(fake)}
            emit = canonical(item)
            end = canonical({"reason": "build-finished", "success": True})
            self.assertEqual(_artifact([emit, end], source, target), fake.resolve())
            # Test record assembly with an inert marker file. Do not execute it.
            driver = manifest.parent / "src/path/crj/tests/composite_oracle.rs"
            driver.parent.mkdir(parents=True)
            driver.write_text(rust(), encoding="utf-8")
            (source / "Cargo.lock").write_text("fixture", encoding="ascii")
            conf = SimpleNamespace(compiler=source / "compiler.txt",
                                   target_dir=source / "target", source=source,
                                   messages=source / "messages", out=source / "id",
                                   revision=self.build["commit"], tree=self.build["tree"])
            conf.compiler.write_text(compiler, encoding="ascii")
            conf.messages.write_bytes(emit + end)
            record = prepare(conf)
            self.assertEqual(record["binary_sha256"], digest(fake.read_bytes()))
            self.assertEqual(record["build_sha256"], digest((conf.out / "build.json").read_bytes()))
            bad = canonical({**item, "profile": {"test": True, "opt_level": "0"}})
            failed = canonical({"reason": "build-finished", "success": False})
            for lines in ([emit, emit, end], [bad, end], [emit], [end], [emit, failed]):
                with self.assertRaises(Invalid):
                    _artifact(lines, source, target)

    def test_no_test_is_not_a_pass(self):
        marker = ("test " + self.build["test"] + " ... ok\n").encode()
        status = b"test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured;"
        _check_test_output(marker + status, 0)
        for out, code in ((marker + status, 1), (status, 0), (marker + marker + status, 0),
                          (marker + status.replace(b"1 passed", b"0 passed"), 0)):
            with self.assertRaises(Invalid):
                _check_test_output(out, code)

    def test_record_inventory(self):
        for key, raw in self.raw.items():
            lines = raw.splitlines(keepends=True)
            for changed in (raw[:-1], b"".join(lines[1:]), raw + lines[-1]):
                with self.subTest(stream=key), self.assertRaises(Invalid):
                    _verify_streams({**self.raw, key: changed})
        with self.assertRaises(Invalid):
            _verify_streams({"trace": self.raw["trace"]})

    def test_semantic_mutations(self):
        mutations = [
            ("meters", lambda m: m.update(trace_omitted=True)),
            ("meters", lambda m: m.update(composite_f=True)),
            ("meters", lambda m: m.update(unmodelled=0)),
            ("answers", lambda a: a["rows"].pop()),
            ("trace", lambda t: t["events"].reverse()),
        ]
        for k, edit in mutations:
            with self.subTest(stream=k), self.assertRaises(Invalid):
                _verify_streams({**self.raw, k: replace_line(self.raw[k], edit)})
        lines = self.raw["answers"].splitlines(keepends=True)
        lines[-1] = lines[0]
        with self.assertRaises(Invalid):
            _verify_streams({**self.raw, "answers": b"".join(lines)})

    def test_receipt_and_replay(self):
        # A local round trip checks the parser. A trusted pin must come from
        # outside the candidate artifact for an actual release.
        with TemporaryDirectory() as scratch:
            bundle = Path(scratch) / "synthetic"
            candidate = _record(self.build, self.raw, bundle)
            args = (bundle, self.build["commit"], candidate["build_sha256"])
            pin = candidate["receipt_sha256"]
            self.assertEqual(verify(*args, pin)["records"], 432)
            with self.assertRaises(Invalid):
                verify(*args, "0" * 64)
            meter = bundle / "meters.jsonl.gz"
            meter.write_bytes(meter.read_bytes()[:-1])
            with self.assertRaises(Invalid):
                verify(*args, pin)
            meter.unlink()
            with self.assertRaises(Invalid):
                verify(*args, pin)

    def test_deferred_receipt_and_control_cannot_be_interchanged(self):
        from .deferred import ARMS, verify_bundle
        from .release import _DEFERRED_DRIVER
        from .release_gate import _record_matrix
        from .replay import expected
        from .workloads import requests

        # Loopback only. Native traces come from a separate pinned bundle.
        build = {**self.build, "driver_sha256": _DEFERRED_DRIVER}
        pin = digest(canonical(build))
        arms = {"composite": self.raw}
        for arm in ARMS[1:]:
            streams = {k: bytearray() for k in FILES}
            for job in requests():
                record = expected(job, arm)
                record.meter.update(scheduler_ns=0, probe_ns=0, peak_bytes=0,
                                    union_bytes=0, watermark_bytes=0)
                streams["trace"].extend(canonical(record.trace))
                streams["meters"].extend(canonical(record.meter))
                streams["answers"].extend(canonical(record.answer))
            arms[arm] = {k: bytes(v) for k, v in streams.items()}

        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "bundle"
            report = _record_matrix(build, arms, folder)
            args = (folder, build["commit"], pin, report["receipt_sha256"])
            got = verify_bundle(*args)
            self.assertEqual(got["records"], 1296)
            costs = [got["arms"][arm]["totals"]["work"] for arm in ARMS]
            self.assertEqual(costs, [21492, 21452, 20872])
            with self.assertRaises(Invalid):
                verify(*args)
            with self.assertRaises(Invalid):
                verify_bundle(*args[:-1], "0"*64)
            path = folder / "opposite.trace.jsonl.gz"
            path.write_bytes((folder / "rebate.trace.jsonl.gz").read_bytes())
            with self.assertRaises(Invalid):
                verify_bundle(*args)

    def test_repayment_is_not_a_second_first_touch(self):
        from .deferred import _delta, _summary
        from .replay import expected
        from .workloads import requests

        def recovered(job):
            m = expected(job, "opposite").meter
            return m["composite_issued"] > m["composite_pending"]

        job = next(j for j in requests() if recovered(j))
        paid = expected(job, "composite").meter
        record = expected(job, "opposite")
        record.meter.update(scheduler_ns=0, probe_ns=0, peak_bytes=0,
                            union_bytes=0, watermark_bytes=0)
        _delta(paid, record.meter)
        for field in ("composite_pending", "composite_issued", "composite_omitted"):
            bad = {**record.meter, field: record.meter[field] + 1}
            with self.subTest(field=field), self.assertRaises(Invalid):
                _delta(paid, bad)
        for record_type, key, value in (("trace", "issued", False),
                                        ("meters", "extra", 1),
                                        ("answers", "rows", [[False]])):
            rows = dict(trace=record.trace, meters=record.meter, answers=record.answer)
            rows[record_type] = {**rows[record_type], key: value}
            with self.subTest(field=key), self.assertRaises(Invalid):
                _summary("opposite", {k: canonical(v) for k, v in rows.items()}, [paid], [job])

    def test_paired_records_reject_trace_and_traceless_drift(self):
        from .deferred import PACKED, _packing, _without_events, layout

        # Only one of two ordinals uses extra storage. Vary time freely.
        def pair(first):
            return b"".join(canonical(dict(events=n, peak_bytes=peak,
                                          probe_ns=n, scheduler_ns=3))
                             for n, peak in enumerate((first, 200)))

        self.assertEqual(sum(map(len, layout(True).values())), 20)
        raw = {arm: dict(answers=b"A\nB\n", meters=pair(108), trace=b"E\nF\n")
               for arm in PACKED}
        raw["packed"]["meters"] = pair(100)
        for arm in PACKED:
            raw[f"plain.{arm}"] = {k: raw[arm][k] for k in ("answers", "meters")}
        plain = raw["plain.packed"]
        plain["meters"] = replace_line(plain["meters"], lambda m: m.update(probe_ns=8))
        self.assertEqual(_without_events(raw), _packing(raw))
        self.assertEqual(_packing(raw)["separate"], {"-8": 1, "0": 1})
        for key, value in (("peak_bytes", True), ("peak_bytes", 109), ("events", 2),
                           ("extra", 1), ("probe_ns", -1), ("scheduler_ns", False)):
            meters = replace_line(plain["meters"], lambda m: m.update({key: value}))
            with self.subTest(field=key, value=value), self.assertRaises(Invalid):
                _without_events({**raw, "plain.packed": {**plain, "meters": meters}})
        for changes in (dict(meters=pair(100).splitlines(keepends=True)[0]),
                        dict(meters=pair(100).rstrip()), dict(answers=b"B\nA\n")):
            with self.assertRaises(Invalid):
                _without_events({**raw, "plain.packed": {**plain, **changes}})
        with self.assertRaises(Invalid):
            _packing({**raw, "packed": {**raw["packed"], "trace": b"F\nE\n"}})

    def test_packed_driver_pins_are_forward_only(self):
        from .deferred import check_driver, compare, layout
        from .release import _DEFERRED_DRIVER, _PACKED_DRIVER

        check_driver({"driver_sha256": _DEFERRED_DRIVER}, False)
        check_driver({"driver_sha256": _PACKED_DRIVER}, False)
        check_driver({"driver_sha256": _PACKED_DRIVER}, True)
        with self.assertRaises(Invalid):
            check_driver({"driver_sha256": _DEFERRED_DRIVER}, True)
        for arm, field in (("packed", "trace"), ("plain.packed", "meters"),
                           ("plain.composite", "trace")):
            raw = {k: dict.fromkeys(v, b"") for k, v in layout(True).items()}
            if field in raw[arm]:
                del raw[arm][field]
            else:
                raw[arm][field] = b""
            with self.subTest(arm=arm, field=field), self.assertRaisesRegex(Invalid, "capture matrix"):
                compare(raw, packed=True)
