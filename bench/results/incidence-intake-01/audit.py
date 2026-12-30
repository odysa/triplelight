"""Gate numeric summaries against sealed components, without opening a database."""
import ast
import re
import facts as f
from facts import need, nat, same
import meter


def required(slot):
    writer, transport = f.SCHEDULE[slot]
    expected = {"ATTEMPT", "before.txt"}
    expected.update(d+"."+ext for d in f.DRIVERS if d != "readback" or writer == "held"
                    for ext in ("rc", "log", "err"))
    native = ("SEAL programs.txt codes.json plan.json construction.json build.json build.tsv "
              "producer.stderr writer.stdout writer.stderr summary.json").split()
    if transport == "file":
        native.extend("map.json map.tsv dictionary.stdout dictionary.stderr".split())
    expected.update(f.RECORD+k for k in native)
    if writer == "held":
        expected.update(k for k in f.KNOWN if k.startswith("check/"))
    return expected


def attestation(slot, blobs, marks):
    names = required(slot)
    need(set(marks) in (names, names | {"duplicates.json"}), "unexpected metadata set")
    need(set(blobs) == set(marks)-{"check/streams.tsv"}, "unexpected published files")
    need(all(f.sha(raw) == marks[name] for name, raw in blobs.items()), "changed blob")
    if slot in f.SEEN:
        need(marks["ATTEMPT"] == f.SEEN[slot], "initial attestation drift")
    root = {k: v for k, v in marks.items() if "/" not in k and k not in ("ATTEMPT", "duplicates.json")}
    root[f.RECORD+"SEAL"] = marks[f.RECORD+"SEAL"]
    need(f.manifest(blobs["ATTEMPT"]) == root, "attempt commitments")
    need(re.fullmatch(rb"[0-9]+(?:\.[0-9]+)?\n", blobs["before.txt"]), "unreviewed setup field")
    raw = {key[len(f.RECORD):]: val for key, val in blobs.items() if key.startswith(f.RECORD)}
    expected = {k: f.sha(v) for k, v in raw.items() if k != "SEAL"}
    need(f.manifest(raw["SEAL"]) == expected, "native commitments")
    for d in f.DRIVERS:
        if d+".rc" in blobs:
            need(blobs[d+".rc"] == b"0\n" and blobs[d+".err"] == b"", "driver status")
    need(blobs["audit12.log"] == blobs["audit14.log"] == raw["summary.json"], "audit replay")
    return raw


def setup(raw, writer, transport):
    need(f.sha(raw["programs.txt"]) == f.PROGRAMS[writer], "binary manifest")
    entries = f.manifest(raw["programs.txt"])
    tools = {k: entries[k] for k in ("hdt-pso", "triplelight-import-hdt", "rect" if writer == "seg" else "held")}
    plan = f.parse(raw["plan.json"])
    minimum = (14 if writer == "seg" else 12) << 30
    free = nat(plan["initial_free_B"])
    fixed = dict(version=f.VERSION[writer], mode=transport, kit=f.KIT[writer], reference=f.REFERENCE,
                 rows=f.N, hdt_sha256=f.HDT, binary_manifest=f.PROGRAMS[writer], programs=tools,
                 platform="darwin", initial_free_B=free, minimum_free_B=minimum, cpu_count=10,
                 python="3.12.12", machine="arm64", kernel="27.0.0")
    need(free >= minimum and raw["plan.json"] == f.encode(fixed), "launch plan")
    need(f.sha(raw["codes.json"]) == f.MAP, "derived variant identity")


def payload(writer, transport):
    sizes = {"image."+writer: f.IMAGE[writer], "dictionary.unified": f.DICT}
    if transport == "file":
        sizes["codes.u64le"] = f.CODES
    return {k: dict(size=v, sha256=f.SHAS[k]) for k, v in sizes.items()}


def clone_note(blobs, writer, transport):
    if "duplicates.json" not in blobs:
        return
    outputs = {}
    for name, meta in payload(writer, transport).items():
        key = name if name.startswith("image.") else "map/"+name
        link = None if name == "codes.u64le" else "db/"+name.replace("image.", "graph.")
        outputs[key] = dict(bytes=meta["size"], link=link, sha256=meta["sha256"])
    expected = dict(attestation=f.sha(blobs["ATTEMPT"]), outputs=outputs,
                    receipt=f.sha(blobs[f.RECORD+"SEAL"]),
                    treatment="reclaimed temporary files after byte comparison and independent clone readback")
    same(f.parse(blobs["duplicates.json"]), expected, "clone attestation")


