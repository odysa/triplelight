#!/usr/bin/env python3
"""Read-only normalization check for custodians of the original private archive."""
import argparse
import lzma
from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r

ARCHIVE = "1a9c6d8026a29f079bcdec43d61a82d7f3f720d6fc8faed5964cc8d8acb69d99"
SEALS = {
    "wdcompact330": "01ebaf7116d8247373d325dd41126380cc562173c7f57a21e3d3796543bf372d",
    "wdverify330": "abe03b97163fdc0c4507f91d414a2cf7b517ef8a69625abc19f768f82f4aae96",
    "wdrecover330": "aecc21ebf057680dc73abf7dc1caa1f5a86250aa59aa4b4da68ce46d0df8a25d",
}


def pin(path):
    return r.sha(path.read_bytes())


def manifest(folder, path, anchor, seal=None):
    data = r.checked(path, seal) if seal else path.read_bytes()
    files = set()
    for line in data.decode("ascii").splitlines():
        digest, rel = line.split("  ")
        f = (folder / rel).resolve()
        r.check(f.is_relative_to(anchor.resolve()) and f not in files, "unsafe member")
        r.checked(f, digest)
        files.add(f)
    return files


def counters(raw):
    return {name: int(val) for name, val in (line.split() for line in raw.splitlines())}


def group(cg):
    r.check(cg["memory.events"] == cg["memory.events.local"] and cg["io.stat"] is None, "cgroup counters")
    numbers = "memory.max memory.swap.max memory.current memory.peak".split()
    return {**{k: int(cg[k]) for k in numbers}, "cpu.stat": counters(cg["cpu.stat"]),
            "memory.events": counters(cg["memory.events"]), "io.stat": None}


def wrapper(folder, phase, boot, release):
    files = manifest(folder, folder.with_suffix(".sha"), folder, SEALS[folder.name])
    r.check(files == {p.resolve() for p in folder.rglob("*") if p.is_file()}, "incomplete source inventory")
    manifest(folder, folder / "registration", folder.parent)
    r.check(pin(folder / "binaries.sha") == release["release_sha256"] and
            (folder / "boot").read_text().strip() == boot, "boot or binary receipt changed")
    binaries = {Path(name).name: h for h, name in
                (line.split() for line in (folder / "binaries.sha").read_text().splitlines())}
    r.check(binaries["triplelight-import-hdt"] == r.BINARIES["build"] and
            binaries["triplelight"] == r.BINARIES["verify"] and
            binaries["source.sha"] == release["inventory"]["sha256"], "measured source identity")
    for name in ("run", phase):
        r.check((folder / (name + ".rc")).read_bytes() == b"0\n" and
                not (folder / (name + ".err")).read_bytes(), "failed wrapper")
    outer = {}
    for when in ("before", "after"):
        lines = (folder / when).read_text().splitlines()
        r.check(lines[1] == boot and lines[2].startswith("Linux 6.8.") and
                lines[3].split(":", 1)[1].strip() == "AMD EPYC-Milan Processor" and lines[4] == "8",
                "host observations")
        k = lines.index("cpu.max")
        r.check(lines[k:k+7] == ["cpu.max", "max 100000", "memory.max", str(12 * r.GIB),
                                "memory.swap.max", "0", "memory.events"] and lines[-2] == "memory.peak",
                "wrapper resource controls")
        outer[when] = dict(events=counters("\n".join(lines[k+7:-2])), peak_B=int(lines[-1]))
    return dict(raw_files=len(files), registration_sha256=pin(folder / "registration"), **outer)


def snapshot(info):
    # Exclude the original machine's file timestamps. Preserve all layout and identity fields.
    cleaned = dict(info)
    cleaned["files"] = {k: {name: v for name, v in f.items() if name != "mtime_ns"}
                        for k, f in info["files"].items()}
    return cleaned


