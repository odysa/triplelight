"""Run the separately registered PSO crossover with frozen service pairs."""

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = Path.cwd().resolve()
INPUT = ROOT / "inputs"


REGISTRATION = "decc12cfe3d46cc07b716a790053d3f453e170d0d0d20b75701709d32acf7ed7"


def registration():
    registered = load(HERE / "registration.json", REGISTRATION)
    for name, pin in registered["inputs"].items():
        require(digest(HERE / name) == pin, f"changed registered source {name}")
    return registered


def sources():
    return {
        **registration()["inputs"],
        "registration.json": REGISTRATION,
        "study.py": digest(Path(__file__)),
    }


def prep():
    from crossover_pso import verify

    expected = load(INPUT / "expected.json", EXPECTED)
    for name, info in expected["files"].items():
        require(digest(INPUT / name) == info["sha256"], "input changed")
    require(len(expected["answers"]) == REG["fixtures"]["references"], "reference count")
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
    verify_services({str(p.relative_to(ROOT)): p for p in paths})
    refs = sorted((ROOT / "arq").glob("*.srj"))
    require(
        {p.name for p in refs} == {f"{l}-{i}.srj" for l in LAYOUTS for i in range(4)},
        "missing or extra references",
    )
    paths.extend(refs)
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
        format="pso-crossover-panel-1",
        registration=REGISTRATION,
        schedule=REG["inputs"]["schedule.json"],
        worker=REG["worker"],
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


REG = registration()
BINARIES = REG["binaries"]
CONTROLS = REG["controls"]
LAYOUTS = REG["design"]["layouts"]
MODES = REG["design"]["modes"]
EXPECTED = REG["inputs"]["expected-inputs.json"]


def verify_services(paths):
    expected = REG["frozen"]["services"]
    require(set(paths) == set(expected), "service roster")
    for key, path in paths.items():
        require(digest(path) == expected[key], f"wrong frozen service {key}")


def order():
    return load(HERE / "schedule.json", REG["inputs"]["schedule.json"])


def qual():
    return [{**r, "id": "gate-" + r["id"]} for r in order() if r["block"] == 0]


def proof(directory, r, report, expected):
    from crossover_pso import verify

    require(
        report == json.loads((directory / "session.json").read_bytes()),
        "session mismatch",
    )
    out = []
    require(
        report["schema"] == "pso-worker-1"
        and report["mode"] == r["mode"]
        and report["clock"] == r["mode"] + "_ns"
        and report["triples"] == REG["fixtures"]["triples"]
        and report["rows"] == REG["fixtures"]["answer_rows"]
        and report["controls"] == CONTROLS[r["arm"]]
        and all(report.get(k) == v for k, v in REG["worker"].items()),
        "worker identity",
    )
    for slot, rec in enumerate(report["calls"]):
        if rec["status"] != "ok":
            continue
        require(
            rec["slot"] == slot and rec["file"] == f"{slot:03d}.srj",
            "answer slot",
        )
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
            file.parent == directory
            and digest(file) == rec["sha256"]
            and file.stat().st_size == rec["bytes"],
            "body binding",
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
        **REG["worker"],
    )


def expected_lines(layout, arm):
    if arm != "fence":
        return []
    _, placement = layout.split("_")
    outcome = REG["expected_markers"][placement]
    return ["physical merge-sip request=fence outcome=" + outcome]


def explain_record(stem, layout, arm, path, code):
    lines = path.read_text(encoding="utf-8").splitlines()
    markers = [line for line in lines if "physical merge-sip " in line]
    merges = re.findall(r"\baccess=merge\b", "\n".join(lines))
    want = expected_lines(layout, arm)
    mergebound = r"\baccess=merge in=8192 out=40960\b"
    ok = (code == 0 and want == markers and len(merges) == 1
          and any(re.search(mergebound, line) for line in lines))
    return dict(
        id=stem, ok=ok, want=want, got=markers, exit=code, sha=digest(path),
        merge_count=len(merges),
    )


