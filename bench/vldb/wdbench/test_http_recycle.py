"""Validate all controlled HTTP slots and adversarial framing independent of server startup."""
from copy import deepcopy
import gzip
import http.client
from pathlib import Path
import socket
import unittest

import framed
import http_recycle as run
import http_recycle_report as review
from http_recycle_wire import Meter


RESULTS = Path(__file__).resolve().parents[2] / "results/crj-http-recycle"


class Integrity(unittest.TestCase):
    def test_tap_distinguishes_socket_reads_and_payload_acceptance(self):
        raw = run.reference("tiny")[0]
        header = f"HTTP/1.1 200 OK\r\nContent-Length: {len(raw)}\r\n\r\n".encode()
        original = http.client.HTTPConnection.response_class, framed.blocks
        meter = Meter()
        server, client = socket.socketpair()
        with server, client, meter.capture():
            server.sendall(header + raw)
            server.shutdown(socket.SHUT_WR)
            with http.client.HTTPConnection.response_class(client) as response:
                response.begin()
                with self.assertRaises(framed.Oversized):
                    framed.read(response, 1024)
        self.assertEqual(original, (http.client.HTTPConnection.response_class, framed.blocks))
        self.assertEqual(meter.decoded_bytes, 0)
        self.assertGreaterEqual(meter.socket_bytes, len(header))
        self.assertFalse(meter.complete)

    def test_streaming_digest_across_fragment_boundaries(self):
        raw = run.reference("tiny")[0]
        sample = dict(status="oversized_bytes", drain=dict(reason="complete", payload_bytes=len(raw)))
        for step in (1, 7, 256, len(raw)):
            tap = Meter()
            tap.socket_bytes = len(raw) + 128
            tap.framing = "length"
            for _ in tap.observe(raw[i:i + step] for i in range(0, len(raw), step)):
                pass
            record = review.check_transfer(sample, tap.record(), "tiny", 1024)
            self.assertTrue(record["full_ordered_wire_match"])
            self.assertEqual(record["discarded_bytes"], len(raw))
            self.assertNotIn("typed", sample)

    def test_terminal_frame_with_corrupt_or_missing_json(self):
        raw = run.reference("tiny")[0]
        for data in (raw[:-3], raw[:-1] + b"!", raw.replace(b"urn:s00022", b"urn:s00021")):
            tap = Meter()
            tap.socket_bytes = len(data) + 128
            tap.framing = "chunked"
            list(tap.observe([data]))
            self.assertTrue(tap.complete)
            sample = dict(status="oversized_bytes", drain=dict(reason="complete", payload_bytes=len(data)))
            with self.assertRaisesRegex(ValueError, "fixture mismatch"):
                review.check_transfer(sample, tap.record(), "tiny", 1024)

    def test_schedule_rotation(self):
        for block in range(3):
            order = [arm for b, arm in run.schedule() if b == block]
            self.assertEqual(order, order[::-1])
            self.assertEqual(set(order), set(run.ARMS))
            self.assertEqual(order[0], run.ARMS[block])
            self.assertTrue(all(order.count(arm) == 2 for arm in run.ARMS))


class Recycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = review.parse(gzip.decompress((RESULTS / "ledger.json.gz").read_bytes()))

    def test_all_attempts_and_public_replay(self):
        data = review.report(self.ledger)
        self.assertEqual(review.encoded(data), (RESULTS / "report.json").read_bytes())
        self.assertEqual([r["attempts"] for r in data["arms"].values()], [96] * 3)
        self.assertEqual([r["verified"] for r in data["arms"].values()], [48] * 3)
        self.assertEqual([r["starts"] for r in data["arms"].values()], [54, 54, 6])
        for arm in data["arms"].values():
            self.assertEqual(sum(arm["parts"].values()), arm["batch_ns"])
        for change in data["comparisons"].values():
            self.assertEqual(sum(change["parts_delta_ns"].values()), change["delta_ns"])

    def test_forced_recycle_and_late_recovery(self):
        trial = deepcopy(self.ledger["trials"][1])
        trial["rows"][0]["forced_recycle"] = False
        with self.assertRaisesRegex(ValueError, "cancellation drift"):
            review.check_trial(trial, 0, "drain-recycle")
        trial = deepcopy(self.ledger["trials"][2])
        first = trial["rows"][0]
        first["drain"]["discard_ns"] = run.http_drain.TIMEOUT_NS + 1
        first["wall_ns"] = first["drain"]["cap_wall_ns"] + first["drain"]["discard_ns"]
        with self.assertRaisesRegex(ValueError, "late recovery"):
            review.check_trial(trial, 0, "drain-reuse")

    def test_read_which_exceeds_whole_exchange_deadline(self):
        trial = deepcopy(self.ledger["trials"][2])
        row = trial["rows"][-1]
        row["wall_ns"] = (run.LIMITS["timeout"] + run.LIMITS["grace"]) * 10**9 + 1
        row["supervised_ns"] = row["wall_ns"] + 1
        with self.assertRaisesRegex(ValueError, "clock accounting"):
            review.check_trial(trial, 0, "drain-reuse")

    def test_drift_on_the_last_sentinel(self):
        trial = deepcopy(self.ledger["trials"][0])
        trial["rows"][-1]["typed"][1] = "0" * 64
        with self.assertRaisesRegex(ValueError, "typed"):
            review.check_trial(trial, 0, "abort")

    def test_hidden_restart_or_mislabeled_discard(self):
        trial = deepcopy(self.ledger["trials"][2])
        trial["rows"][1]["start"] += 1
        with self.assertRaisesRegex(ValueError, "cancellation drift"):
            review.check_trial(trial, 0, "drain-reuse")
        audit = deepcopy(self.ledger["transfers"][3])
        audit["rows"][0]["transfer"]["decoded_bytes"] -= 1
        with self.assertRaisesRegex(ValueError, "fixture mismatch"):
            review.check_audit(audit, *list(run.audit_schedule())[3])

    def test_forced_refusal_still_recovers_the_sentinel(self):
        cases = []
        for item, slot in zip(self.ledger["transfers"], run.audit_schedule(), strict=True):
            stats = review.check_audit(item, *slot)
            if stats["tail_budget"] == run.SMALL_TAIL:
                self.assertFalse(stats["full_ordered_wire_match"])
                self.assertEqual(stats["sentinel_start"], 2)
                cases.append(stats["case"])
        self.assertEqual(cases, ["tiny", "short", "scan"])


if __name__ == "__main__":
    unittest.main()
