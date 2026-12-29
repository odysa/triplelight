"""Rebuild the registered roster and verify normalized dispatch, trace, wire and clock receipts."""
from collections import Counter
import csv
import gzip
import io
import json
import re

from oracle import BASES, MEASUREMENTS, canonical, digest, pack, verify_manifest


PIN = "b910e99f07000b22ac10bd5ae7a02a65dc2af997456c6225e0e9f3f5a45da9a3"
APIS = ("ids", "http")
ARMS = "ARCS"
SECTIONS = ("random", "stress", "fresh", "cross")
BLOCKS = range(12)
ACTIONS = dict(ordinary=272, rank=360, recover=272, fallback=148, inactive=36)


def tsv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def load(name):
    return json.loads((MEASUREMENTS / name).read_bytes())


def admit():
    verify_manifest(MEASUREMENTS, PIN, "RECORD.sha256")
    index = load("index.json")
    assert index["study"] == load("intent.json")["study"] == "rank-recovery-339-v1"
    assert load("intent.json")["arms"] == dict(A="ordinary", R="page-rank", C="page-recover", S="page-recover")
    assert digest((MEASUREMENTS / "intent.json").read_bytes()) == index["kit"]["intent.json"]
    assert index["pins"]["plan"] == "207abaf61cb23123f5992a3d63793f048b1f62691d02dfb0f8ed7c4efbb281e5"
    assert index["pins"]["report"] == digest((MEASUREMENTS / "report.json").read_bytes())
    assert index["stage_errors"] == {k: [] for k in ("plan", "diagnostic", "timed", "report")}
    assert index["stage_exits"] == {k: 0 for k in (*index["stage_errors"], "check")}
    assert index["gate_calls"] == 1088 and index["graph_exit"] == 0
    assert index["registered_slots"] == dict(diagnostic=8, timed=96)
    assert index["common_boot"] is True and 0 < index["budget_ns"] <= 550 * 10**9
    assert index["requested_cache_mib"] == 128 and index["requested_rayon"] == 1
    return index


def roster(refs):
    orders = {-1: sorted(refs)}
    timed = {k for k in refs if k.split("-")[0] in SECTIONS}
    assert len(timed) == 48
    # Interleave steps +1, -1, +2, -2, ... around the base. Rotate the four panels.
    offsets = [0] + [x for d in range(1, 6) for x in (d, -d)] + [6]
    quarters = ("0123", "1230", "2301", "0312", "3021", "2103")
    for q in range(6):
        family = [BASES[(q + d) % 12] for d in offsets]
        order = [f"{SECTIONS[(int(quarter) + BASES.index(name)) % 4]}-{name}"
                 for quarter in quarters[q] for name in family]
        assert set(order) == timed
        orders[2*q], orders[2*q + 1] = order, order[::-1]
    for key in timed:
        places = [orders[i].index(key) for i in BLOCKS]
        assert sorted(i % 12 for i in places) == list(BLOCKS)
        assert Counter(i // 12 for i in places) == dict.fromkeys(range(4), 3)
    return orders


def jobs(orders):
    schedule = {"ids": ("ARCS", "SRCA", "CSRA", "CASR", "SACR", "RASC"),
                "http": ("ACSR", "RCSA", "ASRC", "SRAC", "SCAR", "CRAS")}
    for block in orders:
        q, flip = divmod(max(0, block), 2)
        lead = APIS[q % 2]
        for a in (0, 1):
            api = APIS[(q + a) % 2]
            direction = schedule[api][q]
            perm = direction[::-1] if flip else direction
            for pos, arm in enumerate(perm):
                slot = max(0, block) * 8 + a * 4 + pos
                yield dict(api=api, arm=arm, block=block, lead=lead, position=pos, tag=f"slot-{slot:03d}")


def metadata(job, order):
    env = dict(PATH="/bin:/usr/bin", LANG="C", RAYON_NUM_THREADS="1", BENCH_CACHE_MIB="128")
    if job["arm"] in "RCS":
        rank = "page-rank" if job["arm"] == "R" else "page-recover"
        env.update(TL_ORDERED_PROJECT="1", TL_GROUP_PROJECT=rank, TL_BRIDGE="bits-few")
    if job["block"] < 0:
        env.update(TL_BRIDGE_TRACE="1", TL_ORDERED_PROJECT_TRACE="1")
    return digest(pack(dict(job=job, env=env, order=order)))


def session(w, job, order, prev, budget):
    assert pack({k: w[k] for k in job}) == pack(job)
    assert w["phase"] == ("diagnostic" if job["block"] < 0 else "timed")
    assert w["metadata_sha256"] == metadata(job, order)
    assert w["samples"] == 2 * len(order)
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:ns|µs|us|ms|s)", w["ready"])
    assert w["disk_ok"] is True and w["exit"] == (0 if job["api"] == "ids" else -15)
    for k in ("dispatch_ns", "start_ns", "wall_ns", "registered_offset_ns", "remaining_ns", "peak_bytes"):
        assert type(w[k]) is int and w[k] >= 0
    assert w["peak_bytes"] > 0 and 0 < w["wall_ns"] <= 90 * 10**9
    assert w["sys_s"] >= 0 and w["user_s"] >= 0
    assert w["registered_offset_ns"] + w["remaining_ns"] == budget
    assert prev < w["dispatch_ns"] <= w["start_ns"]
    end = w["start_ns"] + w["wall_ns"]
    assert end - w["dispatch_ns"] < w["remaining_ns"]
    return end


