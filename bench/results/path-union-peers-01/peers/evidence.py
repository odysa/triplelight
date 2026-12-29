"""Authenticate the study inputs and regenerate the exact serialized workloads."""

import gzip
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "frozen"))
import protocol as p
from protocol import check, parse, wire, digest, file_hash
import suite

HERE = Path(__file__).resolve().parent
DATA = HERE / "evidence"
RUNS = ("01", "02", "03")
STAGES = ("smoke", "diagnostic", "timed")
DESIGN = "8dbc086812c2c17c6781dae05cd8ecb85b1a8a41b0685e5de12be907d7a77481"
ROOTS = {
    "design": DESIGN,
    "run01": "9fe5147fad1adb92b49d521f36baa14f79594f6d5e87ef8b19fe262f6ee75157",
    "run02": "40091f8b18c68f13f0432cdac654e40acd229bad23296e5868137d6181d82c0d",
    "run03": "3a1435784adde373fd499f3afa4f7878424b17664458344ae8b0055f5575bb62",
    "reference": "a1f4bc1443050dda84b35ce92049b7ea69918caa46b9d616674fe051f9bc82b4",
    "bodies": "d6312ec8fe2f2055056f361b8f83b7c8b8b758ae35e4438a0d497ef2b39c5d78",
}
PHASES = {
    "01": ("e8f3c5dd27ed3773b51b2eb8186acb6069ada1c6fa6b5417a35d7d4c852ec86b",),
    "02": ("354adf6edb2120c6320c2e04c1d2c62ad3887649a31e8f80b911ddaa598dc79c",),
    "03": (
        "b1c4c379e1bd4a6b6b8002cc2e82efffcd561978b361f11251a40613c7b4d144",
        "047a6a0ec4f74c9def6bc210f78fee8ec882f515eb34e5cbae106d9c4cf2a4fa",
        "fa338eadb1c7ea405e3f5d4bc242bcda2ccfe0f4f9dcb3c462b43945e19700c7",
    ),
}


def load(name):
    with gzip.open(DATA / (name + ".json.gz"), "rb") as f:
        raw = f.read(6 << 20)
    check(digest(raw) == ROOTS[name], "archive " + name)
    return parse(raw)


def pin(raw):
    return [len(raw), digest(raw)]


def verify_inputs():
    manifest = DATA / "comparison.sha"
    check(
        file_hash(manifest) == "e867b86c42437984c4d5eedfa866f0fceb074b6201fb395e642ffc58a5487c13",
        "reference",
    )
    hashes = {f: s for s, f in (line.split("  ") for line in manifest.read_text().splitlines())}
    check(
        hashes["python3.12.json"] == hashes["python3.14.json"] == ROOTS["reference"], "producer comparison"
    )
    models = {}
    for name, scale in (("small", 1), ("expanded", 8)):
        graph, cases = suite.prepare(scale, 0)
        truth, strict = p.model.truth(graph, 0)
        check(
            cases.keys() == truth.keys() and {k for k, v in cases.items() if v["group"]} == p.TIMED,
            "query set",
        )
        for k, x in cases.items():
            check(
                x["order"] == (k in strict) and p.model.bag(x["expected"]) == p.model.bag(truth[k]),
                "reference bag",
            )
            if x["order"]:
                check(p.model.sequence(x["expected"]) == p.model.sequence(truth[k]), "reference order")
        models[name] = dict(graph=graph, cases=cases, arq=p.read_reference(name, graph, cases))
    plan = load("design")
    check(
        wire(p.design(models, ("owned", "http"))) == wire(plan) and len(plan["jobs"]) == 208,
        "balanced schedule",
    )
    return models, plan


def fixture_files(models, plan):
    out = {"design.json": wire(plan)}
    for key, panel in models.items():
        out[key + "/graph.nt"] = panel["graph"]
        for label in (*panel["cases"], *p.GATES):
            out[f"{key}/{label}.rq"] = p.query(panel, label)
    return out


def registration(reg, models, plan):
    check(reg["schema"] == "peer-path-350-v1" and reg["source"] == DESIGN, "design pin")
    check(reg["cases"] == {k: pin(v) for k, v in fixture_files(models, plan).items()}, "case pins")
    for file in p.HERE.rglob("*"):
        if file.is_file() and "__pycache__" not in file.parts:
            check(pin(file.read_bytes()) == reg["kit"][str(file.relative_to(p.HERE))], "frozen helper")
    for name, panel in models.items():
        check(pin(panel["graph"]) == reg["kit"][f"inputs/{name}/graph.nt"], "graph pin")
        check(pin(wire(panel["cases"])) == reg["kit"][f"inputs/{name}/cases.json"], "case pin")


