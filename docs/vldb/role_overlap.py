"""Price membership calls conditional on one fixed ordered Meeting traversal."""

from collections import Counter
from fractions import Fraction
from itertools import product
import json
from math import comb
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard
from .role_costs import require
from .role_prices import digest


PACKET = guard.PACKET.with_name("overlap.json")
GUARD = "77aec3c33a7c16a4355c7d058d3fec0a7c22f053b9d2aa0a0a2e8b42e7863c37"
SOURCE = Path(__file__).with_suffix(".rs")
ORDERS = ("low", "high", "insertion", "ascending", "descending", "newest")
BUFFERS = ("occupied", "steady", "transient", "grows", "copied", "headers")
CHARGES = ("fresh", "scans", "successful", "seen", "capacity", "common", *ORDERS, *BUFFERS)
FIELDS = (*guard.FIELDS, *CHARGES)


def compile_profiler(output):
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("impl Run<'_> {")]
    source = cursor + SOURCE.read_text() + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in (SOURCE, guard.SOURCE, guard.SHARED)}


def generate(root):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "overlap"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(inputs=inputs(), guard=GUARD, fields=FIELDS, panels=panels, extras=extras)


def probability(size, common, rank):
    """Uniform permutation, one-based first hit, or full cost on a miss."""
    require(0 <= common <= size, "impossible cardinality")
    if not common:
        return Fraction(rank == size)
    if 1 <= rank <= size-common+1:
        return Fraction(comb(size-rank, common-1), comb(size, common))
    return Fraction(0)


def audit(journals):
    total = Counter()
    sizes = {}
    for direction, root, n, other, cap, *ranks in journals:
        key = direction, root
        require(all(type(v) is int for v in (direction, root, n, other, cap, *ranks)) and
                direction in (0, 1) and root >= 0 and n + direction <= other and
                sizes.get(key, 0) <= n <= cap and sorted(set(ranks)) == ranks and
                all(1 <= r <= n for r in ranks), "invalid resumed scan")
        sizes[key] = n
        k = len(ranks)
        total.update(scans=1, seen=n, capacity=cap, common=k, successful=int(k > 0),
                     low=1 if k else n, high=n-k+1 if k else n,
                     insertion=ranks[0] if k else n, newest=n+1-ranks[-1] if k else n,
                     mean=Fraction(n+1, k+1) if k else n)
    return total


def decode(lines):
    out = {}
    for line in lines:
        line, raw = line.split("|")
        view, star, *values = line.split()
        fields = dict(zip(FIELDS, map(int, values), strict=True))
        summary = audit(json.loads(raw))
        require(all(summary[k] == fields[k] for k in
                    ("scans", "successful", "seen", "capacity", "common", "low",
                     "high", "insertion", "newest")), "inconsistent rank journal")
        fields["mean"] = summary["mean"]
        for mode in ("Marks", "Stream") if view == "Marks" else (view,):
            key = mode, int(star)
            require(key not in out and min(fields.values()) >= 0, "extra or negative price")
            out[key] = fields
    require(out.keys() == set(product(guard.ORDER, (0, 1))), "missing prices")
    return out


def verify(data):
    require(data["guard"] == GUARD == digest(guard.PACKET.read_bytes()) and
            data["inputs"] == inputs() and tuple(data["fields"]) == FIELDS,
            "different overlap input")
    control = json.loads(guard.PACKET.read_bytes())
    guard.verify(control)
    totals = {}
    for family in ("panels", "extras"):
        require(control[family].keys() == data[family].keys(), "different panel names")
        for name, lines in data[family].items():
            base = dict(guard.variants(control[family][name]))
            for (mode, star), p in decode(lines).items():
                expected = base[mode, "Meeting", star][2]
                require(all(expected[k] == p[k] for k in guard.FIELDS),
                        (name, mode, star, "different traversal"))
                require(p["common"] >= p["successful"] and
                        p["scans"] <= p["pairs"] and p["seen"] <= p["capacity"]
                        and p["successful"] <= min(p["meetings"], p["scans"], p["low"])
                        and p["high"] == p["seen"]-p["common"]+p["successful"]
                        and p["fresh"] <= guard.events(p)-p["ends"]
                        and p["occupied"] <= p["steady"] <= p["transient"]
                        and p["headers"] <= p["f_starts"]+p["r_starts"]
                        and all(p["low"] <= p[k] <= p["high"] for k in ORDERS),
                        "bad overlap ledger")
                cell = totals.setdefault(family, Counter())
                cell.update(n=1, exposed=int(p["low"] != p["high"]))
                cell.update({k: p[k] for k in CHARGES if k not in BUFFERS})
                cell.update(mean=p["mean"], grows=p["grows"], copied=p["copied"],
                            insertion_wins=int(p["insertion"] < p["newest"]),
                            newest_wins=int(p["insertion"] > p["newest"]))
                for key in ("occupied", "steady", "transient", "headers"):
                    cell[key] = max(cell[key], p[key])
        totals[family]["mean"] = float(totals[family]["mean"])
    return totals


if __name__ == "__main__":
    if len(sys.argv) == 2:
        result = generate(Path(sys.argv[1]))
        verify(json.loads(json.dumps(result)))
    else:
        result = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(result, indent=2, sort_keys=True))
