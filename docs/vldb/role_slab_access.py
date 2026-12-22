"""Ordered root probes over the registered 46 panel inputs."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_popcount as pop, role_guard_prices as guard
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")
PACKET = guard.PACKET.with_name("root-access.json")
FIELDS = ("mass", "pairs", "cells", "reuse", "forward", "reverse", "f_starts", "r_starts",
          "meetings", "ends", "rows", "slots", "collisions")
BINS = tuple(f"{kind}_{side}_{state}"
             for kind in ("visit", "test", "retire")
             for side in ("f", "r")
             for state in ("absent", "active", "closed"))


def compile_profiler(output):
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    source = cursor + SOURCE.read_text() + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in
            (SOURCE, guard.SHARED, guard.SOURCE, pop.PACKET, pop.fold.PACKET)}


def generate(root):
    with TemporaryDirectory() as work:
        binary = Path(work) / "access"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    data = dict(inputs=inputs(), fields=FIELDS+BINS, panels=panels, extras=extras)
    verify(data)
    return data


def decode(lines):
    seen = {}
    for line in lines:
        mode, policy, star, *numbers = line.split()
        data = dict(zip(FIELDS+BINS, map(int, numbers), strict=True))
        require(min(data.values()) >= 0 and mode != "Stream", "bad counters")
        for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
            key = view, policy, int(star)
            require(key not in seen, "duplicate observer")
            seen[key] = data
    return seen


def verify(data):
    require(data["inputs"] == inputs() and tuple(data["fields"]) == FIELDS+BINS, "changed pins")
    control = json.loads(pop.PACKET.read_bytes())
    previous = json.loads(pop.fold.PACKET.read_bytes())
    for family in ("panels", "extras"):
        require(set(data[family]) == set(control[family]), "changed inputs")
        for name, lines in data[family].items():
            rows = decode(lines)
            prices = pop.variants(control[family][name], previous[family][name])
            for key, _, eligible, _, (c, stats, _) in prices:
                if eligible:
                    tally = rows.pop(key)
                    require(all(tally[k] == (c | stats)[k] for k in FIELDS), (name, key))
                    require(sum(tally[k] for k in BINS if k.startswith("test_")) == stats["checks"],
                            "changed checks")
            require(not rows, "unexpected requests")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        print(json.dumps(generate(Path(sys.argv[1])), sort_keys=True, indent=2))
    else:
        verify(json.loads(PACKET.read_bytes()))
