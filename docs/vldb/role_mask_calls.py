"""Replay the old leader frequencies with an additional relative live mask per span."""

from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_regret_calls as calls
from .role_costs import require
from .role_prices import digest


RAW = "d848baef867eff9bdb2ca5b05db067c8bb5a966f107085273dbc80367ff50954"
PIN = "56af0952dcb14580acf7a306fb4ecd7b9be595868ec1ed7cc9e48368d3e2b0f0"
PACKET = calls.PACKET.with_name("mask-calls.json.gz")


def instrument():
    tape = calls.instrument().decode()
    tape = calls.once(tape, "struct Profile(HashMap<[usize; 5], u64>);",
                     "struct Profile(HashMap<[usize; 7], u64>);")
    tape = calls.once(
        tape, "*self.0.entry([n, m, y, d as usize, f as usize]).or_default() += 1;",
        """let mask = if n == 0 { 0 } else { live >> live.trailing_zeros() };
        let row = [n, m, y, d as usize, f as usize, mask as usize, (mask >> 64) as usize];
        *self.0.entry(row).or_default() += 1;""")
    tape = calls.once(tape, "[n, m, y, d, f], c", "[n, m, y, d, f, lo, hi], c")
    tape = calls.once(tape, "{y} {d} {f} {c}", "{y} {d} {f} {lo} {hi} {c}")
    return tape.encode()


def outcomes(line):
    it = iter(map(int, line.split()))
    for n, m, y, d, f, lo, hi, mult in zip(*(it,)*8, strict=True):
        mask = lo+2**64*hi
        if n:
            require(mask & 1 and mask.bit_length() == m and mask.bit_count() >= 3,
                    "invalid live interval")
        else:
            require(not mask and m <= 2 and not y, "unexpected short suffix")
        require(mult > 0 and 0 <= lo < 2**64 and 0 <= hi < 2**64, "invalid observation")
        yield n, m, y, d, f, mask, mult


def inputs():
    return dict(profiler=digest(instrument()), history=PIN)


def verify(data):
    previous = calls.unpack()
    require(digest(previous) == PIN and data["inputs"] == inputs(), "changed profiler")
    old = json.loads(previous)
    for family in ("panels", "extras"):
        require(data[family].keys() == old[family].keys(), "changed cohorts")
        for name, lines in data[family].items():
            for past, record in zip(old[family][name], lines, strict=True):
                baseline = iter(map(int, past.split()))
                expected = {row[:5]: row[-1] for row in zip(*(baseline,)*6, strict=True)}
                totals = Counter()
                for n, m, y, d, f, _, count in outcomes(record):
                    totals[n, m, y, d, f] += count
                require(totals == expected, (family, name, "changed old histogram"))


def generate(root):
    old = json.loads(calls.threshold.PACKET.read_bytes())
    with TemporaryDirectory() as work:
        binary = Path(work) / "masks"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        "-o", binary, "-"], input=instrument(), check=True)
        panels = calls.compress(old["panels"], calls.guard.ordinary(binary, root))
        _, raw = calls.guard.tests(binary)
        extras = calls.compress(old["extras"], raw)
    data = dict(inputs=inputs(), panels=panels, extras=extras)
    verify(data)
    return data

def encode(data):
    return (json.dumps(data, sort_keys=True, indent=2)+"\n").encode()


def pack(data):
    lines = sorted({line for family in ("panels", "extras")
                    for rows in data[family].values() for line in rows})
    ordinals = {line: i for i, line in enumerate(lines)}
    index = {family: {name: [ordinals[line] for line in rows]
                      for name, rows in data[family].items()} for family in ("panels", "extras")}
    return encode(dict(lines=lines, inputs=data["inputs"], index=index))


def unpack(raw):
    table = json.loads(raw)
    data = {family: {name: [table["lines"][i] for i in rows]
                    for name, rows in items.items()} for family, items in table["index"].items()}
    data["inputs"] = table["inputs"]
    require(digest(encode(data)) == RAW and pack(data) == raw, "changed mask frequencies")
    return data


def payload():
    return unpack(gzip.decompress(PACKET.read_bytes()))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", nargs="?", type=Path)
    p.add_argument("--pack", type=Path)
    opts = p.parse_args()
    if opts.pack:
        original = json.loads(opts.pack.read_bytes())
        wire = pack(original)
        verify(unpack(wire))
        sys.stdout.buffer.write(gzip.compress(wire, mtime=0))
    elif opts.root:
        sys.stdout.buffer.write(encode(generate(opts.root)))
    else:
        verify(payload())
