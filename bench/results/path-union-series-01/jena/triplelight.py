"""Independent answer-only replay of the registered union-return-342-v1 raw capture."""

from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
import argparse
import base64
import gzip
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import BODY_LIMIT, SUITE, check, digest, file_hash, panel, parse, score, srj, wire
from verify import review

VERSION = "union-return-342-v1"


def one(path):
    check(path.is_file() and not path.is_symlink(), "missing regular file " + path.name)
    raw = path.read_bytes()
    value = parse(raw)
    check(raw == wire(value), "noncanonical record " + path.name)
    return value


def schedule(cases, cycles):
    """Reproduce registration first. Score no unassigned or reordered bodies."""
    check(type(cycles) is int and 0 <= cycles <= 4, "cycles")
    jobs = []
    focus = [q for q in cases if cases[q]["group"]]
    for k in range(4*cycles+1):
        if k:
            arms = ["SUCP", "UPSC", "PCUS", "CSPU"][(k-1) % 4]
            root = f"{VERSION}:{(k-1)//2}:"
            queries = sorted(focus, key=lambda name: digest((root+name).encode()), reverse=k % 2 == 0)
        else:
            arms, queries = "SPUC", sorted(cases)
        for api in (["ids", "http"] if k % 2 else ["http", "ids"]):
            for arm in (arms if api == "ids" else arms[::-1]):
                jobs.append(dict(name=f"{len(jobs)+1:03d}", api=api, arm=arm, block=k, order=queries))
    return jobs


def compare(body, key, record, api, expected, strict, references):
    result = score(key, srj(body), expected, strict)
    rows = record.get("id_rows")
    check((type(rows) is int and rows == result["rows"]) if api == "ids" else rows is None,
          "wrong ID row count")
    other = references.get(key)
    same = None
    if other and other["semantic"]:
        where = result["mode"]
        if where == "unordered_slice":
            # Different legal sub-bags can be returned without ORDER BY.
            same = result["semantic"]
        else:
            field = "order_sha256" if where == "ordered" else "bag_sha256"
            same = result[field] == other[field]
    return result, same


def audit(folder, pin, capture, jena, export=None):
    plan = one(folder/"plan.json")
    check(digest(wire(plan)) == pin and plan["version"] == VERSION and plan["kit"]["suite.py"] == SUITE,
          "registration or generator mismatch")
    config = plan["config"]
    scale = config["scale"]
    pressure = config["pressure"]
    data, cases, expected, strict = panel(pressure, scale)
    check((folder/"graph.nt").read_bytes() == data and plan["graph"] == digest(data)
          and plan["triples"] == data.count(b"\n"), "graph mismatch")
    check((folder/"cases.json").read_bytes() == wire(cases)
          and plan["cases"] == digest(wire(cases)), "template mismatch")
    jobs = schedule(cases, config["cycles"])
    check(wire(plan["schedule"]) == wire(jobs) and one(capture/"start.json")["pin"] == pin,
          "assignment or run mismatch")
    closed, attempted = 0, 0
    rows, bodies, seals, issues = [], {}, [], []
    names = {j["name"] for j in jobs}
    check({d.name for d in capture.iterdir() if d.name.isdecimal()} <= names, "unknown extra worker")
    for job in jobs:
        label = job["name"]
        phases = ("first", "repeat") if job["block"] else ("diagnostic",)
        calls = list(product(phases, job["order"]))
        d = capture/label
        records = []
        if (d/"receipt.json").is_file():
            att = one(d/"launch.json")
            check(att["pin"] == pin and wire(att["job"]) == wire(job), "wrong worker")
            app = plan["binaries"]["stock" if job["arm"] == "S" else "patch"][job["api"]]["path"]
            mode = {"C": "compact", "P": "packed"}.get(job["arm"])
            check(att["argv"][0] == app and att["env"].get("TL_PATH_UNION") == mode
                  and att["env"].get("TL_PATH_UNION_TRACE") == (None if job["block"] else "1"), "wrong arm")
            end = one(d/"receipt.json")
            raw = (d/"samples.jsonl").read_bytes()
            check(digest(raw) == end["samples_sha"] and file_hash(d/"stderr") == end["log_sha"],
                  "changed sample or stderr")
            records = raw.splitlines(keepends=True)
            check(len(records) == end["attempted"] <= len(calls), "worker cardinality")
            if not (end["safe"] is True and end["forced"] is False
                    and end["rc"] == (-15 if job["api"] == "http" else 0)):
                issues.append(dict(job=label, status="unclean_worker"))
            closed += 1
            seals.append([label, end["samples_sha"], end["log_sha"]])
        elif d.exists():
            issues.append(dict(job=label, status="unverified_worker"))
        for i, (phase, key) in enumerate(calls):
            if i >= len(records):
                rows.append([label, phase, key, "blocked", None, None, None])
                continue
            attempted += 1
            item = parse(records[i])
            check(records[i] == wire(item) and (item["phase"], item["case"]) == (phase, key), "wrong call")
            code, rec = item["body"], item["record"]
            rows.append([label, phase, key, rec["status"], code, rec.get("id_rows"), rec.get("http_status")])
            if code is not None:
                check(type(code) is str and re.fullmatch("[a-f0-9]{64}", code), "invalid body identifier")
                path = capture/"bodies"/code
                check(not path.is_symlink() and path.is_file() and path.stat().st_size <= BODY_LIMIT,
                      "bad body path")
                body = path.read_bytes()
                check(digest(body) == code, "changed body")
                if code not in bodies:
                    bodies[code] = base64.b64encode(body).decode("ascii")
    final = one(capture/"final.json") if (capture/"final.json").exists() else {}
    clean = (final.get("pin") == pin and final.get("closed") == closed == len(jobs)
             and final.get("attempted") == attempted == len(rows) == plan["assigned"]
             and final.get("assigned") == plan["assigned"] and final.get("rechecked") is True)
    receipt = dict(plan=pin, suite=SUITE, version=VERSION, conf=config, graph=plan["graph"],
                   cases=plan["cases"], schedule=digest(wire(jobs)), rows=rows, bodies=bodies,
                   seals=seals, complete=clean, issues=issues)
    reference = review(jena, pressure, scale)
    report = tally(receipt, pin, reference, (data, cases, expected, strict))
    if export:
        with export.open("xb") as output:
            output.write(gzip.compress(wire(receipt), mtime=0))
    return report


