"""Rebuild the four all-point training images and check independent strict streams."""

import argparse
import json
import operator
import os
from pathlib import Path
import platform
import re
import resource
import struct
import subprocess
import tempfile

import native_points as model
from staircase import audit, campaign, REAL, total


HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent / "results" / "staircase" / "slots.jsonl"
HISTORY = "6104955553bba702a7752f4009563f58e4f149b7a30d72364a0e9544de553d58"
PIN = "ac5b37e530b54b30217545d0b83427135597aecd"
STAGES = ("plan", "reference", "native", "gate", "open", *model.ORDERS)
RECORD = struct.Struct("<3Q")
LIMIT = 16 << 20


def memory():
    units = 1 if platform.system() == "Darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * units


def protect():
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))


def existing():
    if audit.digest(BASE) != HISTORY:
        raise ValueError("control digest")
    _, *entries, _ = map(json.loads, BASE.read_text().splitlines())
    return {e["graph"]: e["call"]["counters"] for e in entries if e["toll"] == 0}


def meta(binary, oracle):
    scripts = (
        "transfer_points.py", "native_points.py", "reference_points.rs", "staircase.py",
        "head_pairs/audit.py", "head_pairs/campaign.py",
    )
    return dict(
        pin=PIN,
        worker=binary,
        oracle=oracle,
        scripts={name: audit.digest(HERE / name) for name in scripts},
        inputs={name: audit.PANELS[name][0] for name in REAL},
        prior=HISTORY,
    )


def invoke(entry, name, *args, feed=None):
    stage = entry[name] = {"start": campaign.now()}
    mac = platform.system() == "Darwin"
    cmd = ["/usr/bin/time", "-lp" if mac else "-v", *map(str, args)]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        preexec_fn=protect, env={**os.environ, "LC_ALL": "C"}, start_new_session=True,
    ) as child:
        try:
            raw, err = child.communicate(feed, timeout=campaign.TIMEOUT)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, 9)
            child.communicate()
            raise ValueError("timeout") from None
    stage["status"] = child.returncode
    if child.returncode:
        raise ValueError(f"{name} worker failed with status {child.returncode}")
    expr = rb"(\d+)\s+maximum resident set size" if mac else rb"Maximum resident set size \(kbytes\):\s*(\d+)"
    stage["rss"] = int(re.search(expr, err)[1]) * (1 if mac else 1024)
    if not 0 < stage["rss"] < audit.RSS:
        raise ValueError("resident guard")
    if name == "reference":
        return raw
    values = [field.split("=") for field in raw.decode().split()]
    bill = {k: int(v) for k, v in values}
    if len(values) != len(bill) or any(n < 0 for n in bill.values()):
        raise ValueError("worker counters")
    stage["bill"] = bill
    return bill


def source(rows, order):
    key = operator.itemgetter(*("spo".index(ch) for ch in order))
    ordered = sorted(map(key, rows))
    buf = bytearray(len(rows) * 24)
    for i, row in enumerate(ordered):
        RECORD.pack_into(buf, 24 * i, *row)
    return buf


def trial(args, graph, path, reference, record):
    raw = campaign.physical(args.sources, graph)
    if audit.digest(raw) != audit.PANELS[graph][0]:
        raise ValueError("input hash")
    rows = list(RECORD.iter_unpack(raw.read_bytes()))
    if any(r >= rows[i+1] for i, r in enumerate(rows[:-1])):
        raise ValueError("input order")
    n = len(rows)
    dims = (n, *(len({row[i] for row in rows}) for i in (0, 1)))
    record["dims"] = dims
    model.expect(reference["input"], rows=n, subjects=dims[1])
    v, d = model.ceiling(*dims)
    cases = record["cases"]
    invoke(cases, "plan", args.worker, "plan", *dims)
    expected = invoke(cases, "reference", args.oracle, raw)
    if len(expected) != total(reference["image"]) or len(expected) > LIMIT:
        raise ValueError("oracle bytes")
    campaign.check_space(path.parent)
    invoke(cases, "native", args.worker, "native", raw, "-", path, *dims, v, d, feed=source(rows, "pos"))
    if path.read_bytes() != expected:
        raise ValueError("different native and sorted images")
    record["image"] = audit.digest(path)
    size = len(expected)
    del expected
    for name in ("gate", "open", *model.ORDERS):
        campaign.check_space(path.parent)
        budget = model.reads(size, dims, name)
        try:
            if name in model.ORDERS:
                invoke(cases, name, args.worker, f"native-{name}", path, *dims, budget,
                       "-", feed=source(rows, name))
            else:
                invoke(cases, name, args.worker, name, path, *dims, budget)
        except (ValueError, OSError) as error:
            cases.setdefault(name, {})["error"] = description(error)
    if audit.digest(raw) != audit.PANELS[graph][0] or audit.digest(path) != record["image"]:
        raise ValueError("changed input or image")


