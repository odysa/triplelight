"""Generated matches, contradictory coefficients, failed calibration and partial runs."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import branch_scan, independent, joint_check as audit
from .frontier import Profile
from .test_coefficients import ITEM, LINE
from .test_diagnosis import body
from factor_diagnostic import write
from factor_scope import digest


class Check(unittest.TestCase):
    profile = Profile((0, 1, 1, 0), (0, 1, 1, 0, 0, 0, 0, 0), 5, 1)
    keys = ("short", "long")
    left = (0, 1, 5, 0)
    right = (*left, 0, 0, 0, 0)

    def test_independent(self):
        status = dict(controls=4)
        cases = dict(short=independent.Answer("complete", {}, [], 30, self.left),
                     long=independent.Answer("complete", {}, [], 150, self.right))
        with patch.object(branch_scan, "checked", return_value=(status, cases)):
            def replay():
                return audit.independent(None, None, None, self.profile, self.keys)[1]["independent"]
            match = replay()
            self.assertEqual(match["ratio"], "5")
            self.assertTrue(match["inside"])
            self.assertFalse(match["constraints"]["violations"])
            cases["long"] = independent.Answer("timeout", {}, [])
            unavailable = replay()
            self.assertEqual(unavailable["counts"], [30, None])
            self.assertNotIn("inside", unavailable)
            self.assertNotIn("constraints", unavailable)
            status["controls"] = 3
            with self.assertRaises(ValueError):
                replay()

    def test_native_projection(self):
        rows = dict(short=dict(status="ok", value=30, masks=self.profile.short, weights=self.left, tails=(5, 5)),
                    long=dict(status="ok", value=150, masks=self.profile.long, weights=self.right, tails=(5, 5, 5)))
        self.assertTrue(audit.compare(self.keys, self.profile, rows)["inside"])
        rows["short"]["tails"] = (3, 5)
        check = audit.compare(self.keys, self.profile, rows)
        self.assertEqual(check["status"], ["different_projection", "ok"])
        self.assertNotIn("constraints", check)
        rows["short"]["tails"] = (5, 5)
        rows["short"]["value"] = 31
        with self.assertRaises(ValueError):
            audit.compare(self.keys, self.profile, rows)
        del rows["short"]["weights"]
        self.assertFalse(audit.compare(self.keys, self.profile, rows)["inside"])

    def test_private_replay(self):
        with TemporaryDirectory() as td:
            folder = Path(td)
            packet = dict(query=digest(ITEM.query), reply=dict(status="ok", id_rows=1),
                          mode="chains", shutdown="complete", body=body(29).hex())
            for i, trace in enumerate([LINE, LINE + b"\n" + LINE, LINE]):
                if i == 2:
                    packet["body"] = body(30).hex()
                private = folder / f"{i:03}"
                private.mkdir()
                (private / "trace").write_bytes(trace)
                write(private.with_suffix(".json"), packet)
            write(folder / "003.json", dict(query=digest(ITEM.query), reply=dict(status="timeout"), mode="chains"))

            def replay(i, stop=None):
                return audit.native(folder, i, "chains", ITEM, dict(blocked=stop))

            self.assertEqual(replay(0)["weights"], (0, 2, 4, 7))
            self.assertEqual(replay(1)["status"], "invalid_trace")
            self.assertEqual(replay(2)["status"], "different_scalar")
            self.assertEqual(replay(3)["status"], "timeout")
            self.assertEqual(replay(4, "disk")["status"], "blocked_disk")
            with self.assertRaises(ValueError):
                replay(2, "disk")