def check_gate(root, gate, planpin):
    require(
        gate["success"] is True and gate["plan"] == planpin
        and [r["id"] for r in gate["sessions"]] == [r["id"] for r in qual()]
        and all(r["ok"] is True and len(r["proofs"]) == 4 for r in gate["sessions"]),
        "failed qualification",
    )
    oracle = load(HERE / "expected-inputs.json", EXPECTED)["answers"]
    for assignment, session in zip(qual(), gate["sessions"], strict=True):
        require(session["status"] == "ok", "qualification status")
        for slot, result in enumerate(session["proofs"]):
            receipt = dict(result)
            body_sha = receipt.pop("sha256")
            require(
                re.fullmatch("[0-9a-f]{64}", body_sha)
                and receipt.pop("slot") == slot
                and receipt["layout"] == assignment["layout"]
                and receipt["phase"] == assignment["phases"][slot]
                and receipt in oracle,
                "qualification answer binding",
            )
    expected = []
    for layout in LAYOUTS:
        for arm in BINARIES:
            for phase in range(4):
                stem = f"{layout}-{arm}-{phase}"
                path = root / "explain" / f"{stem}.out"
                expected.append(explain_record(stem, layout, arm, path, 0))
    require(
        all(r["ok"] for r in expected) and expected == gate["trace"],
        "EXPLAIN gate differs",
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
            log["ok"] = (
                report["transport_ok"] is True
                and len(report["calls"]) == len(log["proofs"]) == 4
            )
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
                    obs = explain_record(
                        stem, layout, arm, logs / (stem + ".out"), a.returncode
                    )
                except Exception as e:
                    obs.update(error=repr(e))
                trace.append(obs)
    passed = (
        len(records) == REG["design"]["qualification_workers"]
        and len(trace) == REG["design"]["explain"]
        and all(r["ok"] for r in records + trace)
        and plan == design(tag)
    )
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
    check_gate(root, gate, planpin)
    require(plan == design(tag), "stale gate")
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
    check_gate(root, gate, planpin)
    require(plan == design(tag), "gate")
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
    require(len(end["starts"]) <= len(plan["study"]), "unexpected extra start")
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
            row["proofs"] = []
            failures.append([r["id"], repr(failure)])
        observed.append(row)
    if len(observed) < len(plan["study"]):
        failures.extend([r["id"], "unissued"] for r in plan["study"][len(observed):])
    print("PROOFS", save(root / "observed.json", observed))
    print("defects", len(failures), len(observed), failures[:2])
    save(root / "faults.json", failures)
    from pso_merge import merge

    grade = merge(plan["study"], observed, expected)
    print("GRADE", save(root / "grade.json", grade))
    require(
        not failures and len(observed) == REG["design"]["timed_workers"]
        and grade["gate"]["passed"], "unscorable"
    )


def stage(control, candidate, classpath, javac="javac", java="java"):
    """Create new snapshots and ARQ references. Never reuse an existing run."""
    from crossover_pso import generate

    require(not any(ROOT.iterdir()), "run stage in an empty work directory")
    paths = {}
    for name, folder in (("main", control), ("fence", candidate)):
        base = Path(folder)
        for key, binary in (("ids", "wdbench-ids"), ("cli", "triplelight")):
            paths[f"{name}/{key}"] = base / (key if (base / key).is_file() else binary)
    verify_services(paths)
    for name in ("main", "fence"):
        (ROOT / name).mkdir()
    for key, path in paths.items():
        shutil.copy2(path, ROOT / key)
    verify_services({key: ROOT / key for key in paths})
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
        [javac, "-cp", classpath, "-d", classes, HERE / "ArqCrossover.java"],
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
                        "ArqCrossover",
                        INPUT / f"{name}.nt",
                        INPUT / f"q{phase}.rq",
                    ],
                    stdout=out,
                    check=True,
                    timeout=180,
                )
    prep()
    print("All 24 ARQ references verified")


def check():
    """Validate the registration offline, without opening a service or a graph."""
    from crossover_pso import LAYOUTS as fixture_layouts
    from pso_merge import merge

    require(list(fixture_layouts) == LAYOUTS, "layout order")
    expected = load(HERE / "expected-inputs.json", EXPECTED)
    empty = merge(order(), [], expected)
    gate = empty["gate"]
    require(
        empty["analysis"] is None and not gate["passed"]
        and gate["assigned_sessions"] == REG["design"]["timed_workers"]
        and gate["assigned_calls"] == REG["design"]["timed_calls"]
        and len(qual()) == REG["design"]["qualification_workers"],
        "registration mismatch",
    )
    print("REGISTRATION", REGISTRATION)
    print("SCHEDULE", REG["inputs"]["schedule.json"])
    print("EXPECTED", EXPECTED)


def main(args):
    os.umask(0o077)
    out = ROOT / "panel"
    tag = "images"
    match args:
        case ["check"]:
            check()
        case ["stage-services", services, classpath]:
            stage(Path(services) / "main", Path(services) / "fence", classpath)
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
                "Use check, stage-services SERVICES JENA_CP, "
                "stage CONTROL CANDIDATE JENA_CP, setup, "
                "run PLAN READY, or decode PLAN READY END"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
