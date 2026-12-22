"""Independent small sweeps over decoded rank sets with exact partitions per key."""
from functools import lru_cache
from itertools import combinations, product
import unittest

from wd_carry import OUTPUT, PRICES, Sweep, curve, derive, evidence, ROOT, wire


@lru_cache(maxsize=128)
def requests(widths, cap):
    """Fewest primary reads by exhaustive partition of a complete key interval."""
    if not widths:
        return 0
    return 1 + min(requests(widths[k:], cap) for k in range(1, len(widths)+1)
                   if sum(widths[:k]) <= cap)


def keys(counts, links):
    output = []
    for rank, (n, continued) in enumerate(zip(counts, (0, *links), strict=True)):
        for i in range(n):
            if i or not continued:
                output.append([])
            output[-1].append(rank)
    return output


def invoice(ordered, widths, bills, cap, batch, phase=0):
    primary = donor = calls = visits = 0
    held = None
    for i, ranks in enumerate(ordered):
        if batch and i % batch == phase:
            held = None
        fresh = [r for r in ranks if r != held]
        body = tuple(widths[r] for r in fresh)
        primary += sum(body)
        calls += requests(body, cap)
        for r in fresh:
            visits += int(bool(bills[r]))
            donor += bills[r]
        held = ranks[-1]
    return primary, donor, calls, visits


def schedules(test, ordered, local, placements):
    scans, totals, masks = {}, {}, [0]*len(local)
    for bit, (name, selection) in enumerate(zip(("inline", *PRICES), placements, strict=True)):
        widths = [22 if selection >> i & 1 else n for i, n in enumerate(local)]
        bills = [27 if w == 22 else 0 for w in widths]
        for rank, d in enumerate(bills):
            if d:
                masks[rank] |= 1 << (bit-1)
        cost = invoice(ordered, widths, bills, 64, 1)
        primary, donor, calls, visits = cost
        scans[name] = dict(primary=primary, donor=donor, ordered=calls, requests=visits,
                           prefixes=len(ordered), references=selection.bit_count(),
                           donor_once_per_descriptor=sum(bills), stored=sum(widths))
        full = invoice(ordered, widths, bills, 64, None)
        totals[name] = full[2]+full[3]
        test.assertEqual(full[:2], (sum(widths), sum(bills)))
        for h in (2, 3, 4, 5):
            actual = [invoice(ordered, widths, bills, 64, h, j) for j in range(h)]
            for cold, warm, group in zip(cost, full, zip(*actual, strict=True), strict=True):
                test.assertEqual(curve(cold, warm, h), (sum(group), h))
    model = Sweep(scans, {m: masks.count(m) for m in set(masks)})
    for a, b in combinations(scans, 2):
        low, high = model.calls(model.plans[a], model.plans[b])
        test.assertTrue(low <= totals[a]-totals[b] <= high)


def inside(interval, price):
    return bool(interval and interval[0] <= price and (interval[1] is None or interval[1] >= price))


class Fair(unittest.TestCase):
    def test_all_tiny_layouts_and_phases(self):
        for counts in product((1, 2), repeat=3):
            for links in product((0, 1), repeat=2):
                ordered = keys(counts, links)
                for local in product((27, 32), repeat=3):
                    for omit in range(1, 8):
                        schedules(self, ordered, local, [m for m in range(8) if m != omit])

    def test_shift_can_change_sign(self):
        ordered = keys([2, 2], [1])
        signed = []
        for phase in (0, 1):
            base = invoice(ordered, (40, 60), (0, 0), 128, 2, phase)
            shared = invoice(ordered, (22, 22), (27, 27), 128, 2, phase)
            signed.append(sum(shared[:2])-sum(base[:2]))
        self.assertEqual(signed, [-13, 7])

    def test_half_cap_condition(self):
        self.assertEqual(requests((29, 54, 29), 80), 3)
        self.assertEqual(requests((29, 22, 29), 80), 1)

    def test_signed_windows_and_extra_calls(self):
        result = derive()
        self.assertEqual(wire(result)+b"\n", OUTPUT.read_bytes())
        self.assertEqual(result["overflow"], 1107)
        for name, row in result["endpoints"].items():
            self.assertGreater(row["full_calls"][0], 0)
            self.assertGreater(row["bytes"][1], 0)
            self.assertGreater(row["full_gain"][0], 0)
            h = {"heavy": 7, "transfer": 2}.get(name)
            self.assertEqual(row["first_nonnegative_batch"], h)
            if h:
                self.assertLess(curve(*row["bytes"], h-1)[0], 0)
                self.assertGreaterEqual(curve(*row["bytes"], h)[0], 0)

    def test_all_integer_price_crossings(self):
        report = evidence(ROOT)["frames"]
        sweep = Sweep(report["scans"], report["masks"])
        cold = sweep.winners(1000, 1, True)
        self.assertEqual(cold, dict(inline=[436, None], heavy=[29, 192],
                                    highcall=[193, 435], transfer=[0, 28]))
        for q, h in product((0, 100, 1000), (1, 3, None)):
            certified = sweep.winners(q, h, True)
            outer = sweep.winners(q, h, False)
            points = {0, 1, 10**9}
            for bounds in (certified, outer):
                for pair in bounds.values():
                    for price in pair:
                        if price is not None:
                            points.update([max(price-1, 0), price, price+1])
            for c in points:
                for name, a in sweep.plans.items():
                    for strong, table in ((True, certified), (False, outer)):
                        def gain(plan, calls):
                            cold = plan.cold_bytes+c*plan.cold_calls
                            full = plan.full_bytes+c*calls
                            amount, scale = curve(cold, full, h)
                            return 1000*scale*plan.saved-q*amount
                        eligible = all(gain(a, sweep.calls(a, b)[int(strong)]) >= gain(b, 0)
                                       for b in sweep.plans.values())
                        self.assertEqual(eligible, inside(table.get(name), c))


if __name__ == "__main__":
    unittest.main()
