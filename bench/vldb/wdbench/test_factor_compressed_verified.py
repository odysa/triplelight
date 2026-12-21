"""Check every registration tier, typed scalar, ordered source and observer boundary."""

from collections import Counter
from copy import deepcopy
from ctypes import sizeof
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from factor_compressed_check import projection, selection
from factor_compressed_receipts import cross_order, cross_source, observed, replay, scalar
from factor_compressed_trials import MODES, REVISION, TIERS, Request, Resident, order, register
from factor_compressed_verified import contract, group
from factor_meter import Usage
from factor_panel import LIMITS, expected_document
from factor_scope import digest
from test_factor_compressed import access, record

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-compressed-verified"


def jobs():
    ordinal = 0
    for tier, n in zip(TIERS, (26, 3, 11, 7), strict=True):
        for _ in range(n):
            ordinal += 1
            yield Request(str(ordinal).encode(), tier, ordinal if tier != "open" else None, 2)


def row(mode):
    mass, policy = mode.split("/")
    data = record("joined" if mass == "direct" else mass, policy)
    source = selection(data["logical"], data["choices"], policy, 2, 4)
    return dict(status="ok", shutdown="complete", selection=source, logical=data["logical"], number=4,
                minimum=512, physical={}, process=dict(readings=0, unavailable=1),
                memory=dict(peak_reserved_bytes=112))


def body(number):
    return json.dumps(expected_document(number)).encode()


