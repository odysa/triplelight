"""Immutable settings for the two registered ten-arm acquisitions."""

import gzip
import hashlib
import json
from pathlib import Path
import csv

HERE = Path(__file__).resolve().parent
ANCHORS = json.loads((HERE / "anchors.json").read_bytes())
LAYOUTS = ("v5", "seg")
DICT = "dictionary.unified"
TOTAL = {"155": 3798059560441, "158": 368869491}
APIS = ("ids", "owned", "http")
WEIGHTED, SPARSE = PROVIDERS = ("inc_weighted", "inc_sparse")
CROSSED = ("off", "rank", "profile", "suffix")
ROSTER = tuple(prefix + x for x in CROSSED for prefix in ("", "inc_")) + PROVIDERS
LIMITS = dict(
    cache_mb=1024,
    memory_mb=1024,
    timeout=30,
    grace=4,
    startup_timeout=140,
    threads=1,
    scratch_mb=256,
    file_mb=64,
    min_free_mb=4096,
)
GAUGES = ("rss", "anon", "file", "hwm", "io_read", "rchar")
USAGE = (
    "elapsed_ns",
    "worker_ns",
    "startup_ns",
    "call_span_ns",
    "rss_bytes",
    "user_us",
    "system_us",
    "input_blocks",
    "output_blocks",
    "major_faults",
    "minor_faults",
    "scratch_peak",
    "samples",
    *(f"{phase}_{name}_bytes" for phase in ("ready", "last") for name in GAUGES),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(n, low, high):
    require(type(n) is int and low <= n <= high, "integer out of range")
    return n


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate key")
    return result


def layout(arm):
    return "seg" if arm.startswith("inc_") else "v5"


def policy(arm):
    return "weighted-sparse" if arm == SPARSE else arm.removeprefix("inc_")


# Contrasts use this order. Assignment interleaves layouts using ROSTER instead.
ARMS = {
    a: None if policy(a) == "off" else policy(a)
    for a in (*CROSSED, *("inc_" + k for k in CROSSED), *PROVIDERS)
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def write(path, raw):
    with path.open("xb") as f:
        f.write(raw)


def save(path, obj):
    write(path, wire(obj))


def members(manifest, expected):
    require(sha(manifest) == expected, "changed manifest")
    return unique(
        [line.split("  ", 1)[::-1] for line in manifest.read_text(encoding="ascii").splitlines()]
    )


def read(run):
    folder = HERE / "evidence" / run
    seal = ANCHORS[run]
    release = members(folder / "original.sha256", seal["archived"])
    file = folder / "observations.json.gz"
    require(sha(file) == release[file.name] == seal["ledger"], "wrong observations")
    with gzip.open(file, "rb") as f:
        raw = f.read(16 << 20)
    packet = json.loads(raw)
    require(wire(packet) == raw, "noncanonical ledger")
    hooks = folder / "cache.csv"
    require(sha(hooks) == seal["cache"], "cache seal")
    with hooks.open(encoding="ascii", newline="") as f:
        return packet, list(csv.DictReader(f))


def schedule(run, cases):
    pins = ANCHORS[run]
    indices = (1, 7, 12) if run == "pilot" else range(13)
    cells = [(i, api) for i in indices for api in APIS]
    cells.sort(key=lambda x: digest(f"incidence-10:{x[0]}:{x[1]}".encode()))
    jobs = []
    registered = []
    gate = {}
    for block in range(1 if run == "pilot" else 3):
        work = list(enumerate(cells))
        if block == 2:
            work.reverse()
        for index, (case, api) in work:
            order = [ROSTER[(index + shift) % 10] for shift in (0, 1, 9, 2, 8, 3, 7, 4, 6, 5)]
            if block == 0:
                order = order[3:] + order[:3]
            if block == 2:
                order.reverse()
            for arm in order:
                item = dict(
                    case=case,
                    api=api,
                    arm=arm,
                    block=block,
                    calls=4 if block else 1,
                    phase="timed" if block else "diag",
                    cache="cold" if block else "natural",
                    warmup=0,
                )
                slot = len(jobs)
                if block == 0:
                    gate[case, api, arm] = slot
                registered.append(item)
                jobs.append(
                    dict(
                        item, slot=slot, diagnostic=gate[case, api, arm], sent=ANCHORS["requests"][case]
                    )
                )
    require(
        digest(wire(dict(cases=cases, slots=registered, limits=LIMITS))) == pins["roster"],
        "registered roster",
    )
    return jobs


def register(run, packet):
    require(run in ("pilot", "full"), "unknown run")
    pins = ANCHORS[run]
    require(
        set(packet)
        == {
            "format",
            "builds",
            "trusted",
            "require_suffix_counters",
            "cases",
            "receipts",
            "workers",
            "inventory",
            "limits",
        }
        and packet["trusted"] is True
        and packet["format"] == "wdbench-inc-sparse-public-v1"
        and packet["require_suffix_counters"] is True,
        "release",
    )
    require(
        packet["receipts"]
        == dict(
            plan_sha=pins["plan"],
            final_sha=pins["closure"],
            batch_sha=pins["roster"],
            kit_sha=ANCHORS["kit"],
            inventory_sha="7f6a8e2306d05afa2edfd293482c50418eaccfa368f9e011ba8e36da5839ab89",
            pages_sha="52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00",
        ),
        "receipt chain",
    )
    for k, h in {
        "inventory": "d6c806bbf8a7e37218270b827522335ae7946f16811a65bcb9fc1258a04496fd",
        "builds": "00421b286fbccd6a47b99ac109ddde478816be6ff81090215d5f645cd7ef9ecd",
        "cases": "e0fbe9f1b1cd6a87ca482726f5b86bfd312901416cb348a0f53fee454d631758",
    }.items():
        require(digest(wire(packet[k])) == h, "changed " + k)
    require(
        wire(packet["limits"])
        == wire(dict(LIMITS, max_rows=128, max_bytes=65536, expected_triples=1253567798)),
        "resource budget",
    )
    cases = [{k: r[k] for k in ("id", "limit", "offset")} for r in packet["cases"]]
    for c, r in zip(cases, packet["cases"], strict=True):
        n = min(127, max(0, TOTAL[c["id"]] - c["offset"]))
        require(c["limit"] == 127 and [x["rows"] for x in r["orientations"]] == [n, n], "oracle bounds")
    return cases, schedule(run, cases)


def resident_fields(inventory):
    return {
        f"resident_{kind}_{name}": (size + 4095) // 4096
        for kind in LAYOUTS
        for name, size in sorted(inventory[kind]["bytes"].items())
    }
