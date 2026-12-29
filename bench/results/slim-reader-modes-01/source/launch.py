"""Independently bind service and worker assignments to trial registrations. No command execution."""

import ast
from collections import Counter
import csv
from io import StringIO
import json
import lzma
from pathlib import PurePosixPath

from provenance import MEASURED, digest, manifest, pinned, require


PLAN = "7662349e6622aec69641abf21df58bcb8bd553565f8aa89fff7ebb45264b697b"
PROTOCOL = "f1349cce9c137b8e4351514c6fcb60a3189754cb07c739e4716ad84e107bcd1b"
VERSION = "slimprotocol-lease-reader-341-v1"
SERVICE = "slim-lease-reader-341-v1"
WORKER = "slimquery-reader-341-v1"
PHASES = ("cold", "reopen")
MODES = dict(S="stock", O="offsets", D="scalar", F="fold", G="group", C="cuts", B="both", H="sham")
SELECTORS = {"fold": "fold", "group": "group", "cuts": "cuts", "both": "both", "sham": "scalar"}
ORDERS = ("OHSCFDGB", "BGDFCSHO", "CDHBOGSF", "FSGOBHDC", "GFBSDOCH", "HCODSBFG", "SOFHGCBD", "DBCGHFOS")
APIS = ("embedded", "http")
RULES = ["MemoryMax=12G", "MemorySwapMax=0", "KillMode=control-group", "TimeoutStopSec=10",
         "LimitCORE=0", "RuntimeMaxSec=3780"]


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def decode(path, pin):
    return json.loads(pinned(path, pin))


def schedule(manifests):
    for suite, n in (("mini", 36), ("counts", 280)):
        for b, row in enumerate(ORDERS):
            tag = f"{suite}-{b:02d}"
            lead = APIS[int(b % 4 in (1, 2))]
            for i, code in enumerate(row, 1):
                yield dict(id=f"{tag}-{i}", suite=suite, n=n, mode=MODES[code], block=b,
                           first_api=lead, position=i, panel=tag, sha256=manifests[tag],
                           phases=list(PHASES), slots=8*n)


def reader(mode):
    require(mode in MODES.values(), "unknown mode")
    build = {"stock": "stock", "offsets": "patch"}.get(mode, "fast")
    return build, "stock" if build == "stock" else "offsets", SELECTORS.get(mode)


def declarations():
    return {code: dict(mode=mode, binary=role, image=image, TL_SLIM_READ=token)
            for code, mode in MODES.items() for role, image, token in [reader(mode)]}


def validated_source(study, previous, recipe):
    timed = previous["timed"]
    source = study["source"]
    require(source["fast_diff"] == MEASURED and study["sha256"]["registration"] == PLAN, "plan identity")
    require(recipe["selectors"] == declarations() and recipe["service_limits"] == RULES, "selector policy")
    require(recipe["versions"] == [VERSION, SERVICE, WORKER], "protocol versions")
    for k, v in timed["source"].items():
        if k == "binaries":
            require(all(source[k][role] == pins for role, pins in v.items()), "prior binaries")
        else:
            require(source[k] == v, "prior release changed")
    builds = source["binaries"]
    require(set(builds) == {"stock", "patch", "fast"} and
            len({builds[role][api] for role in builds for api in APIS}) == 6, "alias or missing binary")
    require(builds == recipe["binaries"], "binary identity")
    require(recipe["digests"] == study["sha256"], "campaign inputs or outcomes")
    for key in ("controls", "policy", "graph", "triples"):
        require(study[key] == previous[key], "changed setting")
    require(study["slots"] == 161792 and study["same_boot"] is True and study["cpus"] == 8,
            "enrollment or resources")
    for name, members in previous["images"].items():
        require({k: v["sha256"] for k, v in study["images"][name].items()} == members, "changed image")
    programs = study["programs"]
    require(all(programs["acquisition"][k] == timed["kit"][k]
                for k in ("canary.txt", "cacheguard.py", "enforce.py")), "protection change")
    package = recipe["package"]
    require(set(package) == {"cold", "protocol", "root"}, "package parts")
    require(digest(manifest(package["root"].items())) == PROTOCOL, "package manifest")
    for folder, section in (("cold", "acquisition"), ("protocol", "protocol")):
        require(digest(manifest(package[folder].items())) == package["root"][folder + "/SHA256SUMS"],
                "component manifest")
        require(programs[section].items() <= package[folder].items(), "program digests")
    require(study["sha256"]["cold"] == package["root"]["cold/SHA256SUMS"], "cold version")
    require(digest(canonical(dict(diff=MEASURED, **builds["fast"]))) ==
            programs["protocol"]["release.json"], "candidate release")