def response(raw, ids, ordinal, key, ref):
    call = json.loads(raw)
    ns, drop = call["ns"], call["drop_ns"]
    assert type(ns) is int and ns > 0 and type(drop) is int and drop >= 0
    assert ids or drop == 0
    expected = dict(key=key, ordinal=ordinal, ok=True, ns=ns, drop_ns=drop,
                    size=ref["body_bytes"], sha256=ref["body_sha256"],
                    rows=ref["rows"] if ids else None, code=None if ids else 200,
                    media=None if ids else "application/sparql-results+json")
    assert pack(expected) == raw, (key, ordinal)
    return ns, drop


def process(refs, w, job, order, samples, markers):
    assert digest(b"".join(samples)) == w["samples_sha256"]
    diag, ids, ordinary = job["block"] < 0, job["api"] == "ids", job["arm"] == "A"
    stdout, calls = bytearray(), []
    count = 0
    for i, (key, raw) in enumerate(zip(order * 2, samples, strict=True)):
        sweep, position = divmod(i, len(order))
        ref = refs[key]
        ns, drop = response(raw, ids, i, key, ref)
        if ids:
            stdout.extend(f"{position} {sweep} {ref['rows']} {ns} {drop}\n".encode())
        action = "ordinary" if ordinary else ref["route"]
        trace = ref["markers"] if diag and not ordinary else []
        if job["arm"] == "R" and action == "recover":
            action = "fallback"
            if diag:
                trace = [trace[0], "PAGE336 fallback"]
        for line in trace:
            markers.append(dict(phase=w["phase"], tag=job["tag"], index=count, line=line))
            count += 1
        fields = {k: v for k, v in ref.items() if k not in ("query", "markers", "body_sha256")}
        calls.append(dict(**job, sweep=sweep, ordinal=i, key=key, case_position=position,
                          predicted_action=action, observed_action=action if diag else "", **fields,
                          ns=ns, drop_ns=drop, markers=canonical(trace)))
    assert digest(stdout) == w["stdout_sha256"] and w["trace_count"] == count
    query = sum(c["ns"] for c in calls)
    drop = sum(c["drop_ns"] for c in calls)
    assert query + drop <= w["wall_ns"]
    wait = {k: w[k] for k in ("exit", "peak_bytes", "sys_s", "user_s", "wall_ns")}
    worker = dict(**job, **wait, calls=len(calls), query_ns=query, drop_ns=drop,
                  serial_qps=round(len(calls)*1e9 / query, 2),
                  worker_qps=round(len(calls)*1e9 / w["wall_ns"], 2))
    return calls, worker


def verify(index, refs, sessions, stream, traces):
    orders = roster(refs)
    assert digest(pack(list(orders.values()))) == index["registered_order_sha256"]
    assert digest(stream) == index["samples_sha256"]
    lines = stream.splitlines(keepends=True)
    assert len(lines) == 1088 + 9216 and len(sessions) == 104 and sessions[0]["dispatch_ns"] == 0
    out = dict(diagnostic=[], timed=[], diagnostic_workers=[], workers=[])
    markers = []
    offset, prev = 0, -1
    for w, job in zip(sessions, jobs(orders), strict=True):
        order = orders[job["block"]]
        prev = session(w, job, order, prev, index["budget_ns"])
        end = offset + w["samples"]
        calls, worker = process(refs, w, job, order, lines[offset:end], markers)
        offset = end
        out[w["phase"]].extend(calls)
        out["diagnostic_workers" if job["block"] < 0 else "workers"].append(worker)
    assert len(markers) == 1548 and tsv(markers) == traces
    assert offset == len(lines) and len(out["diagnostic"]) == 1088 and len(out["timed"]) == 9216
    assert Counter(c["observed_action"] for c in out["diagnostic"]) == ACTIONS
    assert Counter(c["predicted_action"] for c in out["timed"]) == {
        "ordinary": 2304, "rank": 3168, "recover": 2496, "fallback": 1248}
    return out


def receipts():
    return (list(map(json.loads, (MEASUREMENTS / "sessions.jsonl").read_bytes().splitlines())),
            gzip.decompress((MEASUREMENTS / "calls.jsonl.gz").read_bytes()),
            (MEASUREMENTS / "markers.tsv").read_bytes())
