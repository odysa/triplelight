"""Resolve two-key gap payments and conditional split loads using the original ordered keys."""

from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_residue as prior
from .role_costs import require
from .role_prices import digest

SOURCE = Path(__file__).with_suffix(".rs")
PACKET = prior.PACKET.with_name("payment-calls.json.gz")
RAW = "277c0b348f7994c4facd91fc6ea4301fe2cf5b5c675dc9d9e0d5b4c44aeb6159"


def instrument():
    old = prior.instrument().decode()
    old_call = ".measure(self.codes[d], self.extras[d])"
    new = prior.masks.calls.once(old, old_call, old_call.replace(".measure", ".classify"))
    return new.encode() + b"\n" + SOURCE.read_bytes()


def generate(root):
    calls = prior.masks.calls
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
    return dict(inputs=dict(profiler=digest(payload), base=prior.RAW), panels=panels, extras=extras)


CATEGORIES = ("unpriced", "exterior", "boundary", "gap", "interior", "high_only", "uses_low")


def classify(line, coarse, split):
    """Erase the new classes, then check every old outcome and every fine subdivision."""
    histogram, counts = Counter(), Counter()
    fields = iter(map(int, line.split()))
    seen = set()
    for row in zip(*(fields,) * 9, strict=True):
        *state, verdict, copies = row
        require(row[:-1] not in seen and copies > 0, "duplicate or empty event class")
        seen.add(row[:-1])
        fee, kind = divmod(verdict, 256)
        short = kind % 8
        if short in (1, 7):
            require(1 <= fee <= 4, "missing scalar fallback class")
            n, m, y = state[:3]
            if n:
                branch = 1 if y in (0, 2 * m) else 2 if y in (1, 2 * m - 1) else 4
                require(fee == branch, "fallback rank disagrees with class")
            else:
                require((m == 2 and fee <= 3) or (m == 1 and fee <= 2), "impossible small suffix")
                require(fee != 3 or state[4] == 2, "gap without both tests")
                require(short != 7 or m == 2, "multiple without two candidates")
        elif short in (0, 2):
            require(fee == 0, "unexpected secondary lookup")
        else:
            require(fee in (5, 6), "missing split-word class")
        counts[fee] += copies
        histogram[(*state, kind)] += copies
    older = " ".join(" ".join(map(str, (*key, value))) for key, value in sorted(histogram.items()))
    require(prior.combine(coarse, older) == split, "residual verdict changed")
    return " ".join(str(counts[i]) for i in range(1, len(CATEGORIES)))


def collapse(data):
    require(data["inputs"] == dict(profiler=digest(instrument()), base=prior.RAW), "observer changed")
    baseline, extra = prior.previous.payload(), prior.payload()
    prior.previous.verify(baseline)
    out = dict(inputs=data["inputs"])
    for family in ("panels", "extras"):
        require(data[family].keys() == baseline[family].keys(), "changed labels")
        out[family] = {
            name: [classify(*r) for r in zip(rows, baseline[family][name], extra[family][name], strict=True)]
            for name, rows in data[family].items()
        }
    return out


def verify(data):
    body = prior.masks.encode(data)
    require(data["inputs"] == dict(profiler=digest(instrument()), base=prior.RAW), "different observer")
    require(digest(body) == RAW, "different payment classes")
    return body


def payload():
    encoded = gzip.decompress(PACKET.read_bytes())
    data = json.loads(encoded)
    require(verify(data) == encoded, "noncanonical payment packet")
    return data


def charge(row, fields):
    counts = Counter(dict(zip(CATEGORIES[1:], map(int, fields.split()), strict=True)))
    require(min(counts.values()) >= 0, "negative price")
    require(
        counts["uses_low"] + counts["high_only"] == row["examined"]
        and counts.total() - row["examined"] == row["long_axis"] + row["multiple"],
        "changed fallback or singleton total",
    )
    counts["filtered_miss"] = row["clear"] + row["edge_miss"]
    counts["boundary"] += row["edge_hit"]
    counts["interior"] += row["middle_miss"] + row["middle_hit"]
    counts["empty"] = row["empty"]
    require(counts.total() == row["calls"] + row["examined"], "payment partition")
    return counts


if __name__ == "__main__":
    if len(sys.argv) > 1:
        body = verify(collapse(generate(Path(sys.argv[1]))))
        sys.stdout.buffer.write(gzip.compress(body, mtime=0))
    else:
        payload()
