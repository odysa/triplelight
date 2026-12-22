"""Price a second monotone tier while retaining previous event and payment coordinates."""

from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_payment as previous
from .role_costs import require
from .role_prices import digest

SOURCE = Path(__file__).with_suffix(".rs")
PACKET = previous.PACKET.with_name("nibble-calls.json.gz")
RAW = "76502558edbbc026d190d622d1a5405f5059a231a3fd6e34fae23699137ea025"
masks = previous.prior.masks


def instrument():
    text = previous.instrument().decode()
    for before, after in (
        ("struct Survey {", "struct Survey {\n    precise: [Precision;2],"),
        (
            "self.schedule = [",
            """self.precise = self.keys.each_ref().map(|v|Precision::build(v,ids));
            self.schedule = [""",
        ),
        (
            ".classify(self.codes[d], self.extras[d])",
            ".classify(self.codes[d], self.extras[d], &self.precise[d])",
        ),
        ("codes: LaneCodes, bits: u64) -> usize", "codes: LaneCodes, bits: u64, table:&Precision) -> usize"),
        ("base + 256 * class", "self.both(table, base + 256 * class)"),
    ):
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
    return dict(inputs=dict(profiler=digest(payload), base=previous.RAW), panels=panels, extras=extras)


def simplify(line, coarse, split, payment):
    """Verify the parent event first, then retain its exact scalar price for fallbacks."""
    from . import role_bytes_profile as before

    projected, queries = Counter(), Counter()
    fields = iter(map(int, line.split()))
    seen = set()
    for row in zip(*(fields,) * 9, strict=True):
        n, m, y, d, f, lo, hi, code, copies = row
        require(row[:-1] not in seen and copies > 0, "nonunique or empty observation")
        seen.add(row[:-1])
        old = code & 2047
        projected[(*row[:7], old)] += copies
        kind = old % 8
        if kind in (1, 7):
            counts = before.unit(n, m, y, d, f, lo | (hi << 64), previous.prior.previous.KIND[kind])
            detail = tuple(counts[k] for k in FALLBACK)
        else:
            detail = (0,) * len(FALLBACK)
        # The old histogram keeps the saturation counters. They do not
        # influence prices within a particular first-stage outcome.
        queries[(code & ~56, *detail)] += copies
    plain = " ".join(" ".join(map(str, (*k, n))) for k, n in sorted(projected.items()))
    require(previous.classify(plain, coarse, split) == payment, "changed prior trace")
    return " ".join(" ".join(map(str, (*k, n))) for k, n in sorted(queries.items()))


FALLBACK = ("comparisons", "probes", "exact", "skipped", "legacy", "clamped")


def collapse(data):
    require(data["inputs"] == dict(profiler=digest(instrument()), base=previous.RAW), "observer changed")
    base = previous.prior.previous.payload()
    layers = base, previous.prior.payload(), previous.payload()
    out = dict(inputs=data["inputs"])
    for family in ("panels", "extras"):
        require(data[family].keys() == base[family].keys(), "different label set")
        out[family] = {}
        for label, rows in data[family].items():
            prior = [table[family][label] for table in layers]
            out[family][label] = [simplify(*parts) for parts in zip(rows, *prior, strict=True)]
    return out


def payload():
    encoded = gzip.decompress(PACKET.read_bytes())
    table = json.loads(encoded)
    data = {
        family: {key: [table["lines"][i] for i in rows] for key, rows in bundle.items()}
        for family, bundle in table["index"].items()
    }
    data["inputs"] = table["inputs"]
    require(masks.pack(data) == encoded and digest(masks.encode(data)) == RAW, "changed profile")
    require(data["inputs"] == dict(profiler=digest(instrument()), base=previous.RAW), "wrong observer")
    return data


if __name__ == "__main__":
    if len(sys.argv) > 1:
        data = collapse(generate(Path(sys.argv[1])))
        require(digest(masks.encode(data)) == RAW, "raw profile mismatch")
        sys.stdout.buffer.write(gzip.compress(masks.pack(data), mtime=0))
    else:
        payload()
