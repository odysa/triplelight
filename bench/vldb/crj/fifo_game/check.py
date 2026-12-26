"""Run isolated unit tests and print compact exact receipts. Standard library only."""

import argparse
from collections import Counter
from itertools import combinations, combinations_with_replacement, product
import json
from pathlib import Path
import sys
import unittest

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "fifo_game"

from . import test_game, test_terminal
from .game import Game, solve
from .obligations import check_terminal
from .graph import Family, require
from .verify import grid, posterior, verify_family, verify_value
from .witness import profile, tied_bill


def rank_games():
    for n in (1, 2, 3):
        for d in combinations(range(1, 5), n):
            for c in combinations_with_replacement(range(1, 6), n):
                if all(x <= y for x, y in zip(d, c)):
                    for bill in product(*(range(i, j + 1) for i, j in zip(d, c))):
                        yield Game(d, c), bill


def cycles(full):
    settings = [(0, 0), (1, 3), (2, 4), (3, 5), (5, 4), (8, 7)]
    for n in range(1, 9 if full else 5):
        for a, block in settings if full else settings[:2]:
            yield Family(tuple(range(1, n + 1)), a, block)
    if full:
        for n, a, block in [(16, 1, 3), (32, 1, 3), (64, 0, 0), (64, 1, 3), (64, 3, 8)]:
            yield Family(tuple(range(1, n + 1)), a, block)


def sample(family):
    game = profile(family)
    value = solve(game)
    inferred = solve(game, game.reveal)
    require(inferred.transfer == value.transfer, "sample needs explicit shifted prior")
    return dict(n=len(game.reveal), guards=family.a, T=game.reveal[-1],
                deterministic=str(value.deterministic), mixed=str(value.randomized),
                infer_vs_FIFO_negative=str(inferred.randomized))


def run(full):
    results, count = {}, Counter()
    samples = []
    for family in cycles(full):
        count["dense_families"] += 1
        count["dense_graphs_including_reference"] += 2 * len(family.levels) + 2
        count["dense_grid_states"] += verify_family(family)
        n = len(family.levels)
        if (n == 4 and family.a <= 1) or n >= 32:
            samples.append(sample(family))
    for levels in [(1, 2, 4), (2, 3, 5), (1, 2, 3, 4, 50)]:
        count["fence256_grid_states"] += verify_family(Family(levels, 1, 256))
    for n in range(1, 4 if full else 3):
        for a, block in [(0, 0), (1, 256)]:
            family = Family(tuple(range(1, n + 1)), a, block)
            for meet in (False, True):
                for infer, benchmark in ((False, False), (True, False), (True, True)):
                    count["posterior_states"] += posterior(family, meet, infer, benchmark)[0]
                    count["posterior_trees"] += 1
    for game, bill in rank_games():
        value = verify_value(game, solve(game, bill), bill)
        count["rank_games"] += 1
        count["rank_grid_states"] += grid(game, value, bill)
        count["shifted_dual"] += int(value.transfer != tuple(range(len(value.transfer))))
    for p, q, h, m in product(range(1, 9), range(1, 9), (2, 3, 8, 16), (1, 2, 5)):
        for private in (False, True):
            got = tied_bill(p, q, h, m, private=private)
            require(got["cost"] == 2 * got["optimum"], "forced-pair violation")
            count["tied_private" if private else "tied_batches"] += 1
    results["terminal"] = check_terminal(full)
    results["scope"] = "full" if full else "quick"
    results["counts"] = dict(count)
    results["samples"] = samples
    return results


def _tests():
    tests = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m)
                               for m in (test_game, test_terminal))
    checked = unittest.TestResult()
    tests.run(checked)
    for test, problem in checked.failures + checked.errors:
        print(test, problem, file=sys.stderr)
    require(checked.wasSuccessful() and not checked.skipped and checked.testsRun == 19,
            "incomplete unit tests")
    return checked.testsRun


def _equal(actual, reference, label):
    require(json.dumps(actual, sort_keys=True) == json.dumps(reference, sort_keys=True),
            "receipt mismatch: " + label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="run both exhaustive label panels")
    parser.add_argument("--checkout", type=Path, help="trusted source-pinned checkout")
    args = parser.parse_args()
    expected = json.loads(Path(__file__).with_name("expected.json").read_bytes())
    require(set(expected) == {"quick", "full", "pinned"}, "missing receipt")
    if args.checkout:
        from .compare import compare
        pinned = compare(args.checkout.resolve())
        _equal(pinned, expected["pinned"], "pinned")
    count = _tests()
    report = run(args.full)
    report["counts"]["unit_tests"] = count
    scope = "full" if args.full else "quick"
    _equal(report, expected[scope], scope)
    if args.checkout:
        report["pinned"] = pinned
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
