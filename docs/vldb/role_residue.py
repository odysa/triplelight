"""Refine individual live bucket candidates with three more bits in the same descriptor."""

from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_bytes as previous, role_mask_calls as masks
from .role_costs import require
from .role_prices import digest

SOURCE = Path(__file__).with_suffix(".rs")
PACKET = masks.PACKET.with_name("residue-calls.json.gz")


def instrument():
    src = previous.instrument().decode()
    changes = [
        ("codes: [LaneCodes;2],", "codes: [LaneCodes;2],\n    extras: [u64;2],"),
        (
            "            self.schedule = [",
            """            self.extras = std::array::from_fn(|i| residue(&self.keys[i],ids,self.codes[i]));
            self.schedule = [""",
        ),
        ("measure(self.codes[d])", "measure(self.codes[d], self.extras[d])"),
        ("fn measure(self, table: LaneCodes)", "fn measure(self, table: LaneCodes, bits:u64)"),
        (
            "kind,\n                (id == actual).then_some(i),",
            """kind + 64*refined(id,actual,i,table,bits),
                (id == actual).then_some(i),""",
        ),
    ]
    for old, new in changes:
        src = previous.masks.calls.once(src, old, new)
    return src.encode() + b"\n" + SOURCE.read_bytes()


def generate(root):
    calls = masks.calls
    old = json.loads(calls.threshold.PACKET.read_bytes())
    payload = instrument()
    with TemporaryDirectory() as work:
        binary = Path(work) / "observer"
        subprocess.run(
            ["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes", "-o", binary, "-"],
            input=payload,
            check=True,
        )
        panels = calls.compress(old["panels"], calls.guard.ordinary(binary, root))
        _, raw = calls.guard.tests(binary)
        extras = calls.compress(old["extras"], raw)
    return dict(inputs=dict(profiler=digest(payload), base=previous.RAW), panels=panels, extras=extras)


TAGS = ("unfiltered", "different", "resolved", "remaining")
RAW = "3c6f6ae2896c0f8cf91d86e5da17f91cfeff8e28bc99d443a6bbcb637f31239d"
BASELINE = "92ec954e852701b0fd83349cd38b248efff3d426cad3dea45f0f942a2a6824a9"


def combine(older, line):
    """Fold each new event into the previous verdict. Preserve only singleton subdivisions."""
    rows = Counter()
    fields = iter(map(int, line.split()))
    for row in zip(*(fields,) * 9, strict=True):
        *state, kind, mult = row
        require(mult > 0 and 0 <= kind < 256, "invalid refinement observation")
        key = tuple(state + [kind & 63, kind >> 6])
        require(key not in rows, "duplicate entry")
        rows[key] = mult
    saved = []
    fields = iter(map(int, older.split()))
    for row in zip(*(fields,) * 9, strict=True):
        key = row[:-1]
        if not 3 <= key[-1] % 8 <= 6:
            require(rows.pop((*key, 0), 0) == row[-1], "changed direct or multiple event")
            continue
        a, b, c = (rows.pop((*key, i), 0) for i in (1, 2, 3))
        require(a + b + c == row[-1], "different singleton population")
        saved.extend((a, b))
    require(not rows, "new unregistered event")
    return " ".join(map(str, saved))


def parts(older, line):
    """Emit only the extra observations, preserving endpoint type and multiplicity."""
    saved = iter(map(int, line.split()))
    for *_, kind, zone, count in previous.outcomes(older):
        if not kind.startswith(("edge_", "middle_")):
            continue
        a, b = next(saved, -1), next(saved, -1)
        c = count - a - b
        require(min(a, b, c) >= 0 and not (a if kind.endswith("hit") else b), "impossible singleton decision")
        require(zone in ("normal", "zero"), "saturated singleton")
        yield kind, a, b, c
    require(next(saved, None) is None, "unused subdivisions")


def collapse(data, past):
    require(data["inputs"] == dict(profiler=digest(instrument()), base=previous.RAW), "observer changed")
    out = dict(inputs=data["inputs"])
    for family in ("panels", "extras"):
        require(data[family].keys() == past[family].keys(), "different labels")
        out[family] = {
            name: [combine(prior, current) for prior, current in zip(past[family][name], rows, strict=True)]
            for name, rows in data[family].items()
        }
    return out


def payload():
    encoded = gzip.decompress(PACKET.read_bytes())
    table = json.loads(encoded)
    out = {
        family: {key: [table["lines"][i] for i in rows] for key, rows in bundle.items()}
        for family, bundle in table["index"].items()
    }
    out["inputs"] = table["inputs"]
    require(masks.pack(out) == encoded, "noncanonical table")
    require(
        out["inputs"] == dict(profiler=digest(instrument()), base=previous.RAW)
        and digest(masks.encode(out)) == RAW,
        "changed refinement",
    )
    return out


if __name__ == "__main__":
    control = previous.payload()
    previous.verify(control)
    if len(sys.argv) > 1:
        refined = collapse(generate(Path(sys.argv[1])), control)
        require(digest(masks.encode(refined)) == RAW, "raw profile mismatch")
        sys.stdout.buffer.write(gzip.compress(masks.pack(refined), mtime=0))
    else:
        payload()
