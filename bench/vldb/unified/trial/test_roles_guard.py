"""Exercise role-trial validation without any measured worker or graph."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import roles
else:
    import roles


def weighted():
    # ID 2 returns on a positive cycle. ID 1 has no positive return.
    return dict(
        schema="ordered-positive-product-v1",
        outer="left",
        predicate=0,
        left=[[3, 0], [2, 2], [1, 3], [2, 5]],
        right=[[2, 7], [1, 11], [2, 13], [8, 17]],
        distance=[[0, 0, 0, 0], [1, 0, 1, 1], [2, 0, 2, 0], [1, 0, 1, 1]],
        positive=319,
        pairs=8,
    )


def sample():
    return dict(
        schema="ordered-positive-17-v1",
        outer="left",
        predicate=0,
        left=[[1, 1]] * 17,
        right=[[2, 1]] * 17,
        distance=[[1] * 17 for _ in range(17)],
        positive=289,
        pairs=289,
    )


def selection(fallback):
    return dict(
        cells=2,
        collisions=1,
        left=2,
        right=2,
        fallback=fallback,
        occupied=32,
        capacity=64,
        cursor_extra=8,
        extra_peak=96,
        comparisons=4,
    )


class GuardTrials(unittest.TestCase):
    def test_legacy(self):
        packet = sample()
        self.assertEqual(roles.validate(packet)["left"], packet["left"])
        with self.assertRaises(ValueError):
            roles.validate(weighted())
        packet["left"][0] = [9, 1]
        for guard in (None, "selected", "fallback"):
            with self.assertRaises(ValueError):
                roles.validate(packet, guard=guard)

    def test_occurrences(self):
        q = weighted()
        bags = roles.validate(q, guard="selected")
        self.assertEqual(bags["left"], [[3, 0], [2, 2], [1, 3], [2, 5]])
        self.assertEqual(
            roles.expected_mass(q, star=False, active_identities=False), (319, 0)
        )
        self.assertEqual(
            roles.expected_mass(q, star=True, active_identities=True), (352, 173)
        )
        for star in (True, False):
            with self.assertRaises(ValueError):
                roles.expected_mass(q, star=star, active_identities=not star)
        for invalid in (-1, True, 2**64):
            q["left"][0][1] = invalid
            with self.subTest(weight=invalid), self.assertRaises(ValueError):
                roles.validate(q, guard="fallback")

    def test_suffix_charges(self):
        fold = dict(
            rows=1,
            slots=5,
            hits=2,
            capacity=3,
            checks=1,
            credited=1,
            tested=3,
            rejected=1,
            overflow_fallback=False,
        )
        search = dict(events=[3, 3], ends=3)

        def check(entry, mode="combined", policy="Meeting"):
            return roles.check_fold(entry, mode, policy, search)

        self.assertEqual(check(fold), 5)
        for change in (
            dict(tested=2),
            dict(rows=2),
            dict(credited=3),
            dict(checks=0),
            dict(overflow_fallback=True),
            dict(rejected=True),
            dict(extra=1),
            dict(hits=4),
            dict(capacity=4),
            dict(slots=4),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(dict(fold, **change))
        for mode in ("fold", "narrow"):
            with self.assertRaises(ValueError):
                check(fold, mode)
        with self.assertRaises(ValueError):
            check(fold, policy="Reverse")
        with self.assertRaises(ValueError):
            check(None)

    def test_eligible_and_fallback_masks(self):
        disclosure = dict(aliases=2, wide=False)
        fold = dict(tested=7, rejected=4, hits=2, capacity=2)
        row = dict(rank_mask=disclosure, fold=fold, selection=dict(left=2, right=129))
        roles.check_mask(row, "leaders")
        for key in ("combined", "mask"):
            with self.assertRaises(ValueError):
                roles.check_mask(row, key)
        for change in (
            dict(aliases=4),
            dict(aliases=False),
            dict(wide=True),
            dict(wide=0),
        ):
            with self.assertRaises(ValueError):
                roles.check_mask(
                    dict(row, rank_mask=dict(disclosure, **change)), "leaders"
                )
        fold["capacity"] = 3
        with self.assertRaises(ValueError):
            roles.check_mask(row, "leaders")
        row["rank_mask"] = dict(aliases=0, wide=True)
        roles.check_mask(row, "mask")
        row["selection"]["right"] = 128
        with self.assertRaises(ValueError):
            roles.check_mask(row, "mask")

    def test_dispatch_uses_the_larger_factor_before_promotion(self):
        expected = {
            "small": ((16, 16), (17, 48), (128, 48), (129, 16)),
            "borrowed": ((32, 8), (33, 16), (64, 16), (65, 32), (128, 32), (129, 16)),
            "implicit": ((32, 16), (33, 24), (64, 24), (65, 40), (128, 40), (129, 16)),
        }
        expected["sealed"] = expected["borrowed"]
        for mode, entries in expected.items():
            for n, cost in entries:
                self.assert_width(mode, n, cost)

    def assert_width(self, mode, n, cost):
        row = dict(
            rank_mask=dict(
                wide=n > 128,
                aliases=0,
                largest_axis=n,
                aligned=[cost + 88, cost + 136],
            ),
            fold=dict(tested=1, rejected=0, hits=1, capacity=1),
            selection=dict(
                left=1,
                right=n + 1,
                collisions=1,
                cursor_extra=cost,
                occupied=80,
                capacity=120,
                extra_peak=120 + cost,
            ),
            lookup=dict(owner_slots=0 if n > 128 else n + 1),
            tables=dict(peak_bytes=8, peak_capacity_bytes=16),
            search=dict(starts=[1, 0]),
        )
        roles.check_mask(row, mode)
        for section, field, value in (
            ("selection", "cursor_extra", cost + 8),
            ("lookup", "owner_slots", n + 2),
            ("rank_mask", "largest_axis", n + 1),
            ("rank_mask", "largest_axis", True),
            ("rank_mask", "aligned", [0, 0]),
            ("rank_mask", "aligned", [cost + 88, cost + 137]),
            ("search", "starts", [0, 0]),
        ):
            broken = {**row, section: {**row[section], field: value}}
            with self.assertRaises(ValueError):
                roles.check_mask(broken, mode)
        row["search"]["starts"] = [0, 0]
        row["selection"].update(cursor_extra=0, extra_peak=120)
        row["tables"].update(peak_bytes=0, peak_capacity_bytes=0)
        row["rank_mask"]["aligned"] = [80, 120]
        row["fold"].update(tested=0, hits=0, capacity=0)
        roles.check_mask(row, mode)

    def test_sealed_cursor_budget_ledger(self):
        row = {
            "rank_mask": {"wide": False},
            "selection": dict(occupied=32, capacity=48, extra_peak=80, cursor_extra=8),
            "search": dict(starts=[1, 0], ends=2),
        }
        paid = dict(
            pair_bytes=32,
            body_bytes=336,
            ends=1,
            records_returned=3,
            bytes_returned=40,
            capacity_returned=72,
            present=1,
            active=1,
            closed=1,
            boxed=368,
            boxed_slots=432,
            boxed_growth=432,
            with_tables=440,
            with_slots=552,
        )
        roles.check_terminal(dict(row, terminal=paid), "sealed")
        for key, wrong in (
            ("body_bytes", 344),
            ("pair_bytes", 24),
            ("ends", 2),
            ("present", 2),
            ("closed", 0),
            ("bytes_returned", 16),
            ("capacity_returned", 39),
            ("records_returned", 0),
            ("active", True),
            ("boxed", 366),
            ("boxed_slots", 340),
            ("boxed_growth", 400),
            ("with_slots", 479),
            ("with_tables", 399),
        ):
            with self.subTest(field=key), self.assertRaises(ValueError):
                roles.check_terminal(dict(row, terminal={**paid, key: wrong}), "sealed")
        with self.assertRaises(ValueError):
            roles.check_terminal(dict(row, terminal=paid), "borrowed")
        with self.assertRaises(ValueError):
            roles.check_terminal(row, "sealed")

    def test_ranked_charge_partition(self):
        lookup = dict(
            setup_comparisons=6,
            setup_moves=15,
            slot_bytes=16,
            owner_slots=6,
            empty=1,
            exterior=1,
            boundary=1,
            gap=2,
            interior=2,
            comparisons=11,
            probes=4,
            exact=2,
            issued=2,
        )
        row = dict(
            rank_mask=dict(wide=False, aliases=2),
            fold=dict(tested=9, rejected=5),
            lookup=lookup,
        )
        visits = dict(bytes=88_977, roots=2, nodes=7, logical_bytes=39)
        roles.check_lookup(dict(row, decision_table=visits), "safe")
        chart = dict(
            skipped=1, legacy=1, clamped=1, scheduled_skipped=0, scheduled_clamped=0
        )
        roles.check_lookup(dict(row, hull=chart), "hull")
        tree = dict(
            row,
            decision_table=dict(
                visits, bytes=49_751, codes=3, directories=7, logical_bytes=45
            ),
        )
        activity = dict(chart, skipped=2, scheduled_skipped=1, scheduled_clamped=1)
        roles.check_lookup(dict(tree, hull=activity), "dense-hull")
        for mutation in (
            dict(skipped=1),
            dict(legacy=2),
            dict(clamped=0),
            dict(scheduled_skipped=7, skipped=8),
            dict(legacy=True),
            dict(extra=1),
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                roles.check_lookup(dict(tree, hull=activity | mutation), "dense-hull")
        with self.assertRaises(ValueError):
            roles.check_lookup(dict(row, hull=activity), "hull")
        with self.assertRaises(ValueError):
            roles.check_lookup(dict(row, hull=chart), "clipped")
        with self.assertRaises(ValueError):
            roles.check_lookup(row, "hull")
        for mode, table in [
            ("aligned", dict(bytes=63_700, directories=4, logical_bytes=39)),
            ("dense", dict(bytes=49_751, directories=7, logical_bytes=45)),
        ]:
            traffic = dict(visits | table, codes=3)
            roles.check_lookup(dict(row, decision_table=traffic), mode)
            for change in (dict(codes=1), dict(directories=8), dict(logical_bytes=38)):
                with (
                    self.subTest(mode=mode, change=change),
                    self.assertRaises(ValueError),
                ):
                    roles.check_lookup(dict(row, decision_table=traffic | change), mode)
        for change in (
            dict(bytes=0),
            dict(roots=True),
            dict(nodes=8),
            dict(roots=1, logical_bytes=37),
            dict(nodes=6, logical_bytes=34),
            dict(nodes=12, logical_bytes=64),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                roles.check_lookup(dict(row, decision_table=visits | change), "safe")
        with self.assertRaises(ValueError):
            roles.check_lookup(row, "safe")
        with self.assertRaises(ValueError):
            roles.check_lookup(dict(row, decision_table=visits), "clipped")
        for mode in (
            "dynamic",
            "finger",
            "clipped",
            "small",
            "implicit",
            "borrowed",
            "sealed",
        ):
            roles.check_lookup(row, mode)
            for change in (
                dict(issued=3),
                dict(probes=1),
                dict(empty=True),
                dict(empty=0),
                dict(exact=3),
                dict(exact=0),
                dict(slot_bytes=32),
                dict(comparisons=9),
                dict(owner_slots=0),
                dict(setup_moves=-1),
                dict(setup_comparisons=99),
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    roles.check_lookup(dict(row, lookup=lookup | change), mode)
        with self.assertRaises(ValueError):
            roles.check_lookup(row, "leaders")
        row["rank_mask"]["wide"] = True
        with self.assertRaises(ValueError):
            roles.check_lookup(row, "finger")
        roles.check_lookup(dict(row, lookup=dict.fromkeys(lookup, 0)), "finger")

    def test_byte_filter_partition_and_fallback(self):
        lookup = dict(
            setup_comparisons=6,
            setup_moves=15,
            slot_bytes=16,
            owner_slots=6,
            empty=1,
            filtered_miss=4,
            exterior=1,
            boundary=1,
            gap=0,
            interior=2,
            comparisons=3,
            probes=2,
            exact=1,
            issued=2,
        )
        charges = dict(
            axes=2,
            setup_id_reads=10,
            descriptor_bytes=64,
            filtered=8,
            zones=[0, 1, 5, 1, 1],
            clear=3,
            multiple=1,
            edge_hit=1,
            edge_miss=1,
            middle_hit=1,
            middle_miss=1,
            long_axis=0,
        )
        projection = dict(
            skipped=0,
            legacy=0,
            clamped=0,
            scheduled_skipped=0,
            scheduled_clamped=0,
        )
        row = dict(
            rank_mask=dict(wide=False, aliases=2),
            selection=dict(left=3, right=3),
            fold=dict(tested=11, rejected=7),
            lookup=lookup,
            hull=projection,
            bytes_filter=charges,
        )
        roles.check_lookup(row, "byte-hull")
        for field, variants in (
            (
                "lookup",
                [
                    dict(filtered_miss=3),
                    dict(comparisons=2),
                    dict(probes=3),
                    dict(exact=0),
                    dict(issued=1),
                ],
            ),
            ("hull", [dict(skipped=9), dict(scheduled_skipped=1), dict(clamped=2)]),
            (
                "bytes_filter",
                [
                    dict(filtered=7),
                    dict(setup_id_reads=7),
                    dict(descriptor_bytes=32),
                    dict(axes=1),
                    dict(multiple=0),
                    dict(long_axis=1),
                    dict(clear=4),
                    dict(edge_hit=True),
                    dict(edge_hit=2, middle_hit=0),
                    dict(zones=[1, 1, 2, 2, 2]),
                    dict(zones=[1, 1, 5, 1]),
                    dict(zones=[1, 0, 5, 1, True]),
                    dict(zones=[1, 1, 5, 1, 1]),
                ],
            ),
        ):
            for change in variants:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    roles.check_lookup(row | {field: row[field] | change}, "byte-hull")
        with self.assertRaises(ValueError):
            roles.check_lookup(row, "hull")
        wide = row | dict(
            rank_mask=dict(wide=True, aliases=0),
            lookup=dict.fromkeys(lookup, 0),
            bytes_filter=dict.fromkeys(charges, 0)
            | dict(zones=[0] * 5, descriptor_bytes=64),
        )
        roles.check_lookup(wide, "byte-hull")
        with self.assertRaises(ValueError):
            roles.check_lookup(wide | dict(bytes_filter=charges), "byte-hull")
        mixed = row | dict(
            selection=dict(left=17, right=3),
            lookup=lookup | dict(owner_slots=20),
            bytes_filter=charges
            | dict(
                axes=1,
                setup_id_reads=5,
                multiple=0,
                long_axis=1,
                filtered=7,
                zones=[0, 1, 4, 1, 1],
            ),
        )
        roles.check_lookup(mixed, "byte-hull")

    def test_history_prices(self):
        h = dict(
            pushes=10,
            grows=4,
            copy_bound_words=8,
            peak_bytes=80,
            peak_capacity_bytes=128,
            transient_bytes=160,
            peak_header_bytes=48,
            restarts=2,
            probes=4,
            hits=1,
            table_transient_bytes=512,
        )
        row = dict(
            history=h,
            search=dict(events=[6, 6], ends=2, starts=[1, 1], meetings=1, pairs=3),
            tables=dict(meeting_probes=8, peak_bytes=160, peak_capacity_bytes=272),
        )
        for direction in ("oldest", "newest"):
            roles.check_history(row, direction)
            for bad in (
                dict(pushes=11),
                dict(hits=2),
                dict(grows=-1),
                dict(peak_header_bytes=0),
                dict(probes=9),
                dict(transient_bytes=127),
                dict(table_transient_bytes=271),
                dict(restarts=4),
                dict(copy_bound_words=True),
            ):
                with self.assertRaises(ValueError):
                    roles.check_history(dict(row, history=dict(h, **bad)), direction)
        with self.assertRaises(ValueError):
            roles.check_history(row, None)

    def test_selection(self):
        request = dict(star=True, guard="fallback")
        roles.check_selection(selection(True), request, 2)
        roles.check_selection(selection(False), dict(request, guard="selected"), 3)
        for changes in (
            dict(cells=0),
            dict(cells=3),
            dict(fallback=False),
            dict(fallback=1),
            dict(left=0),
            dict(occupied=-1),
            dict(collisions=0),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                roles.check_selection(dict(selection(True), **changes), request, 2)

    def test_success_and_refusal(self):
        request = dict(
            guard="selected",
            policy="Meeting",
            projection="Cells",
            positions=True,
            retire=True,
            star=True,
            records=17,
        )
        row = dict(
            schema="fiber-reach-v2",
            arm="role-fibers",
            **{
                k: request[k]
                for k in ("guard", "positions", "retire", "policy", "projection")
            },
        )
        failure = dict(row, failure="query-Budget")
        self.assertEqual(roles.check(failure, request, 352, False), "query-Budget")
        with self.assertRaises(ValueError):
            roles.check(dict(failure, mass="352"), request, 352, False)
        counters = dict(
            diagonal="173",
            events=[2, 2],
            rounds=2,
            pairs=3,
            ends=1,
            reuse=1,
            peak_records=17,
        )
        complete = dict(row, mass="352", search=counters, selection=selection(False))
        self.assertEqual(roles.check(complete, request, 352, False, diagonal=173), "ok")
        with self.assertRaises(ValueError):
            roles.check(complete, request, 352, False, diagonal=140)
        with self.assertRaises(ValueError):
            roles.check(dict(complete, guard="fallback"), request, 352, False)

    def test_campaign_contract(self):
        def run(folder, command, settings, timeout):
            request = json.loads(command[-1].read_bytes())
            if request.get("guard"):
                self.assertTrue(request["star"])
                self.assertNotIn("active_identities", request)
                self.assertEqual(request["left"], weighted()["left"])
            status = dict(
                schema="fiber-reach-v2",
                arm="role-fibers",
                failure="query-Budget",
                **{
                    k: request[k]
                    for k in ("guard", "positions", "retire", "policy", "projection")
                    if k in request
                },
            )
            (folder / "stdout").write_text(json.dumps(status))
            return dict(status="ok")

        with TemporaryDirectory() as work, patch.object(roles, "run", run):
            root = Path(work)
            for flags, packet in (
                ([], sample()),
                (["--guard", "selected", "--star", "--active-identities"], weighted()),
            ):
                folder = root / ("guarded" if flags else "plain")
                path = root / "input"
                path.write_text(json.dumps(packet))
                argv = [str(path)] * 3 + [
                    str(folder),
                    "--policies",
                    "Meeting",
                    "--modes",
                    "Marks",
                    "--positions",
                    "--retire",
                    *flags,
                ]
                with redirect_stdout(StringIO()):
                    self.assertEqual(roles.launch(roles.parse_args(argv)), 1)
                plan = json.loads((folder / "plan.json").read_bytes())
                self.assertEqual(plan.get("active_identities"), True if flags else None)
                self.assertEqual(plan["flags"]["star"], bool(flags))
                self.assertEqual("guard" in plan["flags"], bool(flags))
                self.assertEqual(
                    json.loads((folder / "0/verdict.json").read_bytes()), "query-Budget"
                )


if __name__ == "__main__":
    unittest.main()
