"""Reject altered archived bytes and independently exercise semantic checks."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
from archive import E, encode, parse, small, split


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = parse(small(E/"observations.json"))
        cls.base = split(cls.receipt,"second")

    def reject(self, key, field, value):
        raw = self.base.copy()
        data = parse(raw[key])
        target = data
        for step in field[:-1]:
            target = target[step]
        target[field[-1]] = value
        raw[key] = encode(data)
        with self.assertRaises(ValueError):
            audit.analyze(raw)

    def test_archive_and_summary(self):
        self.assertEqual(audit.replay(self.receipt),parse(small(audit.ROOT/"summary.json")))
        altered = dict(self.receipt,first=dict(self.receipt["first"]))
        altered["first"]["dictionary.stderr"] = ""
        with self.assertRaises(ValueError):
            audit.replay(altered)

    def test_traces(self):
        for key,fields,new in (
                ("build.json",["usage","producer","exit"],1),
                ("map.json",["complete"],False),
                ("build.json",["sampled_max_B",0],1),
                ("construction.json",["artifacts","codes.u64le","size"],0),
                ("construction.json",["artifacts","image.seg","sha256"],"f"*64),
                ("construction.json",["upper_sum_child_rss_B"],5006311424),
                ("finish.json",["end_to_end_ns"],678110814166),
                ("digest-POS.stdout",["sha256"],"0"*64),
                ("digest-PSO.stdout",["bytes"],30085627151)):
            with self.subTest(key=key,fields=fields):
                self.reject(key,fields,new)

    def test_time_boundaries(self):
        raw = self.base.copy()
        end = parse(raw["finish.json"])
        build = parse(raw["construction.json"])
        end["construction_ns"] = build["wall_ns"] = parse(raw["build.json"])["elapsed_ns"]
        raw["finish.json"] = encode(end)
        raw["construction.json"] = encode(build)
        with self.assertRaises(ValueError):
            audit.analyze(raw)

    def test_stderr_and_orders(self):
        producer = self.base["producer.stderr"]
        lines = producer.splitlines(keepends=True)
        for key,new in (("producer.stderr",b"".join(lines[:1]+lines[2:])),
                        ("dictionary.stderr",b""),
                        ("producer.stderr",producer+b"warning\n"),
                        ("digest-PSO.stdout",self.base["digest-POS.stdout"]),
                        ("digest-POS.stderr",b"fault\n"),
                        ("scan-POS.stderr",self.base["scan-PSO.stderr"])):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    audit.analyze({**self.base,key:new})


if __name__=="__main__":
    unittest.main()
