"""Small offline checks. Pass the packet directory and trusted digest to exercise the release too."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r

D = "a" * 64
SAMPLE = [8, D]


def marker(state, policy=None, **counts):
    silent = state in ("no_event", "no_seed_event")
    active = state in ("admitted", "projected")
    return dict(event_sha256=D, state=state, policy=policy,
                decision=None if silent else "admitted" if active else "fallback" if state == "declined" else state,
                mask=policy if active else None, reason="blocks_unavailable" if state == "declined" else None,
                strategy={"projected": "triangle-seed-mask", "admitted": "shared-count-join-subject-mask"}.get(state),
                counts=counts, source="private" if state == "admitted" else None,
                selected_kind="larger_side" if state == "admitted" else None)


def plan(t, request, commit):
    return dict(bag=SAMPLE, trace=t, plan=dict(request=request, executed=commit, typed_range=False, event_sha256=D))


def triangle():
    shared = dict(out=6, sip_seed_rows=18, sip_filter_rows=3)
    return dict(off=marker("no_seed_event"), closed=marker("declined", "bitmap"),
                stream=marker("projected", "stream", **shared, blocks_read=5, blocks_skipped=0,
                              frame_bytes=110, frame_bytes_skipped=0, pos_refs_read=3, pos_refs_skipped=0,
                              osp_frames_read=5, osp_bytes_read=170),
                bitmap=marker("projected", "bitmap", **shared, blocks_read=3, blocks_skipped=2,
                              frame_bytes=65, frame_bytes_skipped=45, pos_refs_read=2, pos_refs_skipped=1,
                              osp_frames_read=3, osp_bytes_read=105))


class Replay(unittest.TestCase):
    def test_plan_comparisons_and_unselected_execution(self):
        off = plan(marker("no_seed_event"), None, None)
        r.slot(off, "watdiv/full/L3/off", SAMPLE)
        negative = plan(marker("no_seed_event"), "bitmap", "not_attempted")
        r.slot(negative, "watdiv/full/L3/bitmap", SAMPLE)
        closed = plan(marker("declined", "bitmap"), "bitmap", "fallback")
        r.slot(closed, "watdiv/full/derived/closed", SAMPLE)
        for field, value in (("executed", "bitmap"), ("request", "stream"), ("event_sha256", "b"*64)):
            altered = deepcopy(closed)
            altered["plan"][field] = value
            with self.assertRaisesRegex(ValueError, "plan"):
                r.slot(altered, "watdiv/full/derived/closed", SAMPLE)

    def test_projection_gate_and_typed_bag(self):
        bitmap = plan(triangle()["bitmap"], "bitmap", "bitmap")
        r.slot(bitmap, "watdiv/slice/derived/bitmap", SAMPLE)
        for key in ("watdiv/slice/derived/closed", "watdiv/full/L3/bitmap"):
            with self.assertRaises(ValueError):
                r.slot(bitmap, key, SAMPLE)
        with self.assertRaisesRegex(ValueError, "typed"):
            r.slot(bitmap, "watdiv/slice/derived/bitmap", [8, "b"*64])
        bitmap["trace"]["counts"]["frame_bytes"] = True
        with self.assertRaisesRegex(ValueError, "counter"):
            r.slot(bitmap, "watdiv/slice/derived/bitmap", SAMPLE)

    def test_donor_and_local_decode_units(self):
        rel = dict(eligible_likes=6, likes=18, label=3)
        evidence = r.pos(triangle(), rel)
        self.assertEqual(evidence["decode_calls"], {"stream": 7, "bitmap": 4})
        self.assertEqual(evidence["decode_calls_avoided"], 3)
        self.assertEqual(evidence["osp_frames_avoided"], 2)
        self.assertEqual(evidence["osp_bytes_avoided"], 65)
        self.assertEqual(evidence["pos_bytes_avoided"], 45)
        for name, value in (("osp_frames_read", 2), ("frame_bytes", 66), ("out", 7)):
            events = triangle()
            events["bitmap"]["counts"][name] = value
            with self.assertRaises(ValueError):
                r.pos(events, rel)
        events = triangle()
        events["closed"] = marker("no_seed_event")
        with self.assertRaisesRegex(ValueError, "closed"):
            r.pos(events, rel)
        events["stream"] = marker("no_seed_event")
        null = r.pos(events, rel)
        self.assertEqual(null["state"], "no_projected_pair")
        self.assertNotIn("decode_calls", null)

    def test_grouped_reservation_and_population(self):
        case = dict(expected=SAMPLE, reviewers=[1, 2], review_rows=[3, 4])
        counts = dict(out=8, range_left_values=1, range_right_values=2, sip_total_rows=7, sip_selected_rows=4,
                      sip_build_rows=285000, sip_mask_words=2, sip_mask_reserved=48, sip_tile_reserved=32)
        t = dict(off=marker("off", "off"),
                 stream=marker("admitted", "stream", **counts, blocks_read=7, blocks_skipped=0,
                               frame_bytes=100, frame_bytes_skipped=0),
                 bitmap=marker("admitted", "bitmap", **counts, blocks_read=4, blocks_skipped=3,
                               frame_bytes=60, frame_bytes_skipped=40))
        self.assertEqual(r.pso(t, case)["key_decode_calls_avoided"], 3)
        for field, value in (("sip_mask_reserved", 47), ("blocks_read", 3), ("sip_selected_rows", 3)):
            changed = deepcopy(t)
            changed["bitmap"]["counts"][field] = value
            with self.assertRaises(ValueError):
                r.pso(changed, case)
        t["bitmap"] = marker("no_event")
        self.assertEqual(r.pso(t, case), {"state": "no_matched_admission"})

    def test_failure_preserves_assignments_without_credit(self):
        inputs = dict.fromkeys(r.inventory(), D)
        inputs["watdiv/full/L3/bitmap/plan"] = None
        doc = dict(format=r.FORMAT, status="unverified", issue="missing_input", bsbm=None, watdiv=None,
                   cells=dict.fromkeys(r.roster(), "failed"), scripts=dict.fromkeys(r.SCRIPTS, D),
                   workers=r.BINS, inputs=inputs)
        raw = r.encode(doc)
        report = r.verify(raw, r.digest(raw))
        self.assertEqual((report["scheduled_answers"], report["scheduled_plans"]), (28, 22))
        self.assertEqual(report["verified_answers"] + report["verified_plans"], 0)
        self.assertEqual(report["recorded_only"]["failed"], 28)
        with self.assertRaisesRegex(ValueError, "packet digest"):
            r.verify(raw, D)
        with self.assertRaisesRegex(ValueError, "incomplete evidence"):
            r.summarize(dict(doc, status="verified", issue=None))
        with self.assertRaises(ValueError):
            r.summarize(dict(doc, worker_log="unexpected"))
        del doc["cells"]["bsbm/clustered/ids/off"]
        with self.assertRaisesRegex(ValueError, "roster"):
            r.summarize(doc)


if __name__ == "__main__" and len(sys.argv) >= 3 and not sys.argv[1].startswith("-"):
    ROOT, PIN = Path(sys.argv.pop(1)), sys.argv.pop(1)

    class Published(unittest.TestCase):
        def test_committed_log_and_summary(self):
            self.assertEqual(PIN, "7bf5914bf01187c91a634fe43d2a977dac7661a0ca31a5b760e875e3311e7b03")
            checked = r.verify((ROOT/"packet.json").read_bytes(), PIN)
            self.assertEqual(checked["status"], "verified")
            self.assertEqual(r.encode(checked), (ROOT/"summary.json").read_bytes())
            self.assertEqual((checked["verified_answers"], checked["verified_plans"]), (28, 22))
            self.assertEqual(checked["watdiv"]["graphs"]["full"]["state"], "no_projected_pair")
            self.assertEqual(checked["watdiv"]["graphs"]["slice"]["decode_calls_avoided"], 63)

        def test_conservation_alone_cannot_change_reviewed_work(self):
            doc = json.loads((ROOT/"packet.json").read_bytes())
            for mode in ("ids", "http"):
                counters = doc["cells"][f"bsbm/clustered/{mode}/bitmap"]["trace"]["counts"]
                counters["blocks_read"] += 1
                counters["blocks_skipped"] -= 1
            with self.assertRaisesRegex(ValueError, "two-line review"):
                r.summarize(doc)

        def test_pinned_release_mutations(self):
            doc = json.loads((ROOT/"packet.json").read_bytes())
            for field, value in (("plan", None), ("bag", [1, D]), ("elapsed_ns", 0)):
                changed = deepcopy(doc)
                changed["cells"]["watdiv/full/L3/off"][field] = value
                with self.assertRaises(ValueError):
                    r.summarize(changed)
            doc["inputs"]["review"] = D
            with self.assertRaises(ValueError):
                r.summarize(doc)


if __name__ == "__main__":
    unittest.main()
