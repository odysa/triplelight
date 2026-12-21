"""Execute and check WDBench gate processes on one verified HDT import."""

from collections import Counter
import json
from math import ceil
import mmap
import os
import subprocess
import time

from hdt_layout import FILES, HERE, cool, evict, require, resident_pages, sha256, TRIPLES
from storage import boot_id

JENA = "f84aa22bdb2f0f4b5273f03a1b3940fa03d39fa80a98439c850e56bf7207e02e"
BINS = {"http": "triplelight", "ids": "wdbench-ids"}
LIMITS = {
    "cache_mib": 6144,
    "memory_mib": 1024,
    "timeout_s": 60,
    "grace_s": 2,
    "max_rows": 100_000,
    "max_bytes": 32 << 20,
    "rayon_num_threads": "4",
    "cgroup_v2": {"memory.max": 12 << 30, "memory.swap.max": 0, "memory.oom.group": 1},
}


def schedule(arm, reverse):
    """Both physical images see the same candidate. Main also gets its own binary."""
    readers = ["control", "paired"]
    if arm == "main":
        readers.insert(0, "main")
    pairs = [(reader, mode) for reader in readers for mode in BINS]
    for reader, mode in reversed(pairs) if reverse else pairs:
        for cache in ("evict", "repeat"):
            yield f"{reader}-{mode}-{cache}", reader, mode, cache


def resident(store):
    total = 0
    for name in FILES:
        with (store / name).open("rb") as src:
            total += resident_pages(src.fileno()) * mmap.PAGESIZE
    return total


def save(path, data):
    with path.open("x") as stream:
        print(json.dumps(data, sort_keys=True, separators=(",", ":")), file=stream)


def execute(root, base, release, arm, reverse, reference):
    """Keep failures and press on to every planned slot while the base is stable."""
    store = root / "data/store"
    wd = root / "gate"
    wd.mkdir()
    require(sha256(reference) == JENA, "wrong independent reference")
    baseline = sha256(store / "MANIFEST")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(RAYON_NUM_THREADS="4", PYTHONDONTWRITEBYTECODE="1")
    initial = boot_id()
    for name, reader, mode, cache in schedule(arm, reverse):
        require(sha256(store / "MANIFEST") == baseline and boot_id() == initial, "gate context changed")
        binary = release / ("main" if reader == "main" else "integrated") / BINS[mode]
        settings = ["--crj", "paired"] if reader == "paired" else []
        cmd = [
            "bash",
            HERE / "hdt_workers.sh",
            base / "source",
            store,
            wd / name,
            "--reference",
            reference,
            "--suite",
            "gate",
            f"--{mode}",
            binary,
            "--cgroup-memory-mb",
            "12288",
            "--cache-mb",
            "6144",
            "--memory-mb",
            "1024",
            "--timeout",
            "60",
            "--grace",
            "2",
            "--max-rows",
            "100000",
            "--max-bytes",
            "33554432",
            *settings,
        ]
        plan = dict(reader=reader, mode=mode, cache=cache, boot=initial, executable=sha256(binary))
        print("gate", name, flush=True)
        plan["before"] = cool(lambda: evict(store)) if cache == "evict" else [resident(store)]
        plan["begin_ns"] = time.monotonic_ns()
        save(wd / f"{name}.start.json", plan)
        with (wd / f"{name}.log").open("xb") as dest:
            result = subprocess.run(
                cmd, cwd=HERE.parents[1], env=env, stdout=dest, stderr=subprocess.STDOUT, check=False
            )
        save(
            wd / f"{name}.end.json",
            dict(finish_ns=time.monotonic_ns(), after=resident(store), exit_code=result.returncode),
        )
    require(sha256(store / "MANIFEST") == baseline and boot_id() == initial, "drift during gate")


def read(path):
    return json.loads(path.read_bytes())


