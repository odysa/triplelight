#!/usr/bin/env python3
"""Optional re-extraction and audit against one sealed private handoff.

The public replay is self-contained. This checker documents the selected fields
and makes extraction repeatable for a custodian of the source logs.
"""
import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent


def replay_module(package):
    spec = importlib.util.spec_from_file_location("pilot", package / "replay.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROFILES = {
    "historical": {
        "discovery327.sha": "1c54534e18357927bf29441b9e23ecf6f1c65d8f4ad30fea32749970bd384186",
        "discovery327/verify/SHA256SUMS": "23463d2d6068450cdb747cfcaa747d3fdd1427fc04f35c6d0833e050a9ae21d4",
        "discovery327/reports.sha": "598bc77b0cde95633d4d335ccc1f02580879c2819a373ef669676c94a2a0ee50",
        "query328.sha": "42d95e1d5f03e21e8e2d13474f10f01d3848cc60063ff74233af494778164c83",
        "results329b/SHA256SUMS": "e76c56ab2f05b4bb30d7888ec60081adabad4eadf9053639e67ea18c9838bc29",
    },
    "revision5": {
        "replica330.sha": "520697085207ca5669fa73453157d51d7a19aa85ebaa3ad5e1b3b2bd0f7a8c37",
        "replica330/verify/SHA256SUMS": "23463d2d6068450cdb747cfcaa747d3fdd1427fc04f35c6d0833e050a9ae21d4",
        "replica330/reports.sha": "a89afc283a81ab03feb46202a5c1fb72d1ed510bd93a1288fc716ce4ba7603a7",
        "repq330.sha": "e7e16b71b09b24c9487df777490f7f014047e834201c632cc6153cc5bfaace30",
        "repqresults330/SHA256SUMS": "c5ebd704cd74a1cc5d2a3aa82eb7d2092213effc11ca0c65adc4dbcdd12cf1bf",
    },
}
FOLDERS = {"historical": ("discovery327", "query328", "results329b"),
           "revision5": ("replica330", "repq330", "repqresults330")}


