#!/usr/bin/env python3
"""Offline arithmetic and consistency checks for one derived-55-v1 offsets image."""
import argparse
import gzip
from hashlib import sha256
import json
import lzma
import math
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
REC = HERE / "receipts"
KIT = HERE / "collector"
N = 1_253_567_798
GIB = 1 << 30
ORDERS = ("spo", "pso", "pos", "osp")
MEMBERS = ("MANIFEST", "dictionary.unified", *ORDERS)
PROFILE = {
    "dataset": "10.5281/zenodo.13741626", "variant": "derived-55-v1",
    "mapping_sha256": "27ca309319c4a0b099924f1a90e5c41442b5a8a3472235718bd34eac270f443f",
    "hdt_sha256": "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f",
    "index_workers": 1, "predicate_groups": 825_288_511, "triples": N, "verify_cache_mib": 128,
}
STOCK = "ee223f88e1d9c1b535daf06c45cc22025bf3ee67af19439cad1c14112218ff1c"
OLD_REV = "e7110ab72614d89283e0318f4a3519232be670b6"
SOURCE = "f072011be394a17aad0f2fdeecbc6bc980a11aeca88bd5c33c2bf94bd43d2e3b"
BINARIES = {
    "build": "e5d46793c242285b6208f7ba4bd8bb76e687e6cd7e50bba194dd76adb1e90d38",
    "verify": "fe1cc62b43784645ef7f109da2bb20535f5efe42b4c33c1804e8eb3f8529b1b5",
}
STREAMS = {
    "build": "cb9268f7aa46c37ce30cf710c2c092eee92205cb64a530234beee7699a245901",
    "verify": "68a97d7be5367afba86747388745a6b12fd7e888b3a98cc5873b437c7a2d30e2",
}
PARTS = ("output", "named", "unlinked", "scratch", "total")
DISK = tuple(f"{k}_{u}_B" for k in PARTS for u in ("logical", "allocated"))
METRICS = ("at_ns", "free_B", "observed_files", "vanished", "rss_B", "read_bytes", "write_bytes")
ZERO_EVENTS = dict.fromkeys("low high max oom oom_kill oom_group_kill".split(), 0)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(blob):
    return sha256(blob).hexdigest()


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate key")
    return result


def parse(blob):
    return json.loads(blob, object_pairs_hook=unique)


def load(path):
    return parse(path.read_bytes())


