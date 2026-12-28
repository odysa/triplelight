"""Recompute every reported ablation without trusting the proposal generator."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from direct import project
from study import after, before, read


def compare(root, summary):
    trials = read(root / "search.jsonl")
    vectors = read(root / "prices.jsonl")
    rows = summary["rows"]
    names = ("start", "boundary", "one", "eight", "shift")
    modes = ("clean", "frozen", "refit")
    totals = {k: {n: 0 for n in names} for k in modes}
    values = {}
    moves = []
    cell_count = 0

    def check(i, p, bill, z):
        nonlocal cell_count
        cell_count += 1
        key = (i, p.dirty, tuple(z))
        if key not in values:
            values[key] = project(p, z, {}, [])[0]
        assert bill == values[key]

    for (i, base, z0), (j, p), log, prices, row in zip(
        before(), after(), trials, vectors, rows, strict=True
    ):
        assert i == j == log["index"] == row["index"]
        assert base.items == p.items and p.slots == base.slots == 64
        verified = row["certified"]
        for mode in modes:
            assert set(log[mode]) == set(names)
            for name in names:
                if mode == "frozen":
                    v = log[mode][name]
                    vec = log["clean"][name][1]
                else:
                    v, vec = log[mode][name]
                rates = p.prices(vec)
                assert max(rates) <= 24
                if name == "start":
                    assert rates == z0
                check(i, base if mode == "clean" else p, v, rates)
                assert v <= 8 * verified
                totals[mode][name] += row["reset"] - (v + 7) // 8
        score, last = log["refit"]["shift"]
        z = p.prices(last)
        for move in log["moves"]:
            assert score == move["before"]
            seen = set()
            for pos, step in move["direction"]:
                assert 0 <= pos < len(z) and pos not in seen and step
                seen.add(pos)
                z[pos] += step * move["step"]
            assert min(z) >= 0 and max(z) <= 24
            assert move["after"] > score
            score = move["after"]
            check(i, p, score, z)
            moves.append([i, move])
        assert score == log["supremum"] == row["priced"]
        assert z == p.prices(prices)
    return dict(cells=cell_count, distinct=len(values), moves=moves, upper_on_savings=totals)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    result = compare(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_bytes()))
    print(json.dumps(result, indent=2, sort_keys=True))
