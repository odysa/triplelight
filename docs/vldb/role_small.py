"""Replay the combined guard payload over simultaneous table and cursor lifetimes."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_fold as fold, role_guard_prices as guard, role_lineup as lineup, role_trail as trail
from .role_costs import require
from .role_prices import digest


PACKET = trail.PACKET.with_name("small.json")
SOURCE = Path(__file__).with_name("role_small_meter.rs")
FIELDS = ("hash_occupied", "hash_capacity", "mask_occupied", "mask_capacity")
BASE = "cbb8241bfcdf3ec168b2a0f945b1ca094039238ece5280950273bc68ee295279"
ORDER = "99e96444b4c02a51a7147cf0a1e69da7c642eabad99d10892ea937e0c1d1e3b8"


def compile_profiler(output):
    """Instrument only cut observation and output in the previous independent oracle."""
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    row = text[text.index("struct Row {"):text.index("fn main()")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    meter = trail.SOURCE.read_text()
    for anchor, addition in (("pub(super) struct Replay {", "cuts: Cuts,"),
                             ("cursors: Default::default(),", "cuts: Cuts::default(),"),
                             ("self.peak[j] = self.peak[j].max(self.live[j] + extra);\n        }",
                              "self.cuts.observe(&self.live);")):
        require(meter.count(anchor) == 1, "changed observer")
        meter = meter.replace(anchor, anchor + "\n" + addition)
    meter = "mod meter {\n" + meter + SOURCE.read_text() + row + "}\n"
    block = fold.SOURCE.read_text()
    require(block.count("println!();") == 1, "changed output")
    block = block.replace("println!();", "meter.emit_cuts(); println!();")
    source = cursor + block + base[base.index("fn main()"):] + graph + meter
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in
            (SOURCE, trail.SOURCE, fold.SOURCE, guard.SHARED, guard.SOURCE, trail.PACKET, lineup.PACKET)}


def condense(lines, reference, costs):
    """Compare every old field before removing the shared schedule from this ledger."""
    earlier = {tuple(s.split()[:3]): s.split()[:-4] for s in reference}
    prices = {tuple(s.split()[:3]): s.split()[3:] for s in costs}
    result = []
    for line in lines:
        words = line.split()
        key = tuple(words[:3])
        prefix = earlier[key] + prices[key]
        require(words[:len(prefix)] == prefix, "different schedule, record or cursor peak")
        require(len(words) == len(prefix) + 4*int(prefix[-1]), "missing live cursor states")
        result.append(" ".join((*key, *words[len(prefix):])))
    return result


def generate(root):
    before = json.loads(fold.PACKET.read_bytes())
    costs = json.loads(trail.PACKET.read_bytes())
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "small"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    cases = {family: {name: condense(lines, before[family][name], costs[family][name])
                      for name, lines in cases.items()}
             for family, cases in (("panels", panels), ("extras", extras))}
    return dict(inputs=inputs(), fields=FIELDS, **cases)


def decode(lines):
    result = {}
    for line in lines:
        projection, policy, star, *words = line.split()
        require(projection != "Stream" and len(words) % len(FIELDS) == 0, "incomplete payload")
        rows = [tuple(8 * int(x) for x in words[i:i+4]) for i in range(0, len(words), 4)]
        for mode in ("Marks", "Stream") if projection == "Marks" else (projection,):
            key = mode, policy, int(star)
            require(key not in result, "duplicate job")
            result[key] = rows
    return result


def owners(axes, mode):
    kind = "Raw" if mode == "Raw" else "Group"
    return max(axes[kind, d][0] for d in (0, 1))


def cursor_bytes(count, small=True):
    """The 32 and 64 widths remain independent counterfactuals."""
    return 16 if count > 128 or (small and count <= 16) else 48


def selection(row, size):
    return max(row["growth"], row["capacity"] + row["live"]*size)


def peak(row, cuts, field, size):
    """Occupancy uses only live slots. Capacity also includes prior setup growth."""
    offset = row["capacity" if field % 2 else "occupied"]
    startup = row["growth"] if field % 2 else offset
    walk = max((values[field] + k*size for k, values in enumerate(cuts, 1)), default=0)
    return max(startup, offset + walk)


def threshold(row, cuts, field):
    """Largest integer mask header matching the map peak. Empty walks have no ceiling."""
    require(field in (2, 3), "expected a mask price")
    budget = peak(row, cuts, field-2, 16)
    overhead = row["capacity" if field % 2 else "occupied"]
    return min(((budget - overhead - values[field])//k for k, values in enumerate(cuts, 1)),
               default=None)


def verify_cut(row, cuts):
    require(len(cuts) == row["live"], "different cursor maximum")
    for k, (a, b, x, y) in enumerate(cuts, 1):
        require(16*k <= x <= a <= b and 48*k <= y <= b and x <= y,
                "impossible payload or seed")
    for i, old in enumerate(("hash_peak_bytes", "hash_peak_capacity_bytes",
                             "compact_peak_bytes", "compact_peak_capacity_bytes")):
        require(max((r[i] for r in cuts), default=0) == row[old], "different table peak")
    for field in (2, 3):
        h = threshold(row, cuts, field)
        if h is not None:
            budget = peak(row, cuts, field-2, 16)
            require(h >= 16 and peak(row, cuts, field, h) <= budget
                    < peak(row, cuts, field, h+1), "incorrect width certificate")


def trials(entries, reference, orders):
    for name, lines in entries.items():
        earlier = trail.decode(reference[name])
        axes = lineup.decode(orders[name])
        costs = decode(lines)
        require(earlier.keys() == costs.keys(), "different trial coverage")
        for key, values in costs.items():
            row = earlier[key]
            verify_cut(row, values)
            yield name, key, owners(axes, key[0]), row, values


def summarize(count, row, cuts):
    size, before = cursor_bytes(count), cursor_bytes(count, False)
    change = selection(row, before) - selection(row, size)
    result = Counter(n=1, wide=int(count > 128), small=int(count <= 16),
                     active=int(bool(cuts)), selection=int(change > 0), selection_bytes=change)
    for field, kind in ((2, "occupied"), (3, "capacity")):
        hash_peak = peak(row, cuts, field-2, 16)
        column = field if count <= 128 else field-2
        old = peak(row, cuts, column, before)
        new = peak(row, cuts, column, size)
        require(new <= old and (count > 16 or new <= hash_peak), "small regression")
        result[kind+"_saved"] = old-new
        result[kind+"_smaller"] = int(new < old)
        result[kind+"_map_less"] = int(new < hash_peak)
        result[kind+"_map_more"] = int(new > hash_peak)
        result[kind+"_map_equal"] = int(new == hash_peak)
        if count <= 128 and cuts:
            fit = threshold(row, cuts, field)
            for h in (16, 24, 32, 48):
                result[f"{kind}_fits_{h}"] = int(h <= fit)
            spliced = max(row["growth"] if field == 3 else row["occupied"],
                          row["capacity" if field == 3 else "occupied"] +
                          max(values[field] for values in cuts) + row["live"]*size)
            result[kind+"_apart"] = int(spliced > new)
    return result


def verify(receipt):
    require(receipt["inputs"] == inputs() and tuple(receipt["fields"]) == FIELDS and
            digest(trail.PACKET.read_bytes()) == BASE and digest(lineup.PACKET.read_bytes()) == ORDER,
            "different observer or ledger")
    reference = json.loads(trail.PACKET.read_bytes())
    orders = json.loads(lineup.PACKET.read_bytes())
    trail.verify(reference)
    lineup.verify(orders)
    result = {}
    for family in ("panels", "extras"):
        require(reference[family].keys() == receipt[family].keys() == orders[family].keys(),
                "different family")
        for _, _, count, row, cuts in trials(receipt[family], reference[family], orders[family]):
            totals = summarize(count, row, cuts)
            result.setdefault(family, Counter()).update(totals)
            category = "small" if count <= 16 else "fallback" if count > 128 else "large"
            result.setdefault(family+"/"+category, Counter()).update(totals)
    return result


if __name__ == "__main__":
    if len(sys.argv) == 2:
        report = generate(Path(sys.argv[1]))
        verify(report)
    else:
        report = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(report, indent=2, sort_keys=True))
