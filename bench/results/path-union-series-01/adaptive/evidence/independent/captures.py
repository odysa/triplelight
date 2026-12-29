"""Check raw six-arm captures or replay the small answer-only projection."""

from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
import argparse
import base64
import gzip
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import MATCH, PACKETS, PROFILES, compressed, enrollment, one, panels, registration_index
from truth import BODY_LIMIT, SLICES, answer, digest, need, parse, score, wire

MODES = {"S": None, "U": None, "P": "packed", "C": "compact", "B": "single", "A": "adaptive"}
HEX = re.compile("[0-9a-f]{64}")


def assignments(job):
    phases = ("first", "repeat") if job["block"] else ("diagnostic",)
    return product(phases, job["order"])


def boundary_event(log, reported):
    """Preserve only the shape and search fields for these four diagnostic templates."""
    lines = [line for line in log.splitlines() if b"DIAGONAL342" in line]
    if not lines:
        need(reported is None, "unbacked event")
        return None
    need(len(lines) == 1, "boundary event count")
    marker, *tokens = lines[0].decode("ascii").split(" ")
    need(marker == "DIAGONAL342", "marker header")
    fields = {}
    for part in tokens:
        key, text = part.split("=")
        need(key not in fields, "duplicate trace field")
        if key in ("mode", "status"):
            fields[key] = text
        else:
            need(re.fullmatch("0|[1-9][0-9]*", text), "invalid trace count")
            fields[key] = int(text)
    need(wire(fields) == wire(reported), "boundary marker changed")
    return fields


def treatment(job, plan, launch, pin):
    need(launch["pin"] == pin and wire(launch["job"]) == wire(job), "launch drift")
    arm, env, api = job["arm"], launch["env"], job["api"]
    app = plan["binaries"]["stock" if arm == "S" else "patch"][api]["path"]
    need(launch["argv"][0] == app and env.get("TL_PATH_UNION") == MODES[arm]
         and env.get("TL_PATH_UNION_TRACE") == (None if job["block"] else "1"), "wrong treatment")
    size = str(plan["config"]["memory_mib"])
    if api == "ids":
        need(launch["argv"][4] == size, "embedded budget")
    else:
        need([a for a in launch["argv"] if a.startswith("--query-memory-mb=")]
             == ["--query-memory-mb="+size], "server budget")


def extract(folder, profile, jobs, plan):
    pin = digest(wire(plan))
    seals, issues, rows, bodies = [], [], [], {}
    if (folder/"start.json").exists():
        need(one(folder/"start.json")["pin"] == pin, "mismatched start")
    else:
        issues.append(["profile", "no_start"])
    names = {job["name"] for job in jobs}
    if folder.exists():
        need({d.name for d in folder.iterdir() if d.name.isdecimal()} <= names, "extra worker")
    attempted = 0
    for job in jobs:
        name = job["name"]
        path = folder/name
        calls = list(assignments(job))
        records = []
        if (path/"receipt.json").is_file():
            treatment(job, plan, one(path/"launch.json"), pin)
            end = one(path/"receipt.json")
            data = (path/"samples.jsonl").read_bytes()
            log = (path/"stderr").read_bytes()
            need(digest(data) == end["samples_sha"] and digest(log) == end["log_sha"], "worker receipt")
            records = data.splitlines(keepends=True)
            need(type(end["attempted"]) is int and len(records) == end["attempted"] <= len(calls),
                 "worker count")
            if not (end["safe"] is True and end["forced"] is False
                    and end["rc"] == (-15 if job["api"] == "http" else 0) and "error" not in end):
                issues.append([name, "unclean"])
            cursor = end.get("initial_stderr", 0)
            seals.append([name, end["samples_sha"], end["log_sha"]])
        else:
            issues.append([name, "unverified" if path.exists() else "missing"])
        for i, (phase, key) in enumerate(calls):
            if i >= len(records):
                rows.append([name, phase, key, "blocked", None, None, None, None, None, None])
                continue
            item = parse(records[i])
            need(wire(item) == records[i] and (item["phase"], item["case"]) == (phase, key), "raw assignment")
            attempted += 1
            code, result, claim = item["body"], item["record"], item["score"]
            stop = item["stderr_end"]
            need(type(stop) is int and type(cursor) is int and 0 <= cursor <= stop <= len(log), "log offset")
            event = None
            if key.startswith("boundary_"):
                event = boundary_event(log[cursor:stop], claim.get("event"))
            cursor = stop
            rows.append([name, phase, key, result["status"], code, result.get("id_rows"),
                         result.get("http_status"), claim["verdict"], claim["correct"], event])
            if code is not None:
                need(type(code) is str and HEX.fullmatch(code), "body identifier")
                response = folder/"bodies"/code
                need(not response.is_symlink() and response.is_file()
                     and response.stat().st_size <= BODY_LIMIT, "response path")
                raw = response.read_bytes()
                need(digest(raw) == code, "response hash")
                if code not in bodies:
                    bodies[code] = base64.b64encode(raw).decode("ascii")
    final = one(folder/"final.json") if (folder/"final.json").exists() else {}
    if not (final.get("pin") == pin and final.get("closed") == len(seals) == len(jobs)
            and final.get("assigned") == len(rows) and final.get("attempted") == attempted == len(rows)
            and final.get("rechecked") is True):
        issues.append(["profile", "incomplete"])
    if final.get("admissible") is not True:
        issues.append(["profile", "producer_rejected"])
    return dict(profile=profile, plan=pin, schedule=digest(wire(jobs)), workers=seals,
                issues=issues, rows=rows, bodies=bodies)