def count(samples, mode, ref):
    require(len(ref["query_sha256"]) == 30, "gate cardinality")
    require([s["case"] for s in samples] == list(ref["query_sha256"]), "case order or coverage")
    status, times, exact = Counter(), [], {}
    for item in samples:
        require(item["mode"] == mode, "different surface")
        code = item["status"]
        status[code] += 1
        require(
            not item["cgroup"]["oom_kill_delta"] and not item["cgroup"]["oom_delta"],
            "oom during query",
        )
        if code == "ok":
            key = item["case"]
            require(
                item["reference"] == "match" and item["typed"] == ref["answers"].get(key),
                "missing or different independent answer",
            )
            require(type(item["wall_ns"]) is int and item["wall_ns"] > 0, "invalid time")
            times.append(item["wall_ns"])
            exact[key] = item["typed"][0]
        else:
            require("typed" not in item, "partial answer")
            require(
                code in {"memory_limit", "oversized_rows", "oversized_bytes", "timeout", "client_timeout"}
                and item["reference"] == "incomplete",
                "unexpected outcome",
            )
    times.sort()
    stats = {f"p{p}_ok_ns": times[ceil(p * len(times) / 100) - 1] if times else None for p in (50, 95, 99)}
    return dict(
        stats,
        counts=status,
        verified=len(exact),
        verified_rows=sum(exact.values()),
        missing_reference_keys=sorted(set(ref["answers"]) - exact.keys()),
    )


def verify(root, arm, reverse, releases, reference):
    report = read(root / "receipt.json")
    require(sha256(reference) == JENA, "gate reference")
    ref = read(reference)
    wd = root / "gate"
    names = set()
    checked = {}
    end = report["verify"]["start_ns"] + report["verify"]["last_sample_ns"]
    for name, reader, mode, cache in schedule(arm, reverse):
        prefix, suffix = read(wd / f"{name}.start.json"), read(wd / f"{name}.end.json")
        names.update((name, f"{name}.start.json", f"{name}.end.json", f"{name}.log"))
        binary = releases["main" if reader == "main" else "integrated"]["bins"][BINS[mode]]
        require(
            (prefix["reader"], prefix["mode"], prefix["cache"], prefix["executable"])
            == (reader, mode, cache, binary),
            "wrong launch",
        )
        require(prefix["boot"] == report["boot"] and suffix["exit_code"] == 0, "failed launch")
        require(end < prefix["begin_ns"] < suffix["finish_ns"], "overlapping measurements")
        end = suffix["finish_ns"]
        before = prefix["before"]
        require(
            0 < len(before) <= (3 if cache == "evict" else 1)
            and all(type(n) is int and n >= 0 for n in before + [suffix["after"]]),
            "missing residency",
        )
        trial = wd / name
        data = read(trial / "receipt.json")
        fixed = dict(
            LIMITS,
            suite="gate",
            system="Linux",
            boot=report["boot"],
            kernel=report["kernel"],
            expected_triples=TRIPLES,
            stats=False,
            binaries={mode: binary},
            manifest_sha256=report["files"]["MANIFEST"]["sha256"],
            reference_sha256=JENA,
            source_hdt_sha256=ref["hdt_sha256"],
            cross_variant=False,
        )
        for field in (
            "dataset",
            "source_commit",
            "source_sha256",
            "query_sha256",
            "mapping_sha256",
            "graph_variant",
        ):
            fixed[field] = ref[field]
        require(all(data[k] == v for k, v in fixed.items()), "gate protocol drift")
        require(
            data.get("crj") == ("paired" if reader == "paired" else None) and not data.get("dispatch_log"),
            "changed search policy",
        )
        rows = [json.loads(s) for s in (trial / "samples.jsonl").read_bytes().splitlines()]
        totals = count(rows, mode, ref)
        coverage = read(trial / "coverage.json")["all"]
        expected = {"selected": len(rows)}
        for outcome, n in totals["counts"].items():
            expected[f"{mode}.{outcome}"] = n
        if totals["verified"]:
            expected[f"{mode}.reference.match"] = totals["verified"]
        if totals["verified"] < len(rows):
            expected[f"{mode}.reference.incomplete"] = len(rows) - totals["verified"]
        require(expected == coverage, "wrong coverage")
        duration = end - prefix["begin_ns"]
        checked[name] = dict(
            totals,
            elapsed_ns=duration,
            process_ok_per_s=totals["verified"] * 1e9 / duration,
            before_bytes=before[-1],
            after_bytes=suffix["after"],
            peak_cgroup_bytes=max(row["cgroup"]["peak_bytes"] for row in rows),
        )
    require(names == {x.name for x in wd.iterdir()}, "extra or missing process records")
    return checked, end
