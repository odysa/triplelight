"""Check frozen controls, both possible race winners and every short allowance sequence."""

from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import chain_fixture, charge, experiment
from budget_report import FIELDS
from factor_diagnostic import encoded
from prepare import digest


class Inputs(unittest.TestCase):
    def test_synthetic_bags(self):
        expected = chain_fixture.expectations()
        source = experiment.capture.OUT.parent / "wd-chain"
        self.assertEqual(encoded(expected), (source / "fixture.json").read_bytes())
        self.assertEqual(expected["triples"], 1156)
        self.assertEqual(expected["counts"]["global_only"], 226)
        self.assertEqual(expected["counts"]["late"], 4)
        self.assertEqual(expected["counts"]["heavy"], 2048)
        self.assertEqual(expected["counts"]["lexical"], 3)
        self.assertEqual(digest((source / "registration.json").read_bytes()),
                         "6de25dd762d82b0a46d7210f41aba36cbafa79814f08dd2d69584ee3feb807a9")

    def test_one_worker_ledger(self):
        report = dict.fromkeys(FIELDS, 0)
        report.update(v=1, request=1, limit_bytes=1 << 30, force_rows=None, saturated=False)
        with TemporaryDirectory() as d:
            folder = Path(d)
            self.assertIsNone(experiment.memory(folder, "aborted"))
            line = json.dumps(report).encode() + b"\n"
            for raw in (b"", line * 2, line.replace(b"1073741824", b"134217728")):
                (folder / "budget-1").write_bytes(raw)
                with self.assertRaises(ValueError):
                    experiment.memory(folder, "complete")
            (folder / "budget-1").write_bytes(line)
            self.assertEqual(experiment.memory(folder, "complete"), report)

    def test_switches_isolated(self):
        inherited = {"TL_PACKED_TAIL": "full", "TL_OPTIONAL_MASS": "unwanted",
                     "TRIPLELIGHT_TRACE_PHASES": "1", "TL_COUNT_PRODUCT": "wide"}
        with patch.dict("os.environ", inherited):
            for mode in chain_fixture.MODES:
                flags, limits = experiment.settings(mode, None)
                self.assertEqual(limits, experiment.LIMITS)
                self.assertEqual(flags["RAYON_NUM_THREADS"], "1")
                self.assertEqual(flags["TRIPLELIGHT_TRACE_PLAN"], "1")
                self.assertNotIn("TRIPLELIGHT_TRACE_PHASES", flags)
                self.assertNotIn("TL_COUNT_PRODUCT", flags)
                if mode == "packed":
                    self.assertEqual(flags["TL_OPTIONAL_MASS"], "chain-race")
                    for key, value in experiment.EXTRA.items():
                        self.assertEqual(flags[key], value)
                else:
                    self.assertFalse(experiment.EXTRA.keys() & flags.keys())
                    self.assertEqual(flags.get("TL_OPTIONAL_MASS", "off"), mode)
            with self.assertRaises(ValueError):
                experiment.settings("missing", None)


def metrics(**updates):
    counts = dict.fromkeys(charge.COUNTERS, 0)
    counts.update(descriptor_bytes=40, live=2, edges=3, tail=2, **updates)
    return counts


def costly(direct, reverse):
    return metrics(seeks=direct // 2 + reverse, counts=10 + direct // 2,
                   forward=direct, reverse=reverse)


class Logs(unittest.TestCase):
    def test_root_price_and_shared_setup(self):
        forward = costly(6, 0)
        back = dict(costly(0, 5), reverse_finished=1, owners=1, heavy=1, parents=1, qualified=1)
        race = dict(costly(4, 5), reverse_finished=1, owners=1, heavy=1, parents=1, qualified=1)
        result = charge.coupled(forward, back, race)
        self.assertEqual((result["shared"], result["minimum"], result["race"]), (10, 15, 19))
        for invalid in [dict(race, reverse=4), dict(race, heavy=0), dict(race, live=3),
                        dict(race, forward=6), dict(race, counts=1)]:
            with self.assertRaises(ValueError):
                charge.coupled(forward, back, invalid)
        front_bad = dict(forward, counts=forward["counts"] + 1)
        with self.assertRaises(ValueError):
            charge.coupled(front_bad, back, race)

    def test_refusal_and_truncated_work(self):
        prefix = charge.PREFIX + b"patterns=0 in=1 out=0 us=10 "
        refusal = b"descriptor_bytes=40 policy=Race packed=0 outcome=budget"
        self.assertEqual(charge.trace(prefix + refusal, "chain-race"), ("budget", {"descriptor_bytes": 40}))
        self.assertEqual(charge.trace(b"", "chain-race"), ("unreported", None))
        denied = prefix + refusal
        for bad in [denied + b" us=8", denied + b"\n" + denied,
                    denied.replace(b"budget", b"accepted"), denied.replace(b"packed=0", b"packed=1")]:
            with self.assertRaises(ValueError):
                charge.trace(bad, "chain-race")
        with self.assertRaises(ValueError):
            charge.trace(denied, "off")

    def test_zero_work_and_tie(self):
        zero = dict(costly(0, 0), live=4, missing=4, edges=0)
        self.assertEqual(charge.coupled(zero, zero, zero)["no_correction"], 1)
        forward = costly(6, 0)
        reverse = dict(costly(0, 6), reverse_finished=1, owners=1)
        race = dict(reverse)
        self.assertEqual(charge.coupled(forward, reverse, race)["tied"], 1)

    def test_paid_inverse_prefix_may_end_before_its_next_degree(self):
        row = dict(costly(2, 2), edges=1, live=1, owners=1, heavy=1)
        charge.check("chain-race", row)
        for key, value in [("missing", 2), ("reverse_finished", 1), ("tail", 1),
                           ("reverse", 1), ("forward", 1), ("qualified", 1)]:
            with self.assertRaises(ValueError):
                charge.check("chain-race", dict(row, **{key: value}))


class Allowance(unittest.TestCase):
    def test_short_sequences_and_all_reverse_prices(self):
        commands = 0
        for sizes in product(range(5), repeat=4):
            f = 2 * sum(sizes)
            if not f:
                continue
            for r in range(1, 2 * f + 2):
                forward = reverse = 0
                for n in sizes:
                    reverse += min(2 * n, r - reverse)
                    if reverse == r:
                        break
                    forward += 2 * n
                self.assertEqual(reverse, min(f, r))
                if r <= f:
                    self.assertLessEqual(forward + reverse, 2 * r - 1)
                else:
                    self.assertEqual(forward + reverse, 2 * f)
                commands += 1
        self.assertEqual(commands, 20624)