def tally(receipt, pin, reference, generated=None):
    check(set(receipt) == {"plan", "suite", "version", "conf", "graph", "cases", "schedule",
                           "rows", "bodies", "seals", "complete", "issues"}, "answer receipt fields")
    check(receipt["plan"] == pin and receipt["version"] == VERSION and receipt["suite"] == SUITE,
          "wrong plan or edition")
    config = receipt["conf"]
    pressure, scale = config["pressure"], config["scale"]
    meta = reference["summary"]
    check((meta["pressure"], meta["scale"]) == (pressure, scale), "wrong Jena profile")
    data, cases, expected, strict = generated or panel(pressure, scale)
    jobs = schedule(cases, config["cycles"])
    check(receipt["graph"] == digest(data) and receipt["cases"] == digest(wire(cases))
          and receipt["schedule"] == digest(wire(jobs)), "wrong question set or schedule")
    bodies = {}
    for code, text in receipt["bodies"].items():
        body = base64.b64decode(text, validate=True)
        check(len(body) <= BODY_LIMIT and digest(body) == code, "invalid answer bytes")
        bodies[code] = body
    seals = receipt["seals"]
    check(all(re.fullmatch("[0-9a-f]{64}", s) for row in seals for s in row[1:]), "worker seals")
    if receipt["complete"] is True:
        check([r[0] for r in seals] == [j["name"] for j in jobs]
              and all(len(r) == 3 for r in seals), "incomplete workers")
    refs = {r["case"]: r for r in reference["results"]}
    check(refs.keys() == expected.keys(), "Jena roster")
    summary, detail, issues = Counter(), defaultdict(Counter), list(receipt["issues"])
    cache, commitments, used = {}, [], set()
    rows = iter(receipt["rows"])
    for job in jobs:
        label = job["name"]
        phases = ("first", "repeat") if job["block"] else ("diagnostic",)
        for phase, key in product(phases, job["order"]):
            summary["assigned"] += 1
            raw = next(rows, None)
            check(type(raw) is list and len(raw) == 7 and raw[:3] == [label, phase, key],
                  "missing or out of order call")
            status, code, count, http = raw[3:]
            rec = dict(id_rows=count)
            column = "/".join((job["api"], job["arm"], phase))
            row = dict(job=label, phase=phase, case=key, api=job["api"], arm=job["arm"],
                       status=status, body=code, id_rows=count, http_status=http)
            if status != "blocked":
                summary["attempted"] += 1
            if status != "ok":
                check(code is None and count is None, "unexpected body on failure")
                if status == "blocked":
                    category = "blocked"
                elif status == "memory_limit" and cases[key]["policy"] == "pressure":
                    check(http == (503 if job["api"] == "http" else None), "refusal status")
                    category = "pressure_refusal"
                else:
                    category = "failure"
            else:
                check(code in bodies and http is None, "missing answer")
                used.add(code)
                body = bodies[code]
                try:
                    label_key = (code, key, job["api"], wire(rec.get("id_rows")))
                    if label_key not in cache:
                        cache[label_key] = compare(body, key, rec, job["api"], expected, strict, refs)
                    result, same = cache[label_key]
                    row.update(semantic=result["semantic"], registered=result["registered"], jena=same)
                    if same is not None:
                        if result["mode"] == "unordered_slice":
                            summary["slice_legal"] += int(same)
                            summary["slice_same_bag"] += int(result["bag_sha256"] == refs[key]["bag_sha256"])
                            summary["slice_same_order"] += int(result["order_sha256"] == refs[key]["order_sha256"])
                        else:
                            summary["jena_direct"] += int(same)
                        summary["jena_checked"] += 1
                        summary["jena_compatible"] += int(same)
                    category = ("match" if result["registered"] else
                                "legal_other_order" if result["semantic"] else "incorrect")
                except (ValueError, TypeError, RecursionError) as e:
                    category = "invalid_answer"
                    row["reason"] = str(e)
            row["result"] = category
            commitments.append(row)
            detail[column][category] += 1
            summary[category] += 1
            if category != "match" or row.get("jena") is False:
                issues.append(row)
    check(next(rows, None) is None and used == bodies.keys(), "extra calls or answers")
    clean = (receipt["complete"] is True and summary["attempted"] == summary["assigned"]
             and not meta["failures"] and summary["jena_checked"] == summary["match"])
    admissible = clean and all(x.get("result") == "pressure_refusal" for x in issues)
    return dict(answer_gate=admissible, strict_answer_gate=admissible and meta["mode"] == "strict",
                memory_mib=config["memory_mib"], all_correct=admissible and not issues,
                pressure=pressure, scale=scale,
                plan=pin, summary=summary, by_worker_group=detail, exceptions=issues,
                jena_context=reference["context"],
                jena_mode=meta["mode"], worker_digest=digest(wire(seals)),
                call_digest=digest(wire(commitments)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--jena", type=Path, required=True)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    result = audit(args.plan, args.pin, args.output, args.jena, args.export)
    sys.stdout.buffer.write(wire(result))
    return int(not result["answer_gate"])


if __name__ == "__main__":
    raise SystemExit(main())
