"""Independent local reruns of the sparse COUNT procedure. No engine imports here."""
import argparse
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import native
import protocol as c
import transport

SOURCES = "2266c09ca22aa504bf23f56229eaf922f28ad14c450ac7b5a980e06eabfef038"
FIXTURE = "d5c3feb7a1592543d0febf71ccdde5225e32eba8420ee5e04c093d533304c36a"
COHORT = "ff3391a63a0ef6d6ead6be899396487cfe156823c98d01d7e39aded83f64c313"
APIS = ("embedded", "rust-json", "http")
ARMS = ("TL", "OX")


def read(file):
    return c.decode(file.read_bytes())


def sources():
    path = HERE / "sources.json"
    c.require(c.sha(path) == SOURCES, "source index changed")
    info = read(path)
    for key, pin in info["files"].items():
        c.require(c.sha(HERE / key) == pin, "changed source " + key)
    for row in info["exact_ranges"]:
        data = (HERE / row["file"]).read_bytes()
        offset = row["offset"]
        span = data[offset:offset + row["length"]]
        c.require(sha256(span).hexdigest() == row["sha256"], "source range")
    return info


def stage_rust(out):
    # The fresh output has two independent crates. The sibling checkout is read-only.
    info = sources()
    c.require(not out.exists() and (out.parent / "triplelight/Cargo.toml").is_file(),
              "choose a fresh folder beside the triplelight checkout")
    out.mkdir()
    for file in info["files"]:
        if file.startswith("rust/"):
            dest = out / file[5:].removesuffix(".in")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write((HERE / file).read_bytes())


def cohort(counts, schedule):
    body = c.canonical(dict(counts=counts, schedule=schedule))
    c.require(sha256(body).hexdigest() == COHORT, "different answers or assignments")


def registration(api, paths):
    sources()
    c.require(sys.version_info[:2] == (3,12), "CPython 3.12 required")
    c.require(api in APIS, "interface")
    required = {"python", "input"}
    if api != "http":
        required.add("packages")
    if api != "embedded":
        required.update(ARMS)
    c.require(set(paths) == required and all(Path(v).is_absolute() for v in paths.values()),
              "wrong local inputs for this interface")
    c.require(paths["python"] == sys.executable, "use the registered Python executable")
    c.configure(paths)
    c.require(c.sha(c.FIX / "plan.json") == FIXTURE, "fixture registration")
    graph = read(c.FIX / "plan.json")
    for name, pin in graph["files"].items():
        c.require(c.sha(c.FIX / name) == pin, "changed input " + name)
    expected = read(c.FIX / "expected.json")
    counts = {"gate": str(c.N)}
    for label in graph["order"]:
        record = expected[label]
        value = record["results"]["bindings"][0]["n"]["value"]
        c.exact(c.canonical(record), int(value))
        counts[label] = value
    cohort(counts, c.schedule(graph["order"]))
    artifacts = {"python": c.sha(c.PY)}
    if api != "http":
        for key in ("triplelight/__init__.py","triplelight/_triplelight.abi3.so",
                    "pyoxigraph/__init__.py","pyoxigraph/pyoxigraph.abi3.so"):
            artifacts[key] = c.sha(c.PACKAGES / key)
    if api != "embedded":
        for arm in ARMS:
            binary = Path(paths[arm])
            c.require(os.access(binary, os.X_OK), "non-executable " + arm)
            artifacts[arm] = c.sha(binary)
        c.require(artifacts["TL"] != artifacts["OX"], "identical engine executables")
    if api == "http":
        c.require(sys.platform == "darwin" and Path("/usr/sbin/lsof").is_file(),
                  "the recorded listener check requires macOS lsof")
    return dict(schema=1, api=api, fixture=FIXTURE, sources=SOURCES, runner=c.sha(HERE/"run.py"),
                paths=paths, artifacts=artifacts, schedule=c.schedule(graph["order"]), counts=counts)


def receipt(out):
    keys = ["plan.json", "session.json", "states.json"]
    names = ("create.log","measure.log","server.log","calls.jsonl","lifecycle.json","replies.bin")
    for i in range(8):
        keys.extend(f"{i:02d}/{name}" for name in names if (out/f"{i:02d}"/name).is_file())
    return {k:c.sha(out/k) for k in keys}


def regrade(folder, plan, job, span, ok):
    if plan["api"] == "rust-json":
        stream = native.Replies(job, plan["counts"])
        path = folder/"replies.bin"
        if path.is_file():
            try:
                c.require(path.stat().st_size <= native.CAPTURE_LIMIT, "capture limit")
                stream.feed(path.read_bytes())
            except (TypeError, ValueError):
                if ok:
                    raise
        if ok:
            stream.finish(span)
        return stream.grades(), stream.times
    calls, lifecycle = folder/"calls.jsonl", folder/"lifecycle.json"
    data = calls.read_bytes() if calls.is_file() else b""
    life = read(lifecycle) if lifecycle.is_file() else None
    return transport.samples(data, job["labels"], plan["counts"], life)


