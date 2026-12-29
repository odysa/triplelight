"""Verify every BI adaptive trial call from compact evidence. No database or engine needed."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recover
import tables
from recover import ROOT, checked, need, sha


def integer(n):
    return type(n) is int and n >= 0


def digest(h):
    return type(h) is str and re.fullmatch("[a-f0-9]{64}", h)


def shape(row, keys, label):
    need(type(row) is dict and set(row) == set(keys.split()), label)


def state(job, end):
    http = job["api"] == "http"
    fields = "after before exit_ns forced rc rss_bytes start_ns system_seconds user_seconds"
    shape(end, fields + (" ready_ns" if http else ""), "exit schema")
    for name in ("start_ns", "exit_ns", "rss_bytes"):
        need(integer(end[name]) and end[name] > 0, name)
    for name in ("user_seconds", "system_seconds"):
        n = end[name]
        need(type(n) in (int, float) and math.isfinite(n) and n >= 0, name)
    need(type(end["rc"]) is int and end["rc"] == (-15 if http else 0)
         and end["forced"] is False, "abnormal process")
    if http:
        need(integer(end["ready_ns"]) and end["start_ns"] < end["ready_ns"] < end["exit_ns"],
             "HTTP readiness")
    for field in ("before","after"):
        file = end[field]
        if http or (field == "before" and job["opening"] == "fresh"):
            need(file is None, "unexpected statistics sidecar")
        else:
            shape(file, "bytes payload identity", "statistics schema")
            need(integer(file["bytes"]) and 88 < file["bytes"] <= 1 << 30 and
                 digest(file["payload"]) and integer(file["identity"]) and
                 file["identity"] > 0, "statistics payload")
    need(audit.sidecar_ok(job, end), "statistics state")


def trace(job, key, index, turn, info):
    """An independent arm/activation gate on top of the original per-call parser."""
    if job["phase"] == "timed":
        need(info is None, "instrumented timing")
        return
    if key in (p.Q1, p.Q4):
        need(set(info) == {"strategies", "columns"}, "pair on control")
        return
    first = (index, turn) == (0, 0)
    small = job["suite"] == "bsbm"
    arm = job["arm"]
    eligible = key not in ("tie_limit","error_limit")
    proof = eligible and arm == "A" and small and not first
    pair = eligible and (arm == "J" or (arm == "A" and not small)) and not first
    expected = "pair" if pair else ("columns" if small and not first else "dense")
    need(info["strategy"] == expected and info["gate"] == ("columns" if proof else None),
         "wrong decision")
    need(info["guard"] == (p.ARM[arm] if pair else None) and
         info["prefix"] == ("false" if pair else None), "wrong mode")
    statuses = [x["status"] for x in info["pair"]]
    want = ["seen"] if first and arm in "JA" else []
    if pair:
        want = ["ready" if (index, turn) == (1, 0) else "hit"]
    need(statuses == want, "pair status")


def session(row, job, design, index, bodies):
    shape(row, "name env end stream answers digests", "worker schema")
    need(row["name"] == job["name"], "worker order")
    env = {"BENCH_CACHE_MIB":"6144", "RAYON_NUM_THREADS":"4"}
    if job["arm"] in "JA":
        env["TL_PAIR_FOLD"] = {"J":"projection","A":"adaptive"}[job["arm"]]
    if job["phase"] != "timed":
        env["TRIPLELIGHT_TRACE_PLAN"] = "1"
    need(env == row["env"], "environment")
    end = row["end"]
    state(job, end)
    marks = row["digests"]
    shape(marks, "capture launch.json exit.json stream", "capture schema")
    need(all(map(digest, marks.values())), "capture digest")
    claims = dict(marks)
    capture = claims.pop("capture")
    api = job["api"]
    stream = row["stream"]
    need(type(stream) is list and all(type(s) is str and s.isascii() and s.isprintable() and
         (events.OPEN[api].fullmatch(s) or events.TICK[api].fullmatch(s) or
          s.startswith(("column_cache ", "pair_cache ", "plan_trace "))) for s in stream),
         "stream schema")
    opening, chunks, rest = events.split(job, "\n".join(stream).encode())
    elapsed = end["exit_ns"] - end["start_ns"]
    need(not rest and opening is not None and 0 <= opening <= elapsed + 5_000_000, "opening")
    need(type(row["answers"]) is list and len(chunks) == len(row["answers"]) == 16,
         "call count")
    prior = end.get("ready_ns")
    samples = []
    suite = job["suite"]
    for i, (slot, (tick, notes), h) in enumerate(zip(p.calls(job), chunks, row["answers"], strict=True)):
        step, turn, key = slot
        need(index[suite, key]["wire_sha256"] == h, "body differs from reconstructed witness")
        claims[f"answers/{step}-{turn}.json"] = h
        result = audit.inspect_slot(job, i, slot, design["references"][suite], tick, notes,
                                    bodies / h, end)
        status = "historical_q4" if suite == "bi11" and key == p.Q4 else "exact"
        need(result["status"] == status and "trace" in result, "answer, trace or clock")
        trace(job, key, step, turn, result["trace"])
        if api == "http":
            need(prior < result["start_ns"], "HTTP overlap")
            prior = result["end_ns"]
        samples.append(result)
    need(sha(p.wire(claims)) == capture, "response sequence")
    need(0 < sum(r["ns"] for r in samples) <= elapsed, "clock envelope")
    return dict(job=job, samples=samples, end=end, engine_open_ns=opening, qualified=True)


def compare(sessions, pins):
    controls = defaultdict(dict)
    activations = {}
    for s in sessions:
        j = s["job"]
        group = (j["suite"], j["phase"], j["api"])
        traces = [r["trace"] for r in s["samples"]]
        controls[group][j["arm"]] = traces
        activations["-".join((*group, j["arm"]))] = dict(
            strategies=Counter(t.get("strategy","control") for t in traces),
            pair=Counter(x["status"] for t in traces for x in t.get("pair", [])),
            columns_gate=sum(t.get("gate") == "columns" for t in traces))
    need(len(controls) == 8 and sha(p.wire(activations)) == pins["activations"], "activation totals")
    for key, arms in controls.items():
        need(arms.keys() == p.ARM.keys(), "missing arm")
        for i, quartet in enumerate(zip(*(arms[a] for a in "SOJA"), strict=True)):
            need(all(t["columns"] == quartet[0]["columns"] for t in quartet), "column mismatch")
            def access(t):
                return {k:v for k,v in t.items() if k not in ("microseconds","guard","gate")}
            a, b, c, d = map(access, quartet)
            need(a == b and d == (c if i == 0 or key[0] == "bi11" else b), "differential gate")
    return activations


def replay(rows, design, pins, index, bodies):
    (start, middle), (later, stop) = pins["stages_ns"]
    need(start == 0 < middle < later < stop, "stage order")
    prior, stores, sides, sessions = 0, {}, set(), []
    for row, job in zip(rows, design["schedule"], strict=True):
        s = session(row, job, design, index, bodies)
        sessions.append(s)
        end = s["end"]
        lo, hi = pins["stages_ns"][int(job["phase"] == "timed")]
        need(max(prior,lo) < end["start_ns"] < end["exit_ns"] < hi, "start overlap or drift")
        prior = end["exit_ns"]
        key = job["store"]
        if job["opening"] == "reopen":
            need(key in stores and stores[key] == end["before"], "wrong image")
        else:
            need(key not in stores, "duplicate fresh worker")
            stores[key] = end["after"]
            if job["api"] == "ids":
                token = end["after"]["identity"]
                need(token not in sides, "sidecar alias")
                sides.add(token)
    need(len(sessions) == 96 and len(sides) == 32, "process denominator")
    need(sha(p.wire([r["digests"]["capture"] for r in rows])) == pins["captures"], "capture order")
    counts = Counter((s["job"]["phase"] == "timed", r["status"]) for s in sessions for r in s["samples"])
    need(counts == {(False,"exact"):496, (False,"historical_q4"):16,
                    (True,"exact"):960, (True,"historical_q4"):64}, "answer totals")
    activated = compare(sessions[:32], pins)
    effects = audit.effects(dict(qualified=True, sessions=sessions[32:]))
    for group, panel in effects.items():
        if group.startswith("bi11-"):
            for metrics in panel["ratios"].values():
                need(not any(k in m for m in metrics for k in ("all_ns","q4","rss","process")),
                     "ineligible effect")
    return sessions, activated, effects


def rejection_tests(rows, design, index, bodies):
    def bad(i, alter):
        row = deepcopy(rows[i])
        alter(row)
        try:
            session(row, design["schedule"][i], design, index, bodies)
        except ValueError:
            return
        raise ValueError("mutation survived at " + row["name"])

    def change(name, before, after):
        i = next(i for i,r in enumerate(rows) if r["name"] == name)
        def edit(row):
            n = next(n for n,line in enumerate(row["stream"]) if before in line)
            row["stream"][n] = row["stream"][n].replace(before, after)
        bad(i, edit)

    bad(0, lambda r: r.update(unknown=True))
    bad(0, lambda r: r.update(name="other"))
    bad(0, lambda r: r["env"].update(TL_PAIR_FOLD="projection"))
    bad(0, lambda r: r["answers"].pop())
    bad(0, lambda r: r["stream"].pop(0))
    bad(0, lambda r: r["end"].update(rss_bytes=True))
    bad(0, lambda r: r["end"].update(exit_ns=r["end"]["start_ns"]))
    bad(0, lambda r: r["end"]["after"].update(identity=0))
    bad(0, lambda r: r["digests"].update(stream="0"*64))
    bad(16, lambda r: r["answers"].__setitem__(7,r["answers"][6]))
    bad(32, lambda r: r["stream"].insert(1,"plan_trace invalid"))
    change("bi11-http-guard0-A","pair_mode=adaptive","pair_mode=projection")
    change("bi11-ids-guard0-A","reason=encoding","reason=cached")
    change("bi11-ids-guard0-A","iri_prefix=false","iri_prefix=true")
    change("bi11-http-replica0-A","resident=109155468","resident=109155467")
    change("bsbm-ids-guard0-A"," pair_gate=columns","")
    change("bsbm-http-guard0-O","ranked patterns","ranked pair_gate=columns patterns")
    change("bsbm-http-replica0-S","HTTP 2 0 200","HTTP 2 0 503")
    for n in (1, 2, 9, 10, 11, 12, 18, 99, 999, 1712):
        for order in ("ascending", "descending", "dictionary"):
            suffix = ">" if order == "dictionary" else ""
            expected = sorted(range(n),key=lambda x:str(x)+suffix,reverse=order=="descending")
            need(list(recover.decimals(n,order)) == expected, "decimal order")
    print("18 negative schema, identity, clock, activation and answer checks passed.")


def load(kit, pins):
    global p, audit, events
    sys.path.insert(0, str(kit))
    import protocol as p
    import audit
    import events
    import study
    design = study.specification()
    # Two private documentation/launcher files are excluded from the release.
    # All files used by study.py were checked against the registered inventory.
    design["kit"] = pins["kit"]
    checked(p.wire(design), pins["specification"])
    need(pins["binaries"]["stock"] == p.STOCK and pins["base"] == p.HEAD, "build provenance")
    raw = checked(gzip.decompress((ROOT / "evidence/sessions.jsonl.gz").read_bytes()), pins["sessions"])
    rows = [json.loads(line, object_pairs_hook=p.o.unique) for line in raw.splitlines()]
    need(b"".join(p.wire(row) for row in rows) == raw, "noncanonical records")
    return design, rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--previous", type=Path, default=ROOT.parent / "bi-pair-fold-01")
    cli.add_argument("--tests", action="store_true", help="run offline driver and mutation tests")
    cli.add_argument("--extract", type=Path, help="write patches and a ready driver to a new directory")
    cli.add_argument("--local-stock", type=Path, help="bind an extracted driver to another stock release")
    cli.add_argument("--render", type=Path, help="regenerate the tables and diagram in a new directory")
    args = cli.parse_args()
    if args.local_stock and not args.extract:
        cli.error("--local-stock requires --extract")
    if not args.render:
        need(recover.inventory(ROOT) == (ROOT / "SHA256SUMS").read_bytes(), "release inventory")
    pins = recover.commitments()
    with TemporaryDirectory() as path:
        temp = Path(path)
        kit = recover.unpack(args.previous, args.extract or temp / "source", pins)
        design, rows = load(kit, pins)
        bodies = temp / "witnesses"
        index = recover.witnesses(p, design, bodies)
        sessions, activated, effects = replay(rows, design, pins, index, bodies)
        if args.tests:
            rejection_tests(rows, design, index, bodies)
            subprocess.run([sys.executable, "-IBS", "-Werror", str(kit / "tests.py")], check=True)
        files = tables.outputs(sessions, activated, effects, index)
        if args.render:
            args.render.mkdir()
            for name, data in files.items():
                (args.render / name).write_bytes(data)
        else:
            for name, data in files.items():
                need(data == (ROOT / name).read_bytes(), "derived output differs: " + name)
        if args.local_stock:
            recover.bind_local_stock(kit, p.APIS, args.local_stock)
        print("96 workers, 1,536 response hashes, 496/512 diagnostics and 960/1,024 timed exact.")
        print("All 768 timed Q3 responses exact. Strict gate FAILED on 80 historical BI11 Q4 replies.")
        print("Unrounded effects commitment (libm-dependent):",
              "matches" if sha(p.wire(effects)) == pins["effects"] else "differs")


if __name__ == "__main__":
    main()
