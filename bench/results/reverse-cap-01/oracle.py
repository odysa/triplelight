"""Recheck all protected keys directly against a pinned SPO projection."""
import hashlib
import json
import struct
import sys
from pathlib import Path


def triples(path):
    with path.open("rb") as source:
        while block := source.read(24 * 65536):
            yield from struct.iter_unpack("<QQQ", block)


def census(path, divisor=200):
    # Each decrement cancels divisor + 1 distinct keys. Thus all keys occurring
    # at least N/divisor times survive. The second pass counts them exactly.
    counters = {}
    for _, p, o in triples(path):
        k = p, o
        if k in counters or len(counters) < divisor:
            counters[k] = counters.get(k, 0) + 1
        else:
            counters = {k: n-1 for k, n in counters.items() if n > 1}
    return counters.keys()


def reference(path, count, divisor=200):
    results = {k: [[0, hashlib.sha256()] for _ in range(3)] for k in census(path, divisor)}
    for s, p, o in triples(path):
        outputs = results.get((p, o))
        if outputs is None:
            continue
        row = struct.pack("<QQQ", s, p, o)
        for i in (0, 1, 2):
            if i == 1 and not 5_000_000 <= s < 5_100_000:
                continue
            if i == 2 and (s < 5_000_000 or outputs[i][0]):
                continue
            outputs[i][0] += 1
            outputs[i][1].update(row)
    return [[p, o, [[n, h.hexdigest()] for n, h in outputs]]
            for (p, o), outputs in sorted(results.items()) if outputs[0][0]*divisor >= count]


if __name__ == "__main__":
    pins = Path(__file__).with_name("data.sha256").read_text().splitlines()
    for pin in pins:
        digest, name = pin.split()
        source = Path(sys.argv[1]) / name
        with source.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(name)
        print(json.dumps([source.stem, reference(source, source.stat().st_size // 24)]), flush=True)
