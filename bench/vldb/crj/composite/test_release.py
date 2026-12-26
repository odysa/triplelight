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
