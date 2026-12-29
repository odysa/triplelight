"""Read the original six-arm workers once or replay the sealed answer projection."""

import argparse
import base64
from collections import Counter, defaultdict
import gzip
from itertools import product
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import MATCH, PACKETS, roster, compressed, one, panels, registration_index
from routes import MODES, compare, event_from_log, route
from sparse import MAX_SLOTS, SLOT, capacity, fixed, sufficient
from truth import BODY_LIMIT, SLICES, answer, digest, file_hash, need, parse, score, wire

HEX = re.compile("[0-9a-f]{64}")
MEMORY = b"query needs more memory than its budget"


def assignments(job):
    phases = ("first", "repeat") if job["block"] else ("diagnostic",)
    return product(phases, job["order"])


def treatment(job, plan, launch, pin, output):
    need(launch["pin"] == pin and wire(launch["job"]) == wire(job), "launch drift")
    arm, api = job["arm"], job["api"]
    app = plan["binaries"]["stock" if arm == "S" else "patch"][api]["path"]
    memory = str(plan["config"]["memory_mib"])
    scratch = str(Path(output)/job["name"]/"scratch")
    env = dict(LC_ALL="C", PATH="/usr/bin:/bin", TMPDIR=scratch, TRIPLELIGHT_SCRATCH_DIR=scratch,
               TRIPLELIGHT_HOST="127.0.0.1", RAYON_NUM_THREADS="1")
    if MODES[arm]:
        env["TL_PATH_UNION"] = MODES[arm]
    if not job["block"]:
        env["TL_PATH_UNION_TRACE"] = "1"
    port = launch["port"]
    store = str(Path(output)/"store")
    if api == "ids":
        need(port is None, "embedded port")
        argv = [app, store, "32", "10", memory, "100000", str(BODY_LIMIT)]
    else:
        need(type(port) is int and 1024 <= port < 65536, "HTTP port")
        argv = [app, "serve", store, str(port), "--disk", "--no-stats", "--cache-mb=32",
                "--query-memory-mb="+memory, "--query-timeout=10"]
    need(launch["env"] == env and launch["argv"] == argv, "treatment drift")


def payload(folder, part, code, saved):
    if code is None:
        return
    need(type(code) is str and HEX.fullmatch(code), "body identifier")
    if code not in saved:
        path = folder/part/code
        need(not path.is_symlink() and path.is_file() and path.stat().st_size <= BODY_LIMIT, "body file")
        data = path.read_bytes()
        need(digest(data) == code, "body bytes")
        saved[code] = base64.b64encode(data).decode("ascii")


def extract(folder, profile, jobs, plan):
    pin = digest(wire(plan))
    seals, issues, rows, bodies, errors = [], [], [], {}, {}
    start = folder/"start.json"
    output = None
    if start.exists():
        init = one(start)
        need(init["pin"] == pin, "mismatched start")
        output = init["output"]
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
        records, log, cursor, unverified = [], b"", 0, 0
        if (path/"receipt.json").is_file():
            launch = one(path/"launch.json")
            treatment(job, plan, launch, pin, output)
            end = one(path/"receipt.json")
            data = (path/"samples.jsonl").read_bytes()
            log = (path/"stderr").read_bytes()
            need(digest(data) == end["samples_sha"] and digest(log) == end["log_sha"], "worker receipt")
            records = data.splitlines(keepends=True)
            need(type(end["attempted"]) is int and len(records) == end["attempted"] <= len(calls),
                 "worker count")
            if not (end["safe"] is True and end["forced"] is False
                    and end["rc"] == (-15 if job["api"] == "http" else 0) and "error" not in end
                    and end["admissible"] is True):
                issues.append([name, "unclean"])
            cursor = end.get("initial_stderr", 0)
            need(type(cursor) is int and 0 <= cursor <= len(log), "log start")
            need(b"DIAGONAL342" not in log[:cursor], "startup marker")
            seals.append([name, end["samples_sha"], end["log_sha"], digest(wire(launch)), digest(wire(end))])
        elif (path/"samples.jsonl").is_file():
            # An interrupted worker can have a final torn line. Preserve its
            # commitment without promoting any unsealed bytes into answers.
            data = (path/"samples.jsonl").read_bytes()
            unverified = len(data.splitlines())
            issues.append([name, "unverified", unverified, digest(data)])
        else:
            issues.append([name, "missing"])
        for i, (phase, key) in enumerate(calls):
            if i >= len(records):
                status = "unverified" if i < unverified else "blocked"
                rows.append([name, phase, key, status] + [None]*8)
                continue
            item = parse(records[i])
            need(wire(item) == records[i] and (item["phase"], item["case"]) == (phase, key), "raw assignment")
            attempted += 1
            code, rec, claim = item["body"], item["record"], item["score"]
            stop = item["stderr_end"]
            need(type(stop) is int and cursor <= stop <= len(log), "log offset")
            try:
                event = event_from_log(log[cursor:stop], claim.get("event"))
            except ValueError as exc:
                issues.append([name, phase, key, "trace", str(exc)])
                event = None
            cursor = stop
            error = rec.get("failure_body")
            payload(folder, "bodies", code, bodies)
            payload(folder, "errors", error, errors)
            rows.append([name, phase, key, rec["status"], code, rec.get("id_rows"), rec.get("http_status"),
                         claim["verdict"], claim["correct"], event, error, claim["admissible"]])
            if "trace_error" in claim or rec.get("aborted"):
                issues.append([name, phase, key, "failed exchange or trace"])
        need(b"DIAGONAL342" not in log[cursor:], "orphan marker")
    final = one(folder/"final.json") if (folder/"final.json").exists() else {}
    if not (final.get("pin") == pin and final.get("closed") == len(seals) == len(jobs)
            and final.get("assigned") == len(rows) and final.get("attempted") == attempted == len(rows)
            and final.get("rechecked") is True):
        issues.append(["profile", "incomplete"])
    if final.get("admissible") is not True or final.get("comparison_errors"):
        issues.append(["profile", "producer_rejected"])
    return dict(profile=profile, plan=pin, schedule=digest(wire(jobs)), workers=seals,
                issues=issues, rows=rows, bodies=bodies, errors=errors)


