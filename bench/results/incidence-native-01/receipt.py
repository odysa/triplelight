"""Normalize only completed native JSONL and TLRECT02 TSV receipts."""
from hashlib import sha256
import json
import struct

from reference import WIDTH, identity, need, prove_certificate

NATIVE = {"A": "A-production", "B": "B-independent"}
RECT = {"dual-stars-plain": ("dual-stars", "plain"), "dual-stars-auto": ("dual-stars", "auto"),
        "forward-auto": ("forward", "auto"), "reverse-auto": ("reverse", "auto"),
        "dual-stars-unit": ("dual-stars", "unit"), "stars-auto": ("stars", "auto")}
ORDERS = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")
MODES = ("scan", "jump", "view")


def records(log, arm):
    def parse(line):
        if arm in NATIVE:
            return json.loads(line)
        stage, *fields = line.split("\t")
        row = {"stage": stage}
        for field in fields:
            key, v = field.split("=", 1)
            need(key not in row, "duplicate field")
            row[key] = int(v) if v.isdecimal() else v
        return row
    return [parse(line) for line in log.read_text(encoding="utf-8").splitlines()]


def numbers(row, names):
    for key in names.split():
        need(type(row[key]) is int and row[key] >= 0, f"invalid {key}")


def v5(path, arm, n, b):
    size = path.stat().st_size
    k = 4 if arm == "A" else 6
    directory = 36 * ((n+255)//256)
    need(b["engine"] == NATIVE[arm] and b["input_rows"] == n, "native builder identity")
    need(b["bytes"] == size and b["framing"] == 96+56*k and b["navigation"] == k*directory,
         "V5 framing or directory")
    need(sum(b[c] for c in ("framing", "navigation", "payload", "replicas")) == size,
         "V5 split")
    with path.open("rb") as f:
        h = f.read(64)
        need(h[:8] == b"TLABC01" + arm.encode() and sha256(h).digest() == f.read(32), "V5 envelope")
        lengths = struct.unpack_from("<6Q", h, 16)
        for order, length in zip(ORDERS, lengths, strict=True):
            if arm == "A" and order in ("SOP", "OPS"):
                need(length == 0, "unexpected stored order")
            else:
                need(length >= 56 + directory, "truncated V5 file")
                need(f.read(24) == struct.pack("<8sQQ", b"RDFIDX05", n, 256), "V5 header")
                f.seek(length-24, 1)
        need(f.tell() == size and b["payload"] == lengths[0] - directory - 56, "V5 boundaries")
    return dict(bundle_bytes=size, v5_bytes=size-96, physical_orders=k, envelope_bytes=96,
                headers=56*k, navigation=b["navigation"], payload=b["payload"], replicas=b["replicas"],
                **{order+"_bytes": length for order, length in zip(ORDERS, lengths, strict=True)})


def build(rows, path, arm, case):
    n = case["rows"]
    b = rows[0]
    need(b["stage"] == "build", "builder stage")
    if arm in NATIVE:
        need(len(rows) == 1, "native builder output length")
        numbers(b, "load_ns build_ns persist_ns load_through_sync_ns")
        inventory = v5(path, arm, n, b)
        timings = [b[k] for k in ("load_ns", "build_ns", "persist_ns", "load_through_sync_ns")]
        need(sum(timings[:3]) <= timings[-1], "native build clocks")
        detail = None
    else:
        layout, codec = RECT[arm]
        need(len(rows) == 2 and (b["layout"], b["codec"]) == (layout, codec), "layout or codec")
        numbers(b, "read_ns construct_ns write_sync_ns total_ns")
        timings = [b[k] for k in ("read_ns", "construct_ns", "write_sync_ns", "total_ns")]
        need(sum(timings[:3]) == timings[-1], "rectangle build clocks")
        size = path.stat().st_size
        d = detail = rows[1]
        n_predicates = len(set(case["predicates"]))
        numbers(d, "rows predicates groups members bytes headers navigation incidence")
        need(d["stage"] == "image" and d["rows"] == n and d["predicates"] == n_predicates,
             "rectangle input identity")
        with path.open("rb") as f:
            need(f.read(24) == struct.pack("<8sQQ", b"TLRECT02", n_predicates, n), "rectangle header")
        need(d["bytes"] == d["headers"] + d["navigation"] + d["incidence"] == size
             and d["headers"] == 24 + n_predicates*32, "rectangle split")
        mode = ("stars", "forward", "reverse", "dual-stars").index(layout)
        need(d["modes"] == ",".join(str(n_predicates if i == mode else 0) for i in range(4)),
             "unexpected physical layout")
        inventory = {k: d[k] for k in ("headers", "navigation", "incidence", "members", "groups", "modes")}
    digest = identity(path)
    need(timings[-1] > 0, "zero build time")
    return {"file": digest, "description": detail, "storage": dict(
        **inventory, bytes=digest["bytes"], bytes_per_triple=digest["bytes"]/n,
        read_ns=timings[0], construct_ns=timings[1], write_sync_ns=timings[2],
        total_ns=timings[3], ingest_rows_s=n*1e9/timings[3],
        **({"v5_bytes_per_triple": inventory["v5_bytes"]/n} if arm in NATIVE else {}))}


def validate_call(r, mode, i, arm, case):
    need((r["stage"], r["strategy"], r["trial"]) == ("pair", mode, i), "mode or trial")
    numbers(r, "answer centers largest steps covered used allocated total_ns")
    need((r["answer"], r["centers"], r["largest"]) ==
         (case["count"], case["centers"], case["largest"]), "wrong count or group statistics")
    if arm in NATIVE:
        numbers(r, "scratch probes batch_rows")
        need(r["covered"] == case["entries"] and r["scratch"] <= 262144, "native factors")
    need(2*r["centers"] <= r["covered"] <= case["entries"], "factor slots")
    expected = r["centers"] * (24 if arm in NATIVE else 40) if mode == "view" else 0
    need(r["used"] == expected and r["allocated"] >= expected, "view footprint")


def check(name, rows, folder, arm, case, image):
    if name == "build":
        return build(rows, folder.parent/"image", arm, case)
    need(rows[0]["stage"] == "open", "missing open receipt")
    if arm in NATIVE:
        need(rows[0]["engine"] == NATIVE[arm], "wrong native arm")
        elapsed = rows[0]["open_ns"]
        tail = rows[1:]
    else:
        need(rows[1] == image["description"], "image changed across processes")
        elapsed = rows[0]["validated_ns"]
        tail = rows[2:]
    need(type(elapsed) is int and elapsed >= 0, "open time")
    result = {"open_ns": elapsed}
    if name == "verify":
        need(tail == [dict(stage="verified", rank=i, rows=case["rows"]) for i in range(6)],
             "incomplete six-order proof")
    elif name in ORDERS:
        need(len(tail) == 1 and tail[0]["stage"] == "scan" and tail[0]["rows"] == case["rows"]
             and tail[0]["order"] == name, "ordered scan")
        if name == "SPO":
            result["spo"] = identity(folder/"proof.spo")
            need(result["spo"] == case["source"], "SPO digest differs")
    elif name in (*MODES, "probe"):
        need(len(tail) == 4, "expected first call plus three repeats")
        for i, row in enumerate(tail):
            validate_call(row, name, i, arm, case)
    else:
        validate_call(tail[0], "view", 0, arm, case)
        if name == "cert":
            need(len(tail) == 2 and tail[1]["stage"] == "cert", "missing certificate")
            numbers(tail[1], "ns scratch")
            result.update(prove_certificate(folder/"answer.le", case))
        elif name == "pages":
            need(len(tail) == 8, "seven pages required")
            result["pages"] = []
            for i, r in enumerate(tail[1:]):
                at = case["offsets"][i]
                n = min(WIDTH, max(0, case["count"]-at))
                need((r["stage"], r["index"], r["limit"], r["offset"], r["rows"]) ==
                     ("page", i, WIDTH, at, n), "page bounds")
                numbers(r, "ns scratch")
                file = identity(folder/f"{i}.le")
                need(file == case["pages"][i] and file["bytes"] == n*24, "page SHA-256 or length")
                result["pages"].append(file)
        else:
            raise ValueError("unexpected stage")
    return result
