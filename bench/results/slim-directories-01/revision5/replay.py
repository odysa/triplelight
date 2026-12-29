#!/usr/bin/env python3
"""Offline verification and paired analysis of one Linux pilot."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import runpy
import statistics as stats
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE / "receipts"
JENA = HERE / "jena"
JENA_SEAL = "288ff9a32c64af99f3542d8dd78efbfee30702553a8e584a481ca61ab795d6a1"
PROFILE = "revision5"
BINARIES = {
    "clean_embedded": "54ef0e31c96643683994c9e0e0b1f747d7e1cfb1b03379225d179530752b2d9f",
    "clean_http": "39776d32bc6be5d8a35fba13b70a107adfc6ab4663d788e657b190a53188fc2c",
    "patched_embedded": "debed1e71f88892744c82226b3f44d2def23c4c3c32135114312d5a3ab02218b",
    "patched_http": "fe1cc62b43784645ef7f109da2bb20535f5efe42b4c33c1804e8eb3f8529b1b5",
}
N = 1_000_717
BUILDS = "stock unset literal repeat offsets".split()
ARMS = "stock patch literal repeat offsets reuse".split()
LOAD_PAIRS = [("stock", "unset"), ("literal", "unset"), ("repeat", "literal"),
              ("offsets", "repeat"), ("offsets", "unset"), ("offsets", "stock")]
PAIRS = [("reuse", "offsets"), ("reuse", "stock"), ("offsets", "stock"), *zip(ARMS[1:5], ARMS[:4])]
APIS = ("embedded", "http")
PASSES = ("fresh", "repeat")
ORDERS = ("osp", "pos", "pso", "spo")
FILES = ("MANIFEST", "dictionary.unified", *ORDERS)
DISK = "temporary_logical_B temporary_allocated_B total_logical_B total_allocated_B".split()
SAMPLE = ["at_ns", "observed_files", "vanished", *DISK]
WORK = ("resident_before_bytes peak_rss_bytes ready_after_ns elapsed_ns completed exit "
        "major_faults minor_faults inblock oublock").split()
MEDIA = "application/sparql-results+json"
EVENTS = dict.fromkeys("low high max oom oom_kill oom_group_kill".split(), 0)
CGROUP = {"cpu.max": "max 100000", "memory.max": 12 * 1024**3,
          "memory.swap.max": 0, "memory.events": EVENTS}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def digest(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON key")
        return obj
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def read(p):
    return parse(p.read_bytes())


def lines(p):
    return [parse(x) for x in p.read_bytes().splitlines()]


def fields(obj, keys):
    return {k: obj[k] for k in keys}


def manifest(root, path, expected=None, absent=()):
    blob = path.read_bytes()
    require(expected is None or sha(blob) == expected, "manifest seal")
    found = set()
    for row in blob.decode("ascii").splitlines():
        pin, name = row.split("  ")
        p = root / name
        require(digest(pin) and p.resolve().is_relative_to(root.resolve()) and p not in found,
                "invalid manifest entry")
        if p in absent:
            require(not p.exists(), "unexpected extra file")
        else:
            require(sha(p.read_bytes()) == pin, f"wrong bytes in {p.name}")
        found.add(p)
    require(set(absent) <= found, "unexpected missing files")
    return found


def reference():
    manifest(JENA, JENA / "SHA256SUMS", JENA_SEAL)
    grade = runpy.run_path(str(JENA / "grade.py"))
    r = JENA / "receipts"
    report = grade["replay"](r)
    require(report["ok"] and report["passed"] == 32 and report == read(r / "report.json"),
            "ARQ cross-check failed")
    full = [x for x in lines(r / "observations.jsonl")
            if x["kind"] == "answer" and x["scale"] == "full"]
    require(len(full) == 16 and sum(x["rows"] for x in full) == 31, "full ARQ roster")
    return full, grade


def schedule():
    for shift in range(6):
        row = [ARMS[(i + shift) % 6] for i in (0, 1, 5, 2, 4, 3)]
        for i, first in enumerate(APIS):
            for pos, arm in enumerate(row if i == 0 else row[::-1], 1):
                yield (2 * shift + i + 1, pos, first, arm)


def image(arm):
    return {"patch": "unset", "reuse": "offsets"}.get(arm, arm)


def positive(n):
    return type(n) is int and n > 0


def verify_context(c):
    require(c["study"] == PROFILE and c["binaries"] == BINARIES, "wrong study or binaries")
    require(c["source_coverage"] == dict(build_files=771, query_files=6929, results_files=8,
                                         omitted_query_side_files=288), "source inventory")
    require(c["disk_fields"] == SAMPLE, "disk field labels")
    require(c["fixture"] == read(JENA / "pins.json")["full"] and c["same_boot"] is True,
            "fixture or boot mismatch")
    require(c["cgroups"] == {s: CGROUP for s in ("build_before", "build_after", "query_before", "query_after")},
            "cgroup controls")
    require(c["platform"] == ["Linux", "x86_64", 8] and c["kernel"] == "6.8" and
            c["processor"] == "AMD EPYC-Milan Processor" and c["query_python"] == "3.12.3", "platform mismatch")
    require(c["failures"] == {"build": 0, "query": 0}, "reported failure")
    require(c["flags"] == ["--orders=4", "--build-external", "--parallel-load=4",
                           "--build-memory-mb=2048", "--cache-mb=1024"], "build settings")
    require(c["load"] == dict(source_policy="hash_read", sample_ms=10, timeout_s=240,
                              version="slimload-323-v1", rotate=0), "load controls")
    require(c["query"] == dict(cache_mib=128, threads=1, request_timeout_s=60,
                               ready_timeout_s=320, worker_timeout_s=90, http_limit_mib=64,
                               version="slimquery-323-v1", passes=list(PASSES)), "query controls")


def verify_images(data):
    images = data["images"]
    require(set(images) == set(BUILDS) and images["stock"] == images["unset"], "V5 controls")
    for mode in BUILDS:
        s = images[mode]
        f = s["files"]
        require(s["distinct_triples"] == N and sorted(f) == list(FILES), "snapshot coverage")
        for key in ("logical_B", "allocated_B"):
            require(sum(x[key] for x in f.values()) == s[key], "six-file total")
        require(s["bytes_per_triple"] == s["logical_B"] / N and
                s["allocated_bytes_per_triple"] == s["allocated_B"] / N, "storage rate")
        h = s["sha256"]
        require(sorted(h) == list(FILES) and all(map(digest, h.values())) and
                h["MANIFEST"] == s["manifest_sha256"] and
                h["dictionary.unified"] == images["stock"]["sha256"]["dictionary.unified"],
                "file commitments")
        for name in ORDERS:
            a = f[name]
            require(a["frames"] == math.ceil(N / 256) and
                    a["logical_B"] == a["directory_B"] + a["payload_B"] + 56 and
                    a["payload_B"] == images["stock"]["files"][name]["payload_B"],
                    "frame accounting")
            if mode in ("stock", "unset"):
                require(a["magic"] == "RDFIDX05" and a["directory_B"] == 36 * a["frames"], "V5 directory")
                continue
            chk = data["comparisons"][mode]
            e = chk["orders"][name]
            size = images["stock"]["files"][name]["logical_B"]
            actual = mode if name == "pos" else "literal"
            require(e["mode"] == actual and e["frames"] == a["frames"] and e["rows"] == N
                    and e["bytes"] == a["logical_B"] and e["directory_bytes"] == a["directory_B"]
                    and e["saved_bytes"] == size - a["logical_B"], "order accounting")
            require(a["magic"] == {"literal": "TLSDIR01", "repeat": "TLSDIR02",
                                   "offsets": "TLSDIR03"}[actual], "directory mode")
            repeats, runs = (0, 0) if actual == "literal" else (3001, 248)
            require((e["repeats"], e["runs"]) == (repeats, runs) and
                    e["endpoint_decodes"] == (495 if actual == "offsets" else 0), "directory report")
            # A numerical cross-check on this particular 3,910-frame fixture.
            require(a["directory_B"] == 17 * a["frames"] + 2 - 8 * repeats +
                    (2 * runs if actual == "offsets" else 0), "directory length")
            require(chk["candidate_bytes"] == s["logical_B"] and
                    chk["saved_bytes"] == images["stock"]["logical_B"] - s["logical_B"] and
                    chk["bytes_per_triple"] == s["bytes_per_triple"], "image comparison")
    return images


def verify_load(j, row, snap, c):
    m = j["mode"]
    require(fields(row, j) == j and row["ok"] is True and row["reason"] == "verified"
            and row["exit"] == 0 and j["binary"] == ("clean" if m == "stock" else "patched"),
            "build slot or failure")
    require(row["binary_sha256"] == c["binaries"][j["binary"] + "_http"] and
            row["write_mode"] == (None if m in ("stock", "unset") else m), "build treatment")
    hashes = "".join(f"{h}  {k}\n" for k, h in sorted(snap["sha256"].items()))
    require(row["inventory_sha256"] == sha(hashes.encode()) and
            row["verify_exit_allocated_B"] == snap["allocated_B"], "inventory mismatch")
    b = row["build"]
    v = row["verify"]
    for proc in (b, v):
        require(proc["rc"] == proc["wait_status"] == 0 and proc["reason"] == "ok"
                and proc["wait_method"] == "pidfd" and proc["started"] is True, "process error")
    require(positive(b["wall_ns"]) and positive(b["peak_rss_B"])
            and b["wall_ns"] <= c["load"]["timeout_s"] * 10**9, "invalid build measurement")
    require(math.isclose(b["cpu_s"], b["user_cpu_s"] + b["system_cpu_s"]), "CPU time")
    require(math.isclose(row["distinct_triples_per_s"], N * 1e9 / b["wall_ns"], rel_tol=1e-14)
            and math.isclose(row["source_bytes_per_s"], c["fixture"]["graph_nt_bytes"] * 1e9 /
                             b["wall_ns"], rel_tol=1e-14), "ingest throughput")
    require(b["after_exit"] == dict(observed_files=6, temporary_logical_B=0,
                                     temporary_allocated_B=0, total_logical_B=snap["logical_B"],
                                     total_allocated_B=snap["allocated_B"], vanished=0), "exit disk usage")
    samples = [dict(zip(SAMPLE, s, strict=True)) for s in row["disk"]]
    require(b["samples"] == len(samples) and v["samples"] == len(row["verify_offsets_ns"]),
            "sample count")
    for times in ([x["at_ns"] for x in samples], row["verify_offsets_ns"]):
        require(times and sorted(set(times)) == times and times[0] >= 0, "sample ordering")
    require(samples[-1]["at_ns"] <= b["wall_ns"] and
            b["vanished"] == sum(x["vanished"] for x in samples), "sample status")
    require(all(type(v) is int and v >= 0 for s in samples for v in s.values()), "invalid disk sample")
    require(b["disk_peak"] == {k: max(x[k] for x in samples) for k in DISK}, "sampled disk maximum")
    return b


def load_analysis(c, images, loads):
    plan = read(DATA / "plan.json")
    require(plan["flags"] == c["flags"] and plan["rayon_threads"] == 4, "load plan")
    jobs = plan["jobs"]
    require(len(jobs) == len(loads) == 50, "expected fifty builds")
    rows = {}
    for i, (j, row) in enumerate(zip(jobs, loads), 1):
        require(j["slot"] == i and (j["block"] - 1, j["position"] - 1) == divmod(i - 1, 5),
                "load schedule")
        rows[j["block"], j["mode"]] = verify_load(j, row, images[j["mode"]], c)
    require(len(rows) == 50, "duplicate build")
    summary = [["arm", "logical_B", "allocated_B", "B_per_triple", "allocated_B_per_triple",
                "median_wall_ns", "median_triples_per_s", "max_rss_B", *DISK, "samples", "vanished"]]
    recorded = []
    for m in BUILDS:
        v = [rows[i, m] for i in range(1, 11)]
        s = images[m]
        ns = [x["wall_ns"] for x in v]
        tps = stats.median(N * 1e9 / n for n in ns)
        rss = max(x["peak_rss_B"] for x in v)
        peaks = [max(x["disk_peak"][k] for x in v) for k in DISK]
        summary.append([m, s["logical_B"], s["allocated_B"], s["bytes_per_triple"],
                        s["allocated_bytes_per_triple"], stats.median(ns), tps, rss, *peaks,
                        sum(x["samples"] for x in v), sum(x["vanished"] for x in v)])
        recorded.append([m, s["logical_B"], round(tps), rss, peaks[0], min(x["samples"] for x in v)])
    pairs = [["arm", "base", "block", "arm_ns", "base_ns", "ratio", "slower"]]
    contrasts = [["arm", "base", "ratio", "slower_blocks", "min", "max"]]
    for arm, base in LOAD_PAIRS:
        ratios = []
        for i in range(1, 11):
            a, b = (rows[i, k]["wall_ns"] for k in (arm, base))
            pairs.append([arm, base, i, a, b, a / b, int(a > b)])
            ratios.append(a / b)
        gm = stats.geometric_mean(ratios)
        losses = sum(x > 1 for x in ratios)
        contrasts.append([arm, base, gm, losses, min(ratios), max(ratios)])
        recorded.append([arm, base, round(gm, 5), losses, round(min(ratios), 4), round(max(ratios), 4)])
    require(("".join(" ".join(map(str, row)) + "\n" for row in recorded)).encode() ==
            (DATA / "summary.txt").read_bytes(), "published load counts or estimates")
    return {"build_summary": summary, "build_contrasts": contrasts, "build_blocks": pairs}


def worker(w, api, arm):
    embedded = api == "embedded"
    require(w["api"] == api and w["mode"] == arm and w["ok"] is True and w["stage"] == "finished"
            and w["completed"] == 32 and w["errors"] == [] and w["timed_out_slots"] == []
            and w["timeout"] is False, "worker failure")
    require((w["exit"], w["raw_wait_status"], w["signals"]) ==
            ((0, 0, []) if embedded else (-15, 15, ["SIGTERM"])), "unexpected termination")
    require(w["resident_before_bytes"] == w["launch_resident_B"] == 0 and
            w["ranges"] == ("1" if arm == "reuse" else None), "residency or treatment")
    marker = r"open and statistics in [0-9.]+ms" if embedded else r"statistics ready after [0-9.]+s"
    require(re.fullmatch(marker, w["ready_marker"]) and 0 < w["ready_after_ns"] <= w["elapsed_ns"]
            <= 90 * 10**9 and w["peak_rss_bytes"] == 1024 * w["peak_rss_kib"] > 0, "worker metrics")


def response(row, case, key, bodies, grade):
    arm, api, phase, i = key
    require((row["mode"], row["api"], row["pass"], row["ordinal"], row["status"]) ==
            (*key, "ok") and row["body"] == f"{api}/{phase}/{i:06d}.json", "response coverage")
    require((row["id"], row["query_sha256"]) == (case["id"], case["query_sha256"]),
            "query identity")
    require(positive(row["elapsed_ns"]) and row["elapsed_ns"] <= 60 * 10**9, "invalid timing")
    body = bodies[row["sha256"]]
    require(sha(body) == row["sha256"] and len(body) == row["bytes"] > 0, "body bytes or length")
    count = grade["compare"](case["body"], grade["parse"](body))
    require(count == case["rows"], "ARQ row count")
    if api == "http":
        require(row["http_status"] == 200 and row["media"] == MEDIA and row["rows"] is None
                and row["drop_ns"] is None, "HTTP failure")
        headers = row["headers"]
        require([x[0] for x in headers] == ["Server", "Date", "Content-Type", "Content-Length"]
                and headers[2][1] == MEDIA and headers[3][1] == str(len(body)), "HTTP headers")
    else:
        require(row["rows"] == count and row["media"] is None and row["http_status"] is None
                and type(row["drop_ns"]) is int and row["drop_ns"] >= 0, "embedded status")
    return count


def verify_session(s, slot, snap, c, schedule_row):
    block, pos, first, arm = schedule_row
    require((s["block"], s["position"], s["first"], s["arm"]) == schedule_row and
            s["run_rc"] == s["grade_rc"] == 0 and s["ok"] is True and s["grade_ok"] is True
            and s["failures"] == s["errors"] == s["signals"] == [] and
            s["planned"] == s["completed"] == s["passed"] == 64, "trial schedule or failure")
    variant = "clean" if arm == "stock" else "patched"
    require(s["binaries"] == {api: c["binaries"][variant + "_" + api] for api in APIS}
            and s["image_slot"] == slot and s["manifest_sha256"] == snap["manifest_sha256"]
            and s["files"] == {k: v["logical_B"] for k, v in snap["files"].items()}, "store linkage")
    require(s["api_order"] == list(APIS if first == "embedded" else reversed(APIS))
            and sorted(s["workers"]) == list(APIS), "API order or worker roster")


def query_records(c, images, loads, sessions, stream, bodies):
    full, grade = reference()
    require(len(sessions) == 72 and len(stream) == 4608, "missing session or observation")
    prefix = ["block", "position", "first", "arm", "api"]
    times = [prefix + "pass ordinal id query_sha256 answer_sha256 rows elapsed_ns drop_ns bytes http_status".split()]
    workers = [prefix + WORK]
    obs, used, totals = {}, set(), {}
    for j, (order, s) in enumerate(zip(schedule(), sessions, strict=True)):
        block, pos, first, arm = order
        slot = next(x["slot"] for x in loads if x["mode"] == image(arm))
        verify_session(s, slot, images[image(arm)], c, order)
        raw = stream[j * 64:(j + 1) * 64]
        require(sha(b"".join(raw)) == s["index_sha256"], "session index")
        for api in APIS:
            w = s["workers"][api]
            worker(w, api, arm)
            workers.append([*order, api, *[w[x] for x in WORK]])
        for k, api in enumerate(s["api_order"]):
            original = raw[32 * k:32 * (k + 1)]
            output = bytearray()
            for h, line in enumerate(original):
                p, i = divmod(h, 16)
                phase = PASSES[p]
                r = grade["parse"](line)
                n = response(r, full[i], (arm, api, phase, i), bodies, grade)
                used.add(r["sha256"])
                counts = totals.setdefault((api, phase), [0, 0, 0])
                counts[0] += 1
                counts[1] += n
                counts[2] += r["bytes"]
                if api == "embedded":
                    output.extend(f"{i} {p} {n} {r['elapsed_ns']} {r['drop_ns']}\n".encode())
                times.append([*order, api, phase, i, r["id"], r["query_sha256"], r["sha256"],
                              r["rows"], r["elapsed_ns"], r["drop_ns"], r["bytes"], r["http_status"]])
                obs[arm, api, phase, block, i] = r["elapsed_ns"]
            original_bytes = output if api == "embedded" else b"".join(original)
            require(sha(original_bytes) == s["workers"][api]["output_sha256"], "worker output")
    require(len(obs) == 4608 and used == set(bodies) and len(used) == 16, "coverage or body inventory")
    require(len(totals) == 4 and all(v == [1152, 2232, 212400] for v in totals.values()), "matched rows")
    return obs, workers, times, totals


def pct(v, p):
    return sorted(v)[math.ceil(len(v) * p) - 1]


def query_analysis(obs, workers, times):
    summary = [("arm api pass n p50_ns p95_ns p99_ns serial_qps median_rss_bytes max_rss_bytes "
                "median_ready_ns median_worker_ns").split()]
    columns = "api pass arm base".split()
    contrasts = [columns + "ratio median min max slower_blocks slower_calls p99_ratio".split()]
    blocks = [columns + ["block", "ratio"]]
    by_query = [columns + "ordinal id gm_ratio slower_calls ties min max delta_ns omit_label_ratio".split()]
    sensitivity = [columns + ("first_embedded first_http min_omit_block max_omit_block "
                              "min_omit_label max_omit_label").split()]
    pairs = [columns + "block ordinal id arm_ns base_ns delta_ns slower".split()]
    ids = [x[7] for x in times[1:17]]
    for api in APIS:
        for phase in PASSES:
            vectors = {}
            for arm in ARMS:
                v = [obs[arm, api, phase, b, i] for b in range(1, 13) for i in range(16)]
                vectors[arm] = v
                w = [x for x in workers[1:] if x[3:5] == [arm, api]]
                require(len(w) == 12, "worker coverage")
                summary.append([arm, api, phase, len(v), *[pct(v, p) for p in (.5, .95, .99)],
                                len(v) * 1e9 / sum(v), stats.median(x[6] for x in w), max(x[6] for x in w),
                                stats.median(x[7] for x in w), stats.median(x[8] for x in w)])
            for arm, base in PAIRS:
                prefix = [api, phase, arm, base]
                a, b = vectors[arm], vectors[base]
                ratios = [sum(a[j:j + 16]) / sum(b[j:j + 16]) for j in range(0, 192, 16)]
                contrasts.append([*prefix, stats.geometric_mean(ratios), stats.median(ratios),
                                  min(ratios), max(ratios), sum(x > 1 for x in ratios),
                                  sum(x > y for x, y in zip(a, b)), pct(a, .99) / pct(b, .99)])
                blocks.extend([*prefix, j, x] for j, x in enumerate(ratios, 1))
                omitted_labels = []
                for i, name in enumerate(ids):
                    q = []
                    for j, (x, y) in enumerate(zip(a[i::16], b[i::16]), 1):
                        q.append(x / y)
                        pairs.append([*prefix, j, i, name, x, y, x - y, int(x > y)])
                    omitted = [(sum(a[j:j + 16]) - a[j + i]) / (sum(b[j:j + 16]) - b[j + i])
                               for j in range(0, 192, 16)]
                    omitted_labels.append(stats.geometric_mean(omitted))
                    by_query.append([*prefix, i, name, stats.geometric_mean(q), sum(x > 1 for x in q),
                                     sum(x == 1 for x in q), min(q), max(q),
                                     sum(a[i::16]) - sum(b[i::16]), omitted_labels[-1]])
                omitted_blocks = [stats.geometric_mean(ratios[:k] + ratios[k + 1:]) for k in range(12)]
                sensitivity.append([*prefix, stats.geometric_mean(ratios[::2]), stats.geometric_mean(ratios[1::2]),
                                    min(omitted_blocks), max(omitted_blocks), min(omitted_labels), max(omitted_labels)])
    return {"timings": times, "workers": workers, "summary": summary, "contrasts": contrasts,
            "blocks": blocks, "by_query": by_query, "pairs": pairs, "sensitivity": sensitivity}


def tsv(rows):
    f = io.StringIO()
    csv.writer(f, delimiter="\t", lineterminator="\n").writerows(rows)
    return f.getvalue()


def check_table(path, rows):
    expected = list(csv.reader(path.read_text(encoding="ascii").splitlines(), delimiter="\t"))
    require(len(expected) == len(rows), f"row count in {path.name}")
    for i, (want, got) in enumerate(zip(expected, rows), 1):
        for x, y in zip(want, got, strict=True):
            ok = math.isclose(float(x), y, rel_tol=1e-14) if type(y) is float else x == ("" if y is None else str(y))
            require(ok, f"mismatch in {path.name} row {i}")


def analyze():
    c = read(DATA / "context.json")
    verify_context(c)
    images = verify_images(read(DATA / "images.json"))
    loads = lines(DATA / "loads.jsonl")
    tables = load_analysis(c, images, loads)
    bodies = {p.stem: p.read_bytes() for p in (DATA / "bodies").glob("*.json")}
    stream = gzip.decompress((DATA / "indexes.jsonl.gz").read_bytes()).splitlines(keepends=True)
    obs, workers, times, totals = query_records(c, images, loads, lines(DATA / "sessions.jsonl"), stream, bodies)
    tables.update(query_analysis(obs, workers, times))
    return tables, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", help="print one table as TSV, including pairs or by_query")
    args = parser.parse_args()
    manifest(HERE, HERE / "SHA256SUMS")
    tables, totals = analyze()
    for name, rows in tables.items():
        check_table(HERE / "tables" / (name + ".tsv"), rows)
    if args.table:
        if args.table not in tables:
            parser.error("choose one of " + ", ".join(tables))
        sys.stdout.write(tsv(tables[args.table]))
        return
    print("Slim revision 5 replication only. 50/50 verified loads, 72/72 sessions, 144/144 workers.")
    for (api, phase), (calls, count, size) in sorted(totals.items()):
        print(f"{api} {phase}  {calls} calls, {count} ARQ-matched rows, {size} original response bytes")
    print("No trial or grade failures. HTTP workers intentionally terminated with SIGTERM.")
    print("Matched time ratios above 1 mean slower.")
    for name in ("build_contrasts", "contrasts"):
        print(tsv(tables[name]), end="")


if __name__ == "__main__":
    main()
