"""Exercise the terminal replay, all width ties and both signed cap sequences."""

from copy import deepcopy
import json
from unittest import TestCase

from . import role_terminal_native as native, role_terminal_width as width


class Terminal(TestCase):
    def test_failure_stages(self):
        for name, n, m, b, arm, cap in width.caps.jobs():
            rates = width.caps.cases.prices(n, m, bool(b))
            limit = rates["released" if arm == "sealed" else "old"]
            row = width.caps.price(n, m, b, cap, arm)
            self.assertEqual("mass" in row, cap >= limit)
            completed = min(cap, limit)
            if cap == limit-1 and arm == "borrowed":
                completed -= 1
            self.assertEqual(row["search"]["peak_records"], completed)
            if cap >= limit:
                self.assertEqual(row["mass"], str(rates["mass"]))
                self.assertEqual(row["search"]["events"], rates["events"])
                self.assertEqual(row["search"]["ends"], rates["ends"])
            elif cap == 2048:
                self.assertEqual(row["search"]["events"], [384+b, 384])
                self.assertEqual(row["search"]["starts"], [2, 2])
            else:
                self.assertEqual(row["search"]["events"], [rates["events"][0]-129]*2)
            self.assertIn(name, ("empty", "positive"))

    def test_widths(self):
        for n in width.width.WIDTHS:
            for policy in width.width.DIRECTIONS:
                before = width.expected(n, policy, "borrowed")
                after = width.expected(n, policy, "sealed")
                resident = after.pop("terminal")
                after["guard"] = "borrowed"
                self.assertEqual(after, before)
                self.assertEqual(resident["ends"], 0)
                self.assertEqual(resident["active"], 1)
                self.assertEqual(resident["closed"], 0)
                self.assertEqual(resident["body_bytes"], 0 if n == 129 else 336)

    def test_all_forecasts(self):
        data = json.loads(native.price.PACKET.read_bytes())
        old = json.loads(native.price.front.PACKET.read_bytes())
        costs = json.loads(native.price.trail.PACKET.read_bytes())
        complete = 0
        for family in ("panels", "extras"):
            for name, lines in data[family].items():
                item = dict(sealed=native.price.decode(lines),
                            borrowed=native.price.front.prior.decode(old[family][name]),
                            trail=native.price.trail.decode(costs[family][name]))
                for key in item["sealed"]:
                    fields, c = native.expected(item, key)
                    prior = item["borrowed"][key]
                    selection = {k: item["trail"][key][k] for k in ("occupied", "capacity")}
                    selection["extra_peak"] = prior["extra_peak"]
                    row = dict(guard="sealed", terminal=fields, selection=selection,
                               rank_mask=dict(aligned=[c["aligned_after"], c["reserved_after"]]),
                               search=dict(peak_records=c["records_after"]),
                               tables=dict(peak_bytes=c["occupied_after"],
                                           peak_capacity_bytes=c["usable_after"]))
                    found, changed = native.restore(row, fields, c)
                    self.assertEqual(changed, {})
                    self.assertEqual(found["search"]["peak_records"], c["records_before"])
                    self.assertEqual(found["rank_mask"]["aligned"],
                                     [prior["occupied"], prior["capacity"]])
                    other = deepcopy(row)
                    other["terminal"]["boxed_growth"] += 24
                    self.assertEqual(set(native.restore(other, fields, c)[1]), {"boxed_growth"})
                    other["terminal"]["records_returned"] += 1
                    with self.assertRaises(ValueError):
                        native.restore(other, fields, c)
                    complete += 1
        self.assertEqual(complete, 2208)
