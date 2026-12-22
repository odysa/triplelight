"""Price both maps for a rank-only setup, independently of the guarded traversal."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard, role_threshold as threshold
from .role_costs import require
from .role_prices import digest


PACKET = threshold.PACKET.with_name("lineup.json")
SOURCE = Path(__file__).with_suffix(".rs")
BASE = "36f6b39ef5f4fd5e8b36bbccb9fb76508b53742d38de7deda82449bc13052f50"


def inputs():
    return {p.name: digest(p.read_bytes()) for p in (SOURCE, guard.SHARED)}


def generate(root):
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "lineup"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        "-o", binary, "-"], input=SOURCE.read_bytes()+graph.encode(), check=True)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(inputs=inputs(), threshold=BASE, panels=panels, extras=extras)


def decode(lines):
    result = {}
    for line in lines:
        mode, d, length, *order = line.split()
        key = mode, int(d)
        permutation = list(map(int, order))
        require(key not in result and int(length)-len(order) in (0, 1), "invalid factor width")
        require(sorted(permutation) == list(range(len(order))), "non-permutation")
        require(mode != "Raw" or int(length) == len(order), "empty raw class")
        result[key] = int(length), permutation
    require(result.keys() == {(m, d) for m in ("Raw", "Group") for d in (0, 1)}, "missing axis")
    return result


def prices(order):
    """Derive an insertion depth from the final slot. Count inversions via prefix popcount."""
    count = inversions = seen = 0
    for i, rank in enumerate(order):
        target = (seen & ((1 << rank)-1)).bit_count()
        seen |= 1 << rank
        inversions += i-target
        # There are i+1 possible slots in the previous i-key array.
        width = i+1
        while width > 1:
            count += 1
            left = (width+1)//2
            if target < left:
                width = left
            else:
                target -= left
                width -= left
    n = len(order)
    return Counter(entries=n, comparisons=count, inversions=inversions, moves=2*n+inversions)


def setup(axes, mode):
    kind = "Raw" if mode == "Raw" else "Group"
    (m, a), (n, b) = (axes[kind, d] for d in (0, 1))
    if max(m, n) > 128:
        return True, prices([])
    total = prices(a)
    total.update(prices(b))
    return False, total


def prediction(row, arm, costs):
    """Keep admission, per-minimum search and one-time setup in separate fields."""
    require(arm in ("dynamic", "finger"), "unpriced arm")
    return dict(threshold.traffic(row, arm), issued=row["issued"],
                setup_comparisons=costs["comparisons"], moves=costs["moves"])


def verify(receipt):
    require(receipt["inputs"] == inputs() and receipt["threshold"] == BASE
            == digest(threshold.PACKET.read_bytes()), "setup or threshold source")
    prior = json.loads(threshold.PACKET.read_bytes())
    result = {}
    for family in ("panels", "extras"):
        require(prior[family].keys() == receipt[family].keys(), "different panels")
        for label, lines in receipt[family].items():
            shapes = decode(lines)
            tape = threshold.decode(prior[family][label])
            for (mode, _, _), row in tape.items():
                kind = "Raw" if mode == "Raw" else "Group"
                wide, totals = setup(shapes, kind)
                require(row["wide"] == int(wide) and
                        row["source_limit"] == len(shapes[kind, 0][1]) and
                        row["target_limit"] == len(shapes[kind, 1][1]), "different factor")
                group = result.setdefault(family, Counter())
                group.update(n=1, wide=int(wide), reordered=int(totals["inversions"] > 0), **totals)
                group.update(rejected=row["leaders"]-row["issued"],
                             repeat=row["accepted"]-row["issued"])
                for arm in ("dynamic", "finger"):
                    work = prediction(row, arm, totals)
                    group[arm] += work["comparisons"] + work["probes"] + work["setup_comparisons"]
    return result


if __name__ == "__main__":
    if len(sys.argv) == 2:
        packet = generate(Path(sys.argv[1]))
        verify(packet)
        print(json.dumps(packet, sort_keys=True, indent=2))
    else:
        print(json.dumps(verify(json.loads(PACKET.read_bytes())), sort_keys=True, indent=2))
