"""Reconstruct the empirical comparison inputs from the frozen raw tapes."""

import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard, role_threshold as threshold
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")
PACKET = guard.PACKET.with_name("regret-calls.json.gz")


def unpack():
    return gzip.decompress(PACKET.read_bytes())


def once(text, old, new):
    require(text.count(old) == 1, "different instrumentation point")
    return text.replace(old, new)


def instrument():
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    for tag, edit in (("struct Cursor {", "struct Cursor {\n    position: Position,"),
                      ("struct Counters {", "struct Counters {\n    survey: Survey,"),
                      ("fn step(", "fn raw_step(")):
        cursor = once(cursor, tag, edit)
    text = threshold.SOURCE.read_text()
    text = once(text, "struct Survey {", "struct Survey {\n    calls: Profile,")
    text = once(text, "self.leaders += 1;", """self.leaders += 1;
        let (d0, f0) = (self.dynamic.price(), self.finger.price());""")
    text = once(text, "state.next = cursor as u8;", """self.calls.add(
            [live, pending], keys, x, answer, cursor,
            [self.dynamic.price()-d0, self.finger.price()-f0]);
        state.next = cursor as u8;""")
    text = once(text, "q.finger.print();", "q.finger.print();\n        q.calls.write();")
    return (cursor + text + threshold.PENDING.read_text() + SOURCE.read_text()
            + base[base.index("fn main()"):] + graph).encode()


def inputs():
    return dict(profiler=digest(instrument()), threshold=digest(threshold.PACKET.read_bytes()))


def compress(old, fresh):
    require(old.keys() == fresh.keys(), "changed panels")
    result = {}
    for name, lines in fresh.items():
        output = []
        for left, line in zip(old[name], lines, strict=True):
            before, samples = line.split(" |")
            require(left == before, (name, "changed comparison trace"))
            output.append(samples.strip())
        result[name] = output
    return result


def generate(root):
    old = json.loads(threshold.PACKET.read_bytes())
    with TemporaryDirectory() as work:
        binary = Path(work) / "profile"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        "-o", binary, "-"], input=instrument(), check=True)
        panels = compress(old["panels"], guard.ordinary(binary, root))
        _, raw = guard.tests(binary)
        extras = compress(old["extras"], raw)
    return dict(inputs=inputs(), fields=["unseen", "suffix", "position", "dynamic", "finger", "count"],
                panels=panels, extras=extras)


if __name__ == "__main__":
    print(json.dumps(generate(Path(sys.argv[1])), indent=2, sort_keys=True))
