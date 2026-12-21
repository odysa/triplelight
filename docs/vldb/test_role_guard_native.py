"""Check order-sensitive reuse, record limits and independent input evidence."""

from copy import deepcopy
from itertools import product
import unittest

from . import role_guard_native as audit, role_guard_cases


def count_reuse(width, joint, old):
    """Calculate strict records on the collision graph using raw first lists only."""
    edges, _, _ = role_guard_cases.collision(width)
    incoming = {}
    for s, _, t in edges:
        incoming.setdefault(t, []).append(s)
    x, y, z = width-1, 2*width-1, 2*width+1
    left = [x, y, z, x-1]
    right = [y, x, z, z-1, y-1]
    pairs = ((s, t) for t, s in product(right, left)) if old else product(left, right)
    maxima = {}
    visits = reused = 0
    for s, t in pairs:
        if s == t:
            continue
        # In joint mode y has a nonempty continuation but its sibling does not.
        owner = z if t == z-1 else y if t == y-1 and not joint else t
        row = incoming[t]
        # Every true pair here is direct. An absent source exhausts the cursor.
        # All masks retain x and y where both occur. Their order alone matters.
        depth = row.index(s)+1 if s in row else float("inf")
        previous = maxima.get(owner, 0)
        visits += 1
        reused += int(previous >= depth)
        maxima[owner] = max(previous, depth)
    return visits, reused


class GuardReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panels = audit.grid()

    def test_panel_selection(self):
        self.assertEqual(len(self.panels), 94)
        promoted = set()
        fallbacks = 0
        for name, item in self.panels.items():
            guard, path, _ = name.split("/")
            plan = audit.plan(name, item["packet"], item["image"], audit.FIRST)
            self.assertEqual(plan.get("active_identities"), True if path == "star" else None)
            for index, (policy, mode) in enumerate(audit.JOBS):
                variants = item["prices"][mode, policy, int(path == "star")]
                _, before, selected, _ = variants
                _, _, tests = audit.expected(guard, variants)
                fallbacks += int(tests["fallback"])
                if (selected["right"] > before["right"] and policy == "Reverse"
                        and guard == "selected"):
                    promoted.add((name, index))
        self.assertEqual(promoted, {(f"selected/star/{arm}-collision", i)
                                    for arm in ("role", "joint") for i in range(6, 11)})
        self.assertEqual(fallbacks, 40)

    def test_first_lists(self):
        for width in (2, 4, 128):
            for joint, old in product((False, True), repeat=2):
                reuse = 10 if joint else 12 + int(old)
                self.assertEqual(count_reuse(width, joint, old), (17, reuse))

    def test_shared_identity_requires_evidence(self):
        q = dict(left=[[1, 3]], right=[[1, 4], [2, 1]], distance=[[0, 1]])
        audit.active_identities(q)
        q["distance"][0][1] = 0
        with self.assertRaises(ValueError):
            audit.active_identities(q)
        q["left"][0][1] = 0
        audit.active_identities(q)

    def test_timing_is_the_only_ignored_difference(self):
        before = dict(ns=111, open_ns=222, prepare=dict(ns=333, retained=4),
                      search=dict(reuse=13), selection=dict(comparisons=3))
        after = dict(ns=222, open_ns=333, prepare=dict(ns=444, retained=4),
                     search=dict(reuse=12), selection=dict(comparisons=7))
        self.assertEqual(audit.differences(before, after),
                         {"search.reuse": [13, 12], "selection.comparisons": [3, 7]})
        del after["prepare"]["retained"]
        with self.assertRaises(ValueError):
            audit.differences(before, after)

    def test_first_release_is_not_the_correction(self):
        item = self.panels["selected/star/role-collision"]
        variants = item["prices"]["Marks", "Reverse", 1]
        request = dict(projection="Marks", policy="Reverse", guard="selected", records=1000)
        mass, search, tests = audit.expected("selected", variants)
        tests.update(occupied=304, capacity=448, extra_peak=512, cursor_extra=16, comparisons=3)
        row = dict(schema="fiber-reach-v2", arm="role-fibers", defer=False, positions=True,
                   retire=True, guard="selected", projection="Marks", policy="Reverse",
                   selection=tests, mass=mass, size=dict(total=480),
                   search=dict(search, peak_records=22),
                   tables=dict(peak_bytes=40, peak_capacity_bytes=136))

        def verify(sample, release):
            return audit.verify_row(sample, request, "role", variants, "ok", 480, release)

        self.assertEqual(verify(row, audit.ORDERED)["full_matches"], 1)
        with self.assertRaises(ValueError):
            verify(row, audit.FIRST)
        row["search"]["reuse"] += 1
        self.assertEqual(verify(row, audit.FIRST)["reuse_disagreements"], 1)
        with self.assertRaises(ValueError):
            verify(row, audit.ORDERED)
        for field, key, bad in (("search", "events", [0, 13]), ("search", "starts", [0, 4]),
                                ("search", "reuse", 14), ("search", "peak_records", 1001),
                                ("search", "diagonal", "391"), ("selection", "left", 5),
                                ("selection", "fallback", 0), ("selection", "collisions", 2),
                                ("selection", "extra_peak", 447)):
            changed = deepcopy(row)
            changed[field][key] = bad
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                verify(changed, audit.FIRST)


if __name__ == "__main__":
    unittest.main()