def jobs(plan, stage):
    return [
        j
        for j in plan["jobs"]
        if (bool(j["block"]) == (stage == "timed")) and (stage != "smoke" or j["profile"] == "small")
    ]


def check_launch(start, argv, cwd, controls, stdin=None):
    env = dict(
        LC_ALL="C",
        PATH="/usr/bin:/bin",
        RAYON_NUM_THREADS="1",
        TMPDIR=cwd + "/scratch",
        TRIPLELIGHT_SCRATCH_DIR=cwd + "/scratch",
    )
    env.update(controls)
    check(
        start["argv"] == list(map(str, argv))
        and start["env"] == env
        and start["cwd"] == cwd
        and start.get("stdin_sha") == stdin,
        "launch controls",
    )


def setup(run, campaign, models):
    prepared = campaign["prepared"]
    costs = prepared["stages"]
    stores = {}
    prev = 0
    keys = [
        (name, engine, stage)
        for name in p.PROFILES
        for engine, steps in (("base", ("build-disk", "verify")), ("ox", ("load", "optimize")))
        for stage in steps
    ]
    for (profile, engine, action), step, start in zip(keys, costs, campaign["setup"], strict=True):
        check(
            (step["label"], step["engine"], step["action"]) == (profile, engine, action), "setup schedule"
        )
        cost = step["cost"]
        check(
            cost["code"] == 0
            and cost["rss"] > 0
            and prev <= cost["done"] - step["elapsed"] <= start["enter"] < cost["done"],
            "setup clock",
        )
        prev = cost["done"]
        folder = profile + "/" + engine + "/"
        path = folder + action + "/"
        check(pin(wire(step)) == prepared["files"][path + "status.json"], "setup receipt")
        prefix = folder + "store/"
        template = {k[len(prefix) :]: v for k, v in prepared["files"].items() if k.startswith(prefix)}
        check(template and step["bytes"] > 0, "template files")
        if action in ("verify", "optimize"):
            check(sum(v[0] for v in template.values()) == step["bytes"], "template size")
        stores[profile, engine] = digest(wire(template))
        graph = f"RUN/cases/{profile}/graph.nt"
        target = "RUN/stores/" + folder + "store"
        cwd = "RUN/stores/" + path.rstrip("/")
        stdin = digest(models[profile]["graph"]) if run == "03" and action == "load" else None
        args = {
            "build-disk": [graph, target, "--parallel-load=1", "--build-external", "--orders=4"],
            "verify": [target, "--cache-mb=32", "--scratch=" + cwd + "/scratch"],
            "load": ["--location", target, *(["--format", "nt"] if run == "03" else ["--file", graph])],
            "optimize": ["--location", target],
        }[action]
        check_launch(start, [engine + "/http", action, *args], cwd, {}, stdin)
    return stores, prev


def worker_start(entry, job, stage, stores, previous):
    launch = entry["launch"]
    record = entry["receipt"]
    proc = record["proc"]
    http = job["api"] == "http"
    engine = {"S": "base", "U": "patch", "A": "patch", "O": "ox"}[job["arm"]]
    store = "ox" if engine == "ox" else "base"
    check(record["job"] == job and record["store_hash"] == stores[job["profile"], store], "worker template")
    cwd = f"RUN/{stage}/{job['id']}"
    argv = p.command(
        job,
        engine + "/" + job["api"],
        cwd + "/db",
        port=record["port"],
        out=Path(cwd) / "out",
        queries=Path("RUN/cases") / job["profile"],
    )
    check_launch(launch, argv, cwd, p.treatment(job))
    check(
        0 < record["copy_ns"] <= launch["enter"] - record["entry_ns"]
        and previous <= record["entry_ns"] < launch["enter"] < proc["done"] <= record["leave_ns"],
        "worker clocks",
    )
    if http and "ready" in entry:
        check(launch["enter"] < entry["ready"] < proc["done"], "listener")
    if record["ok"]:
        check(
            proc["code"] == (-15 if http else 0) and not proc.get("timeout") and proc["rss"] > 0,
            "worker exit",
        )
    return record["leave_ns"]


def phase_start(attempt, stage, record, prepared, previous, pin, prior):
    check(
        digest(wire(record)) == pin and record["stage"] == stage and record["previous"] == prior,
        "phase seal",
    )
    check(
        record["registration"] == prepared["reg"] and record["prepared"] == digest(wire(prepared)),
        "enrollment",
    )
    check(
        record["complete"] == (attempt == "03") and previous <= record["start"] < record["end"],
        "phase condition",
    )