def pin(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_sources(r, root, d, q, s, pins):
    absent = {p / "embedded" / "db" / name for p in q.glob("q-*")
              for name in ("CURRENT", "LOCK", "stats-0.v1", "wal.log")}
    r.require(len(absent) == 288, "expected omissions")
    seen = set()
    for name, seal in pins.items():
        path = root / name
        parent = {d.name + ".sha": d, q.name + ".sha": q}.get(name, path.parent)
        seen.add(path)
        seen.update(r.manifest(parent, path, seal, absent if parent == q else ()))
    files = {p for folder in (d, q, s) for p in folder.rglob("*") if p.is_file()}
    r.require(files == seen - absent - {root / (d.name + ".sha"), root / (q.name + ".sha")},
              "unlisted files")
    for folder in (d, q):
        r.manifest(folder, folder / "registration")
        r.require((folder / "run.rc").read_bytes() == b"0\n" and
                  (folder / "failures").read_bytes() == b"0\n" and
                  not (folder / "run.err").read_bytes(), "campaign failure")
    return dict(build_files=sum(p.is_relative_to(d) for p in files),
                query_files=sum(p.is_relative_to(q) for p in files),
                results_files=sum(p.is_relative_to(s) for p in files),
                omitted_query_side_files=len(absent))


def stable(r, mapping, name, value):
    r.require(mapping.setdefault(name, value) == value, f"changed {name}")


def host(r, folder, when, boot):
    raw = (folder / when).read_text().splitlines()
    r.require(raw[1] == boot and raw[2].startswith("Linux 6.8.") and
              raw[3].split(":", 1)[1].strip() == "AMD EPYC-Milan Processor" and raw[4] == "8", "host changed")
    start = raw.index("cpu.max")
    limits = raw[start:start+7]
    r.require(limits[::2] == ["cpu.max", "memory.max", "memory.swap.max", "memory.events"], "limits")
    return {"cpu.max": limits[1], "memory.max": int(limits[3]), "memory.swap.max": int(limits[5]),
            "memory.events": {k: int(v) for k, v in (x.split() for x in raw[start+7:])}}


def settings(env):
    return {k: v for k, v in env.items() if k.startswith("TL_")}


def build(r, d, j, context, boot, images, summary):
    mode, slot = j["mode"], j["slot"]
    tag = f"{slot:03d}-{mode}"
    a = d / ("load-" + tag)
    spec = r.read(a / "spec.json")
    result = r.read(a / "result.json")
    s, b, v = (r.read(a / (k + ".json")) for k in ("snapshot", "build", "verify"))
    proc = r.read(d / (tag + ".out"))
    rc = int((d / (tag + ".rc")).read_text())
    r.require(not (d / (tag + ".err")).read_bytes() and
              (proc["mode"], proc["ok"], proc["reason"]) == (mode, True, "verified"), "driver")
    r.require(spec["slot"] == j and spec["mode"] == result["mode"] == mode and result["slot"] == slot
              and spec["version"] == result["version"] and result["spec_sha256"] == pin(a / "spec.json")
              and result["build"] == b and result["verify"] == v and result["snapshot"] == s,
              "load metadata")
    resources = spec["resources"]
    r.require(resources["boot_sha256"] == boot and resources["machine"] == "x86_64" and
              resources["sys"] == "linux" and resources["affinity"] == list(range(8)), "build host")
    stable(r, context, "load", r.fields(spec, "source_policy sample_ms timeout_s version rotate".split()))
    stable(r, context, "build_driver_sha256", spec["driver_sha256"])
    stable(r, context["binaries"], j["binary"] + "_http", spec["binary"]["sha256"])
    r.require(spec["binary"]["sha256"] == spec["expected_binary_sha256"] and
              context["fixture"]["graph_nt_sha256"] == spec["expected_input_sha256"] == spec["source"]["sha256"]
              and context["fixture"]["graph_nt_bytes"] == spec["source"]["bytes"], "inputs")
    launch = spec["launch"]
    cmd = b["argv"]
    r.require(cmd == launch["build"] and cmd[:3] == [spec["binary"]["path"], "build-disk", spec["source"]["path"]]
              and cmd[4:] == context["flags"] and v["argv"] == launch["verify"] and
              v["argv"][:4] == [cmd[0], "verify", cmd[3], "--cache-mb=1024"], "load invocation")
    flags = settings(launch["build_env"])
    r.require(launch["build_env"]["RAYON_NUM_THREADS"] == launch["verify_env"]["RAYON_NUM_THREADS"] == "4"
              and not settings(launch["verify_env"]) and set(flags) <= {"TL_SLIM_V5"}, "build environment")
    r.require(b["wall_ns"] == b["end_ns"] - b["start_ns"] and spec["clock"] == "clock_gettime(CLOCK_MONOTONIC)",
              "build clock")
    r.require(b["files_at_exit"] == {k: r.fields(x, ("logical_B", "allocated_B"))
                                     for k, x in s["files"].items()}, "files at exit")
    proof = "snapshot verified\n" + "".join(f"{k} {x['logical_B']} bytes\n" for k, x in sorted(s["files"].items()))
    r.require(proof.encode() == (a / "verify.stdout").read_bytes() and not (a / "verify.stderr").read_bytes(),
              "snapshot verification")
    inventory = d / "verify" / f"{mode}-{j['block'] - 1}.files"
    hashes = {k: h for h, k in (line.split("  ") for line in inventory.read_text().splitlines())}
    stable(r, images, mode, dict(s, sha256=hashes))
    sampled = [[x[k] for k in r.SAMPLE] for x in r.lines(a / "build.samples.jsonl")]
    old = summary[mode][j["block"] - 1]
    r.require(old == dict(ns=b["wall_ns"], rss=b["peak_rss_B"], tmp=b["disk_peak"]["temporary_logical_B"],
                          allocated=b["disk_peak"]["temporary_allocated_B"], size=s["logical_B"],
                          tps=result["distinct_triples_per_s"], samples=b["samples"]), "old build summary")
    keep = "rc wait_status wait_method started reason samples".split()
    metrics = "after_exit cpu_s disk_peak in_blocks out_blocks peak_rss_B system_cpu_s user_cpu_s vanished wall_ns".split()
    keys = "ok reason distinct_triples_per_s source_bytes_per_s verify_exit_allocated_B".split()
    return dict(j, **r.fields(result, keys), exit=rc, write_mode=flags.get("TL_SLIM_V5"),
                verify=r.fields(v, keep), build=r.fields(b, keep + metrics), disk=sampled,
                verify_offsets_ns=[x["at_ns"] for x in r.lines(a / "verify.samples.jsonl")],
                inventory_sha256=pin(inventory), binary_sha256=spec["binary"]["sha256"])


def child(r, directory, trial, plan, api):
    w = r.read(directory / "worker.json")
    launch = r.read(directory / "launch.json")
    r.require(w == trial["workers"][api] and w["argv"] == launch["argv"] and
              w["env"] == launch["env"] and w["argv"][0] == plan["binaries"][api]["path"] and
              launch["api"] == api and launch["mode"] == plan["mode"], "worker linkage")
    env, cmd = w["env"], w["argv"]
    flags = settings(env)
    r.require(env["RAYON_NUM_THREADS"] == "1" and env["BENCH_CACHE_MIB"] == "128" and
              set(flags) <= {"TL_SLIM_RANGES"}, "worker settings")
    log = (directory / "stderr").read_text().splitlines()
    r.require(w["ready_marker"] in log, "missing readiness marker")
    if api == "http":
        r.require(cmd[1] == "serve" and cmd[-2:] == ["--disk", "--cache-mb=128"]
                  and any(x.startswith("serving SPARQL at ") for x in log), "HTTP launch")
        out = directory / "receipts.jsonl"
    else:
        r.require(cmd[2:4] == ["owned", "passes"] and
                  [Path(x).name for x in cmd[5:]] == [f"{i:06d}.rq" for i in range(16)], "embedded command")
        out = directory / "stdout"
    keys = ("api errors mode ok raw_wait_status ready_marker signals stage timed_out_slots timeout user_s "
            "sys_s peak_rss_kib").split()
    return dict(r.fields(w, keys + r.WORK), ranges=flags.get("TL_SLIM_RANGES"),
                launch_resident_B=launch["resident_before_bytes"], output_sha256=pin(out))


def session(r, q, order, context, boot, index, bodies, suite):
    block, pos, first, arm = order
    tag = f"{block:02d}-{pos}-{arm}"
    d = q / ("q-" + tag)
    plan, t, g = (r.read(p) for p in (d / "plan.json", d / "trial.json", q / (tag + ".grade")))
    r.require(not (q / (tag + ".log")).read_bytes() and not (q / (tag + ".err")).read_bytes() and
              r.read(q / (tag + ".out")) == r.fields(t, "completed mode ok planned".split()), "session log")
    r.require(t["mode"] == plan["mode"] == g["mode"] == arm and plan["api_order"] == t["api_order"] and
              g["first_api"] == first and t["version"] == plan["version"] and g["scale"] == "full"
              and t["planned"] == g["planned"] and g["panel"] == context["fixture"], "session plan")
    raw = (d / "index.jsonl").read_bytes()
    r.require(g["index_sha256"] == t["index_sha256"] == r.sha(raw) and
              g["plan_sha256"] == pin(d / "plan.json") and g["trial_sha256"] == pin(d / "trial.json"),
              "session links")
    r.require(r.sha((plan["boot"] + "\n").encode()) == boot and plan["affinity"] == list(range(8))
              and plan["uname"][0] == "Linux" and plan["uname"][4] == "x86_64", "session host")
    stable(r, context, "query", r.fields(plan, ("cache_mib threads request_timeout_s ready_timeout_s "
                                            "worker_timeout_s http_limit_mib version passes").split()))
    r.require(plan["controller"] == pin(q / "cold.py") and plan["until_epoch_s"] is None, "controller")
    stable(r, context, "query_driver_sha256", plan["controller"])
    stable(r, context, "query_python", plan["python"].split()[0])
    shot = plan["snapshot"]
    folder = Path(plan["store"]).parts[-3]
    slot = int(folder.split("-")[1])
    r.require(shot["manifest_sha256"] == g["snapshot_manifest_sha256"] and shot["triples"] == r.N
              and folder == f"load-{slot:03d}-{r.image(arm)}", "snapshot link")
    bins = {k: x["sha256"] for k, x in plan["binaries"].items()}
    for k, h in bins.items():
        stable(r, context["binaries"], ("clean_" if arm == "stock" else "patched_") + k, h)
    for i, (x, case) in enumerate(zip(plan["queries"], suite, strict=True)):
        rel = f"queries/{i:06d}.rq"
        r.require(x == dict(id=case["id"], ordinal=i, path=rel, sha256=case["query_sha256"])
                  and pin(d / rel) == case["query_sha256"], "query bytes")
    workers = {api: child(r, d / api, t, plan, api) for api in r.APIS}
    for line in raw.splitlines():
        record = r.parse(line)
        body = (d / record["body"]).read_bytes()
        h = record["sha256"]
        r.require(r.sha(body) == h and len(body) == record["bytes"], "raw response")
        stable(r, bodies, h, body)
    index.extend(raw)
    return dict(block=block, position=pos, first=first, arm=arm, run_rc=0, grade_rc=0,
                **r.fields(t, "api_order completed errors index_sha256 ok planned signals".split()),
                grade_ok=g["ok"], passed=g["passed"], failures=g["failures"], workers=workers,
                binaries=bins, image_slot=slot, manifest_sha256=shot["manifest_sha256"],
                files={k: x["bytes"] for k, x in shot["files"].items()})


def encode(obj, pretty=False):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, indent=2 if pretty else None,
                       separators=None if pretty else (",", ":")) + "\n").encode()


