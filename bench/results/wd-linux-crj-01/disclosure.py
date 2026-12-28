"""Only reviewed fields may enter the redacted measurement ledger.

The projector and the public replay share this validator. replay.decode checks
the sample columns, including every outcome string and diagnostic reason.
"""

from collections import Counter
import re

META = {
    "builds": {
        "main": {
            "BUILD": "3a5ac9bbb46ece5edf83b40b13eedd8305de88687239f5b2b185a3dea1066a38",
            "manifest": "9830669753a30208a5844e75076796018e9c65598991c6f4ebbd80777e7294b6",
            "triplelight": "1f9c72f3cea2c9ced44f0b982f26ba9c772154215587178f13347e5f432e6bce",
            "wdbench-ids": "853edb7e34ede220c5e96023e077a7960322d895a7ad10ae46269d03c7dfcffe",
        },
        "trial": {
            "BUILD": "9891f63aae8fc788e82e0ce639e879b0f5bcb3d5095142623a8800ebd74f55ac",
            "manifest": "11c4ed8b631ad0f359c47834b9b7efe60334edf409a2043e4066bcd7635ee43c",
            "triplelight": "c83232191ac4483db3c6eb01dbe0677b62dc8c3b0b3b1c1400702323a7ff9ab3",
            "wdbench-ids": "cebac269f4fc1ca67e9b00789c0992fb598a490e963b8403db09d72ef41d12c5",
        },
    },
    "census": "72cb865c27b52a646dda4f16385ed91d530fa44f34b080c2a939d9b92bd4684c",
    "disclosure": {
        "changes": "enable CRJ and select saturated meeting, no separation of their effects",
        "diagnostic_adds": "trace plan in all, temporary CRJ log only in treatment",
        "policy": "saturated",
        "primary": ["M", "S"],
        "same_trial": ["N", "S"],
        "source_drift": ["M", "N"],
        "treatment_only": {"TL_CRJ": "saturated-meeting"},
    },
    "index": "6cf82bb9c1ee2c47a36066200e34d2579d8b669f456d662837e70fb5dc4368e8",
    "limits": {
        "cache_mb": 6144,
        "cgroup_memory_mb": 12288,
        "grace": 2,
        "max_bytes": 33554432,
        "max_rows": 100000,
        "memory_mb": 1024,
        "startup_timeout": 300,
        "timeout": 60,
    },
    "rayon": 4,
    "registration": "f1b9547563677333f632f80092c53d664294c19aa1c74343d981278398aae829",
    "schema": "wd-crj-1",
    "sizes": {
        "MANIFEST": 170,
        "dictionary.unified": 3086177252,
        "osp": 5230626183,
        "pos": 4723253938,
        "pso": 5695211725,
        "spo": 7716328826,
    },
    "sources": {
        "main": [
            "b034a321791328c1872c5d1307038f3c7e1ab5b2",
            "47b90c1b55c8730ad75eb764ea3c2cad1b70da43",
        ],
        "trial": [
            "b8cd36fbbc74c0f92179d58b2c06029b666e69ac",
            "bc5fdf993c5b88fd935d225b6aaef29aaea8330c",
        ],
    },
}
COLUMNS = {
    "parsed": ["1"],
    "compiled": ["0", "1"],
    "screened": ["0", "1"],
    "direct_in_screen": ["-", "VCC", "VCV", "VVC", "none"],
    "panels": [
        "-",
        "anchors",
        "anchors,anchors-forced",
        "anchors,gate",
        "bindings,ids-tail,reference-limits",
        "crj",
        "crj,ids-tail",
        "gate",
        "gate,reference-limits",
        "ids-tail",
        "memory,reference-limits",
        "reference-limits",
    ],
    "primary_v3": ["0", "1"],
    "W4_X_ids": [
        "memory_limit",
        "no_reference",
        "oversized_bytes",
        "oversized_rows",
        "timeout",
        "unsupported_bnode",
        "verified_match",
    ],
    "W4_X_http": [
        "memory_limit",
        "no_reference",
        "oversized_bytes",
        "oversized_rows",
        "timeout",
        "unsupported_bnode",
        "verified_match",
    ],
}
FAMILIES = {
    "c2rpqs": 539,
    "single_bgps": 280,
    "multiple_bgps": 681,
    "paths": 660,
    "opts": 498,
}


def require(test, category):
    if not test:
        raise ValueError("unrecognized " + category)


def counters(mapping, required):
    require(set(mapping) == set(required.split()), "counters")
    require(all(type(v) is int and v >= 0 for v in mapping.values()), "counter type")


def validate(packet, records):
    metadata = {
        k: v for k, v in packet.items() if k not in {"reference_rows", "series"}
    }
    require(metadata == META, "metadata")
    for k, v in packet["reference_rows"].items():
        require(re.fullmatch(r"[1-9][0-9]{0,3}", k) and int(k) <= 2658, "slot")
        require(type(v) is int and v >= 0, "reference cardinality")
    families = Counter()
    for row in records:
        require(set(row) == {"case", *COLUMNS}, "census fields")
        family, suffix = row["case"].split("/")
        require(family in FAMILIES and re.fullmatch(r"[0-9]{1,4}", suffix), "identity")
        families[family] += 1
        for k, options in COLUMNS.items():
            require(row[k] in options, "census label")
    require(families == FAMILIES, "family counts")
    for job in packet["series"]:
        fields = {"name", "window", "samples"}
        if job["name"].startswith("full-"):
            fields.add("service")
            summary = job["service"]
            require(
                set(summary) == {"reasons", "worker_events", "peak_by_segment"},
                "service fields",
            )
            expected = (
                "complete oversized_bytes"
                if job["name"].endswith("-http")
                else "complete"
            )
            counters(summary["reasons"], expected)
            counters(summary["worker_events"], "max_events oom oom_kill")
            counters(
                summary["peak_by_segment"], "max min n p50 p95 p99 sum twice_median"
            )
        require(set(job) == fields, "job fields")
        require(
            type(job["window"]) is list and all(type(v) is int for v in job["window"]),
            "window type",
        )
        require(
            type(job["samples"]) is list
            and all(type(r) is list for r in job["samples"]),
            "samples",
        )
