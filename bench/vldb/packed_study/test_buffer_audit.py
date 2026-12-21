"""Check each exported record against the earlier independent physical POS traces."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
from struct import iter_unpack
import subprocess
from tempfile import TemporaryDirectory
import unittest

from buffer_audit import check, fingerprint, geometry, unpack, verify
from check_output import RESULTS, original
from pos_oracle import greedy
from pos_stream import CONTROLS
from stream_certificate import SCENARIOS


class Journal(unittest.TestCase):
    def test_standalone_replay(self):
        src = Path(__file__).with_name("buffer_replay.rs")
        root = RESULTS / "vldb-pos-journal-v1"
        with TemporaryDirectory() as temp:
            exe = Path(temp) / "replay"
            subprocess.run(["rustc", "--edition", "2024", "-D", "warnings",
                            src, "-o", exe], check=True)
            for key in CONTROLS:
                baseline = RESULTS / "vldb-pos-stream-v1" / (key + ".json")
                proof = verify(root / key, exe, baseline)
                self.assertEqual(proof["verified_lines"], 73)
            path = root / "ontology-v6"
            data = gzip.decompress((path / "frames.gz").read_bytes())
            rows = json.loads((path / "receipt.json").read_bytes())["snapshot"]["rows"]
            flipped = bytes([data[7] ^ 0x80])
            for corrupted in (data[:-1], data + b"\0", data[:8] + data[:8] + data[16:],
                              data[:7] + flipped + data[8:], bytes(8) + data[8:]):
                failure = subprocess.run([exe, str(rows)], input=corrupted, capture_output=True)
                self.assertNotEqual(failure.returncode, 0)

    def test_exact_control_journals(self):
        seal = sha256()
        counts = 0
        cohort = set()
        for graph in CONTROLS:
            directory = RESULTS / "vldb-pos-journal-v1" / graph
            packed = directory / "frames.gz"
            raw = (directory / "receipt.json").read_bytes()
            seal.update(raw)
            seal.update(packed.read_bytes())
            record = json.loads(raw)
            self.assertEqual(graph, record["graph"])
            cohort.add((record["binary_sha256"], record["host"]["boot_sha256"]))
            first = json.loads((RESULTS / f"vldb-pos-stream-v1/{graph}.json").read_bytes())
            common, forecast = check(record)
            self.assertEqual(len(forecast), 73)
            self.assertEqual(common, first["run"]["raw"])
            self.assertEqual(fingerprint(packed), record["journal"]["gzip"])
            frames, *_ = original(graph, record["snapshot"])
            data = b"".join(unpack(packed, geometry(record["snapshot"])))
            self.assertEqual(sha256(data).hexdigest(), record["journal"]["raw"]["sha256"])
            prices = [greedy(frames, q, c) for q, c in list(SCENARIOS.values())[1:]]
            for ordinal, (word,) in enumerate(iter_unpack("<Q", data)):
                i = word & 0x7fffff
                frame = frames[i]
                self.assertEqual(ordinal, frame.physical)
                self.assertEqual((word >> 23) & 8191, frame.local)
                self.assertEqual(1 + ((word >> 36) & 255), frame.keys)
                self.assertEqual(bool(word & 1 << 44), frame.continues)
                self.assertEqual((word >> 45) & 16383, frame.donor)
                choices = sum(1 << bit for bit, ids in enumerate(prices) if i in ids)
                self.assertEqual(word >> 59, choices)
                counts += 1
        self.assertEqual(len(cohort), 1)
        self.assertEqual(counts, 17696)
        self.assertEqual(seal.hexdigest(),
                         "05da00addfce4b5d312b8f1849d299403f779b5fefe37ac301fd8a3efe94d15a")

    def test_refuse_truncated_and_oversized_streams(self):
        with TemporaryDirectory() as temp:
            packed = Path(temp) / "broken.gz"
            for data in (b"", b"1234567", b"123456789", b"x" * (1 << 20)):
                packed.write_bytes(gzip.compress(data))
                with self.assertRaises(ValueError):
                    list(unpack(packed, 8))
            packed.write_bytes(gzip.compress(b"12345678") + gzip.compress(b"x"))
            with self.assertRaises(ValueError):
                list(unpack(packed, 8))
            with self.assertRaises(ValueError):
                geometry({"rows": (40 << 20) * 32 + 1})
            with self.assertRaises(ValueError):
                geometry({"rows": (1 << 31) + 1})

    def test_refuse_changed_work_and_missing_forecasts(self):
        path = RESULTS / "vldb-pos-journal-v1/synthetic-v6/receipt.json"
        record = json.loads(path.read_bytes())
        clean = record["run"]["raw"]
        for broken in (clean.replace("pos_buffers ", "other ", 1),
                       clean.replace("pos_choice ", "old ", 1),
                       clean.replace("score=", "score=9", 1),
                       clean.split("pos_buffers", 1)[0]):
            record["run"]["raw"] = broken
            with self.assertRaises(ValueError):
                check(record)
