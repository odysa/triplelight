"""Repeat the registered layout comparison in an isolated directory."""

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
ROOT = Path.cwd().resolve()
INPUT = ROOT / "inputs"


def sources():
    return {
        path.name: digest(path)
        for path in (
            HERE / "study.py",
            HERE / "pso_session.py",
            HERE / "matched_pso.py",
            HERE / "ArqMatched.java",
            HERE.parent / "pso_merge.py",
        )
    }


def prep():
    from matched_pso import verify

    expected = load(INPUT / "expected.json", EXPECTED)
    for name, info in expected["files"].items():
        require(digest(INPUT / name) == info["sha256"], "input changed")
    for answer in expected["answers"]:
        layout, phase = answer["layout"], answer["phase"]
        path = ROOT / "arq" / f"{layout}-{phase}.srj"
        require(verify(layout, phase, path.read_bytes()) == answer, path.name)
    return expected


def boot():
    if sys.platform == "darwin":
        token = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"]
        )
    elif sys.platform == "linux":
        token = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    else:
        raise RuntimeError("This study requires Linux or macOS")
    return hashlib.sha256(token).hexdigest()


def catalog(data):
    paths = [ROOT / r / b for r in ("main", "fence") for b in ("cli", "ids")]
    paths.extend((ROOT / "arq").glob("*.srj"))
    for layout in LAYOUTS:
        rows = [p for p in (data / layout).rglob("*") if not p.is_dir()]
        require(
            rows and all(p.is_file() and not p.is_symlink() for p in rows),
            "invalid snapshot",
        )
        paths.extend(rows)
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted(paths)}


def design(tag):
    return dict(
        format="matched-repeat-1",
        boot=boot(),
        collector=digest(Path(__file__)),
        platform=platform.system(),
        machine=platform.machine(),
        sources=sources(),
        expected=EXPECTED,
        controls=CONTROLS,
        setup=qual(),
        study=order(),
        data=tag,
        files=catalog(ROOT / tag),
    )


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def digest(p):
    if p.is_symlink() or not p.is_file():
        raise ValueError(p.name)
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, x):
    with path.open("x", encoding="utf8") as f:
        json.dump(
            x,
            f,
            sort_keys=True,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
        )
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    return digest(path)


def load(path, pin):
    require(digest(path) == pin, f"bad {path.name}")
    return json.loads(path.read_bytes())


BINARIES = {"main": "main", "off": "fence", "fence": "fence"}
CONTROLS = {"main": {}, "off": {}, "fence": {"TL_MERGE_SIP": "fence"}}
LAYOUTS = ["dense", "skew", "mixture"]
MODES = ["ids", "http"]
ORDERS = [
    ["main", "off", "fence"],
    ["off", "fence", "main"],
    ["fence", "main", "off"],
    ["fence", "off", "main"],
    ["main", "fence", "off"],
    ["off", "main", "fence"],
]
EXPECTED = "74d5390c3e8675bcccd10cfd7297c75dfe65cc820a0236be4dace4c1f05ef352"


def order():
    pairs = [(layout, mode) for mode in MODES for layout in LAYOUTS]
    schedule = []
    for b in range(6):
        for t in range(6):
            u = (b + t) % 6
            l, m = pairs[u]
            rotation = (b + u) % 4
            phases = [(rotation + i) % 4 for i in range(4)]
            for i, a in enumerate(ORDERS[(b + u) % 6]):
                schedule.append(
                    dict(
                        id=f"b{b}-{l}-{m}-{a}",
                        block=b,
                        position=i,
                        layout=l,
                        mode=m,
                        arm=a,
                        phases=phases,
                    )
                )
    return schedule


def qual():
    return [{**r, "id": "gate-" + r["id"]} for r in order() if r["block"] == 0]


def proof(directory, r, report, expected):
    from matched_pso import verify

    require(
        report == json.loads((directory / "session.json").read_bytes()),
        "session mismatch",
    )
    out = []
    for rec in report["calls"]:
        if rec["status"] != "ok":
            continue
        slot = rec["slot"]
        phase = r["phases"][slot % 4]
        q = (INPUT / f"q{phase}.rq").read_bytes()
        require(
            rec["case"] == phase
            and rec["input_sha256"] == hashlib.sha256(q).hexdigest()
            and rec["query_sha256"]
            == hashlib.sha256(q.removesuffix(b"\n")).hexdigest(),
            "query mismatch",
        )
        file = directory / rec["file"]
        require(
            file.parent == directory and digest(file) == rec["sha256"], "body binding"
        )
        result = verify(r["layout"], r["phases"][slot % 4], file.read_bytes())
        require(
            result in expected["answers"] and result["rows"] == 40960, "wrong answer"
        )
        out.append(dict(**result, slot=slot, sha256=rec["sha256"]))
    return out