def tables(path, recipe):
    """Read only the required compressed receipts. Acquisition replay checks the remaining fields."""
    receipts = path / "receipts"
    pins = recipe["receipts"]
    require(set(pins) == {"study.json", "services.tsv.xz", "phases.tsv.xz", "workers.tsv.xz"}, "receipt set")
    data = {}
    for table in ("services", "phases", "workers"):
        file = table + ".tsv.xz"
        raw = lzma.decompress(pinned(receipts / file, pins[file]))
        data[table] = list(csv.DictReader(StringIO(raw.decode("ascii")), delimiter="\t", strict=True))
    return decode(receipts / "study.json", pins["study.json"]), data


def projection(study, data):
    """Compact ledger over service order, arguments affecting treatment, and committed launches."""
    services = data["services"]
    workers = data["workers"]
    phases = data["phases"]
    require((len(services), len(workers), len(phases)) == (128, 512, 256), "launch census")
    records = []
    counts = Counter()
    for j, (job, receipt) in enumerate(zip(schedule(study["manifests"]), services, strict=True)):
        require([receipt[k] for k in "job suite block position arm lead slots rc".split()] ==
                [str(j), job["suite"], str(job["block"]), str(job["position"]), job["mode"],
                 job["first_api"], str(job["slots"]), "0"], "service assignment")
        build, image, selector = reader(job["mode"])
        record = dict(job=job, image=image, build=build, selector=selector, launch=receipt["launch_sha256"],
                      receipt=receipt["receipt_sha256"], phases={}, workers=[])
        for i, phase in enumerate(PHASES):
            entry = phases[2*j+i]
            require((entry["condition"], entry["job"]) == (phase, str(j)), "phase order")
            record["phases"][phase] = entry["plan_sha256"]
        for api in APIS if job["first_api"] == APIS[0] else reversed(APIS):
            for phase in PHASES:
                i = j*4 + len(record["workers"])
                row = workers[i]
                require([row[k] for k in "worker job api condition stats_files completed".split()] ==
                        [str(i), str(j), api, phase, "0", str(2 * job["n"])], "worker assignment")
                record["workers"].append(dict(api=api, condition=phase, launch=row["launch_sha256"],
                    worker=row["worker_sha256"], evidence=row["evidence_sha256"],
                    binary=study["source"]["binaries"][build][api]))
                counts[job["mode"]] += int(row["completed"])
        records.append(record)
    require(counts == {k: 20224 for k in MODES.values()}, "per-arm coverage")
    return records


def package_check(recipe, folder):
    """Read a local sealed collector, never import it or invoke the worker."""
    for name, members in recipe["package"].items():
        root = folder if name == "root" else folder / name
        expected = manifest(members.items())
        require(pinned(root / "SHA256SUMS", digest(expected)) == expected, "trial package")
        for file, h in members.items():
            pinned(root / file, h)
    for name, values in (("cold/trial.py", dict(VERSION=WORKER, SELECTORS=SELECTORS)),
                         ("cold/slimcold.py", dict(VERSION=SERVICE)),
                         ("protocol/protocol.py", dict(VERSION=VERSION, ORDERS=ORDERS, ARM=MODES))):
        found = {}
        for node in ast.parse((folder / name).read_bytes()).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                key = getattr(node.targets[0], "id", None)
                if key in values:
                    require(key not in found, "duplicate constant")
                    found[key] = ast.literal_eval(node.value)
        require(found == values, "selector or version drift")


def service_call(inputs, job, unit, destination):
    """Expected Linux argv for comparison as data only."""
    prefix = ["/usr/bin/systemd-run", "--user", "--wait", "--collect", "--pipe", "--quiet",
              "--service-type=exec", "--unit=" + unit]
    props = [v for rule in RULES for v in ("-p", rule)]
    return prefix + props + [inputs["python"], "-IBS", inputs["cold"] + "/slimcold.py", "run",
        "--registration", inputs["frozen"], "--pin", inputs["pins"]["frozen"], "--mode", job["mode"],
        "--panel", job["panel"], "--first-api", job["first_api"], "--until", str(inputs["until"]),
        "--output", str(destination)]


