"""Decode the exact publication, without importing the collection tools."""
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
INDEX = "161f9becaf9c109693ab295397c01f81848d7d3616d2fb8be38b780a14c1b557"
KIT = "28ef2e3d65f22dc0cb463e8811a2af42244fd9ee464656ad8348e49da18ec565"
PLAN = "7b70ffa4df1b17daa906c075afbcddc111f96e7fc6b5cc72ab073b57841bce0f"
FINAL = "e2bccd31b630229bcfd07ec74762d3c9d7722c0fd0668e686ed0ffc62a16daa8"
N = 2658
ORDER = ("ids.A", "http.B", "ids.B", "http.A")
PAIRS = ((0, 2), (3, 1), (0, 3), (2, 1))
STATUSES = ("ok", "oversized_rows", "oversized_bytes", "memory_limit", "timeout",
            "client_timeout", "unsupported_bnode", "transport_error", "unissued")
CLOCKS = ("wall_ns", "native_ns", "call_ns")
FILES = {"campaign.json.gz", "observations.json.gz", "summary.json", "eligibility.csv"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked(file, expected):
    require(file.is_file() and not file.is_symlink(), file)
    raw = file.read_bytes()
    require(sha256(raw).hexdigest() == expected, file)
    return raw


def decode():
    root = ROOT / "evidence"
    require(not root.is_symlink() and {p.name for p in root.iterdir()} == FILES | {"index.json"},
            "five-file public release")
    pins = json.loads(checked(root / "index.json", INDEX))
    require(pins.keys() == FILES, "index contents")
    raw = {name: checked(root / name, pin) for name, pin in pins.items()}
    campaign = json.loads(gzip.decompress(raw["campaign.json.gz"]))
    runs = json.loads(gzip.decompress(raw["observations.json.gz"]))
    roster = list(csv.DictReader(raw["eligibility.csv"].decode("ascii").splitlines()))
    summary = json.loads(raw["summary.json"])
    require(pins["eligibility.csv"] == campaign["design"]["eligibility"], "eligibility pin")
    return campaign, roster, runs, summary


def protocol(campaign, roster):
    require(campaign["format"] == "wd-seg-public-1" and campaign["plan"] == PLAN
            and campaign["final"] == FINAL, "receipt chain")
    d = campaign["design"]
    require(d["kit"] == KIT and d["group"] == "paired" and d["cool"]
            and d["delivery"] == "bounded-v1" and d["recycle_every"] == 0
            and not d["owned"] and d["pages"] == "off", "design")
    require(d["images"]["triples"] == 1253567798 and set(d["binaries"]) == {"ids", "http"},
            "image or workers")
    treatment = d["treatment"]
    require(treatment["variant"] == "domain-merge" and not treatment["trace"]
            and treatment["page"]["mode"] == "probe" and not treatment["page"]["rdf12"]
            and treatment["node"]["nodes"] == 364795285, "B bundle")
    for i, (job, name) in enumerate(zip(d["jobs"], ORDER, strict=True)):
        require(job["index"] == i and job["mode"]+"."+job["arm"] == name
                and job["layout"] == "seg" and job["page"] == "off", "sweep order")
    limits = d["limits"]
    require(limits["address_bytes"] == 12*2**30 and limits["memory_mb"] == limits["cache_mb"] == 1024
            and limits["timeout"] == 60 and limits["grace"] == 2 and limits["threads"] == 1
            and limits["max_rows"] == 100000 and limits["max_bytes"] == 2**25
            and limits["scratch_mb"] == 8192 and limits["free_mb"] == 2048
            and d["monitor"]["interval_ms"] == 100 and not limits["stats"], "limits")
    require(len(roster) == len({r["case"] for r in roster}) == N, "cohort")
    require(Counter(r["authority"] for r in roster) ==
            {"v3": 1249, "hdt": 16, "none": 1392, "hdt_refusal": 1}, "reference cohorts")
    for i, r in enumerate(roster, 1):
        require(int(r["position"]) == i and r["eligible"] == r["has_limit"] == r["has_offset"] == "0"
                and r["reason"] == "no_slice_limit" and re.fullmatch("[0-9a-f]{64}", r["query_sha256"]),
                "original position or slicing")


def verified(r):
    return r["status"] == "ok" and "match" in (r["primary"], r["secondary"])


def one(r, ref, i):
    status = r["status"]
    require(status in STATUSES and r["case"] == ref["case"] and r["sweep"] == i
            and r["position"] == int(ref["position"]), "case identity")
    require(r["issued"] is (status != "unissued") and not r["delivery_unknown"], "exposure")
    aborted = status in ("client_timeout", "transport_error")
    require(r["aborted"] is aborted, "abort flag")
    if r["issued"]:
        require(0 < r["wall_ns"] <= r["call_ns"] and r["reason"] is None, "attempt clocks")
        require(r["wire_status"] == ("ok" if status == "unsupported_bnode" else status), "wire grade")
        if aborted:
            require(r["native_ns"] is None and not r["memory"], "inferred abort clock")
        else:
            require(0 < r["native_ns"] <= r["wall_ns"] and r["memory"], "native or sample")
        if status == "transport_error":
            require(r["guard"] == "monitor_error" and r["worker_exit"] == -6, "terminal status")
        if status == "oversized_rows":
            require((r.get("minimum_rows") == 100001 and r["reported_rows"] is None)
                    or (i in (0, 2) and "minimum_rows" not in r and (r["reported_rows"] or 0) > 100000),
                    "row refusal witness")
        if status == "oversized_bytes":
            require(r.get("minimum_bytes") == 33554433, "byte refusal witness")
        http_error = i in (1, 3) and status in ("memory_limit", "timeout", "oversized_rows", "oversized_bytes")
        require(r.get("http_status") == (503 if http_error else None), "HTTP status")
    else:
        require("start" not in r and "wall_ns" not in r and "call_ns" not in r
                and r["native_ns"] is r["wire_status"] is None and not r["memory"]
                and r["reason"] == "monitor_error", "censored suffix")
    if status == "ok":
        require(type(r["answer"]) is int and r["answer"] == 0 and 0 <= r["rows"] <= 100000
                and 0 < r["bytes"] <= 33554432, "bounded answer or within-case label")
        require(r["reported_rows"] == (r["rows"] if i in (0, 2) else None), "reported rows")
        authority = ref["authority"]
        require(authority in ("v3", "hdt") and
                (r["primary"], r["secondary"]) ==
                (("match", "unverified") if authority == "v3" else ("unverified", "match")),
                "reference grade")
    else:
        require(r["answer"] is r["rows"] is None and r["primary"] == r["secondary"] == "incomplete",
                "partial result graded")
