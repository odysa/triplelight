"""Replay the published BI pair-fold records. No engine, external inputs or network."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import gzip
import json
import re
import shutil
import sys
from tempfile import TemporaryDirectory

BASE = Path(__file__).resolve().parent
E = BASE / "evidence"
SRC = BASE / "source"
KIT = "ee22a72584e2dd38012abbb6470d773d4cec9219029ee2028c25c86d24513504"
CANDIDATE = "3090067b7d741b0b3467a2b8e0317ed6434a5d0c60a0e83929cc3e0005dc3092"


def need(condition, error):
    if not condition:
        raise ValueError(error)


def digest(data):
    return sha256(data).hexdigest()


def checksums():
    inventory = []
    for f in BASE.rglob("*"):
        need(not f.is_symlink(), "symbolic link")
        if f.is_file() and f != BASE / "SHA256SUMS":
            inventory.append(str(f.relative_to(BASE)))
    return "".join(digest((BASE / f).read_bytes()) + "  " + f + "\n" for f in sorted(inventory))


def unpack(dest):
    """Recreate the registered harness and uncompressed source deltas."""
    dest.mkdir()
    kit = dest / "driver"
    shutil.copytree(SRC / "driver", kit)
    need(digest((kit / "SHA256SUMS").read_bytes()) == KIT, "unrecognized acquisition code")
    # Restore the recorded terminal blank lines before verifying the original kit.
    for name in ("audit.py", "collect.py", "events.py", "protocol.py", "study.py", "tests.py"):
        path = kit / name
        path.write_bytes(path.read_bytes() + b"\n")
    text = json.loads((SRC / "fixtures-text.json").read_bytes())
    for key, data in text.items():
        need(re.fullmatch(r"(queries/\w+\.rq|jena/(bsbm|bi11)/\w+\.json)", key), "fixture name")
        f = kit / key
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("xb") as stream:
            stream.write(data.encode())
    names = sorted(str(f.relative_to(kit)) for f in kit.rglob("*") if f.is_file() and f.name != "SHA256SUMS")
    manifest = "".join(digest((kit / k).read_bytes()) + "  " + k + "\n" for k in names)
    need(manifest.encode() == (kit / "SHA256SUMS").read_bytes(), "acquisition files changed")
    pins = json.loads((E / "commitments.json").read_bytes())
    for name, tag in (("pair", "trial"), ("stock", "stock"), ("rejected", "rejected")):
        data = gzip.decompress((SRC / (name + ".patch.gz")).read_bytes())
        need(digest(data) == pins[tag + "_source"], "patch changed")
        (dest / (name + ".patch")).write_bytes(data)
    need(pins["trial_source"] == CANDIDATE and pins["kit"] == KIT, "source identities")
    return kit


def load(kit):
    global audit, p, events, design, pins, chart
    sys.path.insert(0, str(kit))
    import study
    import audit
    import events
    import protocol as p
    sys.path.insert(0, str(BASE))
    import chart
    pins = json.loads((E / "commitments.json").read_bytes(), object_pairs_hook=p.o.unique)
    design = p.read(E / "design.json")
    need(p.digest(E / "design.json") == pins["calibration"], "design changed")
    need(p.wire(design) == p.wire(study.specification()), "design or reference mismatch")
    historical = p.o.inspect((kit / "prior-q4.json").read_bytes())
    need(historical["typed_sha256"] == p.DATABASES["bi11"]["prior_q4"], "wrong prior answer")
    need(p.o.compare(historical, design["references"]["bi11"][p.Q4]) == "terms_or_multiplicity",
         "unexpected historical Q4 class")
    files = {f.stem: f for f in (E / "bodies").glob("*.json")}
    need(len(files) == 12 and all(p.digest(f) == h for h, f in files.items()), "response hashes")
    records = [json.loads(line, object_pairs_hook=p.o.unique)
               for line in (E / "sessions.jsonl").read_bytes().splitlines()]
    need(set(files) == {h for r in records for h in r["answers"]}, "response coverage")
    return records


def session(record, job):
    need(job == record["job"], "assignment drift")
    timed = job["phase"] == "timed"
    http = job["api"] == "http"
    launch = p.command(dict(work="work", kit_path="kit", stock=pseudo(), trial=pseudo()),
                       job, 50000 if http else None)
    keys = {"TL_PAIR_FOLD", "TRIPLELIGHT_TRACE_PLAN", "BENCH_CACHE_MIB", "RAYON_NUM_THREADS"}
    need(record["env"] == {k: v for k, v in launch["env"].items() if k in keys}, "selector drift")
    end = record["end"]
    need(audit.sidecar_ok(job, end) and end["rc"] == (-15 if http else 0) and
         not end["forced"] and end["rss_bytes"] > 0 and not {"error", "stats_error"} & end.keys(),
         "process or sidecar")
    elapsed = end["exit_ns"] - end["start_ns"]
    lines = record["stream"]
    for line in lines:
        need("\n" not in line and (events.OPEN[job["api"]].fullmatch(line) or
             events.TICK[job["api"]].fullmatch(line) or
             line.startswith(("plan_trace ", "column_cache ", "pair_cache "))), "unknown record")
    opening, chunks, tail = events.split(job, "\n".join(lines).encode())
    need(not tail and opening is not None and 0 <= opening <= elapsed + 5_000_000, "startup/trace")
    refs = design["references"][job["suite"]]
    samples = []
    claims = dict(record["digests"])
    capture = claims.pop("capture")
    need(set(claims) == {"stream", "launch.json", "exit.json"}, "commitment fields")
    prior = end.get("ready_ns")
    if http:
        need(end["start_ns"] < prior, "readiness")
    for i, (slot, (ticks, notes), h) in enumerate(zip(p.calls(job), chunks, record["answers"], strict=True)):
        index, turn, key = slot
        need(re.fullmatch("[0-9a-f]{64}", h), "wire identity")
        claims[f"answers/{index}-{turn}.json"] = h
        actual = audit.inspect_slot(job, i, slot, refs, ticks, notes, E / "bodies" / (h + ".json"), end)
        expected = "historical_q4" if job["suite"] == "bi11" and key == p.Q4 else "exact"
        need(actual["status"] == expected and actual["wire_sha256"] == h, "answer, clock or Q4 drift")
        need("trace" in actual and (actual["trace"] is None) == timed, "route drift")
        if http:
            need(prior < actual["start_ns"], "HTTP overlap")
            prior = actual["end_ns"]
        samples.append(actual)
    need(digest(p.wire(claims)) == capture, "response sequence commitment")
    need(0 < sum(s["ns"] for s in samples) <= elapsed, "process clock envelope")
    return dict(job=job, samples=samples, end=end, engine_open_ns=opening, qualified=True)


def pseudo():
    # Only the four relevant environment choices survive publication.
    return {api: dict(file=name) for api, name in p.APIS.items()}


def compare_traces(sessions):
    controls = {}
    for sess in sessions:
        j = sess["job"]
        if j["phase"] != "timed":
            key = j["suite"], j["phase"], j["api"]
            controls.setdefault(key, {})[j["arm"]] = [r["trace"] for r in sess["samples"]]
    need(len(controls) == 6, "incomplete diagnostic panel")
    for arms in controls.values():
        need(arms.keys() == p.ARM.keys(), "missing diagnostic arm")
        for a, b, c, d in zip(*(arms[x] for x in "SOJP"), strict=True):
            def columns(trace):
                return [{k: v for k, v in col.items() if k != "resident"} for col in trace["columns"]]
            need(columns(a) == columns(b) == columns(c) == columns(d), "ordinary admission")
            need(c.get("pair") == d.get("pair"), "pair admission")
            for x in d.get("pair", []):
                need(x.get("delta_to_ready_prediction", 0) == 0, "pair accounting")


def replay(records):
    (begin, middle), (resume, finish) = pins["stages_ns"]
    need(begin == 0 < middle < resume < finish, "stage chronology")
    last = 0
    stats = {}
    sessions = []
    for row, job in zip(records, design["schedule"], strict=True):
        sess = session(row, job)
        end = sess["end"]
        lo, hi = pins["stages_ns"][int(job["phase"] == "timed")]
        need(max(lo, last) < end["start_ns"] < end["exit_ns"] < hi, "worker overlap")
        last = end["exit_ns"]
        if job["opening"] == "reopen":
            need(end["before"] == stats[job["store"]], "reopen sidecar identity")
        stats[job["store"]] = end["after"]
        sessions.append(sess)
    compare_traces(sessions)
    counts = Counter((s["job"]["phase"] == "timed", r["status"]) for s in sessions for r in s["samples"])
    need(counts == {(False, "exact"): 368, (False, "historical_q4"): 16,
                    (True, "exact"): 960, (True, "historical_q4"): 64}, "coverage drift")
    effects = audit.effects(dict(qualified=True, sessions=sessions[24:]))
    for k, panel in effects.items():
        for entry in panel["ratios"].values():
            if k.startswith("bi11-"):
                need(not any(t in field for field in entry for t in ("all_ns", "q4", "rss", "process")),
                     "ineligible scale-11 comparison")
    return sessions, effects


def reject_tests(rows):
    from copy import deepcopy
    def bad(key, fn):
        r = deepcopy(rows[0])
        fn(r)
        try:
            session(r, design["schedule"][0])
        except ValueError:
            return
        raise ValueError("accepted " + key)
    bad("different arm", lambda r: r["job"].update(arm="J"))
    bad("lost answer", lambda r: r["answers"].pop())
    bad("wrong response", lambda r: r["answers"].__setitem__(0, r["answers"][6]))
    bad("late startup", lambda r: r["stream"].pop(0))
    bad("missing trace", lambda r: r["stream"].pop(1))
    bad("selector", lambda r: r["env"].update(TL_PAIR_FOLD="prefix"))
    bad("memory", lambda r: r["end"].update(rss_bytes=0))
    bad("commitment", lambda r: r["digests"].update(capture="0"*64))
    for index in (16, 24):
        r = deepcopy(rows[index])
        if index == 16:
            need(r["job"]["suite"] == "bi11", "negative fixture")
            r["answers"][7] = r["answers"][6]
        else:
            r["stream"].insert(1, "plan_trace invalid")
        try:
            session(r, design["schedule"][index])
        except ValueError:
            continue
        raise ValueError("accepted changed negative or timed trace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path, help="also write the exact acquisition kit and patches to a new directory")
    parser.add_argument("--render", type=Path, help="write derived tables and chart to a new directory")
    parser.add_argument("--tests", action="store_true", help="also run rejection probes")
    options = parser.parse_args()
    if options.render is None:
        need(checksums().encode() == (BASE / "SHA256SUMS").read_bytes(), "release inventory mismatch")
    with TemporaryDirectory() as folder:
        kit = unpack(Path(folder) / "unpacked" if options.extract is None else options.extract)
        records = load(kit)
        sessions, effects = replay(records)
        if options.tests:
            reject_tests(records)
        derived = chart.outputs(sessions, effects)
        dest = options.render
        if dest is None:
            need(all((BASE / name).read_bytes() == data for name, data in derived.items()), "derived table or figure drift")
        else:
            dest.mkdir()
            for name, data in derived.items():
                (dest / name).write_bytes(data)
        print("Verified 88 sessions and 1,408 replies. Strict gate FAILED. 80 historical scale-11 Q4 misses.")
        print("Diagnostic 368/384 exact. Timed 960/1024 exact. All 768 timed Q3 calls exact.")
        print("Original effects JSON (unrounded floating-point means may vary across libm builds):",
              "byte match" if digest(p.wire(effects)) == pins["effects"] else "digest differs")


if __name__ == "__main__":
    main()