def project(r, root, profile):
    d, q, s = (root / k for k in FOLDERS[profile])
    coverage = check_sources(r, root, d, q, s, PROFILES[profile])
    boot = (d / "boot").read_text().strip()
    plan = r.read(d / "plan.json")
    r.require(boot == (q / "boot").read_text().strip(), "boot changed")
    groups = {kind + "_" + when: host(r, folder, when, boot)
              for folder, kind in ((d, "build"), (q, "query")) for when in ("before", "after")}
    context = dict(fixture=r.read(r.JENA / "pins.json")["full"], cgroups=groups, same_boot=True,
                   failures=dict(build=0, query=0), platform=["Linux", "x86_64", 8], flags=plan["flags"],
                   binaries={}, source_manifests=PROFILES[profile], disk_fields=r.SAMPLE,
                   study=profile, kernel="6.8", processor="AMD EPYC-Milan Processor",
                   source_coverage=coverage, registration_sha256=dict(build=pin(d / "registration"),
                                                                     query=pin(q / "registration")))
    boot_hash = boot.split()[0]
    for folder, header, entries in (
            (d, "slot arm exit", [(j["slot"], j["mode"]) for j in plan["jobs"]]),
            (q, "block position first mode run grade", list(r.schedule()))):
        roster = [list(map(str, x)) for x in entries]
        r.require([x.split() for x in (folder / "schedule.txt").read_text().splitlines()] == roster,
                  "schedule")
        suffix = ["0"] if folder == d else ["0", "0"]
        r.require([x.split() for x in (folder / "output.tsv").read_text().splitlines()] ==
                  [header.split()] + [row + suffix for row in roster], "exit ledger")
    images, bodies, index = {}, {}, bytearray()
    original = r.read(d / "loads-summary.json")
    loads = [build(r, d, j, context, boot_hash, images, original) for j in plan["jobs"]]
    comparisons = {m: r.read(d / "verify" / f"compare-{m}.json") for m in r.BUILDS[2:]}
    full, _ = r.reference()
    sessions = [session(r, q, row, context, boot_hash, index, bodies, full) for row in r.schedule()]
    r.require(len(list(q.glob("q-*/*/*/*.json"))) == 4608, "body count")
    projected = {
        "receipts/context.json": encode(context, True),
        "receipts/plan.json": (d / "plan.json").read_bytes(),
        "receipts/summary.txt": (d / "summary.txt").read_bytes(),
        "receipts/build_protocol.md": (d / "PROTOCOL.md").read_bytes(),
        "receipts/query_protocol.md": (q / "PROTOCOL.md").read_bytes(),
        "receipts/images.json": encode(dict(images=images, comparisons=comparisons), True),
        "receipts/loads.jsonl": b"".join(map(encode, loads)),
        "receipts/sessions.jsonl": b"".join(map(encode, sessions)),
        "receipts/indexes.jsonl.gz": bytes(index),
    }
    for h, body in bodies.items():
        projected[f"receipts/bodies/{h}.json"] = body
    for table in s.glob("*.tsv"):
        content = table.read_bytes()
        if table.name == "timings.tsv":
            # Embedded calls have no HTTP status. Quote the final empty TSV field.
            content = content.replace(b"\t\n", b'\t""\n')
        projected["tables/" + table.name] = content
    return projected


