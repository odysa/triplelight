"""Export bounded public proof receipts. Never read an answer frame."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import degrees
from facts import CASES, PIN, bytes_in_frame, columns, evidence, load, require, small
from traces import check_trace, paired

GRAPH = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
VERIFIER = "418def5b688c0d34a25fb0e818e43d318f99485c8c2213e58a4db5e404672f1e"
SUITE = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
ARGS = ("direct", "alias", "share", "gap", "off")
TRACE = "roles sources roots qualified seeks counts gaps visits leaves".split()


def digest(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "digest")
    return value


def sources(stage):
    # Report operator identity independently of compiler and binary identity.
    root = "crates/triplelight-exec/src/join/star/"
    return [digest(stage[root + path]) for path in ("project.rs", "project/visit.rs")]


def matched(f, k, kind, receipt):
    want = f["reports"][k].replace("\tderived\tmode=stats\t", f"\tequal\tmode={kind}\t")
    require(kind in ("ordered", "bag") and receipt == want, "oracle acceptance line")


def event(f, k, mode, diagnostic, q, done, trace, kind, answer, frame=None):
    rows = f["truth"][k]["rows"]
    require(q["status"] == "ok" and q["rows"] == rows and q["cols"] == columns(k),
            "engine projection or size mismatch")
    require(done["bytes"] == bytes_in_frame(k, rows), "short engine frame")
    matched(f, k, kind, answer)
    result = dict(status="equal", stream_bytes=done["bytes"], method=kind, receipt=answer)
    if frame is not None:
        result["frame_sha256"] = digest(frame)
    require(bool(trace) == (diagnostic and mode != "off"), "trace activation")
    if trace:
        require(trace["mode"] == mode and trace["status"] == "ok" and trace["rows"] == rows,
                "wrong diagnostic")
        result["trace"] = {name: trace[name] for name in TRACE}
    return result


def failure(status):
    # The public schema excludes paths, user text and raw error output.
    known = {"memory_limit", "timeout", "deadline_overrun", "unsupported", "storage_error",
             "syntax", "resource_limit", "cancelled", "graph_state", "unexpected_result",
             "watchdog_startup", "watchdog_query", "watchdog_output", "signal",
             "worker_failure", "protocol_failure", "harness_failure", "validation_failure",
             "unverified", "gated", "skipped", "missing", "oracle_failure", "blocked",
             "unattempted", "stopped", "invalid_worker", "blocked_after_failure"}
    return {"status": status if status in known else "unverified"}


def reader(folder, f):
    files = ["plan.json", "profile.json", "results.json", "oracle/inputs.json", "oracle/results.json"]
    docs = [load(folder / file) for file in files]
    plan, profile, jobs, pins, answers = docs
    require(plan["queries"] == f["query"] and plan["suite"] == SUITE, "query set")
    require(plan["image"]["sha256"] == {"graph.seg": GRAPH,
            "dictionary.unified": f["info"]["dictionary_sha256"]}, "input image")
    require(pins == {"verifier": VERIFIER, "mode": "ordered", "refs":
            {k: f["pins"][k] for k in ("P17.ref", "P31.ref")}}, "oracle configuration")
    mode, diag = plan["mode"], profile["reference"] is None
    require(set(jobs) == set(answers) == set(CASES), "missing or extra case")
    records = []
    for k in CASES:
        rec, ans = jobs[k], answers[k]
        status = rec["status"]
        require(status == ans["reader"], "mismatched reader receipt")
        if status not in ("captured", "identical"):
            require(ans["equal"] is False, "accepted refusal")
            value = failure(status)
        elif ans["equal"] is not True or ans.get("exit") != 0:
            value = failure("oracle_failure")
        else:
            require(status == ("captured" if diag else "identical") and
                    rec["process"]["exit"] == 0 and rec["process"]["watchdog"] is None,
                    "incomplete worker execution")
            e = rec["events"]
            ready = e["ready"]
            require(ready["mode"] == mode and ready["case"] == "opts/" + k
                    and ready["diagnostic"] == str(diag).lower()
                    and ready["triples"] == 1253567798, "reader input")
            value = event(f, k, mode, diag, e["query"], e["done"], e.get("optional_bag"),
                          "ordered", ans["receipt"], rec["sha256"])
        records.append(dict(case=k, mode=mode, diagnostic=diag, **value))
    return dict(format="capture", worker=digest(plan["binary_sha256"]), reference=PIN,
                source=[sha256(small(folder/file)).hexdigest() for file in files],
                operator=sources(plan["stage"]["source"]), records=records)


def validate(doc, f, bins=None):
    require(doc["reference"] == PIN and doc["format"] in ("capture", "panel"), "protocol")
    digest(doc["worker"])
    require(len(doc["operator"]) == 2 and all(map(digest, doc["operator"])), "source files")
    require(doc["source"] and all(map(digest, doc["source"])), "provenance")
    rows = doc["records"]
    if doc["format"] == "capture":
        require(tuple(x["case"] for x in rows) == CASES and len(doc["source"]) == 5,
                "capture coverage")
        require(len({(x["mode"], x["diagnostic"]) for x in rows}) == 1, "mixed capture")
    else:
        from panel import schedule_check
        require(type(doc["stopped"]) is bool and len(doc["source"]) == 2, "panel manifest")
        schedule_check(rows)
    accepted = 0
    invariants = {}
    for row in rows:
        k, mode, diag = row["case"], row["mode"], row["diagnostic"]
        require(k in CASES and mode in ARGS and type(diag) is bool, "treatment")
        if row["status"] != "equal":
            require(failure(row["status"])["status"] == row["status"]
                    and "receipt" not in row, "invalid refusal")
            continue
        n = f["truth"][k]["rows"]
        matched(f, k, row["method"], row["receipt"])
        require(row["stream_bytes"] == bytes_in_frame(k, n), "frame price")
        if doc["format"] == "capture":
            digest(row["frame_sha256"])
            require(row["method"] == "ordered", "capture comparison")
        trace = row.get("trace")
        require(bool(trace) == (diag and mode != "off"), "trace")
        if trace:
            require(set(trace) == set(TRACE) and all(type(x) is int and x >= 0
                    for x in trace.values()), "counter fields")
            check_trace(dict(trace, mode=mode, rows=n, status="ok"), f, k, mode, bins)
            # A cursor change cannot affect logical projector calls.
            require(invariants.setdefault((k, mode), trace) == trace,
                    "cursor changed logical work")
        accepted += 1
    paired(invariants, f)
    return accepted


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("reader", "panel", "check"):
        raise SystemExit("capture.py reader|panel RUN_DIR [DEGREES] | check REPORT [DEGREES]")
    f = evidence()
    counts = degrees.check(load(Path(sys.argv[3])), f) if len(sys.argv) == 4 else None
    command, path = sys.argv[1], Path(sys.argv[2])
    if command == "reader":
        report = reader(path, f)
    elif command == "panel":
        from panel import panel
        report = panel(path, f)
    else:
        report = load(path)
    count = validate(report, f, counts)
    if command != "check":
        print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    print(f"checked equality receipts {count} of {len(report['records'])}", file=sys.stderr)
    sys.exit(int(count != len(report["records"]) or report.get("stopped", False)))
