"""Cross-check capped price minimizers, their incremental costs and draw periods."""

import argparse
from collections import Counter
from functools import partial
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cuts import require, self_test

HERE = Path(__file__).resolve().parent


def check_sources(file, roots):
    seen = set()
    for line in (HERE / file).read_text("ascii").splitlines():
        digest, name = line.split("  ")
        require(name not in seen and ".." not in Path(name).parts, "duplicate or relative source")
        seen.add(name)
        scope, _, relative = name.partition("/")
        path = roots[scope] / relative if relative else HERE / name
        require(sha256(path.read_bytes()).hexdigest() == digest, "changed file " + name)


def load_checker(folder, name, game):
    """Both archived check.py programs accept the game path as argv[1]."""
    spec = importlib.util.spec_from_file_location(name, folder / "check.py")
    module = importlib.util.module_from_spec(spec)
    previous = sys.argv
    sys.argv = [str(folder / "check.py"), str(game)]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = previous
    return module


def run(args):
    os.environ.pop("TL_PRICE_PROPOSAL", None)
    dirs = {k: getattr(args, k).resolve(strict=True) for k in ("game", "raw", "proof")}
    game = dirs["game"]
    if args.pins:
        check_sources("SOURCES", dict(**dirs, repository=game.parents[2]))
    sys.path[:0] = [str(v) for v in (*dirs.values(), game.parents[2])]
    raw = load_checker(dirs["raw"], "projection_checks", game)
    proof = load_checker(dirs["proof"], "reference_checks", game)
    import coupled
    import families

    prior = raw.rooted()
    require(
        (prior["games"], prior["classes"], prior["effective"]) == (1728, 1432, 0),
        "earlier rooted experiment changed",
    )
    results = {"earlier_rooted": prior, "scalar_cut_crosscheck": self_test(Random(338))}
    totals = Counter()
    for name, suite in (
        ("complete_prefix_products", families.products),
        ("dependency_subsets", families.implications),
        ("weighted_pairs", families.weighted_pairs),
        ("uniform_graph_sample", families.random_graphs),
        ("boundary_cases", families.witnesses),
        ("quadratic", coupled.instances),
    ):
        counts = Counter()
        witness = suite(partial(families.exercise, raw, proof, counts))
        totals.update(counts)
        results[name] = {"counts": counts}
        if witness:
            results[name]["witnesses"] = witness
    require(totals["rank_3"] and totals["rank_2"] and totals["rank_1"], "missing affine dimensions")
    require(sum(totals["rank_" + str(i)] for i in range(4)) == totals["games"], "missing game")
    require(totals["effective"] > 300 and totals["different_solver_orders"] > 0, "degenerate sample")
    require(totals["canonical_already_finished"] and totals["auxiliary_ties"], "missing ties")
    require(
        totals["period_above_coordinate_denominator"] and totals["nonlinear_faces"], "missing limits"
    )
    results["totals"] = totals
    return results


def main():
    require(__debug__, "run with Python assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=HERE.parent / "raw")
    parser.add_argument("--proof", type=Path, default=HERE.parent / "proof")
    parser.add_argument("--game", type=Path, default=HERE.parents[1] / "crj-price-game-01")
    parser.add_argument(
        "--pins", action="store_true", help="check the exact original Python dependencies"
    )
    parser.add_argument(
        "--check", action="store_true", help="verify the source kit and compare the report"
    )
    args = parser.parse_args()
    if args.check:
        check_sources("SHA256SUMS", {})
    report = run(args)
    text = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.check:
        require(text.encode() == (HERE / "report.json").read_bytes(), "different report")
        stats = report["totals"]
        denominators = [
            case["minimum_draws"] for case in report["quadratic"]["witnesses"]["rooted"].values()
        ]
        print(
            f"Checked {stats['games']} new rooted games, {stats['effective']} nonzero increments and "
            f"{stats['rank_2']} rank-two faces. Exact draw minima {denominators}."
        )
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
