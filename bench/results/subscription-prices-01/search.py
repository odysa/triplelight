"""Deterministic retrospective search. No input optimum values or stop targets."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from columns import profiles
from direct import project, excludes
from envelope import scan, fresh
from finder import search
from hull import improve
from study import before, after, cuts, emit


def compact(steps):
    return {name: [fee, cuts(z)] for name, (fee, z) in steps.items()}


def correction(p, z, cost):
    # At a noninteger value, plain rounding suffices for this data.
    # An exact-capacity solution at an integer dual bound must be a
    # priced minimizer and must meet all charged capacity cuts exactly.
    if cost % 8 or p.rows or not any(z):
        return None
    profile = min(profiles(p, z), key=lambda g: g[0])
    assert profile[0] == cost
    for weights, parity in search(p, z, profile):
        base, need, best = project(p, z, weights, parity)
        assert base == cost
        if excludes(need, best):
            return [sorted(weights.items()), parity]
    return None


def fit():
    # Hold the no-change vectors unchanged for a separate evaluation.
    planned = [scan(p, z) for _, p, z in before()]
    for (i, p), seed in zip(after(), planned, strict=True):
        fixed = {k: fresh(p, vec) for k, (_, vec) in seed.items()}
        rounds = scan(p, seed["start"][1])
        assert rounds["start"][0] == fixed["start"]
        score, old = rounds["shift"]
        z, directions, mixture = improve(p, old)
        top = fresh(p, z)
        assert top >= score
        obs = correction(p, z, top)
        yield (
            dict(
                index=i,
                clean=compact(seed),
                frozen=fixed,
                refit=compact(rounds),
                moves=directions,
                supremum=top,
            ),
            cuts(z),
            obs,
            mixture,
        )


def pack():
    detail, prices, exclusions, mixtures = [], [], [], []
    for row, z, obs, paths in fit():
        detail.append(row)
        prices.append(z)
        if obs is not None:
            exclusions.append([row["index"], *obs])
        if len(paths) > 1:
            mixtures.append([row["index"], paths])
    return {"search": detail, "prices": prices, "exclude": exclusions, "mixtures": mixtures}


def main():
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    root = Path(sys.argv[1])
    root.mkdir()
    for k, rows in pack().items():
        wire = emit(rows)
        with (root / (k + ".jsonl")).open("xb") as f:
            f.write(wire)
        print(k, len(rows), len(wire))


if __name__ == "__main__":
    main()
