#!/usr/bin/env python3
"""Project one complete, single-boot CRJ coverage archive into replayable public evidence."""
import argparse
from datetime import datetime, timezone
import gzip
import io
from pathlib import Path
import re
import sys
import tarfile
from uuid import UUID

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
sys.path[:0] = [str(HERE.parent / "wdbench"), str(HERE / "classification")]
import audit_pack as wd
import counts
import observe
from audit_pack import encoded, parse, require, same, sha, uint
from prepare import digest

GATE = RESULTS / "vldb-wave68/gate/derived.json"
GATE_HASH = "29c83a661e6392bf954a6182e5ab5f68fc20330dd94954dfd424f873f73288c5"
LINKS = RESULTS / "crj-reference/independent-v1.json"
LINKS_HASH = "8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da"
BUDGETS = dict(cache_mib=6144, memory_mib=1024, rayon_num_threads="4",
               cgroup_v2={"memory.max": 12288 << 20, "memory.swap.max": 0, "memory.oom.group": 1})
POLICIES = ("forward", "reverse", "heuristic", "independent", "paired", "meeting")
BATCH_FIELDS = set("v strategy eligible reason rows sources targets pairs plus inverse predicate_known "
                   "events seeks edges rounds scheduler_ns fallback".split())


def pinned(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, "reference identity")
    return parse(raw)


def identity(tag):
    suite, label, interface, policy = tag.split("-")
    require(suite in ("gate", "full") and re.fullmatch(r"crj(?:main|observe|now|[1-9][0-9]*)|fresh1", label),
            "campaign name")
    require(policy in ("base", "observe", "integrated", *POLICIES), "unknown policy")
    require((label == "crjobserve") == (policy == "observe") and (label != "crjmain" or policy == "base")
            and (label != "crj1" or policy in POLICIES)
            and (label != "fresh1" or policy in ("base", "integrated")),
            "mislabeled worker")
    allowed = ("ids",) if policy == "observe" else ("both",) if suite == "gate" else ("http", "ids")
    require(interface in allowed, "gate or sweep mode")
    return suite, label, interface, policy


def flags(policy):
    if policy == "base":
        return {}
    if policy == "integrated":
        return dict(crj="auto", dispatch_log=False, crj_support="bits", crj_closed="components")
    return dict(crj=policy, dispatch_log=policy == "observe")


def archive(root, tag, diagnostic):
    """Compare every extracted file with the transferred archive without extracting it again."""
    folder = root / tag
    names = {"receipt.json", "samples.jsonl", "coverage.json", "cgroups.jsonl"}
    if diagnostic:
        names.update(("crj.jsonl", "crj-checksums.json"))
    require({p.name for p in folder.iterdir()} == names | {"checksums"}, "archive file set")
    contents = {n: (folder / n).read_bytes() for n in names}
    checks = "".join(f"{digest(contents[n])}  {n}\n" for n in sorted(names)).encode()
    require((folder / "checksums").read_bytes() == checks, "archive file digests")
    contents["checksums"] = checks
    signature = transfer(root, tag, {f"{tag}/{name}": body for name, body in contents.items()})
    return signature, contents


def transfer(root, tag, files):
    """Check the exact member set, including any colocated summary."""
    raw = (root / f"{tag}.tar.gz").read_bytes()
    signature = digest(raw)
    require((root / f"{tag}.verified").read_bytes() == (signature + "\n").encode(), "transfer digest")
    check_members(raw, tag, files)
    return signature


def check_members(raw, tag, files):
    """Match data and digests, including in a separately attested interruption archive."""
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as t:
        seen = set()
        for entry in t:
            if entry.name == tag and entry.isdir():
                continue
            name = entry.name
            require(name in files and name not in seen and entry.isfile()
                    and entry.size == len(files[name]) and t.extractfile(entry).read() == files[name],
                    "transferred member")
            seen.add(name)
    require(seen == files.keys(), "incomplete archive")


def one(text, pattern):
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    require(len(matches) == 1, "missing or repeated log marker")
    return matches[0]


def build(root, label):
    source, package = (root / f"{label}.installed").read_text().split()
    log = (root / f"{label}.install").read_text()
    workers = {m: one(log, rf"^([0-9a-f]{{64}})  {label}/{exe}$")
               for m, exe in (("ids", "wdbench-ids"), ("http", "triplelight"))}
    return dict(source=source, package_sha256=package, workers=workers)