def worker_call(record, spec, worker, folder):
    job = record["job"]
    api = worker["api"]
    build = spec["binaries"][api]
    require(build["sha256"] == worker["binary"] and spec["mode"] == job["mode"], "program selection")
    run = decode(folder / "launch.json", worker["launch"])
    end = decode(folder / "worker.json", worker["worker"])
    require(all(run[k] == end[k] for k in ("mode", "api", "argv", "env")) and run["mode"] == job["mode"] and
            run["api"] == api and run["stage"] == "starting" and end["stage"] == "finished" and
            end["completed"] == 2 * job["n"] and end["ok"] is True, "worker launch")
    home = PurePosixPath(run["env"]["HOME"])
    expected = dict(HOME=str(home), TMPDIR=str(home), PATH="/bin:/usr/bin", LC_ALL="C", TZ="UTC",
                    TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=str(home),
                    RAYON_NUM_THREADS="4", BENCH_CACHE_MIB="1024")
    if record["selector"] is not None:
        expected["TL_SLIM_READ"] = record["selector"]
    require(run["env"] == expected and home.is_absolute() and home.name == api, "worker controls")
    db = str(home / "db")
    if api == "embedded":
        files = [str(home.parent / "queries" / f"{i:06d}.rq") for i in range(job["n"])]
        argv = [build["path"], db, "owned", "passes", str(home / "export"), *files]
    else:
        port = run["argv"][3]
        require(port.isdecimal() and 0 < int(port) < 65536, "port")
        argv = [build["path"], "serve", db, port, "--disk", "--cache-mb=1024", "--no-stats",
                "--query-memory-mb=1024", "--query-timeout=60"]
    require(run["argv"] == argv, "worker arguments")
    return end["pid"]


def capture_check(path, study, records):
    """Verify actual launch settings from pinned restricted inputs, without replaying a query."""
    plan = decode(path / "plan.json", PLAN)
    design, inputs = plan["design"], plan["inputs"]
    blob = inputs["blobs"]["frozen"]
    require(digest(canonical(design)) == study["programs"]["protocol"]["inventory.json"], "inventory")
    require(plan["hashes"] == study["programs"]["protocol"] and design["version"] == VERSION and
            blob["kit"] == study["programs"]["acquisition"] and blob["version"] == SERVICE and
            digest(canonical(blob)) == study["sha256"]["frozen"], "registration programs")
    source = {k: v for k, v in design["source"].items() if k not in ("boot_sha256", "affinity")}
    require(source == study["source"] and inputs["reopen_all"] and not inputs["reopen_mini"], "program chain")
    require(design["jobs"] == [r["job"] for r in records] and len(design["natural_excluded"]) == 64,
            "registered jobs")
    require(inputs["python_version"].split()[0] == "3.12.3" and blob["host"][0] == "Linux" and
            blob["host"][-1] == "x86_64", "collector platform")
    raw = path / "raw"
    start = decode(raw / "start.json", study["sha256"]["start"])
    final = decode(raw / "final.json", study["sha256"]["final"])
    require(start["plan"] == final["plan"] == PLAN and final["ok"] and not final["blocked"], "final seal")
    for item, stamp in zip(records, final["receipts"], strict=True):
        job = item["job"]
        root = raw / job["id"]
        installed = PurePosixPath(start["root"]) / job["id"] / "service/arm"
        unit = f'tl341-{PLAN[:16]}-{job["id"]}.service'
        invocation = decode(root / "launch.json", item["launch"])
        require(stamp == dict(id=job["id"], sha256=item["receipt"], ok=True), "receipt identity")
        receipt = decode(root / "receipt.json", stamp["sha256"])
        require(receipt["launch"] == item["launch"] and invocation["plan"] == PLAN and
                invocation["job"] == job and invocation["unit"] == unit and
                invocation["argv"] == service_call(inputs, job, unit, installed), "service command")
        arm = root / "service/arm"
        specs = {}
        for phase in PHASES:
            spec = decode(arm / phase / "plan.json", item["phases"][phase])
            require(spec["snapshot"] == blob["snapshots"][item["image"]] and
                    spec["binaries"] == blob["binaries"][item["build"]] and spec["version"] == WORKER and
                    spec["controller"] == blob["kit"]["trial.py"] and spec["query_policy"] == study["policy"],
                    "programs or snapshot")
            require(spec["api_order"] == [w["api"] for w in item["workers"] if w["condition"] == phase] and
                    spec["passes"] == ["fresh", "repeat"] and len(spec["queries"]) == job["n"], "worker plan")
            specs[phase] = spec
        for worker in item["workers"]:
            api, phase = worker["api"], worker["condition"]
            pid = worker_call(item, specs[phase], worker, arm / phase / api)
            trace = decode(arm / "evidence" / f"{api}-{phase}.json", worker["evidence"])
            require(trace["worker_sha256"] == worker["worker"] and trace["pid"] == pid and
                    trace["executable"] == blob["executable_ids"][item["build"]][api], "live executable")
