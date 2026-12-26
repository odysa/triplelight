"""Production pricing and projected reads on two artificial POS blocks."""

from copy import deepcopy
from hashlib import sha256
import struct
import unittest
from unittest.mock import patch

import next_packet as study
import next_production as prod
import receipts as r
import test_next_packet as fixture


def image(mode, retained):
    shared = mode == "C"
    refs = 1 - retained if shared else 0
    blocks = [22] * refs + [27] * (2 - refs)
    lengths = [182 if mode == "B" or i not in (1, 5) else 0 for i in range(6)]
    lengths[3] = 128 + sum(blocks)
    head = b"TLABC01" + mode.encode() + struct.pack("<7Q", 0, *lengths)
    pos = struct.pack("<8sQQ", b"RDFPOS01" if shared else b"RDFIDX05", 257, 256)
    pos += bytes(sum(blocks)) + b"".join(struct.pack("<28xI4x", k) for k in blocks) + bytes(32)
    body = head + sha256(head).digest() + bytes(sum(lengths[:3])) + pos + bytes(sum(lengths[4:]))
    orders = 6 if mode == "B" else 4
    size = dict(payload=54, framing=96 + orders * 56, navigation=orders * 72 + refs * 22)
    size.update(replicas=len(body) - sum(size.values()), total=len(body))
    return body, size, [shared, refs]


def trace(bp, retained):
    n = 1 - retained
    stored = 49 + 5 * retained
    return (
        "pos_stream decision=admit budget=201326592 fixed=100 rows=257 blocks=2 predicates=1 pso_decoded=1 stage=0 spills=0\n"
        f"pos_reverse bp={bp} baseline=177 cap={177*bp//10000} eligible=1 retained={retained} "
        f"extra={5*retained} donor_removed={50*retained}\n"
        f"pos_cost arm=ordered stored={stored} primary={stored} extents=2 references={n} "
        f"donor={50*n} requests={n} score={1000*stored}\n"
    ).encode()


class Production(unittest.TestCase):
    def setUp(self):
        self.runner = fixture.NextProjection()
        self.addCleanup(self.runner.doCleanups)
        self.runner.setUp()
        args = self.runner.args
        args.arms = ["A", *prod.OPTIONS]
        args.starts = 2
        args.spo.write_bytes(bytes(257 * 24))
        self.enterContext(patch.object(r, "archived", return_value=(study.panel.resources.identity(args.spo), [], [])))
        self.enterContext(patch.object(study.panel, "capture", self.synthetic))
        self.admit = True

    def synthetic(self, folder, command, options, seconds, build=False):
        binary, reader, phase, src, path = command
        raw = self.runner.fake(folder, [binary, "A", phase, src, path], options, seconds, build)
        bp = int(options.get("TL_POS_REVERSE_BP", 0))
        if not build:
            self.assertFalse(any(k.startswith("TL_POS_") for k in options))
            bp = 400 if prod.RESERVE in folder.parts[-2] or prod.RESERVE in folder.parts[-3] else 0
        retained = int(self.admit and bp > 0)
        data, size, projection = image(reader, retained)
        head = raw["log"][0]
        head.update(size=size, engine={"A": "A-production", "B": "B-independent", "C": "C-shared"}[reader])
        if build:
            head["input_rows"] = 257
            path.write_bytes(data)
            if reader == "C":
                stderr = trace(bp, retained)
                (folder / "stderr").write_bytes(stderr)
                raw["stderr"] = sha256(stderr).hexdigest()
        elif phase == "proof":
            for row in raw["log"][1:]:
                row["extra"] = dict(projection=projection, packed_counts=[1, 2])
        (folder / "stdout").write_bytes(b"".join(r.encode(item) + b"\n" for item in raw["log"]))
        return raw

    def test_physical_price_and_timing(self):
        doc = self.runner.recorded()
        result = study.audit(doc)
        self.assertEqual(result["summary"]["activation"]["reserve_active"], 2)
        self.assertEqual(len(result["slots"]), 2 * 4 * 2 * 6)
        self.assertEqual(result["production"][3]["references"], 0)
        self.assertEqual(result["summary"]["sharing"]["projected_no_references"], 2)
        self.assertEqual(result["production"][3]["target_fallback"], 2)
        self.assertEqual(result["production"][3]["pos_bytes"], 182)
        for change in (
            lambda s: s["physical"]["wire"]["lengths"].__setitem__(3, 178),
            lambda s: s["physical"]["trace"]["price"].update(cap=8),
            lambda s: s["physical"]["trace"]["admission"].update(budget=300),
            lambda s: s["physical"]["trace"]["price"].update(donor_removed=51),
            lambda s: s["proof"]["log"][1]["extra"].update(projection=[True, 2]),
            lambda s: s["time"]["log"][1].update(metered=True, read_bytes=1),
        ):
            copy = deepcopy(doc)
            change(copy["starts"][3])
            with self.assertRaises(ValueError):
                study.audit(copy)

    def test_no_activation(self):
        self.admit = False
        doc = self.runner.recorded()
        result = study.audit(doc)
        self.assertEqual(result["summary"]["activation"]["reserve_unused"], 2)
        start = doc["starts"][2]
        start["build"]["resources"].update(status="timeout", exit_code=-9)
        start["build"]["log"] = []
        start["scans"] = {}
        del start["time"], start["proof"], start["image"]
        start["physical"].update(wire=None, trace=dict(decision="budget", admission=None, price=None, cost=None))
        result = study.audit(doc)
        self.assertEqual(result["production"][2]["activation"], "build_failed")
        self.assertEqual(result["production"][3]["activation"], "unpaired")
        self.assertEqual(result["summary"]["coverage"]["target/first"]["verdicts"]["blocked"], 4)

    def test_independent_output_cannot_receive_sharing_credit(self):
        with self.assertRaisesRegex(ValueError, "requires C-shared-zero"):
            study.workers(["A", prod.RESERVE])
        source = self.runner.recorded()["starts"][0]
        # A stale worker ignoring the reserve options could still write ordinary POS.
        source["arm"] = prod.ZERO
        source["physical"]["trace"] = dict(decision=None, admission=None, price=None, cost=None)
        label, _ = prod.validate(source, source["build"]["log"][0]["size"])
        self.assertEqual(label, "fallback_independent")


if __name__ == "__main__":
    unittest.main()
