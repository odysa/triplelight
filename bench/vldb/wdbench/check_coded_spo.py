"""Check offline WDBench HDT construction evidence, without opening the HDT or stores.

Pass --candidate BUILD.json BUILD.log STORE.sha256, optionally repeating that
triple with --control for the same traced binary without TL_CODED_SPO, and
--baseline for an older untraced build. Logs must include importer stderr.
STORE.sha256 is sha256sum output for every published file. Optional paired
--verify-ROLE VERIFY.json VERIFY.log checks a separate linux_stage.py verify.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re

from linux_stage import PUBLISHED, ROWS, unlinked_summary


IMPORT = (
    "derived WDBench 13741626: 1 language tag and 54 IRI substitutions",
    "Domains { shared: 33580954, subjects: 92498623, predicates: 8604, objects: 305877616 }",
)
TRACE = "[ingest] "
BUDGET = 128 << 20
PHASES = {"parse", "assign", "remap", "dictionary", "indexes", "values", "finalize"}
DISK = {"files", "logical", "allocated", "temp", "temp_allocated"}
COUNTERS = {"runs", "merges", "read_bytes", "write_bytes", "peak_runs", "peak_bytes", "live_bytes", "active_runs"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def decode(data):
    def obj(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result

    def number(text):
        value = float(text)
        require(math.isfinite(value), "non-finite JSON number")
        return value

    return json.loads(data, object_pairs_hook=obj, parse_constant=number, parse_float=number)


def counts(data, name):
    require(isinstance(data, dict) and all(type(x) is int and x >= 0 for x in data.values()), name)
    return data


def stage(path, log, kind):
    raw, text = path.read_bytes(), log.read_bytes()
    rec, lines = decode(raw), text.decode().splitlines()
    require(rec["stage"] == kind and type(rec["schema"]) is int and rec["schema"] == 1, "stage schema")
    require(type(rec["status"]) is int and rec["status"] == 0, f"failed {kind} stage")
    require(not any(s.startswith(("Error:", "verification failed:")) for s in lines), "error in stage log")
    require(re.fullmatch("[a-f0-9]{40}", rec["revision"]) and re.fullmatch("[a-f0-9]{64}", rec["sha256"]),
            "bad revision or binary SHA-256")
    wall = rec["wall_ns"]
    require(type(wall) is int and wall > 0 and len(rec["samples"]) >= 2, "missing stage observations")
    peak = dict.fromkeys(DISK, 0)
    last = -1
    for at, sample in rec["samples"]:
        require(type(at) is int and last <= at <= wall, "sample timestamps")
        last = at
        require(counts(sample, "disk sample").keys() == DISK, "disk fields")
        require(sample["temp"] <= sample["logical"] and sample["temp_allocated"] <= sample["allocated"],
                "impossible temporary size")
        for key in DISK:
            peak[key] = max(peak[key], sample[key])
    require(last == wall and counts(rec["peak"], "disk peaks") == peak, "inconsistent sampled peaks")
    rec["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
    rec["log_sha256"] = hashlib.sha256(text).hexdigest()
    return rec, lines


def disk_summary(receipt):
    """Keep directory peaks, optional fd samples and cumulative I/O distinct."""
    result = dict(named_peak=receipt["peak"], unlinked=None)
    if "inblock" in receipt and "oublock" in receipt:
        result["rusage_blocks"] = counts({k: receipt[k] for k in ("inblock", "oublock")}, "rusage blocks")
    if "unlinked" in receipt:
        extra = receipt["unlinked"]
        rows = extra["samples"]
        zero = dict(files=0, logical=0, allocated=0)
        require(len(rows) == len(receipt["samples"]) and rows[-1] == zero, "unlinked sample alignment")
        for row in rows:
            if row is not None:
                require(counts(row, "unlinked sizes").keys() == zero.keys() and (row["files"] or row == zero),
                        "unlinked sample fields")
        for field in ("peak", "peak_with_named"):
            if extra[field] is not None:
                counts(extra[field], "unlinked peaks")
        require(type(extra["missed"]) is int and extra == unlinked_summary(receipt["samples"], rows),
                "inconsistent unlinked scratch measurements")
        result["unlinked"] = {k: v for k, v in extra.items() if k != "samples"}
    return result


def store_hashes(path):
    files = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        require(match, "invalid sha256sum line")
        name = Path(match[2]).name
        require(name not in files, "duplicate store filename")
        files[name] = match[1]
    require(files.keys() in (PUBLISHED, PUBLISHED - {"values"}), "incomplete or extra store hashes")
    return files


def ordinary(width):
    """Replay balanced initial runs and 32-way merges, including singleton renames."""
    # This HDT's mandatory translation already needs >2 GiB. With one index
    # worker every successful import therefore reaches the 128 MiB run cap.
    n = math.ceil(ROWS / (BUDGET // width))
    capacity = max(math.ceil(ROWS / n), (8 << 20) // width)
    runs = [min(capacity, ROWS - i) * width for i in range(0, ROWS, capacity)]
    written = peak = sum(runs)
    active = created = peak_runs = len(runs)
    merges = 0
    while len(runs) > 32:
        next_runs = []
        for i in range(0, len(runs), 32):
            group = runs[i:i + 32]
            size = sum(group)
            next_runs.append(size)
            if len(group) > 1:
                written += size
                peak = max(peak, ROWS * width + size)
                peak_runs = max(peak_runs, active + 1)
                active += 1 - len(group)
                created += 1
                merges += 1
        runs = next_runs
    return dict(read_bytes=written, write_bytes=written, runs=created, merges=merges,
                peak_bytes=peak, peak_runs=peak_runs, live_bytes=0, active_runs=0)


def route(trace, role, width, expected):
    plan = counts(trace["coded_spo"], "coded_spo counters")
    if role == "control":
        require(not plan, "control unexpectedly opted into segments")
        return "control"
    require(plan, "missing segment decision, check TL_CODED_SPO=segments")
    if "used" not in plan:
        # Only these declines are possible for 1.25B rows under the fixed run cap.
        early = {"metadata_budget", "span_limit", "ordered"}
        reasons = plan.keys() & (early | {"large_bucket", "allocation"})
        require(len(reasons) == 1, "unexpected fallback reason")
        reason = reasons.pop()
        require(plan[reason] == 1 and plan.keys() == ({reason} if reason in early else {reason, "plan_ns"}),
                "conflicting fallback evidence")
        return reason
    require(plan["used"] == 1 and set(plan) == {
        "used", "spans", "buckets", "metadata_bytes", "buffer_bytes", "charged_bytes", "budget_bytes",
        "avoided_read_bytes", "avoided_write_bytes", "plan_ns", "gather_ns",
    }, "ambiguous segment decision")
    meta = plan["metadata_bytes"]
    buffer = plan["buffer_bytes"]
    require(8192 + 16 * plan["spans"] <= meta <= 8192 + (4 << 20) and (meta - 8192) % 16 == 0,
            "span table capacity")
    require(0 < plan["buckets"] <= plan["spans"] <= ROWS // 64 and
            buffer % width == 0 and buffer * plan["buckets"] >= width * ROWS, "bucket capacity")
    require(meta + 4096 * width + buffer == plan["charged_bytes"] <= plan["budget_bytes"] == BUDGET,
            "segment memory charge")
    for key in ("read_bytes", "write_bytes"):
        require(plan["avoided_" + key] == expected[key], f"wrong projected {key}")
    require(plan["gather_ns"] + trace["sort_ns"]["spo"] <= trace["order_ns"]["spo"],
            "gather and sort exceed SPO time")
    return "used"


def ingest(data, role, wall):
    counts({k: data[k] for k in ("version", "triples", "quads", "dictionary_terms")}, "trace header")
    require(data["version"] == 1 and data["complete"] is True and data["direct_map"] is True,
            "incomplete ingestion trace")
    require(data["triples"] == ROWS and data["quads"] == 0 and 0 < data["dictionary_terms"] <= 364_803_889,
            "wrong HDT counts")
    for key in ("phase_ns", "order_ns", "sort_ns", "merge_write_ns", "staged_bytes"):
        counts(data[key], key)
    phases = data["phase_ns"]
    require(phases.keys() == PHASES and sum(phases.values()) <= wall and
            sum(data["order_ns"].values()) <= phases["indexes"], "stage timing mismatch")
    width, remainder = divmod(data["staged_bytes"]["triples"], ROWS)
    require(not remainder and width in (12, 24), "invalid raw triple width")
    expected = ordinary(width)
    decision = route(data, role, width, expected)
    by_sort = data["by_sort"]
    orders = {"spo", "pso", "osp"}
    if "pos" in data["order_ns"]:
        orders.add("pos")
    else:
        require("pos_projection" in data["order_ns"], "missing POS work")
    require(orders <= data["order_ns"].keys(), "missing order timings")
    if role == "control" and "spo" not in by_sort and "spo" not in data["sort_ns"]:
        decision = "ordered"
    require(("spo" in data["merge_write_ns"]) == (decision != "used"), "SPO completion path")
    if decision in ("used", "ordered"):
        orders.remove("spo")
    require(by_sort.keys() == orders | {"terms"}, "unexpected or missing spill stage")
    for name, row in by_sort.items():
        require(counts(row, name).keys() == COUNTERS and row["read_bytes"] == row["write_bytes"] and
                row["active_runs"] == row["live_bytes"] == 0 and 0 < row["peak_runs"] <= row["runs"] and
                0 < row["peak_bytes"] <= row["write_bytes"] and row["merges"] < row["runs"],
                f"invalid {name} run accounting")
        if name != "terms":
            require(row == expected, f"{name} differs from independently replayed sort")
    # This collector uses one worker. Term runs retire before permutation
    # jobs, whose global peak is the maximum of their individual peaks.
    total = {k: (max if k.startswith("peak_") else sum)(r[k] for r in by_sort.values()) for k in COUNTERS}
    require(counts(data["spill"], "total counters") == total, "aggregate spill mismatch")
    return decision, width


def verify(paths, build, files):
    receipt, lines = stage(*paths, "verify")
    cmd = receipt["command"]
    require(len(cmd) == 5 and Path(cmd[0]).name == "triplelight" and cmd[1:3] == ["verify", build["command"][2]]
            and cmd[3].startswith("--scratch=") and cmd[4] == "--cache-mb=128", "different verification target")
    require(receipt["revision"] == build["revision"] and lines.count("snapshot verified") == 1,
            "missing matching verification")
    result = {k: receipt[k] for k in ("wall_ns", "sha256", "receipt_sha256", "log_sha256")}
    result["disk"] = disk_summary(receipt)
    # Some campaigns appended a store inventory to the verify transcript
    # before published_bytes was available in the build receipt.
    sizes = {}
    for line in lines:
        match = re.fullmatch(r"(\S+) (\d+) bytes", line)
        if match and match[1] in PUBLISHED:
            require(match[1] not in sizes, "duplicate verified file size")
            sizes[match[1]] = int(match[2])
    if sizes:
        require(sizes.keys() == files.keys() and min(sizes.values()) > 0
                and sum(sizes.values()) == build["samples"][-1][1]["logical"]
                and sizes == build.get("published_bytes", sizes), "verified store sizes differ")
        result["store_sizes"] = sizes
    return result


def build(paths, role, verification):
    receipt, log, checksums = paths
    rec, lines = stage(receipt, log, "build")
    cmd = rec["command"]
    require(len(cmd) == 6 and Path(cmd[0]).name == "triplelight-import-hdt"
            and cmd[3:] == ["1", str(ROWS), "--wdbench-13741626"], "unexpected HDT import command")
    require(all(lines.count(s) == 1 for s in IMPORT) and lines.index(IMPORT[0]) < lines.index(IMPORT[1]),
            "wrong WDBench import markers")
    require(math.isclose(rec["triples_s"], ROWS * 1e9 / rec["wall_ns"]), "wrong throughput")
    files = store_hashes(checksums)
    final = rec["samples"][-1][1]
    require(final["files"] == len(files) and final["logical"] > 0, "store and checksum file counts differ")
    if "published_bytes" in rec:
        sizes = counts(rec["published_bytes"], "published sizes")
        require(sizes.keys() == files.keys() and min(sizes.values()) > 0 and sum(sizes.values()) == final["logical"]
                and not final["temp"] and not final["temp_allocated"], "unaccounted final store bytes")
    elif "values" not in files:
        require(not final["temp"] and not final["temp_allocated"], "unaccounted temporary files")
    out = {k: rec[k] for k in ("revision", "sha256", "wall_ns", "triples_s", "receipt_sha256", "log_sha256")}
    out.update(store_bytes=final["logical"], store_allocated=final["allocated"], store_hashes=files,
               sampled_peak_bytes=rec["peak"]["logical"], disk=disk_summary(rec),
               verified=verify(verification, rec, files) if verification else None)
    if "published_bytes" in rec:
        out["published_bytes"] = rec["published_bytes"]
    if "build_env" in rec and role != "baseline":
        env = rec["build_env"]
        require(("values" in files) == (env.get("TL_VALUE_IDS") in ("1", "source")), "values flag mismatch")
        require((role == "candidate") == (env.get("TL_CODED_SPO") == "segments"), "segment flag mismatch")
        require(env.get("TL_BUILD_TRACE") == "stages", "missing trace switch")
        out["build_env"] = env
    traces = [i for i, s in enumerate(lines) if s.startswith(TRACE)]
    if role == "baseline":
        require(not traces and "values" not in files, "expected untraced six-file baseline")
        return out, None
    require(len(traces) == 1 and traces[0] > lines.index(IMPORT[1]), "expected exactly one importer trace")
    data = decode(lines[traces[0]][len(TRACE):])
    decision, width = ingest(data, role, rec["wall_ns"])
    out.update(decision=decision, row_bytes=width, spill=data["spill"], by_sort=data["by_sort"], coded_spo=data["coded_spo"],
               spo_ns=data["order_ns"]["spo"], phase_ns=data["phase_ns"])
    return out, data


def compare(candidate, *, control=None, baseline=None, verification=None):
    result, traces = {}, {}
    for role, paths in (("candidate", candidate), ("control", control), ("baseline", baseline)):
        check = (verification or {}).get(role)
        require(paths or not check, f"missing {role} build for verification")
        if paths:
            result[role], traces[role] = build(paths, role, check)
    current = result["candidate"]
    if control:
        prior = result["control"]
        for key in ("revision", "sha256", "store_hashes", "store_bytes", "row_bytes"):
            require(prior[key] == current[key], f"control differs in {key}")
        if "published_bytes" in prior and "published_bytes" in current:
            require(prior["published_bytes"] == current["published_bytes"], "per-file sizes changed")

        def settings(record):
            return {k: v for k, v in record.get("build_env", {}).items() if k != "TL_CODED_SPO"}

        if "build_env" in prior and "build_env" in current:
            require(settings(prior) == settings(current), "other writer switches changed")
        a, b = traces["control"], traces["candidate"]
        for key in ("dictionary_terms", "staged_bytes"):
            require(a[key] == b[key], f"unexpected change in {key}")
        require({k: v for k, v in a["by_sort"].items() if k != "spo"} ==
                {k: v for k, v in b["by_sort"].items() if k != "spo"}, "other spills changed")
        delta = {k: a["spill"][k] - b["spill"][k] for k in ("read_bytes", "write_bytes", "runs", "merges")}
        for key in ("read_bytes", "write_bytes"):
            require(delta[key] == b["coded_spo"].get("avoided_" + key, 0), f"unexplained spill delta {key}")
        result["vs_control"] = dict(identical_files=True, avoided_spill=delta,
                                    saved_wall_ns=prior["wall_ns"] - current["wall_ns"])
    if baseline:
        saved = result["baseline"]["store_bytes"] - current["store_bytes"]
        require(saved >= 0, f"store increased by {-saved} logical bytes")
        result["vs_baseline"] = dict(saved_store_bytes=saved,
                                     saved_wall_ns=result["baseline"]["wall_ns"] - current["wall_ns"])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    roles = ("candidate", "control", "baseline")
    for role in roles:
        parser.add_argument("--" + role, type=Path, nargs=3, required=role == "candidate",
                            metavar=("BUILD", "LOG", "HASHES"))
        parser.add_argument("--verify-" + role, type=Path, nargs=2, metavar=("VERIFY", "LOG"))
    parser.add_argument("--allow-fallback", action="store_true",
                        help="accept a documented fallback while reporting its reason")
    args = parser.parse_args(argv)
    try:
        report = compare(args.candidate, control=args.control, baseline=args.baseline,
                         verification={r: getattr(args, "verify_" + r) for r in roles})
    except (ValueError, KeyError, TypeError, IndexError, OSError, AttributeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return int(not args.allow_fallback and report["candidate"]["decision"] != "used")


if __name__ == "__main__":
    raise SystemExit(main())
