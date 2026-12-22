from collections import Counter
from copy import deepcopy
from unittest import TestCase

from . import role_small_native as audit


class Simultaneous(TestCase):
    def setUp(self):
        self.key = ("Raw", "Paired", 1)
        self.width = 16
        self.costs = dict(live=2, occupied=80, capacity=128, growth=192)
        self.cuts = [(128, 240, 112, 224), (96, 240, 32, 96)]
        self.item = dict(axes={("Raw", 0): (1, [0]), ("Raw", 1): (16, list(range(15)))},
                         trail={self.key: self.costs}, cuts={self.key: self.cuts})
        self.row = dict(rank_mask=dict(aliases=1, wide=False, largest_axis=16, aligned=[208, 368]),
                        selection=dict(cursor_extra=16, extra_peak=192), guard="small")

    def test_only_the_two_repriced_fields_are_restored(self):
        previous, work = audit.normalize(self.row, self.item, self.key)
        self.assertEqual(work["capacity_saved"], 32)
        self.assertEqual(work["occupied_saved"], 32)
        self.assertEqual(previous["selection"], dict(cursor_extra=48, extra_peak=224))
        self.assertEqual(previous["rank_mask"], dict(aliases=1, wide=False))
        self.assertEqual(previous["guard"], "finger")

    def test_no_invented_simultaneous_maximum(self):
        row = deepcopy(self.row)
        row["rank_mask"]["aligned"][1] = 128 + 224 + 2*16
        with self.assertRaises(ValueError):
            audit.normalize(row, self.item, self.key)
        for field in ("rank_mask", "selection"):
            for key in self.row[field]:
                if key in ("aliases", "wide"):
                    continue
                changed = deepcopy(self.row)
                if key == "aligned":
                    changed[field][key][0] += 8
                else:
                    changed[field][key] = float(changed[field][key])
                with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                    audit.normalize(changed, self.item, self.key)

    def test_inactive_and_wide(self):
        self.item["axes"]["Raw", 1] = 129, list(range(128))
        bits, fields = audit.predicted(self.item, self.key, audit.small.cursor_bytes)
        self.assertEqual(bits, dict(largest_axis=129, aligned=[224, 400]))
        self.assertEqual(fields["cursor_extra"], 16)
        self.costs["live"] = 0
        self.cuts.clear()
        bits, fields = audit.predicted(self.item, self.key, audit.small.cursor_bytes)
        self.assertEqual(bits["aligned"], [80, 192])
        self.assertEqual(fields, dict(cursor_extra=0, extra_peak=192))

    def test_exact_noncoincidence_on_registered_orders(self):
        forecast = audit.small
        packet = audit.guard.read(forecast.PACKET)
        active = audit.guard.read(forecast.trail.PACKET)
        axes = audit.guard.read(forecast.lineup.PACKET)
        rows = forecast.trials(packet["panels"], active["panels"], axes["panels"])
        wrong = Counter()
        for label, key, width, old, cuts in rows:
            item = dict(axes=forecast.lineup.decode(axes["panels"][label]),
                        cuts={key: cuts}, trail={key: old})
            mask, sel = audit.predicted(item, key, forecast.cursor_bytes)
            self.assertEqual(width, 16)
            naive = max(old["growth"], old["capacity"] + old["live"]*sel["cursor_extra"]
                        + old["compact_peak_capacity_bytes"])
            if naive != mask["aligned"][1]:
                wrong[naive-mask["aligned"][1]] += 1
            if label == "role-expanded-neighbors" and key == self.key:
                self.assertEqual((naive, mask["aligned"][1]), (3952, 3936))
        self.assertEqual(sum(wrong.values()), 16)
