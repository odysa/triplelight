"""A synthetic, offline, sealed end-to-end replay including a negative attempt."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import evidence
import geometry
import pins
import protocol as p
import tests


def fabricate(root, bad=False):
    """Use invented time counters and digests. No acquisition code executes."""
    reg = tests.registration(root)
    reg.update(version="bi11-merge-sip-1", baseline=pins.BASE, base_tree=pins.BASE_TREE,
               limits=p.LIMITS, env=p.BASE_ENV, session_s=pins.BUDGET, predicted=geometry.verify(),
               scratch="/synthetic", snapshot=p.decode((p.HERE/"base.json").read_bytes()),
               kit=p.file_hash(p.HERE/"SHA256SUMS"))
    for role, group in pins.ROLES.items():
        entries = ""
        for mode, file in pins.PROGRAM.items():
            h = p.sha((role+mode).encode())
            reg["builds"][role]["executables"][mode] = dict(
                path=f"/synthetic/{group}/target/release/{file}", sha=h)
            entries += f"{h}  target/release/{file}\n"
        reg["builds"][role].update(pin=p.sha(entries.encode()), entries=entries)
    (root/"workers").mkdir()
    token = p.save(root/"plan.json", reg)
    begin = p.save(root/"begin.json", dict(boot="synthetic", tick=0, exclusive=True, reg=token))
    ledger = bytearray()
    for job in reg["jobs"]:
        folder = evidence.folder(root, job)
        folder.mkdir()
        pkt, log = tests.fake(reg, job)
        if bad and job["slot"] == 15:
            pkt["calls"][0]["body"] = ""
        (folder/"stderr").write_bytes(log)
        h = p.save(folder/"worker.json", pkt)
        grade = evidence.inspect(reg, job, pkt, log)
        ledger.extend(p.wire(dict(slot=job["slot"], errors=grade["errors"], receipt=h)))
    (root/"index.jsonl").write_bytes(ledger)
    close = p.save(root/"close.json", dict(boot="synthetic", begin=begin, reg=token,
                                           tick=200000, drift=None, ledger=p.sha(ledger)))
    return token, close


class SealTests(unittest.TestCase):
    def test_positive_and_negative(self):
        for bad in (True, False):
            with tempfile.TemporaryDirectory(dir=p.HERE) as directory:
                root = Path(directory)
                pin, close = fabricate(root, bad)
                report, slots, pairs = audit.analyze(root, pin, close)
                self.assertEqual(report["valid"], not bad)
                self.assertEqual(len(slots), 1008)
                self.assertEqual(sum(bool(r["credit_ns"]) for r in slots), 0 if bad else 864)
                self.assertEqual(len(pairs), 0 if bad else 1296)
                self.assertEqual(len(report["routes"]), 12)
                unsealed, ledger, _ = audit.analyze(root, pin, None)
                self.assertFalse(unsealed["valid"])
                self.assertTrue(all(not r["credit_ns"] for r in ledger))
                (root/"workers/002/stderr").write_bytes(b"corrupt\n")
                with self.assertRaises(ValueError):
                    audit.analyze(root, pin, close)


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main()
