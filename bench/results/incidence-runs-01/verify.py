"""Cross-check screens and matched timings, then reproduce the original manifest."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture
import degrees
import panel
from facts import DATA, decode, evidence, require, small, summary

PLAN = "41cbe8f13e04d6da54ac6acbe7e7341f00bb980d39ab523ef8785add074c71e6"
MANIFEST = "6a61ec6843c8e41a19795b115dc252ea83230551e0082f2a9b4d26c779e2958e"
EXPORT = "4e8b9c211173cf7560f437590e11d481d400e0d7aa7e7698dea30457dea60b13"
TREE = "0086c2422eb3dc02898473defdff647b178ec3d5"
LIMIT_JOBS = {9, 11, 15, 16, 21}
POSITIONS = ("first", "repeat")


def digest(b):
    return sha256(b).hexdigest()


def historic(obj):
    return digest((json.dumps(obj, allow_nan=False, indent=2, sort_keys=True) + "\n").encode())


def packet():
    return {name: small(DATA/name) for name in (
        "design.json", "panel.json", "degrees.json", "workers.txt", "resources.json",
        "audit.json", "launch.txt", "stats.tsv")}


def sources(b):
    f = evidence()
    require(summary(f) == decode(small(HERE/"summary.json")), "reference counts")
    meta = decode(b["design.json"])
    h = digest(b["panel.json"])
    seal = f"{h}  panel.json\n{digest(b['degrees.json'])}  degrees.json\n{h}  again.json\n"
    require(digest(seal.encode()) == meta["panel_seal_sha256"] == EXPORT, "degree or panel export")
    doc = decode(b["panel.json"])
    require(doc["source"] == [PLAN, MANIFEST] == [meta["plan_sha256"], meta["manifest_sha256"]]
            and not doc["stopped"], "frozen design")
    require(doc["worker"] == meta["worker_sha256"] and meta["source_tree"] == TREE and
            doc["operator"] == meta["projector_sha256"] and
            meta["verifier_sha256"] == capture.VERIFIER, "build")
    require(meta["query_sha256"] == f["query"] and meta["family_sha256"] == f["info"]["codes_sha256"]
            and meta["image_sha256"] == {"graph.seg": capture.GRAPH,
            "dictionary.unified": f["info"]["dictionary_sha256"]}, "query or image")
    require(meta["references_sha256"] == {n: f["pins"][n] for n in (
        "P17.ref", "P31.ref", "codes.json", "stats.tsv")}, "reference identities")
    bins = degrees.check(decode(b["degrees.json"]), f)
    require(capture.validate(doc, f, bins) == 35, "historical coverage")
    return meta, doc["records"]


def events(raw):
    rows = {}
    for line in raw.decode("ascii").splitlines():
        cells = line.split("\t")
        if cells[0] in ("TL939", "TL928"):
            cells.pop(0)
        event = cells.pop(0)
        values = {}
        for cell in cells:
            key, value = cell.split("=")
            require(key not in values, "duplicate event field")
            values[key] = int(value) if value.isdigit() else value
        rows.setdefault(event, []).append(values)
    return rows


def screen(job, e, failure, reference):
    ledger, = e["ledger"]
    refused = 0 if not failure else 1119767040 if job["n"] == 187 else 1231743744
    require(ledger["refusals"] == int(failure) and ledger["refused_bytes"] == refused and
            ledger["peak_reserved_bytes"] <= 1 << 30 and ledger["reserved_bytes"] == 0 and
            ledger["spill_bytes"] == ledger["cleanup_failures"] == 0 and
            ledger["saturated"] == "false", "reservation accounting")
    expected = []
    if job["mode"] == "off":
        require("optional_bag" not in e, "unexpected projection")
    else:
        trace, = e["optional_bag"]
        require(trace == dict(reference["trace"], mode=job["mode"], status="ok",
                              rows=e["query"][0]["rows"]), "projection signature")
        if job["runs"] != "unset":
            orders = ["PSO"] * trace["sources"]
            if job["n"] == 373:
                orders[0] = "POS"
            expected = [dict(order=o, mode=job["runs"], bytes=112) for o in orders]
    require(e.get("segment_run", []) == expected, "cursor activation")


def treatment(job, e, r, failure, reference, limits):
    info, = e["ready"]
    diag = job["phase"] == "screen"
    require((info["mode"], info["runs"], info["case"], info["diagnostic"]) ==
            (job["mode"], job["runs"], f"opts/{job['n']}", str(diag).lower()), "treatment")
    require(info["triples"] == 1253567798 and info["budget"] == 1 << 30 and
            info["cache_mib"] == 6144 and info["seconds"] == limits["query_s"] == 120, "limits")
    require(info["plain"] == 16 and info["pso"] == info["pos"] ==
            (16 if job["runs"] == "unset" else 112), "cursor reservation")
    n = job["passes"]
    require(e["begin"] == [{"pass": i} for i in range(n)] and len(e["query"]) == n and
            len(e.get("done", [])) == (0 if failure else n), "event coverage")
    if diag:
        screen(job, e, failure, reference)
    else:
        require(set(e) == {"ready", "begin", "query", "done"}, "instrumented paired job")
    procs = r["processes"]
    require(set(procs) == {"worker", *(f"oracle-{j}" for j in range(0 if failure else n))},
            "process count")
    for name, u in procs.items():
        worker = name == "worker"
        require(u["exit"] == (2 if failure and worker else 0), "process exit")
        ceiling = limits["reader_rss" if worker else "oracle_rss"]
        require(0 < u["peak_rss_bytes"] <= ceiling, "RSS ceiling")
    require(r["samples"] > 0 and r["peak_joint_bytes"] > 0, "sampling")


def one_call(files, directory, job, result, i, record):
    e = result["events"]
    q = e["query"][i]
    status = result["status"]
    require(record["job"] == job["job"] and record["index"] == i and
            record["status"] == status, "assignment")
    require(0 < q["query_ns"] <= q["ids_ns"] and q["query_ns"] <= 120_000_000_000, "clock")
    if status == "equal":
        done = e["done"][i]
        require(q["status"] == "ok" and q["cols"] == (4 if job["n"] in (187, 373) else 5) and
                done["pass"] == i and done["bytes"] == record["stream_bytes"], "delivery")
        verdict = record["receipt"] + "\n"
        oracle = dict(result["processes"][f"oracle-{i}"])
        del oracle["sampled_peak_bytes"]
        receipt = dict(query=q, mode=record["method"], oracle=oracle, done=done, receipt=verdict)
        files[directory+f"{i}.verified.json"] = historic(receipt)
        files[directory+f"oracle-{i}.out"] = digest(verdict.encode())
        files[directory+f"oracle-{i}.err"] = digest(b"")
    else:
        require(q["status"] == "memory_limit" and q["rows"] == q["cols"] == 0 and
                "receipt" not in record and "done" not in e, "misreported refusal")
    return dict(block=job["block"], case=job["n"], engine=q["status"], ids_ns=q["ids_ns"],
                job=job["job"], mode=job["mode"], phase=job["phase"], position=POSITIONS[i],
                query_ns=q["query_ns"], runs=job["runs"], status=status, verified=status == "equal")


def contrasts(rows):
    result = []
    for case, block, position in product((185, 186), (1, 2), POSITIONS):
        arms = {r["runs"]: r for r in rows if r["case"] == case and
                r["block"] == block and r["position"] == position}
        a, b = arms["unset"], arms["finger"]
        require(a["mode"] == b["mode"] == "share" and a["verified"] and b["verified"],
                "incomplete pair")
        result.append(dict(block=block, case=case, complete=True, jobs=[a["job"], b["job"]],
                           position=position, unset_over_finger=a["query_ns"]/b["query_ns"]))
    return result


def replay(b):
    meta, records = sources(b)
    resources = decode(b["resources.json"])
    tag = b"TL939\tready\t"
    empty, *logs = b["workers.txt"].split(tag)
    require(not empty and len(resources) == len(logs) == 32, "launch count")
    files = {"stats.tsv": digest(b["stats.tsv"])}
    results, rows, progress = [], [], []
    for job, log, r in zip(panel.schedule(), logs, resources, strict=True):
        k, n = job["job"], job["passes"]
        failure = k in LIMIT_JOBS
        status = "memory_limit" if failure else "equal"
        progress += [f"launch {k} {job['n']} {job['mode']} {job['runs']} {job['phase']}",
                     f"outcome {k} {status}"]
        raw = tag + log
        e = events(raw)
        treatment(job, e, r, failure, records[len(rows)], meta["limits"])
        result = dict(r, job=job, status=status, events=e, observed=e["query"], pass_gate=n-1,
                      phase="refusal-0" if failure else "worker-exit",
                      verified_passes=[] if failure else list(range(n)))
        results.append(result)
        directory = f"{k:02}/"
        files[directory+"worker.err"] = digest(raw)
        files[directory+"worker.out"] = digest(b"")
        files[directory+"result.json"] = historic(result)
        files[directory+"start.json"] = historic(job)
        for i in range(n):
            rows.append(one_call(files, directory, job, result, i, records[len(rows)]))
    total = sum(r["verified"] for r in rows)
    require(total == 35 and len(rows) == len(records) == 40, "coverage")
    progress.append(f"summary {len(rows)} attempted {total} equal None")
    require(b["launch.txt"] == ("\n".join(progress)+"\n").encode() and
            digest(b["launch.txt"]) == meta["launch_sha256"], "launch order")
    outcome = dict(scheduled=40, executed=40, equal=total, stop=None, pairs=contrasts(rows))
    require(outcome == decode(b["audit.json"]) and digest(b["audit.json"]) == meta["audit_sha256"]
            and meta["run_exit"] == meta["audit_exit"] == 1, "incomplete return")
    run = dict(outcome, plan_sha256=PLAN, rows=rows, call_margins=meta["call_margins"],
               workspace_bytes_before_summary=meta["workspace_bytes_before_summary"])
    files["summary.json"] = historic(run)
    require(len(files) == 235 and historic(files) == MANIFEST, "historical manifest")
    return results, rows, outcome["pairs"]


def tsv(rows):
    header = list(rows[0])
    output = ["\t".join(header)]
    for row in rows:
        require(list(row) == header, "table fields")
        output.append("\t".join(map(str, row.values())))
    return ("\n".join(output)+"\n").encode()


def tables(results, rows, pairs):
    calls, paired = [], []
    for r in rows:
        w = results[r["job"]-1]
        e = w["events"]
        i = POSITIONS.index(r["position"])
        diag = e.get("ledger", [{}])[0]
        sent = e["done"][i] if r["verified"] else {}
        reader = w["processes"]["worker"]
        comparator = w["processes"].get(f"oracle-{i}", {})
        calls.append(dict(job=r["job"], case=r["case"], block=r["block"], position=r["position"],
                          phase=r["phase"], mode=r["mode"], cursor=r["runs"], status=r["status"],
                          worker_exit=reader["exit"], verifier_exit=comparator.get("exit","-"),
                          rows=e["query"][i]["rows"] if r["verified"] else "-",
                          query_ns=r["query_ns"], ids_ns=r["ids_ns"], emit_ns=sent.get("emit_ns","-"),
                          frame_bytes=sent.get("bytes","-"), worker_peak_rss=reader["peak_rss_bytes"],
                          verifier_peak_rss=comparator.get("peak_rss_bytes","-"),
                          peak_reserved_bytes=diag.get("peak_reserved_bytes","-"),
                          refused_bytes=diag.get("refused_bytes","-")))
    indexed = {(c["job"], c["position"]): c for c in calls}
    for p in pairs:
        a, b = [indexed[k, p["position"]] for k in p["jobs"]]
        paired.append(dict(case=p["case"], block=p["block"], position=p["position"],
                           order="AB" if a["job"] < b["job"] else "BA",
                           A_job=a["job"], B_job=b["job"], A_query_ns=a["query_ns"],
                           B_query_ns=b["query_ns"], query_A_over_B=f"{p['unset_over_finger']:.8f}",
                           A_ids_ns=a["ids_ns"], B_ids_ns=b["ids_ns"],
                           ids_A_over_B=f"{a['ids_ns']/b['ids_ns']:.8f}"))
    return {"calls.tsv": tsv(calls), "paired.tsv": tsv(paired)}


if __name__ == "__main__":
    jobs, calls, pairs = replay(packet())
    for path, content in tables(jobs, calls, pairs).items():
        require(small(HERE/path) == content, path)
    print(f"Reproduced 235 hashes and {MANIFEST}")
    print("40 attempted, 35 equal, 5 memory limits, 8 verified pairs. Historical exit 1.")
