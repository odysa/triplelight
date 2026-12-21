"""Forecast which rank registrations can skip a nonleader literal."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_fold as fold, role_guard_prices as guard, role_popcount as mask
from .role_costs import require
from .role_prices import digest


PACKET = guard.PACKET.with_name("leaders.json")
SOURCE = Path(__file__).with_suffix(".rs")
BASE = "54d415cbf5b901d7b3f1f4fe26dd7f8d9ff613c8389a78d7ecb877e30021ff4a"
CHECK = tuple(k for k in guard.FIELDS if k not in ("diagonal", "left", "right"))
ARRIVALS = ("outside", "inside", "outside_alias", "inside_alias")
FIELDS = (*CHECK, *ARRIVALS, "wide")


def compile_profiler(output):
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    source = cursor + SOURCE.read_text() + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in (SOURCE, guard.SOURCE, guard.SHARED)}


def generate(root):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "leaders"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(inputs=inputs(), popcount=BASE, fields=FIELDS, panels=panels, extras=extras)


def decode(lines):
    result = {}
    for raw in lines:
        mode, policy, star, *values = raw.split()
        row = dict(zip(FIELDS, map(int, values), strict=True))
        require(mode != "Stream" and min(row.values()) >= 0, "invalid line")
        for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
            key = view, policy, int(star)
            require(key not in result, "repeated price")
            result[key] = row
    return result


def registration(row, skip):
    """Every hit advances the cut. Only leader ranks need lookup in eligible masks."""
    wide = bool(row["wide"])
    active = skip and not wide
    aliases = row["inside_alias"] + row["outside_alias"] if active else 0
    rejected = row["outside"] + (0 if active else row["outside_alias"])
    total = guard.events(row) - row["ends"]
    require(total == sum(row[k] for k in ARRIVALS), "missed positive arrivals")
    require(0 <= aliases+rejected <= total, "inconsistent registrations")
    return dict(wide=wide, aliases=aliases), rejected


def variants(lines, previous, frozen):
    detail = decode(lines)
    roles = mask.decode(previous)
    require(detail.keys() == roles.keys(), "changed schedules")
    for key, widths, eligible, _, prices in mask.variants(previous, frozen):
        row = detail[key]
        require(row["wide"] == int(not eligible), "wrong fallback")
        require(all(row[k] == roles[key][k] for k in CHECK), "changed tape")
        if key[0] == "Raw":
            require(not (row["inside_alias"] or row["outside_alias"]), "raw alias")
        plain = registration(row, False)
        require(plain[1] == prices[1]["rejected"], "changed rejection count")
        newer = registration(row, True)
        yield key, prices, plain, newer


def verify(receipt):
    require(receipt["inputs"] == inputs() and tuple(receipt["fields"]) == FIELDS and
            receipt["popcount"] == BASE == digest(mask.PACKET.read_bytes()), "forecast pin")
    previous = json.loads(mask.PACKET.read_bytes())
    mask.verify(previous)
    frozen = json.loads(fold.PACKET.read_bytes())
    totals = {}
    for family in ("panels", "extras"):
        require(receipt[family].keys() == previous[family].keys(), "changed labels")
        for name, lines in receipt[family].items():
            schedule = variants(lines, previous[family][name], frozen[family][name])
            for (mode, policy, star), prices, plain, newer in schedule:
                rank, rejections = newer
                aliases = rank["aliases"]
                item = totals.setdefault(family, {}).setdefault(policy, Counter())
                item.update(n=1, wide=int(rank["wide"]), tested=prices[1]["tested"],
                            changed=int(aliases > 0), aliases=aliases,
                            outside=plain[1]-rejections, rejected=rejections)
    return totals


if __name__ == "__main__":
    if len(sys.argv) == 2:
        report = generate(Path(sys.argv[1]))
        verify(json.loads(json.dumps(report)))
    else:
        report = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(report, indent=2, sort_keys=True))
