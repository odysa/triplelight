"""Fast arithmetic checks independent of both finite-table optimizers."""

import argparse
import json
import sys
from collections import Counter
from fractions import Fraction as F
from itertools import combinations
from math import gcd
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificates import GAME, HERE, games, require, rows, tickets
from exclusion import exclude, slack


def vertices(game, columns):
    """With h positive probabilities a vertex needs at least h-1 active ties."""
    points = set()

    def add(xs):
        d = gcd(*xs)
        points.add(tuple(x // d for x in xs))

    for i in columns:
        add([int(j == i) for j in columns])
    for lo, hi in combinations(game.axes, 2):
        diff = {
            i: game.costs[lo][i] * game.known[hi] - game.costs[hi][i] * game.known[lo]
            for i in columns
        }
        for i, j in combinations(columns, 2):
            if diff[i] * diff[j] < 0:
                add([abs(diff[j]) if t == i else abs(diff[i]) if t == j else 0 for t in columns])
    if len(game.axes) == 3:
        require(columns == game.support, "only the nonsingular triple is certified")
        add(game.masses)
    for point in sorted(points):
        counts = {j: n for j, n in zip(columns, point, strict=True) if n}
        peak = max(
            F(sum(n * game.costs[k][j] for j, n in counts.items()), game.known[k] * sum(point))
            for k in game.axes
        )
        game.upper(counts, peak)
    return len(points)


def geometry(game):
    support = vertices(game, game.support)
    if len(game.axes) < 3:
        visible = vertices(game, game.visible)
        axis = cap3 = "-"
    else:
        visible = "fails"
        axis = max(F(game.costs[k][0], game.known[k]) for k in game.axes)
        cap3 = F(game.costs[3][0], game.known[3])
        require(cap3 > axis, "missing higher-width counterexample")
    return "\t".join(map(str, (*game.key, support, len(game.visible), visible, axis, cap3)))


def compare_search(game, row, m, baseline, pair, visit_limit):
    bound = F(row["upper"])
    closed = bool(int(row["closed_visible"]))
    require(
        row["closed_visible"] in ("0", "1") and 0 <= int(row["visits"]) <= visit_limit + 1,
        "visit count",
    )
    require(closed == (int(row["visits"]) <= visit_limit), "unexpected search status")
    require(bound <= min(baseline, pair), "worse than search start")
    require(
        int(row["beats_both"]) == int(bound < min(baseline, pair))
        and int(row["beats_restricted"]) == int(bound < baseline),
        "wrong search comparison",
    )
    allocation = tickets(row, m, len(game.hist))
    cap = int(row["cap"])
    require(cap in game.known, "no direct critical cap")
    game.upper(allocation, bound, cap)
    for key, price in (("initial_slack", min(baseline, pair)), ("final_slack", bound)):
        require(slack(game, m, price)[1] == int(row[key]), "reported slack")
    return closed, bound


def check(folder, dense):
    reports = [rows(f"{name}.tsv") for name in ("budget", "pairs", "initial", "visible")]
    notes = rows("uniform.tsv")
    require(len(notes) == 20 and all(len(r) == 180 for r in reports), "incomplete tables")
    counts = Counter()
    improved = set()
    max_excess = {}
    wins = Counter()
    matched = []
    incomplete = []
    seen = set()
    shape = [
        "batch\tmodel\tsupport_vertices\tvisible_histograms\tall_visible_vertices\tcut0_axis_max\tcut0_cap3"
    ]
    for i, (game, note) in enumerate(zip(games(folder, dense), notes, strict=True)):
        require(game.key not in seen, "duplicate game")
        seen.add(game.key)
        game.summary(note)
        shape.append(geometry(game))
        counts["visible_ticket_denominator_equals_necessary"] += game.q == game.N
        counts["bounded_fair_bits_impossible"] += bool(game.q & (game.q - 1))
        counts["primitive_directions_excluded"] += game.directions
        previous = None
        for j in range(9):
            m = 1 << j
            a, p, old, row = [table[9 * i + j] for table in reports]
            require(
                all(
                    (r["batch"], r["model"], int(r["M"])) == (*game.key, m) for r in (a, p, old, row)
                ),
                "budget key",
            )
            floor, restricted, rounded = game.budget(a, m)
            pair = game.pair(p, m, restricted)
            old_closed, old_value = compare_search(game, old, m, restricted, pair, 12000)
            closed, bound = compare_search(game, row, m, restricted, pair, 85000)
            require(closed and floor <= bound <= old_value, "invalid final bound")
            if old_closed:
                require(old_value == bound, "different closed values")
            else:
                incomplete.append([*game.key, m])
            leaves, possible = exclude(game, m, bound, dense=dense)
            if previous is not None:
                # Duplicating every ticket preserves the previous table distribution.
                require(
                    all(x <= y for x, y in zip((restricted, pair, bound), previous, strict=True)),
                    "worse after doubling",
                )
            previous = restricted, pair, bound
            counts["positive_premium_count_vectors"] += leaves
            counts["vectors_after_projection"] += possible
            counts["budgets_checked"] += 1
            counts["indirect_plateau_caps"] += int(a["known"] == "0")
            counts["nearest_optimal_on_support"] += rounded == restricted
            counts["pairs_beat_support"] += pair < restricted
            counts["visible_beats_support"] += bound < restricted
            counts["visible_beats_both"] += bound < min(restricted, pair)
            counts["global_lower_attained"] += floor == bound
            max_excess[m] = max(max_excess.get(m, F(0)), bound - game.v)
            wins[m] += bound < restricted
            if bound < restricted:
                improved.add(game.key)
            if floor == bound and game.v != 1:
                matched.append([*game.key, m])
    counts["games_improved"] = len(improved)
    counts["games"] = len(seen)
    require(
        (HERE / "geometry.tsv").read_bytes() == ("\n".join(shape) + "\n").encode("ascii"),
        "geometry evidence",
    )
    return {
        "counts": counts,
        "by_budget": [
            {"M": m, "visible_beats_support": wins[m], "max_visible_excess": str(value)}
            for m, value in sorted(max_excess.items())
        ],
        "initial_budget_exhaustions": incomplete,
        "nonunit_global_matches": matched,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--game", type=Path, default=GAME, help="directory containing the pinned evidence.jsonl"
    )
    parser.add_argument(
        "--dense",
        action="store_true",
        help="check every integer cap and enumerate all congruent splits",
    )
    args = parser.parse_args()
    print(json.dumps(check(args.game, args.dense), indent=2, sort_keys=True))