class Verified(unittest.TestCase):
    def test_every_rotation_and_denominator(self):
        items = list(jobs())
        self.assertEqual(register(items)["attempts"], 423)
        self.assertEqual(len(set(order(items))), 423)
        for j in items:
            self.assertEqual(Counter(m for _, m, x in order(items) if x == j), Counter(MODES))
        for r in range(9):
            here = [m for i, m, _ in order(items) if i == r]
            self.assertEqual(here[0], MODES[r])
            self.assertEqual(len(here), 54 if r < 2 else 45)
        for bad in (items[:-1], [items[1], *items[1:]]):
            with self.assertRaises(ValueError):
                register(bad)

    def test_integer_is_exact_even_for_open_tier(self):
        for n in (0, 10**12, (1 << 64) - 1):
            self.assertEqual(scalar(body(n)), n)
        invalid = [b"{}", b"[]", b"bad", body(-1), body(1 << 64), body("01"), body("1.0"),
                   body(1).replace(b"#integer", b"#decimal"), body(1).replace(b'"n"', b'"m"'),
                   body(1).replace(b'"value":', b'"value": "2", "value":')]
        for document in invalid:
            self.assertIsNone(scalar(document))

    def test_darwin_usage_and_incomplete_sampling(self):
        self.assertEqual(sizeof(Usage), 160)
        self.assertEqual([getattr(Usage, name).offset for name in ("wired", "resident", "footprint", "disk_read")],
                         [56, 64, 72, 144])
        supervisor = Resident(SimpleNamespace(resident=lambda pid: [100 + pid, 91]))
        supervisor(SimpleNamespace(pid=7, poll=lambda: None))
        supervisor(SimpleNamespace(pid=9, poll=lambda: None))
        supervisor(None)
        data = observed(supervisor.samples)
        self.assertEqual((data["rss"], data["growth_rss"], data["unavailable"]), (109, 2, 1))
        self.assertNotIn("after_rss", data)
        self.assertEqual(observed([None]), dict(readings=0, unavailable=1))
        with self.assertRaises(ValueError):
            observed([[0, -1]])

    def test_preserve_partial_reader_and_unstarted(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            item = next(jobs())
            mode = "joined/packed"
            packet = dict(query=digest(item.query), mode=mode, reply=dict(status="window"))
            self.assertEqual(replay(folder / "missing", packet, mode, item), dict(status="window"))
            packet.update(reply=dict(status="client_timeout", aborted=True), shutdown="aborted",
                          samples=[[512, 1024], None], body=None)
            (folder / "trace").write_text("\n".join(access()))
            (folder / "decisions").touch()
            result = replay(folder, packet, mode, item)
            self.assertEqual(result["status"], "client_timeout")
            self.assertEqual(result["selection"], "unconfirmed")
            self.assertEqual(result["physical"]["build"], 1)
            self.assertEqual(result["process"]["rss"], 512)
            self.assertIsNone(result["memory"])

    def test_refusal_keeps_work_and_checks_bounds(self):
        events = access() + ["packed_workspace state=declined retained=13529 scratch=512"]
        spent = projection(events, "declined", 3, 8, (1536, 1600))
        self.assertEqual(spent["declined"], 1)
        self.assertEqual(spent["payload_bytes"], 480)
        complete = 3 * access() + ["packed_intersection inputs=3 rows=8"]
        self.assertEqual(projection(complete, "accepted", 3, 8, (1536, 1600))["posting_rows"], 1536)
        with self.assertRaises(ValueError):
            projection(complete, "accepted", 3, 8, (1600, 2048))

    def test_probes_and_residual_preserved(self):
        candidate = row("joined/packed")
        reference = row("joined/scalar")
        cross_source(reference, candidate)
        self.assertEqual(cross_order(candidate, row("follow/packed")), "checked")
        for key in ("live", "counts", "seeks", "corrections"):
            bad = deepcopy(candidate)
            bad["logical"][key] += 1
            with self.assertRaises(ValueError):
                cross_source(reference, bad)
        wrong = row("follow/packed")
        wrong["logical"]["point_reads"] += 1
        with self.assertRaises(ValueError):
            cross_order(candidate, wrong)

    def test_complete_partial_and_unanchored_disagreement(self):
        item = list(jobs())[-1]
        matrix = {mode: row(mode) for mode in MODES}
        lookup = {(item, mode): m for mode, m in matrix.items()}
        self.assertEqual(contract(matrix), "unanimous")
        result = group([item], lookup)
        self.assertEqual(result["sources"]["joined/packed"]["comparison"]["rss_missing"], 1)
        matrix["follow/auto"].clear()
        matrix["follow/auto"].update(status="space")
        self.assertEqual(contract(matrix), "partial_agreement")
        matrix["joined/auto"]["number"] = 5
        self.assertEqual(contract(matrix), "disagreement")
        result = group([item], lookup)
        self.assertEqual(result["versus_direct"]["joined/auto"]["comparison"]["incomplete"], 1)
        self.assertEqual(result["modes"]["follow/auto"]["shutdown"], {"unstarted": 1})

    def test_frozen_signature(self):
        data = (FOLDER / "schedule.json").read_bytes()
        self.assertEqual(digest(data), "b2ac7f7e7c4d0f386a05977dc75b64d652d599a098cd5d7e869ed5eb06115de7")
        schedule = json.loads(data)
        self.assertEqual(schedule["worker"], REVISION)
        self.assertEqual(schedule["attempts"], 47 * 9)
        self.assertEqual(schedule["controls"], list(MODES))
        self.assertEqual(schedule["limits"]["memory_mb"], LIMITS["memory_mb"])
        self.assertEqual(schedule["tiers"], dict(typed=26, blank=3, native=11, open=7))

    def test_descriptor_refusal_is_separate_from_cursor(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            job = next(jobs())
            mode = "joined/packed"
            packet = dict(query=digest(job.query), mode=mode, reply=dict(status="client_timeout", aborted=True),
                          shutdown="aborted", body=None, samples=[])
            (folder / "decisions").touch()
            (folder / "trace").write_text("plan_trace strategy=optional-mass patterns=0 in=1 out=0 us=6 "
                                          "descriptor_bytes=96 outcome=budget\n")
            result = replay(folder, packet, mode, job)
            self.assertEqual(result["selection"], "descriptor_refused")
            self.assertNotIn("logical", result)

    def test_complete_private_replay_projection(self):
        payload = (FOLDER / "report.json").read_bytes()
        self.assertEqual(digest(payload), "81d0c1796269a9ec904744cb4ce268bac527e706e5d846a68df85d6e1c944369")
        report = json.loads(payload)
        self.assertEqual(report["frozen"], json.loads((FOLDER / "schedule.json").read_bytes()))
        self.assertEqual(report["worker"]["revision"], REVISION)
        self.assertEqual(len(report["archive"]), 64)
        self.assertEqual(len(report["receipts"]), 64)
        self.assertEqual(set(report["groups"]), set(TIERS))
        for tier, panel in list(report["groups"].items()) + [("all", report["all"])]:
            expected = 47 if tier == "all" else report["frozen"]["tiers"][tier]
            self.assertEqual(panel["assigned"], expected)
            self.assertEqual(sum(panel["agreement"].values()), expected)
            self.assertEqual(set(panel["modes"]), set(MODES))
            for control in panel["modes"].values():
                self.assertEqual(control["attempts"], expected)
                self.assertEqual(sum(control["outcomes"].values()), expected)
                self.assertEqual(sum(control["shutdown"].values()), expected)
                self.assertEqual(sum(control["selections"].values()), expected)
            for metric in ("versus_direct", "sources", "schedules"):
                for pair in panel[metric].values():
                    self.assertEqual(sum(pair["transitions"].values()), expected)
        matrix = report["all"]
        self.assertEqual(matrix["agreement"], {"unanimous": 47})
        for row in matrix["modes"].values():
            self.assertEqual(row["outcomes"], {"ok": 47})
            self.assertEqual(row["shutdown"], {"complete": 47})
            self.assertEqual(row["peak"]["n"], 47)
            self.assertEqual(row["plans"], 47)
            self.assertEqual(row["lost_samples"], 0)
            self.assertEqual(row["budget"]["materialized_rows"], 141)
            for entry in ("flat_rows", "refusals", "spill_bytes", "reserved_bytes"):
                self.assertEqual(row["budget"][entry], 0)
        for arm in ("follow", "joined"):
            mode = matrix["modes"][arm + "/packed"]
            self.assertEqual(mode["selections"], {"accepted": 4, "declined": 40, "ineligible": 3})
            self.assertEqual(mode["logical"]["root_keys"], 297)
            self.assertEqual(mode["projection"]["build"], 8)
            self.assertEqual(mode["projection"]["built_rows"], 295607)
            saved = matrix["sources"][arm + "/packed"]["comparison"]
            self.assertEqual(saved["control_probes"] - saved["candidate_probes"], 88676)


class Admission(unittest.TestCase):
    def test_exact_edges_include_limits_and_one_over(self):
        from factor_compressed_admission import tests

        self.assertEqual(tests(512, 8192, 1024), dict(floor=False, skew=False, space=False))
        self.assertEqual(tests(511, 8193, 1024), dict(floor=True, skew=True, space=True))
        self.assertEqual(tests(512, 8192, 1023), dict(floor=False, skew=False, space=True))
        self.assertEqual(tests(511, 511, 64), dict(floor=True, skew=False, space=False))

    def test_guard_cannot_explain_an_acceptance_or_a_changed_input(self):
        from factor_compressed_admission import classify

        cold = ("Packed", [512, 8193], "Declined", 1025)
        choice = ("Cursor", [512, 8193], "Planned", 1025)
        self.assertEqual(classify(cold, choice), ("skew", "Cursor", 1025))
        with self.assertRaises(ValueError):
            classify(("Packed", [512, 8193], "Accepted", 1025), choice)
        with self.assertRaises(ValueError):
            classify(("Packed", [512, 8192], "Declined", 1025), choice)
        small = ("Packed", [512, 1024], "Declined", 1025)
        self.assertEqual(classify(small, small), ("unresolved", "Packed", 1025))

    def test_replay_uses_all_cases_once(self):
        raw = (FOLDER / "admission.json").read_bytes()
        self.assertEqual(digest(raw), "8f5f4590772b7f8b5f189c3915f8cdd2a841e6869e5df173855d6070384fb930")
        record = json.loads(raw)
        self.assertEqual(record["report"], digest((FOLDER / "report.json").read_bytes()))
        for key in ("categories", "cursor"):
            check = Counter()
            for tier in TIERS:
                check.update(record["groups"][tier][key])
            self.assertEqual(check, record["all"][key])
        results = record["all"]["categories"]
        self.assertEqual(sum(results.values()), 47)
        self.assertEqual(results["unresolved"], 6)
        self.assertEqual(sum(n for r, n in results.items() if "skew" in r), 31)
        self.assertEqual(sum(n for r, n in results.items() if "space" in r), 10)
