#!/usr/bin/env python3
"""Offline consistency check for the three successful acquisition receipts, without the data."""

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slimhdt as trial  # noqa: E402
import recover as ref  # noqa: E402
from recover import check, digest  # noqa: E402


def load(path):
    obj = json.loads(path.read_bytes())
    check(
        trial.encode(obj).encode("ascii") == path.read_bytes(),
        f"noncanonical {path.name}",
    )
    return obj


def term_estimate(observations):
    """A stable total of sorted runs while the private staging file grows estimates L."""
    candidates = [
        (n, k) for n, k in observations.items() if len(k) >= 3 and n >= 14 * trial.TERMS
    ]
    if len(candidates) != 1:
        return None
    runs, sizes = candidates[0]
    lexical = runs - 14 * trial.TERMS
    staging = lexical + 16 * trial.TERMS + 16
    model = trial.estimate(0)
    return dict(
        stable_runs_B=runs,
        distinct_staging_sizes=len(sizes),
        inferred_canonical_B=lexical,
        inferred_mean_B=lexical / trial.TERMS,
        conditional_max_logical_B=max(
            runs + staging,
            staging + model["raw_B"] + ref.SIZES["dictionary.unified"],
            model["estimated_build_B"],
        ),
    )


def timeline(path, row):
    previous = gap = count = races = no_fd = 0
    peak = {}
    staging = {}
    with path.open("rb") as stream:
        for line in stream:
            check(line.endswith(b"\n"), "truncated sample")
            shot = json.loads(line)
            at = shot["at_ns"]
            check(previous <= at <= row["wall_ns"], "sample timestamp")
            check(shot["free_B"] >= row["min_free_B"], "unreported reserve breach")
            gap = max(gap, at - previous)
            previous = at
            count += 1
            races += shot["vanished"]
            no_fd += int(shot["fd_scan"] is False)
            names = shot["useful_logical_B"]
            if (
                not shot["vanished"]
                and names.keys() == {"dictionary"}
                and not shot["output_logical_B"]
            ):
                runs = shot["named_logical_B"] - names["dictionary"]
                staging.setdefault(runs, set()).add(names["dictionary"])
            for unit in ("logical_B", "allocated_B"):
                values = []
                for part in ("output", "named", "unlinked", "scratch", "total"):
                    name = f"{part}_{unit}"
                    n = shot[name]
                    check(type(n) is int and n >= 0, "sample bytes")
                    values.append(n)
                    peak[name] = max(peak.get(name, 0), n)
                output, named, unlinked, scratch, total = values
                check(
                    total == output + scratch and scratch == named + unlinked,
                    "disk sample accounting",
                )
    gap = max(gap, row["wall_ns"] - previous)
    check(
        count == row["samples"] > 0 and peak == row["peaks"], "sampled peaks or counts"
    )
    check(
        (races, no_fd, gap)
        == (row["vanished"], row["fd_unavailable"], row["max_gap_ns"]),
        "sample coverage",
    )
    return term_estimate(staging)


def stage(root, kind):
    result = load(root / "result.json")
    check(
        result["ok"] is True and not result["signals"], f"{kind} failed or interrupted"
    )
    names = {
        "spec.json",
        "launch.json",
        "snapshot.json",
        kind + ".json",
        kind + ".stdout",
        kind + ".stderr",
        kind + ".samples.jsonl",
    }
    check(set(result["artifacts"]) == names, "wrong stage artifacts")
    for name, pin in result["artifacts"].items():
        file = root / name
        check(
            pin == dict(bytes=file.stat().st_size, sha256=digest(file)),
            f"artifact changed: {name}",
        )
    spec = load(root / "spec.json")
    stage_row = load(root / f"{kind}.json")
    snapshot = load(root / "snapshot.json")
    check(digest(root / "spec.json") == result["spec_sha256"], "spec digest")
    check(
        spec["driver_sha256"] == digest(HERE / "slimhdt.py")
        and spec["reader_sha256"] == digest(HERE / "recover.py"),
        "kit differs",
    )
    check(
        result["stage"] == spec["stage"] == kind
        and result["version"] == spec["version"] == trial.FORMAT,
        "stage identity",
    )
    check(
        result["graph"] == spec["graph"] == trial.GRAPH
        and spec["graph_ledger_sha256"] == trial.MAPPING_SHA,
        "graph identity",
    )
    check(
        spec["triples"] == snapshot["triples"] == ref.ROWS
        and spec["mode"] == result["mode"] in ref.MODES,
        "trial identity",
    )
    check(spec["host"]["boot_sha256"] == result["boot_sha256"], "boot identity")
    check(
        not spec["expected_boot_sha256"]
        or spec["expected_boot_sha256"] == result["boot_sha256"],
        "unexpected boot",
    )
    check(
        not spec["expected_binary_sha256"]
        or spec["expected_binary_sha256"] == spec["binary"]["sha256"],
        "binary pin",
    )
    if spec["require_12g"]:
        cg = spec["host"]["cgroup"]
        check(
            cg["memory.max"] == str(12 * trial.GIB) and cg["memory.swap.max"] == "0",
            "memory policy",
        )
    env = spec["environment"]
    controls = {k: v for k, v in env.items() if k.startswith("TL_")}
    expected = (
        {"TL_SLIM_V5": spec["mode"]}
        if kind == "build" and spec["mode"] not in ("stock", "unset")
        else {}
    )
    check(
        env["RAYON_NUM_THREADS"] == "4" and controls == expected, "writer environment"
    )
    command = [spec["binary"]["path"]]
    if kind == "build":
        check(
            spec["workers"] == 1
            and spec["expected_hdt_sha256"] == trial.HDT_SHA
            and spec["source"]["bytes"] == trial.HDT_BYTES,
            "HDT input",
        )
        command += [
            spec["source"]["path"],
            spec["snapshot"],
            "1",
            str(ref.ROWS),
            "--wdbench-13741626",
        ]
        if spec["source_policy"] == "driver_prehash":
            check(result["prehash_sha256"] == trial.HDT_SHA, "HDT prehash")
        check(result["reason"] == "built_pending_verification", "build status")
        check(
            result["triples_per_s"] == ref.ROWS * 1e9 / stage_row["wall_ns"],
            "throughput",
        )
    else:
        command += [
            "verify",
            spec["snapshot"],
            "--scratch=" + env["TMPDIR"],
            "--cache-mb=128",
        ]
        check(result["reason"] == "native_verified", "verification status")
    check(command == spec["argv"], "argv differs")
    check(
        stage_row == result[kind] and snapshot == result["snapshot"], "summary differs"
    )
    check(
        stage_row["started"]
        and stage_row["rc"] == stage_row["wait_status"] == 0
        and stage_row["reason"] == "ok",
        "worker exit",
    )
    check(
        stage_row["end_ns"] - stage_row["start_ns"] == stage_row["wall_ns"] > 0, "wall"
    )
    check(stage_row["cpu_s"] == stage_row["user_s"] + stage_row["system_s"], "CPU")
    guard = stage_row["guard"]
    check(
        guard["polls"] > 0 and not guard["reason"] and "kill_ns" not in guard,
        "watchdog",
    )
    check(
        guard["min_free_B"] >= stage_row["min_free_B"] >= trial.RESERVE, "space floor"
    )
    check(
        stage_row["required_B"] == trial.estimate(0)[f"{kind}_start_required_B"],
        "preflight budget",
    )
    launch = load(root / "launch.json")
    check(
        launch
        == dict(
            stage=kind,
            pid=stage_row["pid"],
            pgid=stage_row["pid"],
            start_ns=stage_row["start_ns"],
        ),
        "launch identity",
    )
    trial.transcript(root, kind, snapshot)
    inferred = timeline(root / f"{kind}.samples.jsonl", stage_row)
    return spec, result, inferred