def encode(data):
    return (json.dumps(data, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()


def select(data, fields):
    return {k: data[k] for k in fields.split()}


def checked(path, digest):
    blob = path.read_bytes()
    check(sha(blob) == digest, f"SHA-256 mismatch for {path.name}")
    return blob


def verify_seal():
    for line in (HERE / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        pin, name = line.split("  ")
        path = HERE / name
        check(path.resolve().is_relative_to(HERE), "manifest member")
        checked(path, pin)


def reference(path):
    # Retain only the graph contract, byte inventory and historical context.
    base = parse(gzip.decompress(checked(path, STOCK)))
    arm = base["arms"]["baseline"]
    check(base["format"] == "wdbench-linux-import-v1" and base["protocol"] == PROFILE
          and arm["source_sha256"] == PROFILE["hdt_sha256"], "reference graph")
    check(arm["importer_revision"] == arm["worker_revision"] == OLD_REV, "reference revision")
    result = dict(protocol=base["protocol"], revision=OLD_REV, receipt_sha256=STOCK,
                  **select(arm, "store verified_bytes manifest_hex"))
    for phase in BINARIES:
        p = arm[phase]
        check(p["status"] == 0 and p["unlinked"] is None and p["interval_ns"] == 250_000_000,
              "reference stage")
        result[phase] = dict(status=p["status"], wall_ns=p["wall_ns"], samples=len(p["samples"]),
                             interval_ns=p["interval_ns"], unlinked=p["unlinked"],
                             peaks={k: max(s[k] for _, s in p["samples"])
                                    for k in ("logical", "allocated", "temp", "temp_allocated")},
                             **select(p["usage"], "user_s system_s maxrss_bytes oublock inblock"))
    return result


def source(root):
    lock = parse(checked(root / "sources.json", SOURCE))
    rev = lock["revisions"]["revision5"]
    patch = gzip.decompress((root / "revision5.patch.gz").read_bytes())
    check(sha(patch) == rev["sha256"] and len(patch) == rev["bytes"], "source patch")
    check(lock["releases"]["revision5"]["binaries"]["patched_http"] == BINARIES["verify"],
          "CLI identity")
    return dict(profile="revision5", source_lock_sha256=SOURCE, revision=rev,
                inventory=lock["sources"]["revision5"], release_sha256=lock["chains"]["revision5_release"])


def check_installed(artifacts, stock, release):
    check(reference(artifacts / "wd-linux-import-01" / "baseline.json.gz") == stock, "historical source")
    check(source(artifacts / "slim-directories-01" / "source") == release, "source lock")
    ledger = parse(checked(artifacts.parent / "vldb" / "wdbench" / "variant.json", PROFILE["mapping_sha256"]))
    check(ledger["variant"] == PROFILE["variant"] and ledger["expected_triples"] == N
          and ledger["hdt_sha256"] == PROFILE["hdt_sha256"] and len(ledger["iri"]["object_ids"]) == 54,
          "mapping ledger")


def layout(stock, inverse):
    # The streaming decoder is needed for a native rerun. Here its two frozen pin sets bind the receipt.
    reader = runpy.run_path(str(KIT / "recover.py"))
    check(stock["protocol"] == PROFILE and stock["receipt_sha256"] == STOCK and
          stock["revision"] == OLD_REV, "wrong historical graph")
    check(stock["verified_bytes"] == reader["SIZES"] and stock["store"] == reader["PINS"],
          "stock sizes or digests")
    check(inverse["mode"] == "offsets" and inverse["ok"] is True and inverse["mismatches"] == [],
          "reconstruction failed")
    snap, actual = inverse["snapshot"], inverse["files"]
    files = snap["files"]
    check(snap["triples"] == N and set(actual) == set(files) == set(MEMBERS), "snapshot coverage")
    check({k: v["recovered_sha256"] for k, v in actual.items()} == stock["store"], "V5 digest mismatch")
    candidate_hashes = {k: v["sha256"] for k, v in actual.items()}
    check(sha(encode(candidate_hashes)) == "97a23491e5377a04255083952090809b989f9da7998c3223bbdffcfa94830c34",
          "candidate digests")
    check(actual["dictionary.unified"]["sha256"] == stock["store"]["dictionary.unified"]
          and files["dictionary.unified"]["magic"] == "RDFDID04", "changed dictionary")
    prefix = b"RDFSNAP6\x1d\x00" + bytes.fromhex(files["dictionary.unified"]["identity"])
    native = prefix + b"".join(bytes.fromhex(files[k]["identity"]) for k in ORDERS)
    old = prefix + b"".join(bytes.fromhex(actual[k]["recovered_identity"]) for k in ORDERS)
    check(len(native) == len(old) == 170 and old.hex() == stock["manifest_hex"]
          and sha(old) == stock["store"]["MANIFEST"], "old manifest")
    check(sha(native) == snap["manifest_sha256"] == actual["MANIFEST"]["sha256"], "native manifest")
    frames = math.ceil(N / 256)
    legacy, literal = 36 * frames, 17 * frames + 2 * bool(N % 256)
    pos = actual["pos"]
    eq, runs = pos["repeats"], pos["runs"]
    check((frames, eq, runs) == (4_896_750, 1_673_330, 141_365), "registered geometry")
    check(pos["endpoint_checks"] == 2 * runs and
          (pos["witnessed_rows"], pos["min_witnessed_posting"], pos["max_witnessed_posting"])
          == (459_855_942, 257, 37_280_216), "endpoint receipt")
    for name in MEMBERS:
        f, info = files[name], actual[name]
        check(f["allocated_B"] % 512 == 0 and f["allocated_B"] >= f["logical_B"] > 0, "allocation")
        if name not in ORDERS:
            check(f["logical_B"] == stock["verified_bytes"][name], "changed fixed size")
            continue
        if name != "pos":
            check(info["runs"] == info["repeats"] == info["endpoint_checks"] == 0
                  and info["witnessed_rows"] is None, "unexpected witnesses")
        directory = literal - 8 * info["repeats"] + 2 * info["runs"]
        check(f["magic"] == ("TLSDIR03" if name == "pos" else "TLSDIR01"), "format")
        check(f["directory_B"] == directory and f["frames"] == frames, "directory accounting")
        check(stock["verified_bytes"][name] - legacy == f["logical_B"] - directory
              == 24 + f["payload_B"] + 32, "payload accounting")
    saved = 4 * (legacy - literal) + 8 * eq - 2 * runs
    check(inverse["directory"] == dict(literal_saved_B=4 * (legacy - literal), repeat_saved_B=8 * eq,
                                        offset_cost_B=2 * runs, net_saved_B=saved), "ablation")
    total = sum(stock["verified_bytes"].values())
    logical = sum(x["logical_B"] for x in files.values())
    allocated = sum(x["allocated_B"] for x in files.values())
    check(saved == snap["logical_saved_B"] == total - logical and logical == snap["logical_B"]
          and allocated == snap["allocated_B"] and snap["bytes_per_triple"] == logical / N
          and snap["allocated_bytes_per_triple"] == allocated / N, "six-file totals")
    return dict(triples=N, frames_per_order=frames, partial_rows=N % 256, legacy_directory_B=legacy,
                literal_directory_B=literal, pos_directory_B=files["pos"]["directory_B"],
                stock_B=total, compact_B=logical, compact_allocated_B=allocated, net_saved_B=saved,
                directory_stock_B=4 * legacy, directory_compact_B=4 * legacy - saved,
                directory_savings_percent=100 * saved / (4 * legacy), candidate=candidate_hashes,
                stock_B_per_triple=total / N, compact_B_per_triple=logical / N,
                logical_savings_percent=100 * saved / total, witnessed_row_share=pos["witnessed_rows"] / N,
                reconstructed={k: actual[k]["recovered_sha256"] for k in MEMBERS})


def inventory(stock, inverse):
    lines = ["file\tstock_B\tcompact_B\tallocated_B\tsaved_B\tcompact_sha256\trecovered_sha256\tstock_sha256"]
    for name in MEMBERS:
        sizes = inverse["snapshot"]["files"][name]
        digest = inverse["files"][name]
        old = stock["verified_bytes"][name]
        new = sizes["logical_B"]
        row = (name, old, new, sizes["allocated_B"], old - new, digest["sha256"],
               digest["recovered_sha256"], stock["store"][name])
        lines.append("\t".join(map(str, row)))
    return ("\n".join(lines) + "\n").encode("ascii")


def validate_sample(row):
    check(set(row) == {*DISK, *METRICS, "fd_scan", "useful_logical_B"} and row["fd_scan"] is True,
          "sample coverage")
    names = row["useful_logical_B"]
    check(names.keys() <= {*MEMBERS, ".triples.raw", "dictionary"}, "unknown sampled name")
    for n in (*[row[k] for k in (*DISK, *METRICS)], *names.values()):
        check(type(n) is int and n >= 0, "invalid sample quantity")
    check(sum(names.get(k, 0) for k in MEMBERS) == row["output_logical_B"], "output attribution")
    for unit in ("logical_B", "allocated_B"):
        out, named, removed, scratch, total = [row[f"{p}_{unit}"] for p in PARTS]
        check(scratch == named + removed and total == out + scratch, "sample accounting")
    check(all(row[k] % 512 == 0 for k in DISK if "allocated" in k), "allocated units")


def timeline(kind, measurement):
    count = gap = last = vanished = unlinked = 0
    available = None
    peaks = {}
    examples = {}
    observations = {}
    digest = sha256()
    with lzma.open(REC / f"{kind}.samples.jsonl.xz", "rb") as stream:
        for count, line in enumerate(stream, 1):
            digest.update(line)
            shot = parse(line)
            validate_sample(shot)
            at = shot["at_ns"]
            check(last < at <= measurement["wall_ns"], "clock ordering")
            gap = max(gap, at - last)
            last = at
            vanished += shot["vanished"]
            unlinked += shot["unlinked_logical_B"] > 0
            available = shot["free_B"] if available is None else min(available, shot["free_B"])
            # Independent maxima are never added. Keep the first simultaneous observations.
            for key in (*DISK, "rss_B"):
                if shot[key] > peaks.get(key, -1):
                    peaks[key] = shot[key]
                    if key in ("total_allocated_B", "scratch_allocated_B", "rss_B"):
                        examples[key] = dict(sample=count, at_ns=at, **select(shot,
                            "rss_B output_allocated_B scratch_allocated_B total_allocated_B"))
            names = shot["useful_logical_B"]
            if not shot["vanished"] and names.keys() == {"dictionary"} and not shot["output_logical_B"]:
                runs = shot["named_logical_B"] - names["dictionary"]
                observations.setdefault(runs, set()).add(names["dictionary"])
    gap = max(gap, measurement["wall_ns"] - last)
    check(digest.hexdigest() == STREAMS[kind], "sample digest")
    check(count == measurement["samples"] > 0 and gap == measurement["max_gap_ns"] and
          vanished == measurement["vanished"] and measurement["fd_unavailable"] == 0, "sample ledger")
    check({k: peaks[k] for k in DISK} == measurement["peaks"], "sampled peaks")
    check(available >= measurement["min_free_B"] >= 8 * GIB, "reserve")
    terms = 364_803_889
    inferred = [(k, len(v)) for k, v in observations.items() if k >= 14 * terms and len(v) >= 3]
    if kind == "build":
        check(inferred == [(18_854_808_965, 824)], "term-stage inference")
    return dict(samples=count, min_sampled_free_B=available, max_sample_gap_ns=gap,
                vanished=vanished, unlinked_samples=unlinked, peaks=peaks, peak_examples=examples,
                inferred_canonical_B=inferred[0][0] - 14 * terms if inferred else None)


def stage(kind, s, snap):
    build = kind == "build"
    check(s["ok"] is True and s["signals"] == [] and s["reason"] ==
          ("built_pending_verification" if build else "native_verified"), "stage failure")
    check(s["binary_sha256"] == BINARIES[kind] and s["rayon_threads"] == 4 and
          s["writer_switch"] == ("offsets" if build else None), "treatment")
    check((s["timeout_s"], s["sample_ms"], s["guard_ms"]) == ((10_800 if build else 7200), 100, 50),
          "limits")
    m = s["process"]
    check(m["started"] is True and m["rc"] == m["wait_status"] == 0 and
          m["reason"] == "ok" and m["wait_method"] == "pidfd", "process exit")
    check(0 < m["wall_ns"] == m["end_ns"] - m["start_ns"] < s["timeout_s"] * 10**9, "wall time")
    check(m["cpu_s"] == m["user_s"] + m["system_s"] and m["peak_rss_B"] > 0
          and m["in_block_B"] == m["in_blocks"] * 512 and m["out_block_B"] == m["out_blocks"] * 512,
          "resource usage")
    guard = m["guard"]
    check(guard["reason"] is None and guard["polls"] > 0 and 0 < guard["max_gap_ns"] < m["wall_ns"]
          and guard["min_free_B"] >= m["min_free_B"] >= 8 * GIB, "free-space watchdog")
    need = 8 * GIB + 12 * N + (26_451_598_094 + 12 * N if build else 0)
    check(s["free_at_start_B"] >= m["required_B"] == need, "preflight")
    check(s["output_at_exit_B"] == (snap["logical_B"] if build else 0)
          and s["scratch_at_exit_B"] == 0, "stage exit inventory")
    before, after = s["before"], s["after"]
    for cg in (before, after):
        check(cg["memory.max"] == 12 * GIB and cg["memory.swap.max"] == 0 and
              cg["memory.current"] <= cg["memory.peak"] <= cg["memory.max"]
              and cg["io.stat"] is None, "cgroup bounds")
    check(before["memory.events"] == ZERO_EVENTS and after["memory.peak"] == 12 * GIB and
          after["memory.events"] == dict(ZERO_EVENTS, max=113359 if build else 4950), "pressure events")
    check(after["cpu.stat"]["nr_throttled"] == before["cpu.stat"]["nr_throttled"] == 0, "CPU throttling")
    return dict(wall_s=m["wall_ns"] / 1e9, child_cpu_s=m["cpu_s"], wait4_peak_rss_B=m["peak_rss_B"],
                cgroup_cpu_s=(after["cpu.stat"]["usage_usec"] - before["cpu.stat"]["usage_usec"]) / 1e6,
                cgroup_peak_B=after["memory.peak"], output_block_B=m["out_block_B"])


def check_run(run, snapshot):
    check(run["graph"] == PROFILE and run["mode"] == "offsets" and run["same_boot"] is True
          and run["source_policy"] == "no_driver_prehash" and run["hdt_B"] == 13_455_782_866, "protocol")
    check(run["source"]["profile"] == "revision5" and run["source"]["source_lock_sha256"] == SOURCE
          and run["source"]["revision"]["tree"] == "d74c78d516f90e11102ec51a62f9bb2f9a1221f3",
          "candidate source")
    check(run["exits"] == {k: [0, 0] for k in ("build", "verify", "recover")}, "wrapper failure")
    check(run["platform"]["cpus"] == 8 and run["platform"]["cpu_max"] == "max 100000", "CPU controls")
    for name, count in (("build", 21), ("verify", 20), ("recover", 14)):
        wrapper = run["wrappers"][name]
        check(wrapper["raw_files"] == count and wrapper["before"]["events"] == ZERO_EVENTS, "source coverage")
        if name in BINARIES:
            check(wrapper["after"]["events"] == run[name]["after"]["memory.events"] and
                  wrapper["after"]["peak_B"] == run[name]["after"]["memory.peak"], "cgroup link")
        else:
            check(wrapper["after"]["events"] == ZERO_EVENTS, "recovery events")
    check(run["build"]["process"]["start_ns"] == 0 and run["build"]["process"]["wall_ns"] > 0 and
          run["build"]["process"]["end_ns"] <= run["verify"]["process"]["start_ns"], "overlap")
    check(run["build"]["result_sha256"] == run["verify"]["trial_sha256"], "build link")
    check(run["build"]["snapshot_sha256"] == run["verify"]["snapshot_sha256"] ==
          run["recovery_snapshot_sha256"] == sha(encode(snapshot)), "image link")
    speed = N * 1e9 / run["build"]["process"]["wall_ns"]
    check(run["triples_per_s"] == speed, "throughput denominator")
    check(run["driver_sha256"] == sha((KIT / "slimhdt.py").read_bytes()) and
          run["reader_sha256"] == sha((KIT / "recover.py").read_bytes()), "acquisition scripts")
    check(sha((REC / "protocol.md").read_bytes()) ==
          "de3072a900a85f15accbb35cb7508a87926007359f9233ef4a4df8a140d25a1d", "protocol")
    check(sha((REC / "import.txt").read_bytes()) ==
          "12e4b8907c51dcd5644e4c55e45f3cc633a5ee9fe2807de2dede2137c5e37eed", "import notices")
    expected = "snapshot verified\n" + "".join(
        f"{k} {f['logical_B']} bytes\n" for k, f in sorted(snapshot["files"].items()))
    check(expected.encode() == (REC / "verify.txt").read_bytes(), "verification transcript")
    prior = load(KIT / "archive.json")
    check(prior["prior_import_rc"] == 0 and prior["prior_receipt_complete"] is False and
          prior["prior_failure"] == "ValueError: missing build process IO", "prior failure")
    return speed


def analyze(installed=None):
    run = load(REC / "run.json")
    stock = load(REC / "reference.json")
    inverse = load(REC / "reconstruction.json")
    if installed:
        check_installed(installed, stock, run["source"])
    result = dict(layout=layout(stock, inverse), triples_per_s=check_run(run, inverse["snapshot"]))
    check(inventory(stock, inverse) == (HERE / "files.tsv").read_bytes(), "six-file inventory")
    for phase in BINARIES:
        result[phase] = stage(phase, run[phase], inverse["snapshot"])
        result[phase].update(timeline(phase, run[phase]["process"]))
    # These are counts inferred from a stable sort-run total during staging, never a disk bound.
    lexical = result["build"]["inferred_canonical_B"]
    terms = 364_803_889
    runs = lexical + 14 * terms
    staging = lexical + 16 * terms + 16
    model = max(runs + staging, staging + 12 * N + stock["verified_bytes"]["dictionary.unified"],
                result["layout"]["stock_B"] + 24 * N)
    check(run["term_model"] == dict(conditional_max_logical_B=model, distinct_staging_sizes=824,
                                   inferred_canonical_B=lexical, inferred_mean_B=lexical / terms,
                                   stable_runs_B=runs), "conditional model")
    check(stock["build"]["status"] == stock["verify"]["status"] == 0 and
          stock["verify"]["unlinked"] is None, "historical status")
    result["historical_build"] = dict(wall_s=stock["build"]["wall_ns"] / 1e9,
                                      triples_per_s=N * 1e9 / stock["build"]["wall_ns"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", action="store_true", help="also check sibling source and reference files")
    parser.add_argument("--results", type=Path, help="explicit path to bench/results for sibling checks")
    parser.add_argument("--json", action="store_true", help="print the complete recomputed summary")
    args = parser.parse_args()
    verify_seal()
    report = analyze(args.results or (HERE.parent.parent if args.installed else None))
    check(report == load(HERE / "summary.json"), "summary drift")
    if args.json:
        print(encode(report).decode(), end="")
        return
    info = report["layout"]
    print(f'{N:,} derived-55-v1 triples, {info["compact_B"]:,} B, {info["compact_B_per_triple"]:.6f} B/triple')
    print(f'{info["net_saved_B"]:,} B saved, six reconstructed V5 digests match the historical inventory')
    for kind in BINARIES:
        x = report[kind]
        print(f'{kind} {x["wall_s"]:.6f} s, {x["child_cpu_s"]:.6f} CPU s, {x["samples"]:,} samples')
    print(f'{report["triples_per_s"]:,.2f} triples/s in one unpaired import')


if __name__ == "__main__":
    main()
