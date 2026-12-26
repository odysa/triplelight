"""Offline SIP marker and bag-commitment replay. No clocks, engine or graph access."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


FORMAT = "sip-proof-v1"
PINS = {
    "bsbm/report": "1c1acf99cd5cc8d12e6f6e9285758264a5d61994cc31e54717335b6bf4890b3e",
    "watdiv/report": "8da43340864798104b018d4d2eabb70f118bc4760062677466984d7c006eaf29",
    "review": "578a11914b08b1edf3daccd3815d7180f319702d0e16172d5705ae4eb81070e1",
    "watdiv/L3/query": "c9c41a3048d5933164a5305e393d894dde83fa55a7d67ec169fa65ee247497f0",
    "watdiv/L3/jena": "fa0dee90873b0fd6ea30843b10d7442171e22c8e860a979d76cf6c86a85ce64d",
}
B_SOURCE = "3a207c6725820036eec87d08dd414090d3548ac2839ca192414dad6e352f680e"
W_SOURCE = "947ad62646c4ecca28686d72db060c6b6fbb72b49308bb2f89761e31f87bc713"
BINS = dict(http="b9124848e18129df4735caefe95c33ff142ecab4714a9d3a4d5dee324170c833",
            ids="c8c471145a2acb3b671b1f333757771d4befd27903529409e2d06bd9dd6d0c07")
PROFILES = ("clustered", "dispersed")
MODES = ("ids", "http")
GRAPHS = ("full", "slice")
QUERIES = ("derived", "L3")
B_ARMS = ("off", "stream", "bitmap")
W_ARMS = ("off", "closed", "stream", "bitmap")
SCRIPTS = ("checker", "cohorts", "ledger", "probe", "watdiv", "canonical")
BLOCKS = (("blocks_read", "blocks_skipped"), ("frame_bytes", "frame_bytes_skipped"))
POS = (*BLOCKS, ("pos_refs_read", "pos_refs_skipped"))
B_COUNTS = ("out", "range_left_values", "range_right_values", "sip_total_rows", "sip_selected_rows",
            "sip_build_rows", "sip_mask_words", "sip_mask_reserved", "sip_tile_reserved",
            *(k for pair in BLOCKS for k in pair))
W_COUNTS = ("out", "sip_seed_rows", "sip_filter_rows", "osp_frames_read", "osp_bytes_read",
            *(k for pair in POS for k in pair))
RELATIONS = ("likes", "friendOf", "label", "subscribers", "eligible_likes")
FAILURES = {"blocked", "failed", "missing", "invalid", "timeout", "error", "memory_limit",
            "unsupported", "oversized_bytes", "oversized_rows", "worker_oom", "client_timeout"}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def fields(d, keys):
    need(type(d) is dict and d.keys() == set(keys), "unexpected fields or incomplete roster")


def digest(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def fingerprint(value):
    need(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "digest")


def count(n, low=0):
    need(type(n) is int and low <= n < 2**63, "counter")
    return n


def bag(x):
    need(type(x) is list and len(x) == 2, "bag commitment")
    count(x[0])
    fingerprint(x[1])


def roster():
    cells = {f"bsbm/{p}/{m}/{a}": m == "http" for p in PROFILES for m in MODES for a in B_ARMS}
    cells.update({f"watdiv/{g}/{q}/{a}": True for g in GRAPHS for q in QUERIES for a in W_ARMS})
    return cells


def inventory():
    keys = set(PINS) | {"bsbm/jena_log", "watdiv/selection", "watdiv/derived/query"}
    for profile in PROFILES:
        keys.update(f"bsbm/{profile}/{s}" for s in ("jena", "query"))
    for store in ("bsbm", "watdiv/full", "watdiv/slice"):
        keys.update(f"{store}/{s}" for s in ("manifest", "header", "verify"))
    for key, plan in roster().items():
        keys.update((key+"/answer", key+"/trace"))
        if plan:
            keys.add(key+"/plan")
    return keys


def explain_choice(request, state, grouped):
    policy = request if grouped or request != "off" else None
    if request == "off":
        return policy, None
    if state in ("admitted", "projected", "other_scan"):
        return policy, request
    return policy, "fallback" if state in ("declined", "fallback") else "not_attempted"


def slot(cell, key, expected):
    family, _, report, arm = key.split("/")
    grouped = family == "bsbm"
    requested = "bitmap" if arm == "closed" else arm
    fields(cell, ("bag", "trace", "plan"))
    bag(cell["bag"])
    need(cell["bag"] == expected, "typed disagreement")
    t = cell["trace"]
    fields(t, ("state", "event_sha256", "policy", "decision", "mask", "strategy", "source", "selected_kind",
               "reason", "counts"))
    fingerprint(t["event_sha256"])
    state, reason = t["state"], t["reason"]
    if grouped:
        need(state in {"off", "admitted", "fallback", "empty", "no_event", "two_columns"}, "group state")
        if state == "fallback":
            fingerprint(reason)
        else:
            need(reason is None, "unexpected grouped reason")
    else:
        need(state in {"no_seed_event", "declined", "projected", "other_scan"}, "seed state")
        if arm == "off" or report == "L3":
            need(state == "no_seed_event", "unregistered seed")
        need(arm != "closed" or state != "projected", "closed projected reader")
        # Only the derived query's reviewed reason codes occur in the frozen two-line log.
        if reason is not None:
            need(report == "derived" and type(reason) is str and re.fullmatch("[a-z0-9_]{1,64}", reason),
                 "reason code")
        if state == "declined":
            need(reason is not None, "missing decline reason")
    active = state in ("admitted", "projected", "other_scan")
    silent = state in ("empty", "no_event", "no_seed_event")
    need((t["source"], t["selected_kind"]) == (("private", "larger_side") if state == "admitted" else (None, None)),
         "group mask binding")
    decision = None if silent else "admitted" if active else "fallback" if state == "declined" else state
    need(t["decision"] == decision and t["policy"] == (None if silent else requested), "policy marker")
    if active:
        need(arm != "off" and t["mask"] == requested and t["strategy"] == (
            "shared-count-join-subject-mask" if grouped else "triangle-seed-mask"), "unproved admission")
    else:
        need(t["mask"] is None and t["strategy"] is None, "spurious admission")
    counters = t["counts"]
    fields(counters, B_COUNTS if state == "admitted" else W_COUNTS if state == "projected" else ())
    for v in counters.values():
        count(v)
    if counters:
        need(bool(counters["blocks_skipped"]) == bool(counters["frame_bytes_skipped"]), "skipped frame bytes")
        if arm == "stream":
            need(all(counters[b] == 0 for _, b in (BLOCKS if grouped else POS)), "stream skips")
    plan = cell["plan"]
    if grouped and report == "ids":
        need(plan is None, "unexpected plan")
    else:
        fields(plan, ("request", "executed", "typed_range", "event_sha256"))
        need(plan["event_sha256"] == t["event_sha256"] and plan["typed_range"] is grouped
             and (plan["request"], plan["executed"]) == explain_choice(requested, state, grouped), "plan choice")
    return t


def populations(stream, bitmap, totals):
    for read, skipped in totals:
        need(stream[read] == bitmap[read] + bitmap[skipped], "different frame populations")


def pso(events, case):
    for t in events.values():
        if t["state"] != "admitted":
            continue
        c = t["counts"]
        need([c["range_left_values"], c["range_right_values"]] == case["reviewers"]
             and c["sip_selected_rows"] == max(case["review_rows"])
             and c["sip_total_rows"] == sum(case["review_rows"]) and c["sip_build_rows"] == 285000
             and c["out"] == case["expected"][0], "group inputs")
        need(0 < c["sip_mask_words"]*24 <= c["sip_mask_reserved"] and c["sip_tile_reserved"] > 0
             and min(c["blocks_read"], c["frame_bytes"]) > 0, "unpaid PSO work")
    if [events[k]["state"] for k in B_ARMS] != ["off", "admitted", "admitted"]:
        return dict(state="no_matched_admission")
    a, b = (events[k]["counts"] for k in ("stream", "bitmap"))
    need(all(a[k] == b[k] for k in ("sip_build_rows", "sip_mask_words", "sip_mask_reserved",
                                    "sip_tile_reserved", "out")), "mask comparability")
    populations(a, b, BLOCKS)
    return dict(state="pruned" if b["blocks_skipped"] else "no_skips", total_blocks=a["blocks_read"],
                total_bytes=a["frame_bytes"], key_decode_calls_avoided=a["blocks_read"]-b["blocks_read"],
                key_bytes_avoided=b["frame_bytes_skipped"])


def pos(events, relations):
    for t in events.values():
        if t["state"] != "projected":
            continue
        c = t["counts"]
        need((c["sip_seed_rows"], c["sip_filter_rows"], c["out"]) ==
             (relations["likes"], relations["label"], relations["eligible_likes"]), "triangle cardinality")
        for blocks, size, refs in zip(*POS):
            need(c[refs] <= c[blocks] and 22*c[refs] <= c[size], "invalid reference charge")
        refs, n, size = c["pos_refs_read"], c["osp_frames_read"], c["osp_bytes_read"]
        need(refs <= n <= 2*refs and size >= n and bool(n) == bool(size), "invalid donor charge")
    decisions = {k: v["reason"] or v["state"] for k, v in events.items()}
    if any(events[k]["state"] != "projected" for k in ("stream", "bitmap")):
        return dict(state="no_projected_pair", decisions=decisions)
    need(events["closed"]["state"] == "declined" and events["closed"]["reason"] == "blocks_unavailable",
         "missing closed control")
    a, b = (events[k]["counts"] for k in ("stream", "bitmap"))
    populations(a, b, POS)
    refs = b["pos_refs_skipped"]
    frames = a["osp_frames_read"] - b["osp_frames_read"]
    saved = a["osp_bytes_read"] - b["osp_bytes_read"]
    need(refs <= frames <= 2*refs and (saved > 0 if refs else saved == 0), "donor delta")
    dec = {k: c["blocks_read"]-c["pos_refs_read"]+c["osp_frames_read"] for k, c in (("stream", a), ("bitmap", b))}
    return dict(state="donors_avoided" if refs else "no_donors_avoided", decisions=decisions,
                osp_bytes_avoided=saved, osp_frames_avoided=frames, pos_bytes_avoided=b["frame_bytes_skipped"],
                total_blocks=a["blocks_read"], skipped=b["blocks_skipped"], total_references=a["pos_refs_read"],
                skipped_references=refs, decode_calls=dec, decode_calls_avoided=dec["stream"]-dec["bitmap"])



def grouped(info, cells):
    fields(info, ("source_sha256", "triples", "layout", "memory_mib", "cache_mib", "cases"))
    need((info["source_sha256"], info["triples"], info["layout"], info["memory_mib"], info["cache_mib"])
         == (B_SOURCE, 10102032, "RDFIDX07", 1024, 128), "BSBM graph or limits")
    fields(info["cases"], PROFILES)
    result = {}
    for p, case in info["cases"].items():
        fields(case, ("expected", "jena", "degree", "reviewers", "review_rows"))
        bag(case["expected"])
        bag(case["jena"])
        need(case["jena"] == case["expected"] and case["expected"][0] > 0, "BSBM oracle")
        for name in ("degree", "reviewers", "review_rows"):
            need(type(case[name]) is list and len(case[name]) == 2, "review sides")
        for i, hist in enumerate(case["degree"]):
            need(type(hist) is dict and all(re.fullmatch("[1-9][0-9]{0,5}", k) for k in hist), "histogram")
            need(sum(count(n, 1) for n in hist.values()) == count(case["reviewers"][i], 1)
                 and sum(int(k)*n for k, n in hist.items()) == count(case["review_rows"][i], 1), "review totals")
        events = {}
        for m in MODES:
            for arm in B_ARMS:
                key = f"bsbm/{p}/{m}/{arm}"
                t = slot(cells[key], key, case["expected"])
                need(events.setdefault(arm, t) == t, "interface marker drift")
        result[p] = dict(pso(events, case), answer_rows=case["expected"][0], review_rows=case["review_rows"],
                         decisions=[events[k]["state"] for k in B_ARMS])
    need(info["cases"]["clustered"]["degree"] == info["cases"]["dispersed"]["degree"], "different cohorts")
    x, y = (result[k] for k in PROFILES)
    status = "no_matched_admission"
    if all(c["state"] != status for c in (x, y)):
        need((x["total_blocks"], x["total_bytes"]) == (y["total_blocks"], y["total_bytes"]), "different PSO")
        status = "verified_contrast" if x["key_decode_calls_avoided"] > y["key_decode_calls_avoided"] else "no_contrast"
    return dict(answers=12, required=12, jena=2, explains=6, explain_required=6,
                cases=result, result=status, plan_evidence="http+traces")


def projected(info, cells):
    fields(info, ("graphs", "expected", "jena", "distinct_users"))
    fields(info["graphs"], GRAPHS)
    fields(info["expected"], QUERIES)
    for b in (*info["expected"].values(), info["jena"]):
        bag(b)
    rows = info["expected"]["derived"][0]
    need(info["jena"] == info["expected"]["L3"] and count(info["distinct_users"]) <= rows, "WatDiv oracle")
    summary = {}
    for graph in GRAPHS:
        data = info["graphs"][graph]
        fields(data, ("source_sha256", "layout", "triples", "relations"))
        fingerprint(data["source_sha256"])
        need(data["layout"] in ("RDFPOS01", "RDFPOS02", "RDFPOS03"), "wrong POS header")
        r = data["relations"]
        fields(r, RELATIONS)
        for value in r.values():
            count(value)
        need(r["eligible_likes"] <= r["likes"], "likes count")
        if graph == "full":
            need(data["source_sha256"] == W_SOURCE and data["triples"] == 10914314, "full WatDiv")
        else:
            reference = info["graphs"]["full"]["relations"]
            need(data["source_sha256"] != W_SOURCE and count(data["triples"], 1) == sum(r[k] for k in RELATIONS[:4])
                 and all(r[k] == reference[k] for k in ("eligible_likes", "label", "subscribers"))
                 and all(r[k] <= reference[k] for k in ("likes", "friendOf")), "diagnostic slice")
        for q in QUERIES:
            events = {}
            for arm in W_ARMS:
                key = f"watdiv/{graph}/{q}/{arm}"
                events[arm] = slot(cells[key], key, info["expected"][q])
            if q == "derived":
                summary[graph] = pos(events, r)
    return dict(answers=16, required=16, explains=16, explain_required=16, graphs=summary,
                derived_rows=rows, derived_distinct_users=info["distinct_users"])


def reviewed_bytes(b, w):
    return "".join(json.dumps({name: view}, sort_keys=True) + "\n"
                   for name, view in (("bsbm", b), ("watdiv", w))).encode()


def summarize(doc):
    fields(doc, ("format", "inputs", "scripts", "workers", "status", "issue", "bsbm", "watdiv", "cells"))
    need(doc["format"] == FORMAT and doc["workers"] == BINS, "packet or binary identity")
    fields(doc["scripts"], SCRIPTS)
    for sha in doc["scripts"].values():
        fingerprint(sha)
    hashes = doc["inputs"]
    fields(hashes, inventory())
    missing = sorted(k for k, v in hashes.items() if v is None)
    for sha in hashes.values():
        if sha is not None:
            fingerprint(sha)
    cells = doc["cells"]
    fields(cells, roster())
    report = dict(format="sip-reduction-v1", packet_sha256=digest(encode(doc)), status=doc["status"],
                  scheduled_answers=len(cells), scheduled_plans=sum(roster().values()), missing_inputs=missing)
    if doc["status"] == "unverified":
        need(doc["issue"] in {"missing_input", "wrong_pin", "raw_audit", "review_drift", "projection"},
             "unknown audit issue")
        need(doc["bsbm"] is None and doc["watdiv"] is None, "untrusted comparison")
        need(all(s in FAILURES | {"ok"} for s in cells.values()), "untrusted slot")
        return dict(report, issue=doc["issue"], recorded_only=Counter(cells.values()),
                    verified_answers=0, verified_plans=0)
    need(doc["status"] == "verified" and not missing and doc["issue"] is None, "incomplete evidence")
    need(all(hashes[k] == v for k, v in PINS.items()), "raw evidence pin")
    b = grouped(doc["bsbm"], cells)
    w = projected(doc["watdiv"], cells)
    need(digest(reviewed_bytes(b, w)) == PINS["review"], "different two-line review")
    views = {}
    for label in ("bsbm", "watdiv/full", "watdiv/slice"):
        selected = [c for k, c in cells.items() if k.startswith(label + "/")]
        plans = [c["plan"] for c in selected if c["plan"] is not None]
        views[label] = dict(answers=len(selected), plans=len(plans), states=Counter(c["trace"]["state"] for c in selected),
                            choices=Counter(p["executed"] or "off" for p in plans))
    return dict(report, verified_answers=sum(x["answers"] for x in views.values()),
                verified_plans=sum(x["plans"] for x in views.values()), populations=views, bsbm=b, watdiv=w)


def verify(raw, pin):
    fingerprint(pin)
    need(digest(raw) == pin, "packet digest")
    doc = json.loads(raw)
    need(encode(doc) == raw, "noncanonical or duplicate JSON fields")
    return summarize(doc)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("packet", type=Path)
    cli.add_argument("--sha256", required=True, help="independently recorded packet digest")
    cli.add_argument("--check", type=Path)
    args = cli.parse_args()
    report = verify(args.packet.read_bytes(), args.sha256)
    if args.check:
        need(args.check.read_bytes() == encode(report), "summary drift")
    else:
        print(encode(report).decode(), end="")
    return int(report["status"] != "verified")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, KeyError, OSError, IndexError, AttributeError) as error:
        print("Rejected SIP packet —", str(error) if type(error) is ValueError else type(error).__name__, file=sys.stderr)
        sys.exit(2)
