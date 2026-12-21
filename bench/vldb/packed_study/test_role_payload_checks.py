"""Protocol and corruption tests independent of the new worker measurements."""
from fractions import Fraction
import unittest

from role_checks import records
from role_cost import first
from role_ledger import ORDERS, entry
from role_payload_account import Pair, dense
from role_payload_archive import redact_events, reply
from role_payload_census import crossover
from role_payload_io import blocks, verify_bytes
from role_payload_plan import Arm, Layout, PRIOR, read
from role_payload_release import errors, observations
from role_release import digest


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = Layout(read(PRIOR)["setup"]["snapshot"])
        cls.sides = [cls.graph.prefixes[k] for k in ("all", "reverse")]

    def test_successful_empty_and_refusal(self):
        driver, _ = first(self.sides)
        source = (12 << 10) + self.graph.bytes(driver.frames())
        for clip in (False, True):
            tracker = Pair(self.graph, self.sides, Arm(11, "fence", True, clip))
            target = (72 << 10) + (9595 if clip else 256 << 10)
            cost = source + target
            plan = dict(root_declines=int(not clip), root_keys=0, live=0)
            e = records([])
            e["packed_pool"] = tracker.pools
            e["packed_roles"] = [dict(source=source, targets=target)]
            e["packed_scratch"] = [dict(source="local" if clip else "declined", requested=cost)]
            ledger = [entry("capacity", tracker.cap), entry("begin", tracker.live)]
            if clip:
                e["packed_filter"] = [dict(mode="fence", input_rows=256)]
                ledger += [entry("acquire", dict(tracker.live, pos=cost)), entry("release", tracker.live)]
            else:
                ledger += [entry("refuse", tracker.live)]
            ledger += [entry("complete" if clip else "decline", tracker.live)]
            e["packed_ledger"] = ledger
            result = tracker.replay(e, plan, 0)
            self.assertEqual((result["callback_sum"], result["final"], result["granted"]),
                             (0, 0, cost * clip))
            e["packed_ledger"][2]["spo"] += 1
            with self.assertRaisesRegex(ValueError, "per-order"):
                tracker.replay(e, plan, 0)

    def test_retained_target_at_every_callback(self):
        target, driver = self.sides
        tracker = Pair(self.graph, self.sides, Arm(11, "hybrid", True, True))
        plan = dict(root_declines=0, root_keys=256, live=256)
        retained = dense(target)
        source = (12 << 10) + self.graph.bytes(driver.frames())
        self.assertEqual(retained, 1216)
        before = dict.fromkeys(ORDERS, 0)
        ready = dict(before, pos=retained)
        both = dict(ready, spo=source)
        for repeat in (0, 1):
            e = records([])
            e["packed_pool"] = [] if repeat else tracker.pools
            e["packed_filter"] = [dict(mode="target", input_rows=256)]
            e["packed_tail"] = [dict(action="hit" if repeat else "build", shape="dense",
                                     rows=8193, bytes=retained, direct_frames=0 if repeat else 31)]
            e["packed_source"] = [dict(state="admitted", scratch=source)]
            ledger = [entry("capacity", tracker.cap), entry("begin", ready if repeat else before)]
            if not repeat:
                scratch = self.graph.bytes(target.frames()) + (12 << 10)
                e["packed_workspace"] = [dict(state="admitted", retained=retained, scratch=scratch)]
                ledger += [entry("acquire", dict(ready, pos=retained + scratch)), entry("retain", ready)]
            ledger += [entry("acquire", both), entry("emit", both, 256),
                       entry("release", ready), entry("complete", ready)]
            e["packed_ledger"] = ledger
            state = tracker.replay(e, plan, repeat)
            self.assertEqual(state["initial"], retained * repeat)
            self.assertEqual(state["callback_sum"], 256 * (retained + source))
            self.assertEqual(state["final"], retained)

    def test_edge_matching_rejects_unearned_complete_frame(self):
        side = self.sides[0]
        rank = {("pos", 0)}
        trace = blocks(self.graph, side, rank)
        empty = dict(frames=0, payload_bytes=0, frame_rows=0, matched_rows=0, decoded_rows=0,
                     mask_rows=0, lane_rows=0, gap_frames=0, shared_frames=0, references=0,
                     donor_retries=0, donor_bytes=0, donor_rows=0, donor_decoded_rows=0)
        self.assertEqual(verify_bytes(self.graph, side, rank, "edges", trace, empty), 0)
        for invalid in ("partial", "raw"):
            with self.assertRaises(ValueError):
                verify_bytes(self.graph, side, rank, invalid, trace, empty)
        with self.assertRaises(ValueError):
            verify_bytes(self.graph, side, rank, "edges", dict(trace, payload_bytes=0), empty)
        terminal = self.graph.prefixes["reverse"]
        self.assertEqual(terminal.partial(), {terminal.frame(terminal.start)})

    def test_observations_bind_to_logical_record(self):
        study = dict(registration=dict(schedule="q"), pairs=[dict(arm="x")])
        sample = dict(before=[1, 2, 3], after=[2, 3, 4], samples=[[11, 22]])
        host = dict(logical=digest(study), schedule="q", observations=[[sample, sample]])
        observed = observations(study, host)
        self.assertEqual(observed["x-warm"]["cpu_ns"], 1)
        self.assertEqual(observed["x-cold"]["rss"], 11)
        with self.assertRaises(ValueError):
            observations(study, dict(host, schedule="other"))
        with self.assertRaises(ValueError):
            observations(study, dict(host, logical="wrong"))

    def test_redaction(self):
        sample = dict(reply=dict(status="ok", start=1, wall_ns=55, id_rows=1), body="7b7d")
        self.assertEqual(reply(sample), dict(status="ok", start=1, id_rows=1, document={}))
        self.assertEqual(redact_events(b"other event\nrole_io slot=1\n"
                                      b"plan_trace strategy=optional-mass us=99 outcome=accepted\n"),
                         ["role_io slot=1", "plan_trace strategy=optional-mass outcome=accepted"])
        with self.assertRaises(ValueError):
            redact_events(b"packed_event value=private/path\n")

    def test_errors_report_forecast_failure(self):
        shape = dict(route="scalar", owner=None, wanted=0, skipped=True, probes=9)
        low = dict.fromkeys(("bytes", "reads", "misses", "frames", "packed"), 1)
        high = dict.fromkeys(low, 2)
        interval = dict(shape, low=dict(pos=low, spo=low), high=dict(pos=high, spo=high))
        self.assertEqual(errors(interval, shape, dict(pos=high, spo=low)), {})
        self.assertEqual(errors(interval, shape, dict(pos=dict(high, bytes=3), spo=low)),
                         dict(pos_bytes=[[1, 2], 3]))

    def test_crossover_prices(self):
        for reads in range(-4, 5):
            for payload in range(-4, 5):
                condition, *price = crossover(payload, reads)
                for half in range(11):
                    c = Fraction(half, 2)
                    if condition in ("above", "below"):
                        cut = Fraction(*price)
                        valid = c > cut if condition == "above" else c < cut
                    else:
                        valid = condition == "all"
                    self.assertEqual(valid, payload + c * reads < 0)


if __name__ == "__main__":
    unittest.main()