def measure(data, r, path, repeat):
    from pso_session import session

    seq = r["phases"] * (2 if repeat else 1)
    b = "ids" if r["mode"] == "ids" else "cli"
    binary = ROOT / BINARIES[r["arm"]] / b
    reqs = [(p, (INPUT / f"q{p}.rq").read_bytes()) for p in seq]
    return session(
        mode=r["mode"],
        binary=binary,
        base=data / r["layout"],
        requests=reqs,
        out=path,
        controls=CONTROLS[r["arm"]],
        timeout_s=60,
        grace_s=2,
        startup_s=30,
        cache_mib=256,
        memory_mib=1024,
        max_bytes=32 << 20,
        rayon_threads=1,
    )


def setup(root, tag, expected):
    root.mkdir()
    plan = design(tag)
    print("PLAN", save(root / "plan.json", plan), flush=True)
    data = ROOT / tag
    records = []
    for r in plan["setup"]:
        d = root / r["id"]
        log = {"id": r["id"]}
        try:
            report = measure(data, r, d, False)
            log["status"] = report["status"]
            log["proofs"] = proof(d, r, report, expected)
            log["ok"] = report["transport_ok"] and len(log["proofs"]) == 4
        except Exception as e:
            log.update(error=repr(e), ok=False)
        records.append(log)
        print(r["id"], log["ok"], log.get("error", log.get("status")), flush=True)
    trace = []
    logs = root / "explain"
    logs.mkdir()
    for layout in LAYOUTS:
        for arm in BINARIES:
            for p in range(4):
                stem = f"{layout}-{arm}-{p}"
                cmd = [
                    ROOT / BINARIES[arm] / "cli",
                    "explain",
                    data / layout,
                    (INPUT / f"q{p}.rq").read_text().strip(),
                    "--disk",
                ]
                obs = dict(id=stem, ok=False)
                try:
                    a = subprocess.run(
                        cmd,
                        cwd=logs,
                        capture_output=True,
                        env=dict(RAYON_NUM_THREADS="1", **CONTROLS[arm]),
                        timeout=90,
                    )
                    (logs / (stem + ".err")).write_bytes(a.stderr)
                    (logs / (stem + ".out")).write_bytes(a.stdout)
                    lines = a.stdout.decode().splitlines()
                    msg = [v for v in lines if v.startswith("physical merge-sip ")]
                    exp = []
                    if arm == "fence":
                        x = int(p == 0)
                        decision = (
                            f"accepted accepted=1 declined=0 considered={640 + x} skipped=384 loaded={256 + x} fence_hits=160"
                            if layout == "skew"
                            else "declined accepted=0 declined=1 considered=0 skipped=0 loaded=0 fence_hits=0"
                        )
                        exp.append(
                            "physical merge-sip request=fence outcome=" + decision
                        )
                    obs.update(
                        want=exp,
                        got=msg,
                        exit=a.returncode,
                        sha=digest(logs / (stem + ".out")),
                    )
                    obs["ok"] = (
                        not a.returncode
                        and exp == msg
                        and any("access=merge in=8192 out=40960" in l for l in lines)
                    )
                except Exception as e:
                    obs.update(error=repr(e))
                trace.append(obs)
    passed = all(r["ok"] for r in records + trace) and plan == design(tag)
    print(
        "READY",
        save(
            root / "ready.json",
            dict(
                sessions=records,
                trace=trace,
                success=passed,
                plan=digest(root / "plan.json"),
            ),
        ),
    )
    require(passed, "qualification failed")


def run(root, tag, planpin, ready):
    plan = load(root / "plan.json", planpin)
    gate = load(root / "ready.json", ready)
    require(
        gate["success"] and gate["plan"] == planpin and plan == design(tag),
        "stale gate",
    )
    require(shutil.disk_usage(root).free > 18_000_000_000, "low start space")
    work = root / "timed"
    work.mkdir()
    entries = []
    t = time.monotonic()
    try:
        for r in plan["study"]:
            free = shutil.disk_usage(root).free
            require(free > 11_000_000_000 and time.monotonic() - t < 2400, "reserve")
            d = work / r["id"]
            row = dict(id=r["id"], utc=time.time_ns(), free=free)
            try:
                result = measure(ROOT / tag, r, d, True)
                row.update(
                    ok=result["transport_ok"], session=digest(d / "session.json")
                )
            except Exception as e:
                row.update(ok=False, error=repr(e))
            row.update(end=time.time_ns())
            entries.append(row)
            save(work / (r["id"] + ".json"), row)
    finally:
        payload = dict(
            boot=boot(),
            plan=planpin,
            ready=ready,
            starts=entries,
            finished_ns=time.time_ns(),
            script=digest(Path(__file__)),
            files=catalog(ROOT / tag),
        )
        print("END", save(root / "end.json", payload), flush=True)
    require(
        payload["boot"] == plan["boot"] and payload["files"] == plan["files"],
        "host or image changed",
    )
    require(all(z["ok"] for z in entries), "transport failed")


