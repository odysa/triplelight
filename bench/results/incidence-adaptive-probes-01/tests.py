"""Replay the singleton posting examples without a graph, engine or planner."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys


ROOT = Path(__file__).resolve().parent
ORACLE = ROOT / "oracle"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inventory(pin):
    listing = ROOT / "SHA256SUMS"
    require(listing.is_file() and not listing.is_symlink(), listing)
    lines = listing.read_bytes()
    digest = sha256(lines).hexdigest()
    require(pin is None or pin == digest, "unexpected inventory digest")
    actual = []
    for path in sorted(ROOT.rglob("*")):
        require(not path.is_symlink(), path)
        if path.is_dir() or path == listing:
            continue
        require(path.is_file(), path)
        name = path.relative_to(ROOT).as_posix()
        actual.append(f"{sha256(path.read_bytes()).hexdigest()}  {name}\n")
    require(actual and "".join(actual).encode("ascii") == lines, "source or receipt changed")
    return digest


def receipt(name):
    return (ORACLE / f"{name}.json").read_bytes()


def switches():
    """Independently score the t=3 subset and find each four-list ambiguity."""
    from witness import subset

    rows = (8, 8, 8, 7, 7, 7, 1)
    cols = (6, 6, 6, 4, 4, 4, 4, 4, 4, 4)
    base = 4 * sum(r * r for r in rows) + 6 * sum(rows[:-1])
    scores = {}
    for matrix in set(subset(3)):
        require(len(matrix) == len(rows), "height")
        neighbors = [set() for _ in cols]
        value = 0
        for i, (word, r) in enumerate(zip(matrix, rows, strict=True)):
            require(0 <= word < 1 << len(cols) and word.bit_count() == r, "row")
            for j, c in enumerate(cols):
                if word >> j & 1:
                    neighbors[j].add(i)
                    value += r * c
        require(tuple(map(len, neighbors)) == cols, "column")
        j = matrix[-1].bit_length() - 1
        expected = base
        if j < 3:
            hole, = set(range(6)) - neighbors[j]
            expected -= 2 * (rows[hole] - 1)
        require(value == expected, "two-probe answer")
        scores[matrix] = value

    frozen = json.loads(receipt("witness"))
    require(len(scores) == frozen["count"] == 333, "subset size")
    require(sorted(Counter(scores.values()).items()) ==
            list(map(tuple, frozen["answers"])), "answer histogram")

    # Replace only the two unequal row replies. Requiring both fillings to
    # exist with different scores tests the witness independently of the DP.
    missing = set(product(range(3), range(3, 6), range(3), range(3, 10)))
    for matrix, value in scores.items():
        j = matrix[-1].bit_length() - 1
        if j >= 3:
            continue
        for p, q in product(range(3), range(3, 6)):
            for low in range(3, 10):
                bits = (1 << j) | (1 << low)
                if (matrix[p] ^ matrix[q]) & bits != bits:
                    continue
                changed = list(matrix)
                changed[p] ^= bits
                changed[q] ^= bits
                if scores.get(tuple(changed), value) != value:
                    missing.discard((p, q, j, low))
    require(not missing, "unwitnessed choice of four lists")


def quick():
    from counts import census
    from exact import main, packed

    require(packed(main("tiny")) + b"\n" == receipt("tiny"), "tiny replay")
    result = main("seed")
    require(packed(result) + b"\n" == receipt("seed"), "seed replay")
    require(result["count"] == 108 and result["fixed"]["whole"]["both"][0] == 6,
            "seed fixed plan")
    require(result["adaptive"]["whole"]["both"]["worst"] == 4, "seed adaptive plan")
    schedule = result["prescribed"]["read"]
    require(schedule["whole"]["stop"][-1][0] == 7 and
            schedule["skip"]["complete"][-1][0] == 4, "stopping versus skipping")
    require([census(t) for t in (2, 3)] == json.loads(receipt("counts"))[:2], "census")
    switches()
    print("Passed tiny controls, all 108 seed fillings, t=2,3 census and 189 switch choices.")


def exhaustive():
    from exact import packed
    from verify import verify

    marks = verify()
    require(packed(marks) + b"\n" == receipt("replay"), "full replay")
    print("Regenerated", ", ".join(sorted(marks)))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("suite", nargs="?", choices=("tiny", "full"), default="tiny")
    parser.add_argument("--pin", help="trusted SHA-256 of SHA256SUMS")
    args = parser.parse_args()
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "use -IBS")
    print("inventory", inventory(args.pin))
    sys.path.insert(0, str(ORACLE))
    quick()
    if args.suite == "full":
        exhaustive()