def description(error):
    return type(error).__name__ if isinstance(error, OSError) else str(error)

def run(args):
    campaign.check_space(args.ledger.parent)
    controls = existing()
    header = meta(audit.digest(args.worker), audit.digest(args.oracle))
    with args.ledger.open("x") as out:
        def save(value):
            print(json.dumps(value, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), meta=header))
        for graph in REAL:
            record = dict(graph=graph, cases={})
            try:
                campaign.check_space(args.ledger.parent)
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as folder:
                    trial(args, graph, Path(folder) / "graph", controls[graph], record)
            except (ValueError, OSError, IndexError, TypeError, KeyError) as error:
                record["error"] = description(error)
            record["oracle_driver_rss"] = memory()
            save(record)
        if header != meta(audit.digest(args.worker), audit.digest(args.oracle)):
            raise ValueError("lineage changed")
        save(dict(finish=campaign.now()))


def verify(record, ref):
    calls = record["cases"]
    if list(calls) != list(STAGES) or not 0 < record["oracle_driver_rss"] < audit.RSS:
        raise ValueError("missing stage or oversized driver")
    if not re.fullmatch(r"[0-9a-f]{64}", record["image"]):
        raise ValueError("missing image")
    n, s, p = dims = record["dims"]
    v, d = model.ceiling(*dims)
    size = total(ref["image"])
    if not 0 < size <= min(d, LIMIT):
        raise ValueError("wrong size")
    model.expect(ref["input"], rows=n, subjects=s)
    for name, receipt in calls.items():
        if receipt["status"] or not 0 < receipt["rss"] < audit.RSS:
            raise ValueError("status or memory")
        if name == "reference":
            continue
        bill = receipt["bill"]
        f = d if name == "plan" else size
        model.expect(bill, bytes=f, open_vectors=model.reads(f, dims, "open"))
        for key in model.ORDERS:
            model.expect(bill, **{key + "_vectors": model.reads(f, dims, key)})
        if name in ("plan", "native"):
            model.expect(bill, vector_ceiling=v, image_ceiling=d)
        if name in ("plan", "gate"):
            continue
        model.expect(bill, rows=n, subjects=s, labels=ref["input"]["labels"])
        if name == "native":
            model.expect(bill, source=n, pos_source=n, predicates=p)
            if not bill["moved"] <= bill["object_reads"] <= bill["moved"] + 8 * (p - 1):
                raise ValueError("reverse merge traffic")
            continue
        marks = ref["slots"]
        model.expect(bill, mandatory_row=marks["row"], mandatory_label=marks["label"],
                     bonds=marks["bonds"], check_reads=calls["open"]["bill"]["check_reads"])
        if name != "open":
            model.expect(bill, verified=1, distinct=n, sorted=bill["buffered"])
            if not (0 <= bill["buffered"] <= n and bill["reads"] > 0):
                raise ValueError("wrong scan")
            if name in ("spo", "pos", "ops"):
                model.expect(bill, buffered=0)
            if name in ("sop", "osp"):
                model.expect(bill, buffered=n)
    return sum(calls[name]["bill"]["reads"] for name in model.ORDERS)


def inspect(path):
    first, *body, end = map(json.loads, path.read_text().splitlines())
    info = first["meta"]
    if info != meta(info["worker"], info["oracle"]) or not end["finish"]:
        raise ValueError("lineage")
    controls = existing()
    print("graph n p bytes moved build_rss open_rss opening spo sop pso pos osp ops all prior")
    failed = 0
    for record, graph in zip(body, REAL, strict=True):
        if graph != record["graph"]:
            raise ValueError("graph order")
        cases = record["cases"]
        if "error" in record or any("error" in case for case in cases.values()):
            print(graph, "failed", record.get("error", "call"))
            failed += 1
            continue
        ref = controls[graph]
        aggregate = verify(record, ref)
        b = cases["native"]
        print(graph, b["bill"]["rows"], b["bill"]["predicates"], b["bill"]["bytes"],
              b["bill"]["moved"], b["rss"], cases["open"]["rss"], cases["open"]["bill"]["check_reads"],
              *(cases[order]["bill"]["reads"] for order in model.ORDERS),
              aggregate, sum(ref[order]["reads"] for order in model.ORDERS))
    print("graphs", len(REAL), "failed", failed)
    if failed:
        raise ValueError("registered transfer has failures")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ledger", type=Path)
    cli.add_argument("--worker", type=Path)
    cli.add_argument("--oracle", type=Path)
    cli.add_argument("--sources", type=Path)
    args = cli.parse_args()
    supplied = (args.worker, args.oracle, args.sources)
    if all(supplied):
        run(args)
    elif any(supplied):
        cli.error("supply all launch arguments together")
    inspect(args.ledger)


if __name__ == "__main__":
    main()