def stage(folder, name, origin, outer, boot):
    stage_dir = folder / name
    spec = r.load(stage_dir / "spec.json")
    result = r.load(stage_dir / "result.json")
    status = r.load(folder / (name + ".out"))
    r.check(r.select(status, "stage ok reason") == r.select(result, "stage ok reason"), "outer result")
    h = spec["host"]
    r.check(h["machine"] == "x86_64" and h["sys"] == "linux" and h["affinity"] == list(range(8))
            and h["python"].split()[0] == "3.12.3" and h["clock"] == "clock_gettime(CLOCK_MONOTONIC)"
            and h["boot_sha256"] == spec["expected_boot_sha256"] == boot.split()[0], "host identity")
    r.check(spec["require_12g"] is True and spec["mode"] == "offsets", "wrong treatment")
    process = r.load(stage_dir / (name + ".json"))
    proc = r.select(process, "cpu_s fd_unavailable guard in_block_B in_blocks max_gap_ns min_free_B "
                   "out_block_B out_blocks peak_rss_B peaks rc reason required_B samples started "
                   "system_s user_s vanished wait_method wait_status wall_ns")
    proc.update(start_ns=process["start_ns"] - origin, end_ns=process["end_ns"] - origin)
    before, after = group(h["cgroup"]), group(result["cgroup_after"])
    r.check(h["cgroup"]["path"] == result["cgroup_after"]["path"] and
            before["memory.events"] == outer["before"]["events"] and
            after["memory.events"] == outer["after"]["events"] and
            after["memory.peak"] == outer["after"]["peak_B"], "cgroup mismatch")
    for file, data in result["snapshot"]["files"].items():
        r.check(r.select(data, "logical_B allocated_B mtime_ns") ==
                result["snapshot_files_at_exit"][file], "exit inventory")
    work = result["work_at_exit"]
    r.check(work["vanished"] == work["scratch_allocated_B"] == 0, "exit work directory")
    summary = dict(**r.select(result, "ok signals reason"), **r.select(spec, "timeout_s guard_ms sample_ms"),
                   rayon_threads=int(spec["environment"]["RAYON_NUM_THREADS"]),
                   writer_switch=spec["environment"].get("TL_SLIM_V5"), process=proc,
                   binary_sha256=spec["binary"]["sha256"], before=before, after=after,
                   snapshot_sha256=r.sha(r.encode(snapshot(result["snapshot"]))),
                   result_sha256=pin(stage_dir / "result.json"), free_at_start_B=spec["estimate"]["free_B"],
                   output_at_exit_B=work["output_logical_B"], scratch_at_exit_B=work["scratch_logical_B"])
    if name == "verify":
        r.check(spec["cache_mib"] == 128, "verification cache")
        summary["trial_sha256"] = spec["trial_sha256"]
    return summary


def project(root, baseline, source):
    """Return only public bytes. Raw logs always remain in the trusted source directory."""
    r.checked(root / "results331-private.tar.gz", ARCHIVE)
    build, verify, recovery = (root / k for k in SEALS)
    release = r.source(source)
    boot = (build / "boot").read_text().strip()
    outer = {phase: wrapper(folder, phase, boot, release) for phase, folder in
             (("build", build), ("verify", verify), ("recover", recovery))}
    # Invoke only the original offline receipt checker. No shell script or engine is executed.
    audit = runpy.run_path(str(r.KIT / "replay.py"))["audit"]
    raw = audit(build / "build", verify / "verify", recovery / "recovery.json")
    r.check(raw == r.load(recovery / "replay.json") and
            (recovery / "recover.out").read_bytes() == (recovery / "replay.json").read_bytes(),
            "original replay mismatch")
    inverse = r.load(recovery / "recovery.json")
    inverse["snapshot"] = snapshot(inverse["snapshot"])
    target = inverse["snapshot"]
    origin = r.load(build / "build" / "build.json")["start_ns"]
    spec = r.load(build / "build" / "spec.json")
    run = dict(graph=r.PROFILE, mode=raw["mode"], same_boot=True, source=release,
               archive_sha256=ARCHIVE, raw_manifests=SEALS, wrappers=outer,
               platform=dict(os="Linux", kernel="6.8", arch="x86_64", cpus=8, python="3.12.3",
                             processor="AMD EPYC-Milan Processor", cpu_max="max 100000"),
               exits={k: [0, 0] for k in outer}, hdt_B=spec["source"]["bytes"],
               **r.select(spec, "driver_sha256 reader_sha256 source_policy"),
               build=stage(build, "build", origin, outer["build"], boot),
               verify=stage(verify, "verify", origin, outer["verify"], boot),
               triples_per_s=raw["triples_per_s"], recovery_snapshot_sha256=r.sha(r.encode(target)),
               recovery_result_sha256=raw["recovery_sha256"], term_model=raw["inferred_terms"])
    output = {"run.json": r.encode(run), "reconstruction.json": r.encode(inverse),
              "reference.json": r.encode(r.reference(baseline)), "protocol.md": (build / "PROTOCOL.md").read_bytes(),
              "import.txt": (build / "build" / "build.stderr").read_bytes(),
              "verify.txt": (verify / "verify" / "verify.stdout").read_bytes()}
    for kind, parent in (("build", build), ("verify", verify)):
        stream = r.checked(parent / kind / (kind + ".samples.jsonl"), r.STREAMS[kind])
        for line in stream.splitlines():
            r.validate_sample(r.parse(line))
        output[kind + ".samples.jsonl.xz"] = stream
    return output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="private handoff containing archive and extracted receipts")
    cli.add_argument("--baseline", type=Path, default=r.HERE.parent.parent / "wd-linux-import-01" /
                     "baseline.json.gz")
    cli.add_argument("--source", type=Path, default=r.HERE.parent / "source")
    args = cli.parse_args()
    r.verify_seal()
    for name, expected in project(args.root, args.baseline, args.source).items():
        data = (r.REC / name).read_bytes()
        r.check((lzma.decompress(data) if name.endswith(".xz") else data) == expected, name)
    r.check(r.analyze() == r.load(r.HERE / "summary.json"), "derived summary")
    print("Private input seals and public projection agree.")


if __name__ == "__main__":
    main()
