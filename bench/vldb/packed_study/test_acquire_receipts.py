"""Pin the complete registered four-arm native capture, including all higher-read replays."""
from hashlib import sha256
import json
import unittest

from acquire_release import ARCHIVE, load, summarize
from acquire_transfer import charge


class AcquireReceipt(unittest.TestCase):
    def test_pinned_raw_reconstruction(self):
        self.assertEqual(sha256(ARCHIVE.read_bytes()).hexdigest(),
                         "f82cf25646bf80ba20dd0ad7973a2d5018ce14db72c3600f963175d58686db32")
        data = load(ARCHIVE)
        self.assertEqual(data["revision"], "4c1764b14de93f62360d4b7d80215b6e7733e8f0")
        self.assertEqual(data["worker"], "e1e7dc401daa3a14e64eb9cbc7f2f23e2d4d0e4e479843d44128862c84a7dfad")
        report = summarize(data)
        self.assertEqual(report["paired"]["more"],17)
        self.assertEqual(sha256((json.dumps(report,sort_keys=True,indent=2)+"\n").encode()).hexdigest(),
                         "939cce0b6a3d8de28813004c812083962cf12128668b18ad2cb2cd66d2ea5ea7")

    def test_two_cut_envelope(self):
        cells = [x for x in load(ARCHIVE)["rows"] if x["phase"]==0 and x["arm"]=="vector"]
        self.assertEqual(len(cells),48)
        self.assertEqual(max(r["descriptors"] for r in cells),4)
        self.assertEqual(max(r["vector"] for r in cells),2)
        self.assertTrue(all(r["scalar"]+r["vector"]==r["groups"] for r in cells))
        self.assertEqual(charge(4,2,121969,False,16),9560+121969+128)
        self.assertEqual(charge(4,2,121969,True,0),9560+3*121969)