def replay(out, pin, seal):
    sources()
    c.require(c.sha(out/"receipt.json") == seal and read(out/"receipt.json") == receipt(out),
              "changed receipt or capture")
    c.require(c.sha(out/"plan.json") == pin, "changed registration")
    plan, states, session = [read(out/f"{key}.json") for key in ("plan","states","session")]
    api = plan["api"]
    cohort(plan["counts"], plan["schedule"])
    c.require(plan["fixture"] == FIXTURE and plan["runner"] == c.sha(HERE/"run.py")
              and plan["sources"] == SOURCES and api in APIS, "different study")
    c.require(session["api"] == api and session["initial"] >= c.START_FREE
              and len(states) == len(plan["schedule"]) == 8, "invalid session")
    previous, stopped, starts, clocks = 0, False, [], {}
    for i, (job, state) in enumerate(zip(plan["schedule"], states, strict=True)):
        where, stages, status = out/f"{i:02d}", state["stages"], state["status"]
        c.require(state["slot"] == i and status in ("ok","failed","blocked")
                  and (status == "blocked") == stopped, "nonterminal failure")
        stopped |= status == "failed"
        if status == "blocked":
            c.require(not where.exists() and not stages, "blocked start ran")
        span = None
        if status == "ok":
            for name in ("create.log","measure.log"):
                c.require((where/name).is_file(), "missing stage log")
            previous = native.check_stages(stages,session,previous)
            span = previous - stages[1]["start"]
            if api != "rust-json":
                life = read(where/"lifecycle.json")
                c.require((life["api"],life["block"],life["arm"]) == (api,job["block"],job["arm"]),
                          "worker identity")
                transport.closed(api, life, stages, session["initial"])
                if api == "http":
                    c.require(life["route"] == ("/sparql" if job["arm"]=="TL" else "/query")
                              and (where/"server.log").is_file(), "listener route")
        grades, times = regrade(where, plan, job, span, status=="ok")
        starts.append(dict(slot=i, block=job["block"], arm=job["arm"], status=status, **grades))
        if status == "ok":
            c.require(grades["gate"] == "matched" and grades["matched"] == 30, "incomplete grade")
            for phase in (0,1):
                clocks[job["block"],job["arm"],phase] = times[phase]
    return dict(api=api, scheduled=240, gate_assignments=8, starts=starts,
                paired=None if stopped else c.summary(clocks))


def acquire(plan_file, pin, out):
    c.require(c.sha(plan_file) == pin, "plan pin")
    plan = read(plan_file)
    api = plan["api"]
    current = registration(api, plan["paths"])
    c.require(sha256(c.canonical(current)).hexdigest() == pin, "input or build drift")
    c.require(out.is_absolute() and not out.exists() and out.parent.is_dir(), "fresh absolute output")
    out = out.resolve()
    c.require(not any(out.is_relative_to(p.resolve()) for p in (c.FIX, HERE)), "protected input tree")
    initial = shutil.disk_usage(out.parent).free
    c.require(initial >= c.START_FREE, "need 1536 MiB free")
    os.umask(0o077)
    out.mkdir(mode=0o700)
    transport.write(out/"plan.json",plan)
    transport.write(out/"session.json",dict(api=api,initial=initial))
    states = [dict(slot=i,status="blocked",stages=[]) for i in range(8)]
    for i,(state,job) in enumerate(zip(states,plan["schedule"],strict=True)):
        state["status"] = "failed"
        try:
            folder = out/f"{i:02d}"
            folder.mkdir()
            transport.admission(folder,initial)
            work = Path(tempfile.mkdtemp(prefix="scratch-", dir=folder))
            arm = job["arm"]
            if api != "embedded":
                exe = Path(plan["paths"][arm])
                c.require(c.sha(exe)==plan["artifacts"][arm], "engine changed")
            deadline = time.monotonic() + c.DEADLINE
            for phase in ("create","measure"):
                if api == "rust-json" and phase == "measure":
                    result = native.measure(exe,job,plan["counts"],folder,work,initial,deadline)
                else:
                    driver = "http" if api == "http" else "embedded"
                    result = transport.stage(phase,driver,i,folder,work,initial,deadline,pin)
                state["stages"].append(result)
                c.require(result["rc"] == 0 and time.monotonic() < deadline, "worker failure or cap")
            if api != "embedded":
                c.require(c.sha(exe)==plan["artifacts"][arm], "engine changed")
            shutil.rmtree(work)
            state["status"] = "ok"
        except (Exception,KeyboardInterrupt) as error:
            state["error"] = f"{type(error).__name__}: {error}"
            break
    transport.write(out/"states.json",states)
    transport.write(out/"receipt.json",receipt(out))
    seal = c.sha(out/"receipt.json")
    print("receipt",seal,flush=True)
    report = replay(out,pin,seal)
    transport.write(out/"summary.json",report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode",required=True)
    modes.add_parser("stage-rust").add_argument("out",type=Path)
    p = modes.add_parser("plan")
    p.add_argument("api", choices=APIS)
    p.add_argument("--input", type=Path, required=True)
    for field in ("packages","tl","ox"):
        p.add_argument("--"+field, type=Path)
    for action in ("run","replay"):
        p = modes.add_parser(action)
        p.add_argument("--pin", required=True)
        p.add_argument("--out", type=Path, required=True)
        if action == "run":
            p.add_argument("--plan", type=Path, required=True)
        else:
            p.add_argument("--receipt", required=True)
    args = parser.parse_args()
    if args.mode == "stage-rust":
        stage_rust(args.out)
        return 0
    if args.mode == "plan":
        paths = {"python":sys.executable, "input":str(args.input.resolve())}
        for key in ("packages","TL","OX"):
            value = getattr(args,key.lower())
            if value is not None:
                paths[key] = str(value.resolve())
        sys.stdout.buffer.write(c.canonical(registration(args.api,paths)))
        return 0
    if args.mode == "run":
        with (HERE/"run.py").open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            report = acquire(args.plan,args.pin,args.out)
    else:
        report = replay(args.out,args.pin,args.receipt)
    print(c.canonical(report).decode(),end="")
    return 0 if report["paired"] is not None else 3


if __name__ == "__main__":
    raise SystemExit(main())
