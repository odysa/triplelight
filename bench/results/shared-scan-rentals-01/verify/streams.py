"""Independent phase-level and action-level checks of the examples in limits.py."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import covers, mask, offers, online, shortest
from limits import cyclic, deterministic_stream


def phase_check(k, b, phases):
    # Offline state DP on whole repeated phases. Starting residents answer
    # before eviction. If the key is absent at both ends, transient building
    # needs either one free slot or one extra restoration in a full fixed set.
    states = [a for a in range(1 << (k + 1)) if a.bit_count() <= k]
    values = {0: 0}
    requests = 0
    for j in range(phases):
        key = 1 << (j % (k + 1))
        length = b * (1 + int(j > 0 and j % k == 0))
        requests += length
        new = {}
        for src, prev in values.items():
            for dst in states:
                cost = prev + b * (dst & ~src).bit_count()
                if not (src | dst) & key:
                    restore = int((src & dst).bit_count() == k)
                    cost += min(length, b * (1 + restore))
                if dst not in new or cost < new[dst]:
                    new[dst] = cost
        values = new
    optimum = min(values.values())
    online_cost = requests + phases * (b - 1)
    if phases <= 12:
        report = cyclic(k, b, phases)
        assert (report["rounds"], report["online"], report["opt"]) == (
            requests,
            online_cost,
            optimum,
        )
    assert online_cost <= (2 * k + 1) * optimum
    print(k, b, phases, requests, online_cost, optimum, f"{online_cost / optimum:.6f}")


def check_stream(seed):
    # Replay only the workload generator. Compute all service costs by subset DP.
    def draw(n):
        nonlocal state
        state = state * 16807 % 2147483647
        return state % n

    state = seed
    builds = (7, 3, 7, 6, 2)
    edges = [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2)]
    valid = {a for a in range(32) if a.bit_count() + int(bool(a & 8)) <= 3}
    dp = {0: 0}
    fresh = separate = 0
    events = []
    for _ in range(64):
        fees = tuple(draw(4) for _ in builds)
        stale = frozenset(i for i in range(5) if draw(8) == 0)
        ids = frozenset(i for i in range(5) if draw(5) != 4)
        left = {u: 1 + draw(8) for u in range(2)}
        right = {v: 1 + draw(8) for v in range(3)}
        direct = tuple(1 + draw(b) for b in builds)
        acts = offers(edges, (left, right, direct))
        dp = shortest(dp, valid, builds, fees, mask(stale), mask(ids), acts)
        cost = covers(5, acts)
        fresh += cost[mask(ids)]
        separate += sum(cost[1 << i] for i in ids)
        events.append((fees, stale, ids, left, right, direct, cost))
    assert min(dp.values()) <= fresh <= separate
    for scale in (1, 2, 4, 8):
        p = online.Policy(edges, builds, lambda c: mask(c) in valid, scale)
        report = deterministic_stream(64, seed, scale)
        assert (report["offline"], report["recompute"], report["independent"]) == (
            min(dp.values()),
            fresh,
            separate,
        )
        retained = p.empty
        rent = admitted = write_cost = maintenance = hits = 0
        for fees, stale, ids, left, right, direct, cost in events:
            present = tuple(
                0 if i in stale else max(0, v - scale * fees[i]) if v > 0 else v
                for i, v in enumerate(retained)
            )
            maintenance += sum(fees[i] for i in range(5) if present[i] > 0)
            answered = {i for i in ids if present[i] > 0}
            v = p.serve(present, ids, left, right, direct)
            hits += len(answered)
            admitted += len(v.built)
            write_cost += sum(builds[i] for i in v.built)
            rent += cost[mask(ids - answered - v.built)]
            retained = v.state
        total = write_cost + maintenance + rent
        assert report["online"] == dict(
            total=total, maintain=maintenance, rent=rent, builds=admitted, hits=hits
        )
        assert scale * total <= (scale + 2) * fresh


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    print("slots build phases requests online optimum ratio")
    for k in (1, 2, 3):
        for b, n in ((4, 12), (32, 192)):
            phase_check(k, b, n)
    for seed in range(1, 9):
        check_stream(seed)
    print("Verified all 32 deterministic stream summaries.")
