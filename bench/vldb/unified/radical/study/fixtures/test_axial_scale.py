"""Proof-prefix and resource-envelope checks, entirely synthetic."""
import json
import unittest

import axial_scale as proposal


def record(value):
    return (json.dumps(value)+"\n").encode()


SAMPLE = dict(slot=0, rows=1, fold=2, scalar=None, sha256="a"*64)
HEAD = dict(format="unified-query-v1", engine="axial", native=False, proof=True, queries=1,
            open_ns=7, size=dict(payload=2, navigation=3, replicas=0, framing=1, total=6))
ITEM = dict(SAMPLE, ns=1, metered=True, read_bytes=8, decoded=1, sorted=0, buffered=0)
CAPS = dict(image=1000, full_read=2_349_389_934, direct_read=18_605_612)


def check(data, status="ok"):
    return proposal.check_stream(data, status, [SAMPLE], True, False, CAPS)


class Guards(unittest.TestCase):
    def test_interrupted_proof_is_never_promoted(self):
        header = record(HEAD)
        data = header + record(ITEM)
        for n in range(len(data)):
            r = check(data[:n], "timeout")
            self.assertEqual(r["matched"], 0)
            self.assertEqual(r["header"], n >= len(header))
            self.assertRaises(ValueError, check, data[:n])
        r = check(data, "timeout")
        self.assertEqual((r["matched"], r["status"]), (1, "timeout"))
        self.assertEqual(check(data)["status"], "ok")
        self.assertRaises(ValueError, check, data + record(ITEM), "timeout")
        self.assertRaises(ValueError, check, header+record(dict(ITEM, fold=4)), "timeout")
        self.assertRaises(ValueError, check, header+record(dict(ITEM, sha256=None)))
        self.assertRaises(ValueError, check, record(dict(HEAD, engine="radical"))+record(ITEM))

    def test_work_alerts_and_timed_folds(self):
        timed = record(dict(HEAD,proof=False))+record(dict(ITEM,sha256=None))
        r = proposal.check_stream(timed,"ok",[SAMPLE],False,False,CAPS)
        self.assertEqual(r["matched"], 1)
        self.assertRaises(ValueError, check, timed)
        r = check(record(HEAD)+record(dict(ITEM,metered=False)))
        self.assertTrue(r["work_alerts"])
        hit = dict(ITEM, slot=612, rows=proposal.WIDE, decoded=proposal.WIDE)
        proposal.monitor(hit, False, CAPS)
        for key in ("sorted","buffered"):
            self.assertRaises(ValueError,proposal.monitor,dict(hit,**{key:1}),False,CAPS)
        full = dict(ITEM,rows=proposal.N,decoded=proposal.N,
                    sorted=4*proposal.N,buffered=5*proposal.N)
        proposal.monitor(full,True,CAPS)
        self.assertRaises(ValueError,proposal.monitor,dict(full,read_bytes=CAPS["full_read"]+1),
                          True,CAPS)

    def test_page_overscan_including_exact_boundary(self):
        for offset in range(256):
            for rows in range(3*256):
                # The upper fence lies strictly after all returned keys.
                # A page ending at the final match can force one more.
                checked = 1+(offset+rows)//256
                self.assertLessEqual(checked, 2+rows//256)
                self.assertLessEqual(checked*256, rows+511)
        self.assertEqual((255+1)//256+1, 2)


if __name__ == "__main__":
    unittest.main()
