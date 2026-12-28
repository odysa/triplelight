"""Replay the previously released subscriptions without reading the old lower bounds."""

import json
from pathlib import Path
from problem import Problem, decode

HOME = Path(__file__).resolve().parent
ROOT = HOME.parent / "repeated-subscriptions-01"


def read(path):
    rows = list(map(json.loads, path.read_bytes().splitlines()))
    assert len(rows) == 40
    return rows


def emit(rows):
    return "".join(
        json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n" for line in rows
    ).encode()


def bundle(spec):
    h, w, edition = decode(spec)
    assert w > 0 and all(edition)
    return h, w, edition


def before():
    subs = read(ROOT / "subscriptions.jsonl")
    seeds = read(ROOT / "reset.jsonl")
    for i, (s, r) in enumerate(zip(subs, seeds, strict=True)):
        p = Problem(*bundle(s), [])
        pair = r["root"]["cuts"]
        z = p.prices(pair)
        assert not any(z[p.switch :]) and not z[p.switch - 1]
        yield i, p, z[: p.switch] * 2


def changed(pair):
    a, b = pair
    assert len(a) == len(b) and len(a) % 16 == 0
    return [t // 16 for t in range(0, len(a), 16) if a[t : t + 16] != b[t : t + 16]]


def after():
    subs = read(ROOT / "subscriptions.jsonl")
    tables = read(ROOT / "tables.jsonl")
    for i, (s, t) in enumerate(zip(subs, tables, strict=True)):
        p = Problem(*bundle(s), changed(t))
        assert len(t[0]) == p.h * p.w * 16
        yield i, p


def cuts(rates):
    return [[j, w] for j, w in enumerate(rates) if w]
