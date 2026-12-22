"""Disambiguate original ID hits using a packed order-preserving roster filter."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import json
import subprocess
import sys

from . import role_mask_calls as masks
from .role_costs import require
from .role_prices import digest

SOURCE = Path(__file__).with_suffix(".rs")
PACKET = masks.PACKET.with_name("byte-calls.json.gz")
KIND = ("empty", "long_axis", "clear", "edge_miss", "edge_hit", "middle_miss", "middle_hit", "multiple")


def instrument():
    text = masks.instrument().decode()
    changes = [
        ("struct Graph {", "struct Graph {\n    original: Vec<u64>,"),
        ("terms.into_iter().enumerate()", "terms.iter().copied().enumerate()"),
        ("            ranks,\n        }", "            ranks,\n            original: terms,\n        }"),
        ("struct Survey {", "struct Survey {\n    codes: [LaneCodes;2],"),
        ("demand: &Demand, empty: usize", "demand: &Demand, empty: usize, ids: &[u64]"),
        (
            "self.log.survey.begin(demand, self.g.minimum.len());",
            "self.log.survey.begin(demand, self.g.minimum.len(), &self.g.original);",
        ),
        (
            "self.schedule = [",
            "self.codes = self.keys.each_ref().map(|keys| LaneCodes::build(keys, ids));\n            self.schedule = [",
        ),
        ("fn observe(&mut self, d: usize,", "fn observe(&mut self, ids: &[u64], d: usize,"),
        ("stats.observe(d, g.key(", "stats.observe(&g.original, d, g.key("),
        (
            "[self.dynamic.price()-d0, self.finger.price()-f0]",
            """[self.dynamic.price()-d0, self.finger.price()-f0,
              Trial { active:pending, keys, ids, id:ids[x], expected:new, cut:cursor }.measure(self.codes[d]) as u64]""",
        ),
        ("costs: [u64; 2]", "costs: [u64; 3]"),
        ("let [d, f] = costs;", "let [d, f, verdict] = costs;"),
        ("struct Profile(HashMap<[usize; 7], u64>);", "struct Profile(HashMap<[usize; 8], u64>);"),
        ("(mask >> 64) as usize];", "(mask >> 64) as usize, verdict as usize];"),
        ("[n, m, y, d, f, lo, hi], c", "[n, m, y, d, f, lo, hi, verdict], c"),
        ("{y} {d} {f} {lo} {hi} {c}", "{y} {d} {f} {lo} {hi} {verdict} {c}"),
    ]
    for before, after in changes:
        text = masks.calls.once(text, before, after)
    return text.encode() + b"\n" + SOURCE.read_bytes()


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
    return dict(inputs=dict(profiler=digest(payload), masks=masks.RAW), panels=panels, extras=extras)


ZONES = ("unused", "under", "zero", "normal", "last", "over")
RAW = "8d0df2c7c4fe465b51be96503fd5ebdfd208c1e83a7cfa216fcf2402f229fe48"


def outcomes(line):
    fields = iter(map(int, line.split()))
    last = ()
    for n, m, y, d, f, lo, hi, kind, mult in zip(*(fields,) * 9, strict=True):
        bits = lo + (hi << 64)
        values = n, m, y, d, f, lo, hi, kind
        zone, kind = divmod(kind, 8)
        require(mult > 0 and values > last and 0 <= zone < len(ZONES), "invalid packed observation")
        require((kind <= 1) == (zone == 0), "missing byte filter")
        require(zone not in (1, 4, 5) or kind == 2, "impossible clipped bucket hit")
        require(0 <= lo < 2**64 and 0 <= hi < 2**64, "invalid lanes")
        require((kind == 0) == (n == 0 and m == 0), "changed empty state")
        last = values
        yield n, m, y, d, f, bits, KIND[kind], ZONES[zone], mult


def verify(data):
    require(data["inputs"] == dict(profiler=digest(instrument()), masks=masks.RAW), "changed observer")
    require(digest(masks.encode(data)) == RAW, "changed original ID observations")
    original = masks.payload()
    for family in ("panels", "extras"):
        require(data[family].keys() == original[family].keys(), "different labels")
        for label, lines in data[family].items():
            history = original[family][label]
            for line, old in zip(lines, history, strict=True):
                now = Counter()
                for *key, _, _, mult in outcomes(line):
                    now[tuple(key)] += mult
                was = {tuple(key): mult for *key, mult in masks.outcomes(old)}
                require(now == was, (family, label, "different history"))


def payload():
    raw = gzip.decompress(PACKET.read_bytes())
    table = json.loads(raw)
    data = {
        family: {name: [table["lines"][i] for i in rows] for name, rows in items.items()}
        for family, items in table["index"].items()
    }
    data["inputs"] = table["inputs"]
    require(masks.pack(data) == raw, "different frequency encoding")
    return data


if __name__ == "__main__":
    if len(sys.argv) > 1:
        source = generate(Path(sys.argv[1]))
        verify(source)
        sys.stdout.buffer.write(gzip.compress(masks.pack(source), mtime=0))
    else:
        verify(payload())