def transition(arm, event, witness, budget):
    if MODES[arm] is None:
        need(event is None, "unexpected stock trace")
        return "no_marker"
    need(type(event) is dict and event["mode"] == MODES[arm] and event["status"] in ("accepted", "declined"),
         "boundary dispatch")
    regular = set("arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split())
    single = arm in ("A", "B")
    if single:
        regular.update(("id_capacity", "rank_bytes", "stack_capacity", "domain_complete"))
    need(event.keys() == regular | {"mode", "status"}
         and all(type(event[k]) is int and event[k] >= 0 for k in regular), "boundary fields")
    accepted = event["status"] == "accepted"
    need(event["arms"] == 4 and event["rows"] == int(accepted), "boundary cardinality")
    n = event["candidates"]
    complete = event.get("domain_complete", 1)
    need(complete in (0, 1) and (n == witness["candidate_count"] if complete
                               else n <= witness["candidate_count"] and not accepted), "candidate domain")
    if single:
        rank, stack, slots = event["rank_bytes"], event["stack_capacity"], event["id_capacity"]
        if rank:
            need(complete and rank == (witness["rank_bytes"] if arm == "A" else 4), "rank transition")
            need(event["scc_bytes"] == rank * (3*n + 4*stack) and n <= slots and stack <= n,
                 "rank storage")
            need(not accepted or stack > 0, "accepted without stack")
        else:
            need(not accepted and stack == event["scc_bytes"] == event["edge_seeks"] == 0, "empty search")
        need(8 * slots + event["scc_bytes"] <= budget << 20, "budget")
    return event["status"]


def evaluate(packet, panel):
    p, cases, expected, orders, witnesses, refs, jobs, plan = panel
    need(set(packet) == {"profile", "plan", "schedule", "workers", "rows", "bodies", "issues"},
         "receipt fields")
    need(wire(packet["profile"]) == wire(p) and packet["schedule"] == digest(wire(jobs)), "profile drift")
    need(packet["plan"] == enrollment()["plans"][p["name"]]
         and (plan is None or packet["plan"] == digest(wire(plan))), "plan drift")
    seals = packet["workers"]
    need(all(len(row) == 3 and HEX.fullmatch(row[1]) and HEX.fullmatch(row[2]) for row in seals),
         "worker seals")
    if not packet["issues"]:
        need([s[0] for s in seals] == [j["name"] for j in jobs], "worker roster")
    samples, bodies = iter(packet["rows"]), {}
    for code, data in packet["bodies"].items():
        raw = base64.b64decode(data, validate=True)
        need(len(raw) <= BODY_LIMIT and digest(raw) == code, "response drift")
        bodies[code] = raw
    summary, parts, issues = Counter(), defaultdict(Counter), []
    cache, used, probes = {}, set(), []
    for job in jobs:
        name, api, arm = job["name"], job["api"], job["arm"]
        for phase, key in assignments(job):
            row = next(samples, None)
            need(type(row) is list and len(row) == 10 and row[:3] == [name, phase, key], "call order")
            status, code, count, http, verdict, correct, event = row[3:]
            summary["assigned"] += 1
            case = dict(job=name, api=api, arm=arm, phase=phase, case=key, status=status)
            if status != "blocked":
                summary["attempted"] += 1
                if key in witnesses:
                    route = transition(arm, event, witnesses[key], p["memory_mib"])
                    probes.append(dict(**case, route=route, event=event))
                else:
                    need(event is None, "unexpected event")
            if status != "ok":
                need(code is None and count is None, "unexpected partial answer")
                if status == "blocked":
                    result = "blocked"
                elif status == "memory_limit" and cases[key]["policy"] == "pressure":
                    need(http == (503 if api == "http" else None), "memory status")
                    result = "refusal"
                else:
                    result = "error"
                if status == "blocked":
                    need(event is None and verdict is None and correct is None and http is None, "blocked receipt")
                else:
                    need(verdict == status and correct is False, "failure score")
            else:
                need(code in bodies and http is None, "missing response")
                used.add(code)
                if (code, key) not in cache:
                    try:
                        cache[code, key] = score(key, answer(bodies[code]), expected, orders)
                    except (ValueError, TypeError, RecursionError):
                        cache[code, key] = None
                typed = cache[code, key]
                if typed is None:
                    result = "invalid"
                elif ((api == "ids" and (type(count) is not int or count != typed["rows"]))
                      or (api == "http" and count is not None)):
                    result = "count_error"
                elif typed["registered"]:
                    result = "match"
                else:
                    result = "legal_other" if typed["legal"] else "mismatch"
                if (verdict == "match") != (result == "match") or correct is not (result == "match"):
                    case["producer_disagrees"] = True
                    result = "verdict_error"
                if key in refs and typed is not None:
                    if key in SLICES:
                        summary["arq_slice_legal"] += int(typed["legal"])
                        summary["arq_slice_equal_bag"] += int(typed["bag"] == refs[key]["bag"])
                    else:
                        field = "sequence" if key == "ordered" else "bag"
                        same = typed[field] == refs[key][field]
                        summary["arq_direct"] += int(same)
                        if not same:
                            result = "arq_mismatch"
            if result != "match":
                issues.append(dict(**case, result=result))
            summary[result] += 1
            parts[f"{api}/{arm}/{phase}"][result] += 1
    need(next(samples, None) is None and used == bodies.keys() and summary["assigned"] == p["assigned"],
         "surplus evidence")
    valid = not packet["issues"] and all(x["result"] == "refusal" for x in issues)
    return dict(profile=p["name"], plan=packet["plan"], summary=summary, by_group=parts, exceptions=issues,
                admission=valid, all_correct=valid and not issues, profile_issues=packet["issues"],
                boundary=probes, reference_packet=PACKETS.get(MATCH.get(p["name"])),
                packet_sha256=digest(wire(packet)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--trial", type=Path)
    mode.add_argument("--archive", type=Path)
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--index-sha256")
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    index = registration_index(args.index, args.index_sha256)
    need(not args.trial or args.registration, "trial requires registration")
    need(not args.export or args.trial, "export requires raw trial")
    if args.export:
        args.export.mkdir()
    if args.archive:
        need({p.name for p in args.archive.glob("*.json.gz")} == {p+".json.gz" for p in PROFILES},
             "answer archive membership")
    results = []
    for panel in panels(args.registration, index):
        p, *_, jobs, plan = panel
        name = p["name"]
        if args.trial:
            receipt = extract(args.trial/name/"run", p, jobs, plan)
        else:
            receipt = parse(compressed(args.archive/(name+".json.gz")))
        if args.export:
            with (args.export/(name+".json.gz")).open("xb") as out:
                out.write(gzip.compress(wire(receipt), mtime=0))
        results.append(evaluate(receipt, panel))
    need(tuple(x["profile"] for x in results) == PROFILES, "profile membership")
    sys.stdout.buffer.write(wire(results))
    return int(not all(x["admission"] for x in results))


if __name__ == "__main__":
    main()