def decode(root, tag, expected, planpin, ready, endpin):
    plan = load(root / "plan.json", planpin)
    gate = load(root / "ready.json", ready)
    end = load(root / "end.json", endpin)
    require(gate["success"] and gate["plan"] == planpin and plan == design(tag), "gate")
    require(
        end["boot"] == plan["boot"]
        and end["script"] == plan["collector"]
        and end["files"] == plan["files"]
        and end["plan"] == planpin
        and end["ready"] == ready,
        "chain",
    )
    work = root / "timed"
    observed = []
    failures = []
    for r, e in zip(plan["study"], end["starts"]):
        require(
            e["id"] == r["id"]
            and e == json.loads((work / (r["id"] + ".json")).read_bytes()),
            "order",
        )
        d = work / r["id"]
        row = {"id": r["id"], "report": None, "proofs": []}
        try:
            row["report"] = load(d / "session.json", e["session"])
            row["proofs"] = proof(d, r, row["report"], expected)
            require(e["ok"] and len(row["proofs"]) == 8, "missing")
        except Exception as failure:
            failures.append([r["id"], repr(failure)])
        observed.append(row)
    print("PROOFS", save(root / "observed.json", observed))
    print("defects", len(failures), len(observed), failures[:2])
    save(root / "faults.json", failures)
    from pso_merge import merge

    grade = merge(plan["study"], observed, expected)
    print("GRADE", save(root / "grade.json", grade))
    require(
        not failures and len(observed) == 108 and grade["gate"]["passed"], "unscorable"
    )


def stage(control, candidate, classpath, javac="javac", java="java"):
    """Create new snapshots and ARQ references. Never reuse an existing run."""
    from matched_pso import generate

    require(not any(ROOT.iterdir()), "run stage in an empty work directory")
    for name, folder in (("main", control), ("fence", candidate)):
        target = ROOT / name
        target.mkdir()
        for program, source in (("ids", "wdbench-ids"), ("cli", "triplelight")):
            shutil.copy2(Path(folder) / source, target / program)
    generate(INPUT)
    snapshots = ROOT / "images"
    snapshots.mkdir()
    for name in LAYOUTS:
        subprocess.run(
            [
                ROOT / "main" / "cli",
                "build-disk",
                INPUT / f"{name}.nt",
                snapshots / name,
                "--parallel-load=1",
                "--build-memory-mb=256",
                "--build-external",
                "--orders=6",
            ],
            check=True,
            timeout=300,
            env=dict(RAYON_NUM_THREADS="1", PATH=os.defpath),
        )
    classes = ROOT / "classes"
    classes.mkdir()
    subprocess.run(
        [javac, "-cp", classpath, "-d", classes, HERE / "ArqMatched.java"],
        check=True,
        timeout=120,
    )
    (ROOT / "arq").mkdir()
    for name in LAYOUTS:
        for phase in range(4):
            body = ROOT / "arq" / f"{name}-{phase}.srj"
            with body.open("xb") as out:
                subprocess.run(
                    [
                        java,
                        "-XX:ActiveProcessorCount=2",
                        "-Xmx1536m",
                        "-cp",
                        str(classes) + os.pathsep + classpath,
                        "ArqMatched",
                        INPUT / f"{name}.nt",
                        INPUT / f"q{phase}.rq",
                    ],
                    stdout=out,
                    check=True,
                    timeout=180,
                )
    prep()
    print("All 12 ARQ references verified")


def main(args):
    os.umask(0o077)
    out = ROOT / "panel"
    tag = "images"
    match args:
        case ["stage", control, candidate, classpath]:
            stage(control, candidate, classpath)
        case ["setup"]:
            setup(out, tag, prep())
        case ["run", plan, ready]:
            prep()
            run(out, tag, plan, ready)
        case ["decode", plan, ready, end]:
            decode(out, tag, prep(), plan, ready, end)
        case _:
            raise SystemExit(
                "Use stage CONTROL CANDIDATE JENA_CP, setup, "
                "run PLAN READY, or decode PLAN READY END"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
