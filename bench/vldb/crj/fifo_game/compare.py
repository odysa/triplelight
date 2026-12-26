"""Optional source-pinned cross-check. No engine process is started."""

from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

from .graph import Batch, Family, Observation, require
from .terminal import bill, compile_work
from .witness import hidden_end, retired, shared_positive, tied_bill, unstable


def batches(prices):
    p, q = prices
    for h, m in [(2, 1), (3, 2), (4, 1)]:
        yield shared_positive(p, q, h, m), tied_bill(p, q, h, m)
    for a, block in [(0, 0), (1, 256)]:
        family = Family((1, 2, 3), a, block)
        for s, length in product(range(2), family.levels):
            yield family.negative(s, length), None
        yield family.positive(), None


def verify_sources(checkout):
    pins = Path(__file__).with_name("sources.sha256").read_bytes()
    require(sha256(pins).hexdigest() == "ae476cb5b285259cfdae094c3cfa2eacef38009028112706b71f955db052560e",
            "source pin set changed")
    lines = pins.decode().splitlines()
    require(len(lines) == 18, "incomplete pin set")
    for line in lines:
        digest, name = line.split("  ")
        path = checkout / name
        require(path.is_file() and sha256(path.read_bytes()).hexdigest() == digest,
                "source snapshot mismatch: " + name)


def compare(checkout):
    verify_sources(checkout)
    sys.path.insert(0, str(checkout))
    from bench.vldb.crj.composite.workloads import Graph, Request, RATES
    from bench.vldb.crj.composite.projection import cuts, compile_plan
    from bench.vldb.crj.composite.independently import brute
    from bench.vldb.crj.composite.replay import expected

    for name in ("workloads", "projection", "independently", "replay"):
        origin = sys.modules["bench.vldb.crj.composite." + name].__file__
        require(Path(origin).resolve() == checkout / "bench/vldb/crj/composite" / (name + ".py"),
                "wrong import origin")
    counts = Counter()
    for rate, prices in RATES.items():
        for batch, shared in batches(prices):
            graph = Graph("synthetic", tuple(sorted(batch.arcs)), batch.roots, batch.goal)
            obs = None if shared else Observation(batch)
            for meeting, reverse, inverse in product([False, True], repeat=3):
                job = Request(graph, rate, meeting, reverse, inverse)
                plan = compile_plan(job)
                curve = list(cuts(plan))
                require(curve == list(brute(job)), "cut curve mismatch")
                optimum = min(v.weighted for v in curve)
                work = compile_work(batch, meeting)
                require(list(work.cuts(*prices)) == [c.weighted for c in curve],
                        "independent work curve mismatch")
                policy = bill(work, *prices)
                counts["cuts"] += len(curve)
                counts["requests"] += 1
                if not shared:
                    require(optimum == sum(prices) * obs.optimum(meeting), "one-demand mismatch")
                    for tape, word in zip((plan.left[batch.roots[0]], plan.right), obs.words):
                        cells = tuple((c.head, c.previous, c.child or 0) for c in tape)
                        require(cells == word[:len(cells)], "word mismatch")
                else:
                    require(optimum == shared["optimum"], "repeated denominator mismatch")
                for arm in ("composite", "rebate", "opposite"):
                    got = expected(job, arm)
                    require(got.optima.weighted == optimum, "replay denominator")
                    require(got.cost.weighted <= 2 * optimum, "factor")
                    if arm == "composite":
                        require(got.cost.weighted == policy.strict, "strict baseline mismatch")
                    counts["policy replays"] += 1
                    if shared:
                        require(got.cost.weighted == shared["cost"], "repeated bill")
                        for key in "fur":
                            require(got.meter["composite_" + key] == shared[key.upper()],
                                    "physical mismatch")
                        for key in ["waived", "issued", "pending", "omitted"]:
                            require(not got.meter.get("composite_" + key), "unexpected cancellation")
                        counts["repeat exact ties"] += 1
    require(counts == {"cuts": 9984, "requests": 408, "policy replays": 1224,
                       "repeat exact ties": 216}, "incomplete matrix")
    challenges = (*hidden_end(), *retired(), *unstable(), Batch(((1, 2), (2, 3), (3, 4)), (1, 2), 4))
    for rate, prices in RATES.items():
        private = shared_positive(*prices, 3, private=True)
        for batch in (*challenges, private):
            graph = Graph("terminal", batch.arcs, batch.roots, batch.goal)
            for meet, reverse, inverse in product([False, True], repeat=3):
                job = Request(graph, rate, meet, reverse, inverse)
                work = compile_work(batch, meet)
                direct = list(brute(job))
                require(list(cuts(compile_plan(job))) == direct, "adversarial cut")
                require([v.weighted for v in direct] == list(work.cuts(*prices)), "work price")
                control = bill(work, *prices)
                require(expected(job).cost.weighted == control.strict, "strict tie mismatch")
                counts["challenge requests"] += 1
                counts["challenge cuts"] += len(direct)
    require(counts["challenge requests"] == 192 and counts["challenge cuts"] == 2760,
            "challenge omission")
    return dict(counts)