def window(root, tag, checksum, stamp):
    log = (root / f"{tag}.log").read_text()
    require(one(log, rf"^([0-9a-f]{{64}})  {tag}\.tar\.gz$") == checksum, "remote archive identity")

    def marker(name):
        raw = one(log, rf"^{tag} {name} (.+)$")
        return int(datetime.strptime(raw, "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=timezone.utc).timestamp())

    receipt = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return dict(started=marker("started"), receipt=int(receipt.timestamp()), complete=marker("complete"))


def check_windows(times, elapsed_ns):
    require(times.keys() == {"started", "receipt", "complete"} and all(uint(t, 1) for t in times.values()),
            "invalid job markers")
    start, receipt, end = (times[k] for k in ("started", "receipt", "complete"))
    # date -u and receipt timestamps are truncated to whole seconds.
    require(start <= receipt <= end and end > start and elapsed_ns < (end - receipt + 1) * 10**9,
            "impossible job duration")


def check_dispatch(entries, keys):
    require(isinstance(entries, dict) and list(entries) == list(keys), "missing, extra or reordered observer records")
    for batches in entries.values():
        require(isinstance(batches, list), "observer batch list")
        for b in batches:
            require(b.keys() == BATCH_FIELDS, "unsafe observer fields")
            observe.batch(b)


def check_measurements(worker, clocks):
    require(isinstance(clocks, dict) and list(clocks) == list(worker["outcomes"]), "timing order")
    elapsed = 0
    for key, outcome in worker["outcomes"].items():
        values = clocks[key]
        require(isinstance(values, list) and len(values) == 2, "clock tuple")
        wall, measured = values
        require(uint(wall, 1), "attempt duration")
        if isinstance(outcome, list):
            require(uint(measured, 1) and measured <= wall, "complete answer clock")
        else:
            require(measured is None, "partial answer clock")
        elapsed += wall
    return elapsed


def validate(run, tag):
    suite, _, interface, policy = identity(tag)
    diagnostics = policy == "observe"
    keys = {"format", "tag", "archive_sha256", "boot_sha256", "kernel", "build", "utc_seconds", "flags",
            "evidence", "counts", "clocks"}
    if diagnostics:
        keys.update(("observations", "dispatch_sha256"))
    require(run.keys() == keys and run["format"] == "crj-corpus-v1" and run["tag"] == tag
            and same(run["flags"], flags(policy)), "pack header")
    require(sha(run["archive_sha256"]) and sha(run["boot_sha256"]) and
            re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-[0-9]+-gcp", run["kernel"]), "host identity")
    build_info = run["build"]
    require(build_info.keys() == {"source", "package_sha256", "workers"}
            and re.fullmatch(r"[0-9a-f]{40}", build_info["source"]) and sha(build_info["package_sha256"])
            and build_info["workers"].keys() == {"http", "ids"} and all(map(sha, build_info["workers"].values())),
            "worker identities")
    data = run["evidence"]
    wd.validate(data)
    expected = ["http", "ids"] if interface == "both" else [interface]
    require(data["suite"] == suite and list(data["modes"]) == expected and data["graph"] == wd.DERIVED
            and same(data["budgets"], BUDGETS) and same(data["limits"], wd.LIMITS), "protocol")
    if suite == "gate":
        reference = pinned(GATE, GATE_HASH)
        require(data["inputs_sha256"]["reference.json"] == reference["inputs_sha256"]["reference.json"],
                "gate reference")
    else:
        require("reference.json" not in data["inputs_sha256"], "unexpected in-run reference")
    require(list(run["clocks"]) == list(run["counts"]) == expected, "clock or count modes")
    elapsed = 0
    for mode, worker in data["modes"].items():
        require(worker["worker_sha256"] == build_info["workers"][mode], "wrong installed worker")
        counts.summarize(mode, worker, run["counts"][mode])
        elapsed += check_measurements(worker, run["clocks"][mode])
        if diagnostics:
            require(sha(run["dispatch_sha256"]), "dispatch checksum")
            check_dispatch(run["observations"], worker["outcomes"])
    check_windows(run["utc_seconds"], elapsed)


def pack(root, tag, *, installation=build):
    suite, label, interface, policy = identity(tag)
    signature, contents = archive(root, tag, policy == "observe")
    meta = parse(contents["receipt.json"])
    settings = flags(policy)
    expected = set("source_commit source_sha256 suite query_sha256 dataset graph_variant source_hdt_sha256 "
                   "mapping_sha256 expected_triples graph_check manifest_sha256 binaries timestamp system kernel "
                   "boot rayon_num_threads stats cache_mib timeout_s grace_s memory_mib max_rows max_bytes "
                   "cgroup_v2".split()) | settings.keys()
    reference = None
    if suite == "gate":
        expected.update(("reference_sha256", "reference_variant", "cross_variant"))
        reference = pinned(GATE, GATE_HASH)
    require(meta.keys() == expected and same({k: meta[k] for k in settings}, settings), "strategy or receipt")
    boot = str(UUID(meta["boot"]))
    require(boot == meta["boot"] and meta["system"] == "Linux", "boot identity")
    folder = root / tag
    data = wd.pack(folder, reference)
    require(all(data["inputs_sha256"][name] == digest(contents[name]) for name in
                ("receipt.json", "coverage.json", "samples.jsonl", "cgroups.jsonl")), "input drift")
    rows = [parse(line) for line in contents["samples.jsonl"].splitlines()]
    clocks = {m: {r["case"]: [r["wall_ns"], r[m + "_ns"] if r["status"] == "ok" else None]
                  for r in rows if r["mode"] == m} for m in data["modes"]}
    out = dict(format="crj-corpus-v1", tag=tag, archive_sha256=signature,
               boot_sha256=digest(boot.encode()), kernel=meta["kernel"], build=installation(root, label),
               utc_seconds=window(root, tag, signature, meta["timestamp"]), flags=settings,
               evidence=data, counts=counts.extract(data, folder), clocks=clocks)
    if policy == "observe":
        _, raw, hashes = observe.logs(folder)
        require(raw == contents["crj.jsonl"] and all(digest(contents[k]) == h for k, h in hashes.items()),
                "observer mismatch")
        observe.read_batches(raw, data["modes"][interface]["outcomes"])
        records = [parse(line) for line in raw.splitlines()]
        out.update(observations={r["id"]: r["batches"] for r in records}, dispatch_sha256=digest(raw))
    validate(out, tag)
    return out


def publish(output, tag, run):
    raw = encoded(run)
    path = output / f"{tag}.json.gz"
    if path.exists():
        require(gzip.decompress(path.read_bytes()) == raw, "refusing to replace evidence")
    else:
        with path.open("xb") as f, gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as stream:
            stream.write(raw)
    print(tag, digest(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("tags", nargs="+")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    for tag in args.tags:
        publish(args.output, tag, pack(args.campaign, tag))


if __name__ == "__main__":
    main()
