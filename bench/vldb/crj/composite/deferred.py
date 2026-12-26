"""Replay the paired control, repeated-tie and all-tie captures offline."""
from collections import Counter
from fractions import Fraction
from io import BytesIO

from .evidence import _archive, _digest
from .projection import check
from .release import (_DEFERRED_DRIVER, _GAUGES, _PACKED_DRIVER, _STREAM_LIMIT, _keys, _read,
                      _verify_streams, build_identity)
from .verify import FILES, decode, exact, validate
from .workloads import requests

ARMS = ("composite", "rebate", "opposite")
PACKED = (*ARMS, "packed")


def name(arm, stream):
    return f"{arm}.{stream}.jsonl.gz"


def _rows(stream):
    return [decode(raw) for raw in stream.splitlines()]


def _work(row):
    return (row["composite_p"] * row["events"]
            + row["composite_q"] * (row["composite_u"] + row["composite_r"]))


def _delta(control, row):
    """Check the virtual replay identity independently of event predictions."""
    p, q = control["composite_p"], control["composite_q"]
    issued = row.get("composite_issued", 0)
    pending = row.get("composite_pending", 0)
    omitted = row["composite_omitted"]
    check(control["composite_r"] == row["composite_r"], "opposite progress")
    check(control["composite_f"] == row["composite_f"] + issued + omitted, "delivery credit")
    check(control["composite_u"] == row["composite_u"] + pending, "distinct credit")
    savings = _work(control) - _work(row)
    check(savings == p * (issued + omitted) + q * pending, "weighted credit")
    check(0 <= pending <= issued and omitted >= 0, "invalid balance")
    return savings


def _summary(arm, streams, base, jobs):
    for stream in streams.values():
        check(0 < len(stream) <= _STREAM_LIMIT and stream.endswith(b"\n")
              and stream.count(b"\n") == len(jobs), "stream bounds")
    replay = validate({k: BytesIO(v) for k, v in streams.items()}, jobs, arm)
    if replay["status"] != "consistent":
        first = replay["failures"][0].get("record", len(jobs)+1)
        check(False, f"{arm} record {first} rejected, {len(replay['failures'])} failures")
    groups = replay["groups"]
    check(all(not g["worst"] or Fraction(g["worst"]) <= 2 for g in groups.values()),
          "single-plan competitive bound")
    extra = set()
    if arm != "composite":
        extra.add("composite_omitted")
    if arm == "opposite":
        extra.update(("composite_issued", "composite_pending"))
    totals = Counter()
    rows = _rows(streams["meters"])
    for a, b in zip(base, rows, strict=True):
        check(b.keys() == a.keys() | extra, "unreviewed meter")
        totals["work"] += _work(b)
        for key in extra:
            totals[key] += b[key]
        if arm != "composite":
            savings = _delta(a, b)
            totals["savings"] += savings
            totals["wins"] += int(savings > 0)
            totals["peak_increases"] += int(b["peak_bytes"] > a["peak_bytes"])
    return {"groups": groups, "counts": replay["counts"], "totals": dict(totals),
            "max_bytes": {k: max(row[k] for row in rows) for k in _GAUGES}}


def layout(packed):
    """Pin the entire capture inventory, including the event-free control."""
    arms = {arm: FILES for arm in (PACKED if packed else ARMS)}
    if packed:
        arms.update({f"plain.{arm}": ("answers", "meters") for arm in PACKED})
    return arms


def check_driver(build, packed):
    drivers = {_PACKED_DRIVER} if packed else {_DEFERRED_DRIVER, _PACKED_DRIVER}
    check(build["driver_sha256"] in drivers, "wrong deferred driver")


def _same_progress(a, b):
    check(a.keys() == b.keys(), "different meter keys")
    for key in a:
        if key in ("probe_ns", "scheduler_ns", "peak_bytes"):
            check(type(b[key]) is int and b[key] >= 0, "invalid gauge")
        else:
            check(exact(a[key], b[key]), "changed delivery meter")


def _without_events(raw):
    """Compare a fresh, untraced execution against each independently replayed trace."""
    quiet = {}
    for arm in PACKED:
        traced = raw[arm]
        plain = quiet[arm] = raw[f"plain.{arm}"]
        check(plain["answers"] == traced["answers"], "changed plain answer")
        stream = plain["meters"]
        check(0 < len(stream) <= _STREAM_LIMIT and stream.endswith(b"\n"), "plain stream")
        before, after = _rows(traced["meters"]), _rows(stream)
        check(len(before) == len(after), "plain meter count")
        for a, b in zip(before, after, strict=True):
            _same_progress(a, b)
    return _packing(quiet)


def _packing(arms):
    """Preserve exact action and result bytes. Only clocks and peak may differ."""
    separate = arms["opposite"]
    packed = arms["packed"]
    for key in separate.keys() - {"meters"}:
        check(packed[key] == separate[key], "changed paired stream")
    baseline, external, internal = (_rows(arms[k]["meters"])
                                    for k in ("composite", "opposite", "packed"))
    deltas = {"control": Counter(), "separate": Counter()}
    for a, b, c in zip(baseline, external, internal, strict=True):
        _same_progress(b, c)
        check(c["peak_bytes"] <= b["peak_bytes"], "charged peak regression")
        for label, other in (("control", a), ("separate", b)):
            delta = c["peak_bytes"] - other["peak_bytes"]
            deltas[label][str(delta)] += 1
    check(any(int(k) < 0 for k in deltas["separate"]), "no observable packing")
    return {k: dict(v) for k, v in deltas.items()}


def compare(raw, *, packed=False):
    names = layout(packed)
    check(raw.keys() == names.keys() and
          all(raw[k].keys() == set(v) for k, v in names.items()), "capture matrix")
    _, reference = _verify_streams(raw["composite"])
    base = _rows(raw["composite"]["meters"])
    jobs = tuple(requests())
    arms = {k: _summary(k, raw[k], base, jobs) for k in ARMS}
    result = {"records": len(jobs)*len(names), "checked_cuts": reference["checked_cuts"],
              "arms": arms}
    if packed:
        arms["packed"] = _summary("opposite", raw["packed"], base, jobs)
        result["peak_delta_bytes"] = _packing(raw)
        result["plain_peak_delta_bytes"] = _without_events(raw)
    return result


def verify_bundle(folder, revision, build_pin, receipt_pin, *, packed=False):
    names = layout(packed)
    files = {name(a, k) for a, streams in names.items() for k in streams}
    check({x.name for x in folder.iterdir()} == files | {"receipt.json"}, "bundle inventory")
    encoded = _read(folder / "receipt.json", 16 << 10)
    check(_digest(encoded) == receipt_pin, "untrusted receipt")
    receipt = decode(encoded)
    _keys(receipt, "version build archives")
    check(exact(receipt["version"], 3 if packed else 2), "deferred receipt schema")
    build = receipt["build"]
    build_identity(build, revision, build_pin)
    check_driver(build, packed)
    archives = receipt["archives"]
    check(type(archives) is dict and archives.keys() == files, "archive inventory")

    def read(key):
        info = archives[key]
        _keys(info, "sha256 bytes uncompressed_bytes")
        for k in ("bytes", "uncompressed_bytes"):
            check(type(info[k]) is int and 0 < info[k] <= _STREAM_LIMIT, "archive size")
        return _archive(_read(folder / key, _STREAM_LIMIT), info)

    raw = {a: {k: read(name(a, k)) for k in streams} for a, streams in names.items()}
    return {"status": "matched-pinned-receipt", "commit": revision,
            "binary_sha256": build["binary_sha256"], **compare(raw, packed=packed)}
