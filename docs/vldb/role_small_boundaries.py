"""Exercise all four register widths outside the 46-image experiment."""

from pathlib import Path
from tempfile import TemporaryDirectory

from . import role_guard_cases as guard, role_small as small
from .role_costs import require
from .role_support_family import write


def fixture(width, hits):
    """One missing target forces exhaustion. The other predicate keeps dead terms distinct."""
    require(0 <= hits < width, "need at least one unreachable target")
    filler = 8 * width
    targets = list(range(filler+1, filler+1+width))
    edges = [(0, 0, x) for x in range(1, filler+1)]
    edges += [(0, 0, x) for x in targets[1:1+hits]]
    edges += [(x, 1, x) for x in range(filler+1+width)]
    return sorted(edges), [[0, 3]], [[x, 5] for x in targets]


def check(lines, width, hits):
    seeds = 1+8*width+hits
    tested = 0
    for line in lines:
        mode, policy, star, *rest = line.split()
        if policy != "Forward":
            continue
        values = list(map(int, rest))
        row = dict(zip(small.trail.FIELDS, values[-24:-4], strict=True))
        cuts = [tuple(8*x for x in values[-4:])]
        small.verify_cut(row, cuts)
        require(row["live"] == 1 and values[0] == 15*hits and values[4] == 2*seeds-1,
                (mode, star, "different complete tape"))
        require(small.threshold(row, cuts, 2) == 16*(1+hits), "occupied boundary")
        require(small.threshold(row, cuts, 3) == 16 + 48*int(hits > 0), "capacity boundary")
        tested += 1
    require(tested == 10, "different projection count")
    return tested


def boundary_checks():
    results = 0
    with TemporaryDirectory() as temporary:
        path = Path(temporary)
        binary = path / "observer"
        small.compile_profiler(binary)
        for cutoff in (16, 32, 64, 128):
            for width in (cutoff-1, cutoff, cutoff+1):
                for hits in (0, 1, 2):
                    rows, left, right = fixture(width, hits)
                    packet = guard.packet(rows, left, right)
                    require(packet["positive"] == 15*hits, "independent positive mass")
                    write(rows, path / "rows.bin")
                    for partition in ("role", "joint"):
                        lines = small.guard.execute(binary, path / "rows.bin", partition, packet)
                        results += check(lines, width, hits)
    return results


if __name__ == "__main__":
    print(boundary_checks())