def decode(encoded):
    decoded = {}
    for code, data in encoded.items():
        raw = base64.b64decode(data, validate=True)
        need(len(raw) <= BODY_LIMIT and digest(raw) == code, "response drift")
        decoded[code] = raw
    return decoded


def http_failure(status, http, raw):
    """A budget refusal and a timeout can both have HTTP status 503."""
    if http is None:
        need((raw is not None) == (status == "invalid_answer"), "failure bytes")
        return
    need(raw is not None and type(http) is int and 100 <= http < 600 and http != 200, "failure status")
    if http == 503 and raw.startswith(MEMORY):
        kind = "memory_limit"
    elif http == 503 and raw == b"query timed out":
        kind = "timeout"
    else:
        kind = {400:"syntax", 500:"storage_error", 501:"unsupported"}.get(http, "error")
    need(kind == status, "HTTP rejection misclassified")


def classification(route, result):
    if route == "declined":
        if result == "match":
            return "declined_fallback_match"
        if result == "refusal":
            return "declined_api_refusal"
        return "declined_other"
    return route + "_" + result


def inverse_summary(event, witness, case, budget):
    """Infer a charge interval, not an exact unobserved probe or caller allocation."""
    n = event["candidates"]
    slots = event["stack_bytes"] // SLOT
    info = dict(slots=slots, active=event["active_peak"], depth=event["depth_peak"],
                bucket=event["bucket_peak"], full=event["stack_full"],
                domain_complete=event["domain_complete"], component_peak_bytes=event["component_peak_bytes"])
    if slots:
        ids = event["id_bytes"]
        surplus = budget - ids - fixed(n) - SLOT*slots
        lo = 0 if slots == min(n, MAX_SLOTS) else max(0, surplus-SLOT+1)
        info.update(external_bytes_interval=[lo, surplus], max_slots_before_external=capacity(n, ids, budget))
    if witness and "peaks" in witness:
        expected = witness["peaks"]
        total = case["stats"]["rows"]
        upper = sufficient(case["stats"]["candidates"], expected["depth_peak"], total)
        info.update(required=expected["active_peak"], inferred_ceiling=upper)
    return info


