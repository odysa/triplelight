"""Verify formulae, schedule, source decisions, physical counters and archive integrity."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factor_compressed import configure, inspect
from factor_compressed_cases import ARMS, ORDERS, POLICIES, STARTS, cases, graph, schedule
from factor_compressed_check import Roots, compare, reference, storage
from factor_compressed_report import policies
from factor_compressed_scope import components
from factor_race import SIZES
from factor_scope import digest
from test_factor_panel import explicit

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-compressed"
BAGS = {
    1024: "9a2481317ac6e40649774932463812009c40e3c127c17ed34eb2b80dcfce0ed4",
    16384: "5c4ccf76b2ffad14e8635d4719d946ae8ec56b3e08a35ec45ecf33163932cf27",
}
DOMAIN = Roots(sizes=(512, 512), unary=True, mandatory_work=1027, mandatory_seeks=513, live=4,
               sources=1, aliases=0, meetings=4, repeated=4, corrections=4, counts=4, aligned=4,
               lower=4, upper=4)


def record(mode, policy):
    """Four common roots with a repeated right degree on each."""
    planned = policy != "scalar"
    packed = policy in ("packed", "auto")
    hits = 3 if mode == "follow" else 0
    work = 2 if packed else DOMAIN.mandatory_work
    seeks = 0 if packed else DOMAIN.mandatory_seeks
    row = ("plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=20 descriptor_bytes=96 "
           "heads_bytes=16 heads_refused=0 components=1 exceptions=1 "
           f"seeks={seeks + 4 - hits} counts={work - seeks + 4} "
           "repeated=4 corrections=4 races=0 abandoned=0 intersections=1 meetings=4 last_candidates=0 "
           f"unions=1 sources=1 aliases=0 joined=1 live=4 base_probes={work}")
    if mode == "follow":
        row += f" credits=0 point_reads={hits} point_hits={hits}"
    decisions = b""
    if planned:
        row += f" root_requests=1 root_lists=2 root_declines={int(not packed)} root_keys={4 if packed else 0}"
        decision = dict(schema="repr-1", shape="intersection", inputs=[512, 512], rows=512, exact_inputs=True,
                        scores=[9, 8], arms=2, known=2, reason="Cost" if policy == "auto" else "Forced",
                        operator="Packed" if packed else "Cursor", outcome="Accepted" if packed else "Planned")
        decisions = json.dumps(decision).encode()
    return inspect((row + " outcome=accepted\n").encode(), mode, planned, decisions)


def access():
    return ["packed_workspace state=admitted retained=128 scratch=24576",
            ("packed_access frames=2 payload_bytes=480 matched_rows=512 frame_rows=512 decoded_rows=0 "
             "mask_rows=512 lane_rows=0 gap_frames=0 shared_frames=0 references=0 donor_retries=0 donor_bytes=0 "
             "donor_rows=0 donor_decoded_rows=0"),
            "packed_tail action=build shape=dense rows=512 bytes=128 direct_frames=2"]


class Compressed(unittest.TestCase):
    def test_frozen_graphs_and_explicit_mapping_bags(self):
        for size in SIZES:
            text = b"".join(graph(size))
            self.assertEqual(digest(text), BAGS[size])
            if size != 1024:
                continue
            facts = [row.split()[:3] for row in text.splitlines()]
            signals = Counter()
            for item in cases(size):
                self.assertEqual(explicit(facts, item.body), item.count, item.name)
                expected = reference(item, text)
                syntax = list(components(f"SELECT * WHERE {{ {item.body} }}".encode()))
                self.assertEqual(expected.eligible(), bool(syntax), item.name)
                signals[syntax[0][1] if syntax else "control"] += 1
            self.assertEqual(signals, dict(pos=9, mixed=2, spo=1, control=2))

    def test_all_policy_positions_and_trace_starts(self):
        plans = list(schedule(1024))
        self.assertEqual(len(plans), 14 * STARTS * len(ARMS) * 2)
        positions, first = Counter(), Counter()
        for i in range(0, len(plans), 2):
            (x, a), (y, b) = plans[i:i + 2]
            self.assertEqual(a, b)
            self.assertEqual(y, dict(x, traced=not x["traced"]))
            positions[a.name, x["route"], (i // 2) % len(ARMS)] += 1
            first[a.name, x["route"], x["traced"]] += 1
        self.assertTrue(all(k == 1 for k in positions.values()))
        self.assertTrue(all(k == STARTS // 2 for k in first.values()))

    def test_isolated_flags_and_append_only_choices(self):
        with TemporaryDirectory() as folder, patch.dict("os.environ", {"TL_REPR_LOG": "external",
                                                                        "TL_PACKED_MULTI": "adaptive"}):
            identity = dict(route="follow/auto", traced=False)
            flags, _ = configure(identity, Path(folder))
            self.assertNotIn("TL_PACKED_MULTI", flags)
            self.assertNotIn("TL_REPR_LOG", flags)
            self.assertNotIn("TL_PACKED_TRACE", flags)
            self.assertEqual(flags["TL_REPR_INTERSECT"], "auto")
            flags, read = configure(dict(identity, traced=True), Path(folder))
            self.assertEqual(flags["TL_OPTIONAL_MASS"], "follow")
            raw = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=20 descriptor_bytes=96 "
                   b"heads_bytes=16 heads_refused=0 components=1 exceptions=1 seeks=4 counts=6 "
                   b"repeated=4 corrections=4 races=0 abandoned=0 intersections=1 meetings=4 last_candidates=0 "
                   b"unions=1 sources=1 aliases=0 joined=1 live=4 base_probes=2 credits=0 point_reads=0 point_hits=0 "
                   b"root_requests=1 root_lists=2 root_declines=0 root_keys=4 outcome=accepted\n")
            path = Path(flags["TL_REPR_LOG"])
            for i in range(2):
                with path.open("a") as out:
                    out.write(json.dumps({"sequence": i}) + "\n")
                self.assertEqual(read(raw)["choices"], [dict(sequence=i)])
            with self.assertRaises(ValueError):
                read(raw.replace(b"root_lists=2", b"lists=2"))

    def test_projection_and_probe_conservation(self):
        plans = {f"{mode}/{policy}": record(mode, policy) for mode in ORDERS for policy in POLICIES}
        observed = compare(plans, DOMAIN)
        self.assertEqual(observed["suffix"], dict(joined=8, follow=5))
        self.assertEqual(observed["status"], dict(scalar="scalar", cursor="cursor", packed="accepted", auto="accepted"))
        self.assertEqual(observed["probes"]["follow/packed"], 7)
        for key, value in [("counts", 4), ("root_keys", 3), ("live", 3), ("point_hits", 0), ("root_declines", 1)]:
            bad = deepcopy(plans)
            bad["follow/packed"]["logical"][key] = value
            with self.assertRaises(ValueError):
                compare(bad, DOMAIN)
        for key, value in [("scores", [8, 9]), ("inputs", [512, 513]), ("exact_inputs", False), ("arms", 1)]:
            bad = deepcopy(plans)
            bad["joined/auto"]["choices"][0][key] = value
            with self.assertRaises(ValueError):
                compare(bad, DOMAIN)

    def test_physical_ledger_keeps_declined_work(self):
        source = access() * 2 + ["packed_intersection inputs=2 rows=4"]
        stats = storage(source, "accepted", DOMAIN)
        self.assertEqual((stats["matched_rows"], stats["mask_rows"], stats["direct_frames"]), (1024, 1024, 4))
        partial = access() + ["packed_workspace state=declined retained=128 scratch=24576"]
        self.assertEqual(storage(partial, "declined", DOMAIN)["payload_bytes"], 480)
        for bad in [source[:-1], source + ["packed_intersection inputs=2 rows=4"],
                    [s.replace("mask_rows=512", "mask_rows=511") for s in source],
                    [s.replace("direct_frames=2", "direct_frames=1") for s in source]]:
            with self.assertRaises(ValueError):
                storage(bad, "accepted", DOMAIN)

    def test_zero_denominators_and_ties(self):
        costs = {"a": {arm: 0 for arm in ARMS}, "b": {arm: 1 for arm in ARMS}}
        costs["a"]["follow/auto"] = 2
        before = deepcopy(costs)
        result = policies("follow", "follow/auto", costs)
        self.assertEqual(costs, before)
        for pair in result.values():
            self.assertEqual(pair["positive_denominators"], 1)
            self.assertEqual(pair["more"], 1)
            self.assertEqual(pair["equal"], 1)

    def test_census_keeps_every_reference_tier(self):
        data = (FOLDER / "scope.json").read_bytes()
        self.assertEqual(digest(data), "061f6f7ab6d5f077c58a4f583fb987c6e82ee8db0bd7b9bbe8c468ba2032dd62")
        scope = json.loads(data)
        self.assertEqual(scope["totals"]["requests"], 47)
        self.assertEqual(scope["widths"], {"2": 45, "3": 2})
        self.assertEqual(scope["prior_select"], dict(typed=26, unsupported_bnode=3,
                                                     oversized_rows=11, memory_limit=7))
        self.assertEqual(scope["controls"], dict(typed=26, typed_rows=49330, blank=3, blank_rows=72963))

    def test_preserved_capture_and_all_traced_work(self):
        from factor_compressed_report import compact, reduce

        archive = FOLDER / "trials.jsonl.gz"
        report = (FOLDER / "report.json").read_bytes()
        self.assertEqual(digest(archive.read_bytes()), "5ce22470a399fa51a6d4dc1fcdae59fce2ca51211f76b7f3206d827a884085b9")
        self.assertEqual(digest(report), "9df83e959c7ab23174720ead37a671db0e51cadd593cb7a63e0569958880b0f3")
        replay = compact(reduce(archive))
        self.assertEqual((json.dumps(replay, sort_keys=True, indent=2) + "\n").encode(), report)
        self.assertEqual(replay["host"]["worker"]["revision"], "ea1d7b4c148fb5efa72aaa32727e91e43ee525c2")
        for panel in replay["panels"].values():
            self.assertEqual(panel["outcomes"], {"ok": 3584})
            self.assertEqual(panel["processes"], 1792)
            self.assertEqual(len(panel["cases"]), 14)
            for request, summary in panel["summary"].items():
                selection = panel["selections"][request]["packed"]
                self.assertEqual(selection, dict(ineligible=2, declined=2, accepted=10))
                for mode in ORDERS:
                    scalar = summary["work"][mode + "/scalar"]
                    packed = summary["work"][mode + "/packed"]
                    self.assertLess(packed["scalar_probes"], scalar["scalar_probes"])
                    if request == "initial":
                        self.assertGreater(packed["index_bytes"], scalar["index_bytes"])
                        self.assertEqual(packed["build"], 21)
                    else:
                        self.assertEqual(packed["hit"], 21)
                        self.assertEqual(packed["index_bytes"], 0)