def readback(blobs, marks):
    receipt, inputs = blobs["check/emit.json"], blobs["check/input.json"]
    orders, verified = blobs["check/orders.json"], blobs["check/verified.json"]
    need(f.sha(inputs) == f.READBACK and f.sha(orders) == f.ORDER_RECEIPT and
         marks["check/streams.tsv"] == f.STREAMS and not blobs["check/emit.err"], "readback files")
    same(f.parse(orders), f.ORDERS | dict(bytes_per_order=f.N*24, predicates=f.P, rows=f.N), "orders")
    info = f.parse(receipt)
    same(info, dict(exit=0, system="darwin", rss_bytes=nat(info["rss_bytes"], True)), "readback status")
    hashes = {k: marks["check/"+k] for k in ("orders.json", "streams.tsv", "emit.err")}
    same(f.parse(verified), dict(hashes=hashes, input=f.sha(inputs), orders=f.ORDERS, receipt=f.sha(receipt)),
         "readback chain")
    need(blobs["readback.log"] == (f.sha(verified)+"\n").encode(), "readback attestation")


def driver(lines, transport, wall, phases, raw):
    lines = lines.decode("ascii").splitlines(keepends=True)
    need(len(lines) == 2*len(phases)+2, "driver log length")
    for i, label in enumerate(phases):
        need(lines[2*i] == label+" start\n" and lines[2*i+1].startswith(label+" "), "phase order")
        text = lines[2*i+1].removeprefix(label+" ")
        values = ast.literal_eval(text)
        need(repr(values)+"\n" == text and f.encode(values) == raw[label+".json"], "phase log")
    need(lines[-2] == "record/SEAL "+f.sha(raw["SEAL"])+"\n", "logged seal")
    need(lines[-1] == f"ready {transport} {wall} ns {f.N*10**9/wall} rows/s\n", "reported rate")


def summary(raw, writer, transport, wall, phases, peak):
    logged = f.parse(raw["summary.json"])
    historical = logged["historical"]
    need(f.sha(f.encode(historical)) == f.HISTORY, "prior identity")
    for axis, mark in f.ORDERS.items():
        same(historical["streams"][axis], dict(bytes=f.N*24, sha256=mark), "historical orders")
    expected = dict(mode=transport, rows=f.N, wall_ns=wall, rows_per_s=f.N*10**9/wall,
                    payload=payload(writer, transport), phases=phases, sampled_max_B=peak,
                    importer_exit="wait4" if transport == "file" else "inferred zero from producer admission",
                    historical=historical)
    if writer == "held":
        forecast = logged["writer_expectation"]
        need(f.sha(f.encode(forecast)) == f.FORECAST, "writer projection")
        expected.update(numeric_saved_B=f.IMAGE["seg"]-f.IMAGE["held"], writer_expectation=forecast,
                        stream_proof="exact HELD archive and paired dictionary match historical bytes")
    else:
        expected.update(same_rect=True, stream_proof="identical SEG bytes under historical reader",
                        historical_time_over_current=historical["wall_ns"]/wall,
                        historical_peak_minus_current_logical_B=historical["sampled_max_B"][1]-peak["logical_B"])
    need(f.encode(expected) == raw["summary.json"], "summary disagreement")


def accepted(slot, blobs, marks):
    writer, transport = f.SCHEDULE[slot]
    raw = attestation(slot, blobs, marks)
    setup(raw, writer, transport)
    if writer == "held":
        readback(blobs, marks)
    clone_note(blobs, writer, transport)
    clocks, preflight, writer_elapsed = meter.producer(raw, writer, transport)
    wall, phases, peak, terminal = meter.account(raw, writer, transport)
    driver(blobs["build.log"], transport, wall, phases, raw)
    summary(raw, writer, transport, wall, phases, peak)
    build = phases["build"]
    need(clocks["wall_ns"] <= build["usage"]["producer"]["done_ns"], "producer clock enclosure")
    if writer_elapsed is not None:
        need(writer_elapsed <= build["usage"]["writer"]["done_ns"], "writer clock enclosure")
    metrics = meter.metrics(slot, wall, phases, peak, terminal, clocks, preflight, writer_elapsed)
    return dict(metrics=metrics, phases=phases, terminal=terminal)
