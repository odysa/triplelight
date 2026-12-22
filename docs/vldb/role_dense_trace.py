"""Record only transitions of the two active sets and simultaneous discovery pressures."""

import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard, role_terminal as terminal
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")
PACKET = terminal.PACKET.with_name("dense-trace.json.gz")
TRACE = "a563596e5c04511368d45ec01bb2ad23c2f095bcd1eaacc5fc417e5e53fd7fb3"


def compile_profiler(output):
    """Obtain the two prior discovery counts needed only on the last round of a pivot."""
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    for anchor, addition in (("struct Cursor {", "previous: [usize; 2],"),
                             ("let origin = self.pending[0];",
                              "self.previous = [self.seen.len(), self.labels.len()];")):
        require(cursor.count(anchor) == 1, "changed cursor")
        cursor = cursor.replace(anchor, anchor + "\n" + addition)
    source = cursor + SOURCE.read_text() + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in
            (SOURCE, guard.SHARED, guard.SOURCE, guard.PACKET, terminal.PACKET)}


def condense(lines, control):
    before = guard.decode(control)
    result = []
    for line in lines:
        words = line.split()
        mode, policy, star = words[:3]
        oracle = before[mode, policy, int(star), 1]
        require(list(oracle.values()) == list(map(int, words[3:17])), "different traversal")
        result.append(" ".join((*words[:3], *words[17:])))
    return result


def generate(root):
    previous = json.loads(guard.PACKET.read_bytes())
    with TemporaryDirectory() as folder:
        binary = Path(folder) / "dense"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    results = {family: {name: condense(lines, previous[family][name]) for name, lines in records.items()}
               for family, records in (("panels", panels), ("extras", extras))}
    return dict(inputs=inputs(), **results)


def read():
    data = gzip.decompress(PACKET.read_bytes())
    require(digest(data) == TRACE, "different transition ledger")
    return json.loads(data)


if __name__ == "__main__":
    print(json.dumps(generate(Path(sys.argv[1])), sort_keys=True, indent=2))
