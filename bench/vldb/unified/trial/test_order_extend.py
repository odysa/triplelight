"""Exhaustive regroup bills, physical corruption checks and cross-order binding."""

from itertools import combinations_with_replacement, product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from matrix import save
import order_extend as run
import order_policy as plan
from order_siblings import GROUP_GRANT, feed_digest, producer, regroup
from test_order_run import fake_cache


def allocation(groups, peak, sorts, moved, n):
    return {
        "grant_bytes": GROUP_GRANT,
        "pair_bytes": 16,
        "reserved_bytes": min(16 * n, GROUP_GRANT),
        "peak_pairs": peak,
        "groups": groups,
        "sorted_groups": sorts,
        "sorted_rows": moved,
        "scratch_file_bytes": 0,
    }


def stream(order, n=6):
    record = dict(
        schema="native-feed-v1",
        order=order,
        encoding="u64le[3]",
        rows=n,
        sha256=f"{plan.ORDERS.index(order):064x}",
    )
    if order not in run.SIBLINGS:
        return dict(record, sample=0, sample_sha256=None)
    sibling = run.SIBLINGS[order]
    return dict(
        record,
        schema="native-regroup-v1",
        source_order=sibling,
        source_sha256=stream(sibling)["sha256"],
        regroup=allocation(3, 3, 1, 2, n),
    )


class GroupBills(unittest.TestCase):
    def test_all_possible_group_totals(self):
        # Flag an arbitrary subset of nonsingleton groups as unordered.
        for n in range(1, 9):
            for groups in range(1, n + 1):
                feasible = set()
                for sizes in combinations_with_replacement(range(1, n + 1), groups):
                    if sum(sizes) != n:
                        continue
                    for flags in product(*(range(1 + int(k > 1)) for k in sizes)):
                        moved = sum(k * f for k, f in zip(sizes, flags))
                        feasible.add((max(sizes), sum(flags), moved))
                found = set()
                for peak, sorts, moved in product(
                    range(n + 2), range(groups + 2), range(n + 2)
                ):
                    try:
                        regroup(allocation(groups, peak, sorts, moved, n), n)
                    except ValueError:
                        continue
                    found.add((peak, sorts, moved))
                self.assertEqual(found, feasible)

    def test_exact_grant_and_identity(self):
        self.assertEqual(
            producer("f", "s", "ops"), ["f", "ops", "s", "--regroup", str(GROUP_GRANT)]
        )
        self.assertEqual(producer("f", "s", "osp"), ["f", "osp", "s"])
        maximum = GROUP_GRANT // 16
        regroup(allocation(1, maximum, 1, maximum, maximum), maximum)
        with self.assertRaises(ValueError):
            regroup(allocation(1, maximum + 1, 0, 0, maximum + 1), maximum + 1)
        for mode, source in run.SIBLINGS.items():
            data = stream(mode)
            pins = {source: stream(source)["sha256"]}
            self.assertEqual(feed_digest(data, mode, 6, pins), data["sha256"])
            for key in data:
                with self.assertRaises((TypeError, ValueError)):
                    feed_digest(dict(data, **{key: None}), mode, 6, pins)
            for key in data["regroup"]:
                with self.assertRaises(ValueError):
                    feed_digest(
                        dict(data, regroup=dict(data["regroup"], **{key: False})),
                        mode,
                        6,
                        pins,
                    )
            with self.assertRaises(ValueError):
                feed_digest(data, mode, 6, {})
            with self.assertRaises(ValueError):
                feed_digest(data, mode, 6, {source: "a" * 64})


def sample(order):
    process = dict(
        exit_code=0,
        max_rss_bytes=300,
        major_faults=0,
        minor_faults=1,
        user_s=0.1,
        system_s=0.02,
        in_blocks=1,
        out_blocks=0,
    )
    return dict(
        status="ok",
        wall_ns=123456789,
        sample_interval_s=0.02,
        samples=3,
        rss_sampled_bytes=590,
        rss_largest_process=300,
        rss_sum_of_maxima=600,
        free_low_bytes=plan.RESERVE,
        temporary_peak_sampled_bytes=0,
        temporary_end_bytes=0,
        processes={"worker": process, order: dict(process)},
    )


class Replay(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.proto = dict(orders=dict(boot="host"), design=run.design())
        self.parent = dict(
            files={key: dict(bytes=8192) for key in ("spo", "osp", "pos", "pso")},
            complete=True,
            image=dict(bytes=80),
            feeds={key: stream(key)["sha256"] for key in ("spo", "pos")},
        )
        for name in (*self.parent["files"], "image"):
            size = 80 if name == "image" else 8192
            (self.root / name).write_bytes(bytes(size))
        scale = patch.object(plan, "SOURCE_ROWS", 6)
        scale.start()
        self.addCleanup(scale.stop)

    def author(self, state, missing=None):
        loc = self.root / state
        loc.mkdir()
        save(
            loc / "source.json",
            dict(protocol=self.proto, source=self.parent, state=state, boot="host"),
        )
        for order in run.PASSES[state]:
            folder = loc / order
            folder.mkdir()
            save(
                folder / "verdict.json",
                dict(
                    boot="host",
                    order=order,
                    status="timeout" if order == missing else "ok",
                ),
            )
            if order == missing:
                continue
            paths = [self.root / run.SIBLINGS.get(order, order), self.root / "image"]
            save(folder / "cache.json", fake_cache(paths, state))
            save(folder / "resources.json", sample(order))
            save(folder / (order + ".log"), stream(order))
            work = " ".join(key + "=1" for key in run.audit.WORK)
            (folder / "stdout").write_text(
                f"verified=1 order={plan.ORDERS.index(order)} rows=6 bytes=80 grant={plan.GRANT} {work}\n"
            )
            (folder / "stderr").touch()
        return lambda: run.replay(loc, self.proto, state, self.parent)

    def test_full_denominator(self):
        self.assertEqual(set(run.PASSES["warm"]), set(plan.ORDERS))
        self.assertEqual(set(run.PASSES["cold"]), set(plan.ORDERS) - {"spo", "pos"})
        for state in run.PASSES:
            self.assertTrue(self.author(state)()["six"])

    def test_partial_parent_and_failure(self):
        self.parent["complete"] = False
        cold = self.author("cold")()
        self.assertTrue(cold["complete"])
        self.assertFalse(cold["six"])
        warm = self.author("warm", "ops")()
        self.assertEqual(warm["failures"], {"ops": "timeout"})
        self.assertFalse(warm["six"])

    def test_false_success(self):
        replay = self.author("warm")
        folder = self.root / "warm/ops"
        for file, key, bad in [
            ("cache.json", "pages", []),
            ("ops.log", "source_sha256", "0" * 64),
            ("resources.json", "temporary_peak_sampled_bytes", 10),
            ("resources.json", "wall_ns", (plan.DEADLINE + 1) * 10**9),
            ("resources.json", "free_low_bytes", plan.RESERVE - 1),
            ("resources.json", "rss_sampled_bytes", plan.ADDRESS_BYTES + 1),
            ("resources.json", "rss_sum_of_maxima", 150),
            ("resources.json", "processes", {}),
            ("verdict.json", "boot", "different"),
        ]:
            target = folder / file
            before = target.read_bytes()
            row = run.audit.strict(target)
            target.unlink()
            save(target, dict(row, **{key: bad}))
            with self.assertRaises(ValueError):
                replay()
            target.write_bytes(before)
        (folder / "stderr").write_text("reader incomplete")
        with self.assertRaises(ValueError):
            replay()


if __name__ == "__main__":
    unittest.main()
