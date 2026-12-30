"""Canonical compact receipt set. Rejection records never carry raw diagnostics."""
import gzip
import io
import re

import audit
import facts as f
from facts import need

STATUSES = {"accepted", "failed", "unobserved", "incomplete", "invalid"}
OMIT = "check/streams.tsv"


def exits(blobs):
    values = {}
    for job in f.DRIVERS:
        raw = blobs.get(job+".rc", b"")
        values[job] = int(raw) if re.fullmatch(rb"(?:0|-?[1-9][0-9]{0,3})\n", raw) else None
    return values


def classify(slot, files, codes):
    if not files:
        return "unobserved"
    if f.RECORD+"failure.json" in files or any(x not in (None, 0) for x in codes.values()):
        return "failed"
    if not audit.required(slot) <= files.keys():
        return "incomplete"
    return "accepted"


def add(slot, blobs, stream_pin, objects):
    marks = {k: f.sha(data) for k, data in blobs.items()}
    if stream_pin is not None:
        marks[OMIT] = stream_pin
    codes = exits(blobs)
    status = classify(slot, marks, codes)
    if status == "accepted":
        # A malformed success never enters the measured set. Publish a fixed
        # category and hashes only, keeping the complete diagnostic private.
        try:
            audit.accepted(slot, blobs, marks)
        except (ValueError, KeyError, SyntaxError, TypeError, ArithmeticError, IndexError):
            status = "invalid"
        else:
            for key, data in blobs.items():
                objects[marks[key]] = data.decode("ascii")
    return dict(slot=slot, status=status, files=marks, codes=codes)


def pack(objects):
    return gzip.compress(f.encode(objects), compresslevel=6, mtime=0)


def unpack(raw):
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as data:
        decoded = data.read((32 << 20)+1)
    need(len(decoded) <= 32 << 20, "oversized receipts")
    objects = f.parse(decoded)
    need(f.encode(objects) == decoded and type(objects) is dict, "noncanonical receipts")
    return objects


def recover(item, objects):
    return {k: objects[v].encode("ascii") for k, v in item["files"].items() if k != OMIT}


def validate(bundle, objects):
    need(set(bundle) == {"version", "plan", "source", "slots"} and bundle["version"] == 1 and
         bundle["plan"] == f.PLAN and f.HEX.fullmatch(bundle["source"]), "binding")
    need(type(bundle["slots"]) is list and len(bundle["slots"]) == 8, "incomplete roster")
    needed, records = set(), []
    for slot, item in enumerate(bundle["slots"]):
        need(set(item) == {"slot", "status", "files", "codes"} and f.nat(item["slot"]) == slot,
             "roster order")
        files, codes, status = (item[k] for k in ("files", "codes", "status"))
        need(set(files) <= f.KNOWN and all(f.HEX.fullmatch(x) for x in files.values()), "receipt set")
        need(set(codes) == set(f.DRIVERS) and status in STATUSES, "status")
        for key, rc in codes.items():
            if rc is not None:
                need(type(rc) is int and -9999 <= rc <= 9999 and
                     files[key+".rc"] == f.sha(f"{rc}\n".encode()), "exit code commitment")
        auto = classify(slot, files, codes)
        need(status == auto or (auto == "accepted" and status == "invalid"), "status inconsistency")
        if status != "accepted":
            records.append(None)
            continue
        blobs = recover(item, objects)
        need(codes == exits(blobs), "accepted exit records")
        records.append(audit.accepted(slot, blobs, files))
        needed.update(files[name] for name in blobs)
    need(needed == set(objects), "unreferenced receipt")
    return records