def verify_tables(module):
    tables, _ = module.analyze()
    for name, rows in tables.items():
        module.check_table(module.HERE / "tables" / (name + ".tsv"), rows)
    return tables


def normalize(profile, source, output=None):
    """Verify all raw bytes and optionally export a standalone copy of this one study."""
    if profile not in PROFILES:
        raise ValueError("unknown study")
    r = replay_module(HERE / profile)
    r.require(r.PROFILE == profile, "wrong build profile")
    source = Path(source)
    r.manifest(r.HERE, r.HERE / "SHA256SUMS")
    raw = project(r, source, r.PROFILE)
    for name, blob in raw.items():
        archived = (r.HERE / name).read_bytes()
        r.require((gzip.decompress(archived) if name.endswith(".gz") else archived) == blob, name)
    verify_tables(r)
    print(f"{r.PROFILE} verified against 50 builds, 4,608 original bodies, recorded timings and grades.")
    print("The private handoff excludes four embedded database side files per session.")
    if output is None:
        return
    # Emit only known safe files. Never copy a raw source directory or overwrite an existing path.
    output = Path(output)
    output.mkdir()
    for name in ("README.md", "METHODS.md", "replay.py", "tests.py", "SHA256SUMS"):
        shutil.copyfile(r.HERE / name, output / name)
    jena = r.manifest(r.JENA, r.JENA / "SHA256SUMS", r.JENA_SEAL)
    for path in jena | {r.JENA / "SHA256SUMS"}:
        dest = output / path.relative_to(r.HERE)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    for name, blob in raw.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Match the frozen deflate stream once the exact expanded bytes have been verified.
        path.write_bytes((r.HERE / name).read_bytes() if name.endswith(".gz") else blob)
    standalone = replay_module(output.resolve())
    tables, _ = standalone.analyze()
    for name, rows in tables.items():
        rel = f"tables/{name}.tsv"
        # Retain the recorded decimal spellings after comparing local arithmetic.
        standalone.check_table(r.HERE / rel, rows)
        if rel not in raw:
            shutil.copyfile(r.HERE / rel, output / rel)
        standalone.check_table(output / rel, rows)
    standalone.manifest(output, output / "SHA256SUMS")
    print(f"Reconstructed {r.PROFILE} SHA256SUMS {pin(output / 'SHA256SUMS')}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", choices=sorted(PROFILES))
    cli.add_argument("source", type=Path, help="one private source root")
    cli.add_argument("--output", type=Path, help="write a new standalone directory after verification")
    args = cli.parse_args()
    normalize(args.profile, args.source, args.output)