def audit(build_root, verify_root, recovery):
    bspec, b, terms = stage(build_root, "build")
    vspec, v, _ = stage(verify_root, "verify")
    check(
        vspec["trial_sha256"] == digest(build_root / "result.json"), "build receipt pin"
    )
    check(
        b["mode"] == v["mode"] and b["boot_sha256"] == v["boot_sha256"],
        "different trials",
    )
    check(
        bspec["snapshot"] == vspec["snapshot"]
        and b["build"]["end_ns"] <= v["verify"]["start_ns"],
        "stage order",
    )
    check(
        ref.signature(b["snapshot"]) == ref.signature(v["snapshot"]), "snapshot changed"
    )
    inverse = load(recovery)
    check(
        inverse["ok"] and not inverse["mismatches"] and inverse["mode"] == b["mode"],
        "recovery status",
    )
    check(
        ref.signature(b["snapshot"]) == ref.signature(inverse["snapshot"]),
        "different recovered snapshot",
    )
    files = inverse["files"]
    check(
        {k: r["recovered_sha256"] for k, r in files.items()} == ref.PINS,
        "reconstructed stock hashes",
    )
    check(
        files["MANIFEST"]["sha256"] == b["snapshot"]["manifest_sha256"],
        "manifest mismatch",
    )
    check(
        files["dictionary.unified"]["sha256"] == ref.PINS["dictionary.unified"],
        "dictionary mismatch",
    )
    sizes = b["snapshot"]
    check(
        inverse["directory"] == ref.directory_account(b["mode"], files)
        and inverse["directory"]["net_saved_B"] == sizes["logical_saved_B"],
        "directory accounting",
    )
    total = sum(row["logical_B"] for row in sizes["files"].values())
    check(
        total == sizes["logical_B"]
        and sum(ref.SIZES.values()) - total == sizes["logical_saved_B"],
        "size accounting",
    )
    return dict(
        ok=True,
        mode=b["mode"],
        graph=trial.GRAPH,
        boot_sha256=b["boot_sha256"],
        build_sha256=digest(build_root / "result.json"),
        verify_sha256=digest(verify_root / "result.json"),
        recovery_sha256=digest(recovery),
        logical_B=total,
        logical_saved_B=sizes["logical_saved_B"],
        build_wall_ns=b["build"]["wall_ns"],
        sampled_peak_B=b["build"]["peaks"]["total_allocated_B"],
        sampled_scratch_B=b["build"]["peaks"]["scratch_allocated_B"],
        min_free_B=b["build"]["min_free_B"],
        guard_max_gap_ns=b["build"]["guard"]["max_gap_ns"],
        peak_rss_B=b["build"]["peak_rss_B"],
        triples_per_s=b["triples_per_s"],
        inferred_terms=terms,
        directory=inverse["directory"],
        witnessed_rows=files["pos"].get("witnessed_rows"),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("build", "verify", "recovery"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    try:
        result = audit(args.build, args.verify, args.recovery)
    except Exception as exc:
        result = dict(ok=False, error=repr(exc))
    print(trial.encode(result), end="")
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
