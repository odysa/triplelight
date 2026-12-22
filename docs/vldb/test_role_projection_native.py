"""Cross-check frozen projections and reject field substitutions before any campaign."""

from collections import Counter
from copy import deepcopy
import json
from unittest import TestCase

from . import role_projection_native as native
from . import role_projection_model as model
from .role_prices import digest


class Forecasts(TestCase):
    def test_prices(self):
        raw = model.hull.pulses.payload()
        model.hull.pulses.verify(raw)
        for kind, table in (("clipped", b""), ("forecast", model.books.generate("dense"))):
            frozen = model.hull.PACKET.with_name("hull-" + kind + ".json")
            counts = {k: Counter() for k in ("panels", "extras")}
            for (family, _, _), estimate in model.projection(raw, table):
                counts[family].update(estimate.counts)
                self.assertEqual("decision_table" in estimate.extra, bool(table))
                if table:
                    book = estimate.extra["decision_table"]
                    self.assertEqual(book["nodes"], book["directories"])
                    self.assertEqual(book["logical_bytes"], 6 * book["nodes"] + book["codes"])
            previous = json.loads(frozen.read_bytes())
            for family in counts:
                self.assertEqual(dict(counts[family]), previous["groups"][family])

    def test_charges(self):
        totals = {}
        for (family, _, _), old, new, work, fees in model.byte_prices():
            self.assertEqual(old["boundary"], new["boundary"])
            self.assertLessEqual(new["exact"], old["exact"])
            self.assertEqual(work["calls"], sum(new[k] for k in model.split.PHASES))
            bill = totals.setdefault(family, Counter())
            bill.update(old=old["comparisons"] + old["probes"], new=new["comparisons"] + new["probes"])
            bill.update(fees)
        packets = {
            "byte": "92ec954e852701b0fd83349cd38b248efff3d426cad3dea45f0f942a2a6824a9",
            "residue": "493d828b08c4fc2c76eff29343b50557ea7c7a7fc45c2eb4e99178f628dbe2be",
            "payment": "532df790eae4935fd0afc27687251ce49b0557fdf2b8763b5877659a8d709252",
        }
        for key, pin in packets.items():
            body = model.hull.PACKET.with_name(key + "-forecast.json").read_bytes()
            self.assertEqual(digest(body), pin)
            data = json.loads(body)["groups"]
            for label, charges in totals.items():
                if key == "payment":
                    for k in (*model.split.PHASES, "high_only", "uses_low"):
                        self.assertEqual(charges[k], data[label].get(k, 0))
                else:
                    self.assertEqual(charges["old" if key == "byte" else "new"], data[label]["tests"])


class Wire(TestCase):
    def test_disallow_hidden_differences(self):
        price = model.Prediction({"exact": 0}, {"hull": {"legacy": 2}}, Counter())
        finger = {"exact": 1}
        body = {"guard": "hull", "lookup": {"exact": 0}, "hull": {"legacy": 2}}

        def strip(row):
            return native.strip(row, "hull", price, finger, price.changed)

        self.assertEqual(strip(deepcopy(body)), {"guard": "finger", "lookup": finger})
        for changed in (
            {"lookup": {"exact": False}},
            {"hull": {"legacy": 0}},
            {"hull": {"legacy": 2, "extra": 0}},
            {"decision_table": {}},
            {"guard": "dense-hull"},
            {"bytes_filter": {"filtered": 0}},
        ):
            with self.assertRaises(ValueError):
                strip(body | changed)

    def test_setup(self):
        history = {"source_limit": 16, "target_limit": 17, "wide": 0}
        fees = model.byte_setup(history, Counter(under=10, zero=20, normal=30, last=40, over=50))
        self.assertEqual(fees["axes"], 1)
        self.assertEqual(fees["setup_id_reads"], 18)
        self.assertEqual(fees["zones"], [10, 20, 30, 40, 50])
        wide = model.byte_setup(history | {"wide": 1}, Counter())
        self.assertEqual((wide["axes"], wide["setup_id_reads"], wide["descriptor_bytes"]), (0, 0, 64))
