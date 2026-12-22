"""Independent arithmetic, wire and receipt tests for the source rank experiment."""

import io
import struct
import unittest

from sparse_check import build_audit, entries, mask_and_saving, samples, wide


class SparseTest(unittest.TestCase):
    def test_every_payload_tail_and_the_four_lane_words(self):
        self.assertEqual(list(samples(b"")), [])
        for n in range(1, 257):
            body = b"\xff"*256 + b"\x01"*n
            words = [struct.unpack("<Q", word)[0] for word in samples(body)]
            self.assertEqual(len(words), 2)
            self.assertEqual(words[0], 512 + (512 << 10) + (512 << 20))
            self.assertEqual(words[1] >> 32, 2048)
            for j in range(3):
                self.assertEqual((words[1] >> (j*10)) & 1023, min(64, max(0, n-64*j)))

    def test_width_and_size_thresholds(self):
        self.assertEqual(mask_and_saving(512, 17, "support"), (0, 0))
        self.assertEqual(mask_and_saving(513, 1, "support"), (0, 0))
        self.assertEqual(mask_and_saving(513, 2, "support"), (3, 8))
        self.assertEqual(mask_and_saving(2049, 257, "front5"), (62, 112))
        self.assertEqual(mask_and_saving(1 << 32, 3, "support"), (0, 0))
        self.assertEqual(mask_and_saving(825_288_511, 8604, "support"), (32767, 145_070_272))
        self.assertEqual(len({p for _, p, _ in wide()}), 8604)

    def test_charged_framing_and_identity(self):
        build = dict(groups=513, alphabet=[513, 2, 1], pos_records=513, spo_records=513,
                     grant=64 << 20, distinct=513, navigation=32, payload=512,
                     framing=72, replicas=0, total=616)
        dense = dict(mode="off", image="00"*32, length=616, reconstructed="00"*32, build=build)
        sparse = dict(mode="support", image="11"*32, length=608, reconstructed="11"*32,
                      build=dict(build, navigation=16, framing=80, total=608))
        self.assertEqual(build_audit(dense, "off", dense), 0)
        self.assertEqual(build_audit(sparse, "support", dense), 3)
        for mutation in (dict(reconstructed="00"*32), dict(image="00"*32, reconstructed="00"*32),
                         dict(build=dict(sparse["build"], framing=72, payload=520)),
                         dict(build=dict(sparse["build"], navigation=24))):
            with self.assertRaises(ValueError):
                build_audit(dict(sparse, **mutation), "support", dense)

    def test_preserved_logs_reject_missing_and_duplicated_fields(self):
        valid = '{"columns":["alpha","beta"]}\n[17,19]\n'
        self.assertEqual(list(entries(io.StringIO(valid))), [dict(alpha=17, beta=19)])
        for invalid in (valid.replace(',"beta"', ',"alpha"'), valid.replace(",19", ""),
                        valid.replace(",19", ",19,21")):
            with self.assertRaises(ValueError):
                list(entries(io.StringIO(invalid)))


if __name__ == "__main__":
    unittest.main()
