"""Joint replay of cursor records, direct tables, discovery and chronological vectors."""

from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_fold as fold, role_guard_prices as guard, role_overlap as overlap
from .role_costs import require
from .role_prices import digest


PACKET = fold.PACKET.with_name("trail.json")
SOURCE = Path(__file__).with_name("role_trail_meter.rs")
COSTS = ("peak_bytes", "peak_capacity_bytes", "table_transient_bytes")
ARMS = ("hash", "compact", "hash_ordered", "compact_ordered")
FIELDS = ("base", "stream", "ordered", "stream_ordered", *(f"{a}_{c}" for a in ARMS for c in COSTS),
          "occupied", "capacity", "growth", "live")


def compile_profiler(output):
    """Compose prior exact class traversal, all-fold observer and an independent joint meter."""
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    row = text[text.index("struct Row {"):text.index("fn main()")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    meter = "mod meter {\n" + SOURCE.read_text() + row + "}\n"
    block = fold.SOURCE.read_text()
    source = cursor + block + base[base.index("fn main()"):] + graph + meter
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    files = (SOURCE, fold.SOURCE, guard.SHARED, guard.SOURCE, fold.PACKET, overlap.PACKET)
    return {p.name: digest(p.read_bytes()) for p in files}


def condense(lines, reference):
    """Verify the complete prior schedule, then save only simultaneous high-water marks."""
    prior = {tuple(line.split()[:3]): line.split()[:-4] for line in reference}
    result = []
    for line in lines:
        words = line.split()
        mode, policy, star = words[:3]
        require(words[:-len(FIELDS)] == prior[mode, policy, star], "different guard or suffix")
        result.append(" ".join((mode, policy, star, *words[-len(FIELDS):])))
    return result


def generate(root):
    prior = json.loads(fold.PACKET.read_bytes())
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "trail"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    cases = {family: {name: condense(lines, prior[family][name]) for name, lines in cases.items()}
             for family, cases in (("panels", panels), ("extras", extras))}
    return dict(inputs=inputs(), fields=FIELDS, **cases)


def decode(lines):
    result = {}
    for line in lines:
        view, policy, star, *values = line.split()
        row = dict(zip(FIELDS, map(int, values), strict=True))
        require(min(row.values()) >= 0 and view != "Stream", "invalid price")
        for mode in ("Marks", "Stream") if view == "Marks" else (view,):
            key = mode, policy, int(star)
            require(key not in result, "duplicate record")
            result[key] = row
    require(result.keys() == set(product(guard.ORDER, guard.POLICIES, (0, 1))), "missing record")
    return result


def price(row, mode, wide, chronology):
    arm = ("hash" if wide else "compact") + ("_ordered" if chronology else "")
    name = "stream" if mode == "Stream" else "base"
    if chronology:
        name = "stream_ordered" if mode == "Stream" else "ordered"
    return row[name], tuple(row[f"{arm}_{k}"] for k in COSTS)


def verify(receipt):
    require(receipt["inputs"] == inputs() and tuple(receipt["fields"]) == FIELDS, "different input")
    cases = json.loads(fold.PACKET.read_bytes())
    vectors = json.loads(overlap.PACKET.read_bytes())
    total = unaligned = 0
    for family in ("panels", "extras"):
        require(receipt[family].keys() == cases[family].keys(), "different coverage")
        for name, lines in receipt[family].items():
            old = fold.decode(cases[family][name])
            ranks = overlap.decode(vectors[family][name])
            for key, row in decode(lines).items():
                mode, policy, star = key
                rank = ranks[mode, star]
                maximum = rank["occupied"] if policy == "Meeting" else 0
                narrow = old[key]
                require(row["occupied"] <= row["capacity"] <= row["growth"] and
                        row["live"] <= narrow["f_starts"]+narrow["r_starts"], "selection")
                if policy == "Meeting":
                    require(row["live"] == rank["headers"], "different cursor peaks")
                plain = narrow["narrow_stream" if mode == "Stream" else "narrow_peak"]
                for wide in (False, True):
                    a, (x, y, z) = price(row, mode, wide, False)
                    b, (u, v, w) = price(row, mode, wide, True)
                    require(plain == a <= b <= a+maximum and x <= y == z and x <= u <= v <= w,
                            "impossible combined peak")
                    require(u-x <= 8*maximum and y <= v <= y+8*rank["steady"],
                            "impossible vector contribution")
                unaligned += int(b < a+maximum)
                total += 1
    return dict(comparisons=total, unaligned=unaligned)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        packet = generate(Path(sys.argv[1]))
        verify(packet)
        print(json.dumps(packet, sort_keys=True, indent=2))
    else:
        print(json.dumps(verify(json.loads(PACKET.read_bytes())), sort_keys=True))