def evaluate(packet, panel, expected_plan):
    p, cases, expected, orders, witnesses, refs, jobs, plan = panel
    need(set(packet) == {"profile", "plan", "schedule", "workers", "rows", "bodies", "errors", "issues"},
         "receipt fields")
    need(wire(packet["profile"]) == wire(p) and packet["schedule"] == digest(wire(jobs)), "profile drift")
    need(packet["plan"] == expected_plan and HEX.fullmatch(expected_plan)
         and (plan is None or expected_plan == digest(wire(plan))), "plan drift")
    seals = packet["workers"]
    need(all(len(row) == 5 and all(HEX.fullmatch(x) for x in row[1:]) for row in seals), "worker seals")
    if not packet["issues"]:
        need([s[0] for s in seals] == [j["name"] for j in jobs], "worker roster")
    samples = iter(packet["rows"])
    bodies, errors = decode(packet["bodies"]), decode(packet["errors"])
    summary, parts, issues = Counter(), defaultdict(Counter), []
    cache, used, rejected, seen = {}, set(), set(), {}
    probes, activation, invalid = [], Counter(), []
    disposition, sparse, saturation = Counter(), [], Counter()
    for job in jobs:
        name, api, arm = job["name"], job["api"], job["arm"]
        for phase, key in assignments(job):
            row = next(samples, None)
            need(type(row) is list and len(row) == 12 and row[:3] == [name, phase, key], "call order")
            status, code, count, http, verdict, correct, event, error, admitted = row[3:]
            summary["assigned"] += 1
            case = dict(job=name, api=api, arm=arm, phase=phase, case=key, status=status)
            if status in ("blocked", "unverified"):
                need(row[4:] == [None]*8, "unconfirmed receipt")
                decision = result = status
            else:
                summary["attempted"] += 1
                try:
                    decision = route(arm, phase, event, cases[key], witnesses.get(key), p["memory_mib"])
                except ValueError as exc:
                    invalid.append(dict(**case, event=event, reason=str(exc)))
                    decision = "invalid_route"
                if status != "ok":
                    need(code is None, "unexpected partial answer")
                    if error is not None:
                        need(error in errors, "missing HTTP error")
                        rejected.add(error)
                    if api == "http":
                        http_failure(status, http, errors.get(error))
                    else:
                        need(error is None and http is None, "HTTP error on embedded call")
                    if status == "memory_limit" and cases[key]["policy"] == "pressure":
                        need(count is None and http == (503 if api == "http" else None), "memory status")
                        result = "refusal"
                    else:
                        result = "error"
                    need(verdict == status and correct is False, "failure score")
                else:
                    need(code in bodies and http is None and error is None, "missing response")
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
                if ((verdict == "match") != (result == "match") or correct is not (result == "match")
                        or admitted is not (result in ("match", "refusal"))):
                    case["producer_disagrees"] = result
                    result = "verdict_error"
            if phase == "diagnostic":
                activation[f"{api}/{arm}/{decision}"] += 1
                fate = classification(decision, result)
                disposition[f"{api}/{arm}/{fate}"] += 1
                if arm == "K" and decision in ("accepted", "declined"):
                    study = inverse_summary(event, witnesses.get(key), cases[key], p["memory_mib"] << 20)
                    sparse.append(dict(**case, **study, disposition=fate))
                    if study["full"]:
                        saturation[fate] += 1
                if decision in ("accepted","declined"):
                    seen.setdefault((api,key),{})[arm] = event,result=="match"
                if cases[key]["policy"] == "pressure" or decision == "declined":
                    probes.append(dict(**case, route=decision, event=event, result=result, error=error))
            if result != "match":
                issues.append(dict(**case, result=result, route=decision, evidence=code or error))
            summary[result] += 1
            parts[f"{api}/{arm}/{phase}"][result] += 1
    need(next(samples, None) is None and used == bodies.keys() and rejected == errors.keys()
         and summary["assigned"] == p["assigned"], "surplus evidence")
    mismatches, effects = compare(seen)
    invalid.extend(mismatches)
    valid = not packet["issues"] and not invalid and all(x["result"] == "refusal" for x in issues)
    commitments = [[key, code, value] for (code, key), value in sorted(cache.items())]
    return dict(profile=p["name"], plan=packet["plan"], summary=summary, by_group=parts, exceptions=issues,
                admission=valid, all_correct=valid and not issues, profile_issues=packet["issues"],
                effects=effects, pressure=probes, routes=activation, route_errors=invalid,
                diagnostic_outcomes=disposition, sparse=sparse, stack_full=saturation,
                typed_sha256=digest(wire(commitments)),
                reference_packet=PACKETS.get(MATCH.get(p["name"])), packet_sha256=digest(wire(packet)))


def manifest(folder,names):
    return "".join(f"{file_hash(folder/(k+'.json.gz'))}  {k}.json.gz\n" for k in names).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--trial", type=Path)
    mode.add_argument("--archive", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--bound-kit", type=Path)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--index-sha256", required=True)
    parser.add_argument("--adversary",action="store_true")
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    names = roster(args.adversary)
    index = registration_index(args.index,args.index_sha256,args.adversary)
    need(not args.trial or args.registration, "trial requires registration")
    need(not args.export or args.trial, "export requires raw trial")
    if args.trial:
        need((args.trial/"run.started").read_bytes() == args.index.read_bytes(), "wrong run registration")
    if args.export:
        args.export.mkdir()
    if args.archive:
        need({p.name for p in args.archive.iterdir()} == {"SHA256SUMS", *(p+".json.gz" for p in names)},
             "answer archive membership")
        seals = (args.archive/"SHA256SUMS").read_bytes()
        need(digest(seals) == args.archive_sha256 and seals == manifest(args.archive,names), "answer archive seal")
    results = []
    for panel in panels(args.registration,index,args.adversary,args.bound_kit):
        p, *_, jobs, plan = panel
        name = p["name"]
        try:
            if args.trial:
                receipt = extract(args.trial/name/"run", p, jobs, plan)
            else:
                receipt = parse(compressed(args.archive/(name+".json.gz")))
            if args.export:
                with (args.export/(name+".json.gz")).open("xb") as out:
                    out.write(gzip.compress(wire(receipt), mtime=0))
            results.append(evaluate(receipt, panel, index["plans"][name]))
        except (ValueError, TypeError, KeyError, IndexError, OSError, RecursionError) as exc:
            # Preserve acquisition files in place, continue with independent profiles.
            results.append(dict(profile=name, admission=False, all_correct=False,
                                assigned=p["assigned"], integrity_error=str(exc)))
    need(tuple(x["profile"] for x in results) == names, "profile membership")
    if args.export and all((args.export/(name+".json.gz")).is_file() for name in names):
        with (args.export/"SHA256SUMS").open("xb") as out:
            out.write(manifest(args.export,names))
    sys.stdout.buffer.write(wire(results))
    return int(not all(x["admission"] for x in results))


if __name__ == "__main__":
    sys.exit(main())
