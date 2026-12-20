#!/usr/bin/env python3
"""Opt-in one-shot HTTP verification of the WDBench answer beyond the usual cap."""
import argparse
import os
from pathlib import Path
import platform
import resource
from tempfile import TemporaryDirectory

from audit_pack import LIMITS, STORE, SUPPORT, encoded, parse, require, same, sha, uint
from http_stream_verify import exchange
from prepare import cases, digest
from worker import session

KEY = "c2rpqs/143"
REFERENCE = Path(__file__).resolve().parents[2] / "results/crj-reference/independent-v1.json"
HDT = "8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da"
PREFIXES = REFERENCE.parents[1] / "crj-prefixes/expanded.jsonl"
PREFIX_SHA = "700fb6ff0ca7775b7d5f890a86934faba9bcbf1c66756df519a71345d907822c"
BUDGETS = dict(normal_bytes=LIMITS["max_bytes"], normal_rows=LIMITS["max_rows"], verify_bytes=512 << 20,
               verify_rows=1_000_000, scratch_bytes=128 << 20, request_bytes=16 << 20, deadline_s=182)
SERVER = dict(cache_mb=1024, memory_mb=1024, timeout=180, grace=2, startup_timeout=200,
              expected_triples=SUPPORT["expected_triples"], crj="meeting")
METRICS = ("rows", "pairs", "sources", "targets", "rounds", "events", "edges", "seeks", "peak_bytes")


def reference():
    raw = REFERENCE.read_bytes()
    require(digest(raw) == HDT, "HDT receipt drift")
    data = parse(raw)
    require(data["expected_triples"] == SERVER["expected_triples"] and data["hdt_sha256"] == SUPPORT["hdt_sha256"]
            and data["mapping_sha256"] == SUPPORT["mapping_sha256"], "graph drift")
    return data["query_sha256"][KEY], data["answers"][KEY]


def settings():
    h, _ = reference()
    return dict(protocol="http-stream-verification-v1", query=KEY, query_sha256=h, reference_sha256=HDT,
                store_sha256=STORE, threads=2, budgets=BUDGETS, server=SERVER)


def rss(target):
    value = resource.getrusage(target).ru_maxrss
    return value if platform.system() == "Darwin" else value * 1024


def capture(args):
    os.environ["RAYON_NUM_THREADS"] = "2"
    query_sha256, expected = reference()
    case = next(c for c in cases(args.source, "full") if c.key == KEY)
    require(digest(case.query) == query_sha256 and len(case.query) <= BUDGETS["request_bytes"], "query drift")
    before = digest(args.binary.read_bytes())
    manifest = args.store / "MANIFEST"
    require(digest(manifest.read_bytes()) == STORE, "store drift")
    with TemporaryDirectory() as private:
        stream = Path(private) / "dispatch.jsonl"
        stream.touch()
        config = argparse.Namespace(**SERVER, dispatch_path=stream, store=args.store, max_bytes=BUDGETS["normal_bytes"])
        with session("http", args.binary.resolve(), config) as worker:
            worker.start()
            record = exchange(worker.port, case.query, case.variables, expected, BUDGETS)
            alive = worker.proc.poll() is None
        batches = []
        for line in stream.read_bytes().splitlines():
            b = parse(line)
            batches.append(dict(meeting=b["strategy"] == "meeting", active=b["eligible"] is True,
                                fallback=b["fallback"] is True, **{k: b[k] for k in METRICS}))
    require(digest(args.binary.read_bytes()) == before and digest(manifest.read_bytes()) == STORE, "worker drift")
    return dict(settings=settings(), binary_sha256=before, request_bytes=len(case.query), response=record,
                live_at_close=alive, dispatch=batches, os=platform.system(), client_rss_bytes=rss(resource.RUSAGE_SELF),
                child_rss_bytes=rss(resource.RUSAGE_CHILDREN))


def verify(data):
    fields = {"settings", "binary_sha256", "request_bytes", "response", "live_at_close", "dispatch", "os",
              "client_rss_bytes", "child_rss_bytes"}
    require(data.keys() == fields and same(data["settings"], settings()) and sha(data["binary_sha256"])
            and data["os"] in ("Linux", "Darwin") and data["live_at_close"] is True
            and same(data["request_bytes"], 181) and uint(data["client_rss_bytes"], 1)
            and uint(data["child_rss_bytes"], 1), "invalid capture")
    b, = data["dispatch"]
    require(b.keys() == set(METRICS) | {"meeting", "active", "fallback"} and b["meeting"] is True
            and b["active"] is True and b["fallback"] is False and all(uint(b[k]) for k in METRICS)
            and 0 < b["events"] == 2 * b["rounds"] and b["edges"] <= b["events"], "invalid dispatch")
    # The expanded prefix run enabled extra tracing. Logical counts
    # are comparable, while high-water charges can include trace space.
    expanded = PREFIXES.read_bytes()
    require(digest(expanded) == PREFIX_SHA, "prefix receipt drift")
    prior, = (x for x in map(parse, expanded.splitlines()) if x.get("id") == KEY and x["strategy"] == "meeting")
    require(all(prior[k] == b[k] for k in METRICS if k not in ("peak_bytes", "seeks"))
            and b["seeks"] == b["events"] and b["peak_bytes"] > 0, "meeting work drift")
    r = data["response"]
    fields = {"status", "http_status", "typed", "bytes", "wire_sha256", "ordered", "spill_bytes_peak",
              "received_bytes", "frame_boundary", "terminal", "normal_limit"}
    require(r.keys() == fields and r["status"] == "verified" and same(r["http_status"], 200)
            and r["terminal"] is True and r["ordered"] is False and sha(r["wire_sha256"])
            and same(r["typed"], reference()[1]), "typed answer or framing")
    require(uint(r["bytes"]) and r["bytes"] <= BUDGETS["verify_bytes"] and same(r["bytes"], r["received_bytes"])
            and r["typed"][0] <= BUDGETS["verify_rows"] and uint(r["spill_bytes_peak"])
            and r["spill_bytes_peak"] <= BUDGETS["scratch_bytes"], "verification budget")
    if r["bytes"] > BUDGETS["normal_bytes"]:
        require(r["normal_limit"] == "oversized_bytes" and uint(r["frame_boundary"])
                and r["frame_boundary"] <= BUDGETS["normal_bytes"], "byte boundary")
    else:
        require(r["normal_limit"] == "oversized_rows" and r["frame_boundary"] is None
                and r["typed"][0] > BUDGETS["normal_rows"], "row boundary")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("capture")
    for field in ("source", "store", "binary", "ledger"):
        c.add_argument(field, type=Path)
    sub.add_parser("verify").add_argument("ledger", type=Path)
    args = p.parse_args()
    if args.command == "capture":
        require(not args.ledger.exists(), "choose a new ledger")
        result = capture(args)
        # Retain the failure even if the publication checks below reject it.
        with args.ledger.open("xb") as sink:
            sink.write(encoded(result))
    raw = args.ledger.read_bytes()
    data = parse(raw)
    require(encoded(data) == raw, "noncanonical ledger")
    verify(data)


if __name__ == "__main__":
    main()
