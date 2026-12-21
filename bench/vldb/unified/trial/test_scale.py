"""Small real executables, synthetic page observations and adversarial replay."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import matrix
from questions import SPO
import resources
import scale_audit as audit
import scale_policy as policy
import scale_run as runner
import scale_scans as scans


def simulated(files, state):
    if state == "unknown":
        return {"state": state}
    (f,) = files
    n = (f.stat().st_size + 4095) // 4096
    return dict(
        state=state,
        verified=True,
        pages=[dict(file=f.name, pages=n, resident=0 if state == "cold" else n)],
    )


class Evidence(unittest.TestCase):
    def test_label_switches(self):
        lanes = [None] * 16
        lanes[0] = [0, 1]
        lanes[-1] = [2**64 - 2, 2**64 - 1]
        self.assertEqual(policy.dispatch(lanes, 4)["bands"], "direct")
        self.assertEqual(policy.dispatch(lanes, 4)["refine"], "hash")
        lanes[0][1] = 61
        self.assertEqual(policy.dispatch(lanes, 4)["ranked"], "rank")
        lanes[0][1] += 1
        self.assertEqual(policy.dispatch(lanes, 4)["ranked"], "hash")
        lanes[0][1] = 1 << 62
        with self.assertRaises(ValueError):
            policy.dispatch(lanes, 4)

    def test_refused_cold_start_and_missing_queries(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            state = dict(
                state="cold",
                verified=False,
                pages=[
                    dict(
                        file="rows.bin",
                        pages=(policy.SAMPLE * 24 + 4095) // 4096,
                        resident=1,
                    )
                ],
            )
            refusal = dict(action="build", status="cache_misspecification", cache=state)
            row = dict(arm="A", settings={}, requests=1, phases=[refusal])
            matrix.save(folder / "receipt.json", row)
            got = audit.summarize(folder, "A", policy.design(), [{}])
            self.assertEqual(
                [p["status"] for p in got["phases"]],
                ["cache_misspecification", "not_started", "not_started", "not_started"],
            )
            state["pages"][0]["resident"] = 0
            (folder / "receipt.json").write_text(json.dumps(row))
            with self.assertRaises(ValueError):
                audit.summarize(folder, "A", policy.design(), [{}])

    @unittest.skipUnless(os.getenv("RELATION_TRIAL"), "requires the trial binary")
    def test_replay_every_arm(self):
        with tempfile.TemporaryDirectory() as scratch:
            self.panel(Path(scratch))

    @unittest.skipUnless(
        os.getenv("RELATION_TRIAL") and os.getenv("REFERENCE_SCANS"),
        "requires trial and oracle",
    )
    def test_replay_wide(self):
        with tempfile.TemporaryDirectory() as scratch:
            self.panel(Path(scratch), Path(os.environ["REFERENCE_SCANS"]).resolve())

    def panel(self, root, sorter=None):
        binary = Path(os.environ["RELATION_TRIAL"]).resolve()
        rows = [(1, 3, 5), (1, 3, 6), (5, 3, 6), (8, 8, 8), (10, 9, 2**63 + 1)]
        (root / "rows.bin").write_bytes(b"".join(SPO.pack(*r) for r in rows))
        with (
            patch.object(policy, "SAMPLE", len(rows)),
            patch.object(audit, "SAMPLE", len(rows)),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch.object(policy, "boot", return_value="fixture"),
            patch.object(runner, "boot", return_value="fixture"),
            patch.object(runner, "limited"),
            patch("resource.getpagesize", return_value=4096),
            patch.object(matrix, "cache", side_effect=simulated),
            redirect_stdout(StringIO()),
        ):
            matrix.save(root / "design.json", policy.design())
            matrix.save(
                root / "host.json",
                dict(
                    boot="fixture",
                    binary=resources.identity(binary),
                    reference=resources.identity(sorter) if sorter else None,
                ),
            )
            self.assertEqual(policy.oracle(root / "rows.bin", root / "packet"), 697)
            if sorter:
                scans.prepare(root, root / "rows.bin", sorter)
            status = runner.execute(root, binary, root)

            def replay():
                return audit.replay(root, root / "runs", root / "packet")

            result = replay()
            failed = {
                k: row.get("error", row["status"])
                for k, row in result["attempts"].items()
                if row["status"] != "ok"
            }
            if sorter:
                broad = scans.replay(root, result)
                self.assertEqual(broad, policy.read(root / "scan-results.json"))
                self.assertEqual(
                    broad["starts"],
                    {"ok": 22},
                    {
                        k: q.get("error", q["status"])
                        for k, q in broad["attempts"].items()
                        if q["status"] != "ok"
                    },
                )
                self.assertEqual(broad["verified_time_queries"], 22 * 58 * 2)
                first = policy.read(root / "scans/0/queries.json")
                self.assertEqual(
                    first[::-1], policy.read(root / "scans/1/queries.json")
                )
                path = root / "runs/00-D-fixed/scans/receipt.json"
                receipt = policy.read(path)
                receipt["reused"]["bytes"] += 1
                path.write_text(json.dumps(receipt))
                self.assertEqual(scans.replay(root, result)["starts"]["invalid"], 1)
                self.assertEqual(replay()["starts"], {"ok": 22})
                truth = root / "scans/stdout"
                data = policy.read(truth)
                data["complete"][1]["fold"] += 1
                truth.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    scans.replay(root, result)
            self.assertEqual(status, 0, failed)
            self.assertEqual(result, policy.read(root / "matrix.json"))
            self.assertEqual(result["verified_time_queries"], 22 * 697 * 2)
            self.assertIsNone(
                result["attempts"]["00-A"]["phases"][2]["work"]["read_bytes"]
            )
            slot = root / "runs/01-G-build-ranked"
            data = policy.read(slot / "receipt.json")
            data["phases"][2]["cache"]["pages"][0]["resident"] = 1
            (slot / "receipt.json").write_text(json.dumps(data))
            self.assertEqual(replay()["starts"]["invalid"], 1)
            changed = root / "runs/00-F/1/stdout"
            raw = changed.read_bytes().splitlines()
            raw[1] = json.dumps(dict(json.loads(raw[1]), sha256=None)).encode()
            changed.write_bytes(b"\n".join(raw) + b"\n")
            self.assertEqual(replay()["starts"]["invalid"], 2)
            (root / "host.json").write_text('{"binary":null,"boot":"fixture"}')
            with self.assertRaises(ValueError):
                replay()
