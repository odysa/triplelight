"""Replay both native captures, then verify the independent single-plan denominator."""
from collections import Counter
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from .emit import rust
from .independently import brute
from .projection import check, compile_plan, cuts
from .verify import FILES, decode, exact, validate
from .workloads import requests, RATES


_ROOT = Path(__file__).resolve().parent
_PINS_SHA256 = "c8012c4e9d3b89058edb71e640d807fc0f9429c0fd8cf3d44ea9a941446ecb5b"
_TIMES = {"probe_ns", "scheduler_ns"}


def _digest(data):
    return sha256(data).hexdigest()


def _pins():
    raw = (_ROOT / "pins.json").read_bytes()
    check(_digest(raw) == _PINS_SHA256, "pins")
    pins = decode(raw)
    check(pins["format"] == 1, "format")
    original = pins["provenance"]["capture_input_sha256"]
    check(_digest(rust().encode()) == original["composite_oracle.rs"], "harness")
    return pins


def _archive(data, entry):
    check(len(data) == entry["bytes"], "archive length")
    check(_digest(data) == entry["sha256"], "archive digest")
    size = entry["uncompressed_bytes"]
    with GzipFile(fileobj=BytesIO(data)) as archive:
        raw = archive.read(size + 1)
    check(len(raw) == size, "decoded length")
    return raw


def _stable_counters(debug, release):
    differences = Counter()
    for a, b in zip(debug.splitlines(), release.splitlines(), strict=True):
        x, y = decode(a), decode(b)
        check(x.keys() == y.keys(), "meter schema")
        for key in x:
            if not exact(x[key], y[key]):
                check(key in _TIMES, "changed non-clock meter")
                differences[key] += 1
    return dict(differences)


def _check_cuts(jobs, meter_bytes):
    """Use fresh FIFO traversals at each cut and compare like-for-like meters."""
    positions = incompatible = 0
    pairs = {}
    for job, raw in zip(jobs, meter_bytes.splitlines(), strict=True):
        reference = list(brute(job))
        check(list(cuts(compile_plan(job))) == reference, "reverse-prefix oracle")
        positions += len(reference)
        p, q = RATES[job.rate]
        separate = p * min(x.deliveries for x in reference) + q * min(
            x.distinct for x in reference
        )
        optimum = min(x.weighted for x in reference)
        incompatible += separate < optimum

        row = decode(raw)
        distinct = row["composite_u"] + row["composite_r"]
        weight = q * distinct + p * row["events"]
        check(optimum <= weight <= 2 * optimum, "single-plan bound")
        metrics = (distinct, row["events"], weight, optimum, row["peak_bytes"])
        case = pairs.setdefault((job.graph.name, job.rate), {})
        transforms = case.setdefault(job.meeting, {})
        transforms[job.reverse, job.inverse] = metrics

    fields = ("distinct", "deliveries", "weighted", "optimum", "meter_peak_bytes")
    summary = {name: dict(lower=0, equal=0, higher=0) for name in fields}
    adverse = []
    for (graph, rate), pair in pairs.items():
        check(pair.keys() == {False, True}, "evidence modes")
        for variants in pair.values():
            check(len(variants) == 4 and len(set(variants.values())) == 1, "orientation")
        a, b = (pair[mode][False, False] for mode in (False, True))
        if any(y > x for x, y in zip(a, b, strict=True)):
            adverse.append(dict(graph=graph, rate=rate, direct=dict(zip(fields, a, strict=True)),
                                meeting=dict(zip(fields, b, strict=True))))
        for name, x, y in zip(fields, a, b, strict=True):
            summary[name]["lower" if y < x else "higher" if y > x else "equal"] += 1
    check(len(pairs) == 54 and positions == 14184 and incompatible == 36, "cut inventory")
    return dict(positions=positions, incompatible=incompatible, matched=len(pairs),
                meeting_against_direct=summary, adverse=adverse)


def audit():
    """Return one result for matched profiles, without double counting the corpus."""
    pins = _pins()
    jobs = tuple(requests())
    check(len(jobs) == len({job.key for job in jobs}) == 432, "fixture registry")
    data = {name: _archive((_ROOT / "raw" / name).read_bytes(), spec)
            for name, spec in pins["archives"].items()}
    streams = {}
    for profile in ("debug", "release"):
        streams[profile] = {
            key: data[(profile + "." if key == "meters" else "") + key + ".jsonl.gz"]
            for key in FILES
        }
        receipt = validate({k: BytesIO(v) for k, v in streams[profile].items()}, jobs)
        check(receipt["status"] == "consistent", "oracle rejection")
        pinned = pins["profiles"][profile]
        check(receipt["sha256"] == pinned["streams"], "raw digest")
        report = (json.dumps(receipt, sort_keys=True) + "\n").encode()
        check(_digest(report) == pinned["report_sha256"], "original verifier output")
        receipt.pop("sha256")
        check(exact(receipt, pins["reference"]), "reference mismatch")

    differences = _stable_counters(streams["debug"]["meters"], streams["release"]["meters"])
    check(differences == {key: 432 for key in _TIMES}, "clock-difference count")
    comparison = _check_cuts(jobs, streams["debug"]["meters"])
    return {**pins["reference"], "profiles": ["debug", "release"],
            "meter_differences": differences, "cut_check": comparison}
