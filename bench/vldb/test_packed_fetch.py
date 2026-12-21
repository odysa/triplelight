import unittest
from packed_fetch import analyze, grouped


def trial(mode, calls, size):
    return {"frames.visits": 20, "fetch." + mode: 2, "fetch.requested": 8, "fetch.payload": 1900,
            "fetch.contiguous": 8, "fetch.calls": calls, "fetch.fetched": size,
            "fetch.allowance": size - 1900}


class Fetch(unittest.TestCase):
    def test_preserve_all_incomplete_and_require_matching_calls(self):
        plans = [{"frames.visits": 20}, trial("exact", 8, 1900), trial("twice", 6, 2500),
                 trial("quad", 3, 6000)]
        result = analyze([{"one": ("ok", plan), "two": ("timeout", {})} for plan in plans])
        self.assertEqual(result["incomplete"], {"two": ("timeout",) * 4})
        self.assertEqual(result["totals"]["quad_calls"], 3)
        for bad in [trial("quad", 7, 6000), trial("quad", 2, 2200), trial("quad", 2, 8000),
                    trial("twice", 2, 2400), {}, {**plans[3], "fetch.requested": 9}]:
            with self.subTest(invalid=bad), self.assertRaises(ValueError):
                grouped([*plans[:3], bad])
