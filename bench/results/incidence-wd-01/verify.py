"""Replay the released WDBench accounting without accessing a graph or an engine."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import exposure as ex
import stats

DATA = ROOT / "evidence"
INDEX = "bba1e70e6c93b297d206327c6a8d704a1e13d31252451a3d087a6a50f519a7c0"
CENSUS = "3b4a9b60af2775ac97e2684c7cf7078a6f2e174fd2eacae6112c908b675c98fc"
REFERENCE = "8f45a82d5fb537c3f1568ce21e4bd4ff983b60146103da67776edcc894c491f8"
TARGETS = "31076db79a1884ef920083a90e0adc09301b9fb8c4f4495be8a25bcee40455ee"
LABELS = ["-".join(job) for job in ex.SCHEDULE]


def load():
    census = ex.public(DATA, INDEX)
    encoded = json.dumps(census, sort_keys=True, indent=2) + "\n"
    ex.need(sha256(encoded.encode()).hexdigest() == CENSUS, "exposure report drift")
    digests = ex.parse(ex.read(DATA / "index.json", INDEX))

    def source(name):
        return ex.read(DATA / name, digests[name])

    meta, runs = [ex.parse(gzip.decompress(source(key + ".json.gz")))
                  for key in ("campaign", "observations")]
    ex.need(stats.aggregate(meta, runs) == ex.parse(source("summary.json")), "summary drift")
    refs = list(csv.DictReader(source("eligibility.csv").decode().splitlines()))
    cases = [r["case"] for r in refs]
    ex.need(cases == sorted(set(cases), key=lambda q: sha256(q.encode()).digest()), "case order")
    for n, ref in enumerate(refs, 1):
        ex.need(int(ref["position"]) == n and ref["has_limit"] == ref["has_offset"] ==
                ref["eligible"] == "0" and ref["reason"] == "no_slice_limit", "slice gate")
        ex.pin(ref["query_sha256"])
    ex.need(meta["design"]["cool"] and meta["design"]["pages"] == "off", "experiment arm")
    return census, meta, runs, refs


def ledger(rows, rec, limits):
    workers, starts, first = rec["segments"], {}, 1
    tally = Counter()
    for n, proc in enumerate(workers, 1):
        ex.need(proc["start"] == n and proc["ready"] and proc["closed"] and
                proc["as_limit"] == limits["address_bytes"], "worker state")
        tally.update(proc["child"])
    ex.need(dict(tally, rss_peak=max(p["sweep_rss_peak"] for p in workers)) == rec["child"]
            and rec["scratch_peak"] == max(p["scratch_peak"] for p in workers), "process totals")
    n = 1
    for pos, row in enumerate(rows, 1):
        if not row["issued"]:
            ex.need("start" not in row and row["status"] == "unissued", "worker on tail")
            continue
        ex.need(row["start"] == n, "worker boundary")
        starts[pos] = first
        if row["status"] == "ok":
            ex.need(0 < row["bytes"] <= limits["max_bytes"], "response cap")
        if row["aborted"] or pos == len(rows):
            worker = workers[n-1]
            reason = row["status"] if row["aborted"] else "complete"
            ex.need(worker["reason"] == reason and worker["guard"] == row["guard"],
                    "worker end")
            first = pos + 1
            n += 1
    ex.need(n == 1 + len(workers), "orphan worker")
    return starts


def storage(design, record, label, layout):
    images = design["images"]
    ex.need(images["v5"]["sha256"]["dictionary.unified"] ==
            images["seg"]["sha256"]["dictionary.unified"], "dictionary change")
    for store in ("v5", "seg"):
        sizes = images[store]["bytes"]
        for phase in ("before", "after"):
            page_map = record[phase][store]
            ex.need(page_map.keys() == sizes.keys(), "page inventory")
            for key, sample in page_map.items():
                ex.need(0 <= sample["resident"] <= sample["pages"] ==
                        (sizes[key]+4095)//4096, "cache sample")
                if phase == "before":
                    ex.need(sample["resident"] == 0, "initial residency")
    total = sum(images[layout]["bytes"].values())
    return [label, total, f"{total/images['triples']:.6f}",
            sum(x["pages"] for x in record["before"][layout].values()),
            sum(x["resident"] for x in record["after"][layout].values()),
            record["child"]["rss_peak"], record["scratch_peak"], record["starts"],
            sum(x["startup_ns"] for x in record["segments"])]


def distribution(values):
    d = ex.dist(values)
    return [d.get(key, "-") for key in ("n", "sum", "p50", "p95", "p99")]


def http_pairs(runs, starts):
    groups = defaultdict(list)
    for v5, seg in zip(runs[3], runs[2], strict=True):
        if v5["status"] != "ok" or seg["status"] != "ok":
            continue
        ex.need(ex.agreement([v5, seg]) and ex.grade(v5) == ex.grade(seg), "HTTP conflict")
        grade, pos = ex.grade(v5), v5["position"]
        groups[grade].append((v5, seg))
        if grade == "primary":
            v, s = starts[3][pos], starts[2][pos]
            cohort = "different_start" if v != s else "both_first" if pos == v else "same_start_later"
            groups[cohort].append((v5, seg))
            groups[v5["case"].split("/")[0]].append((v5, seg))
    for key, pairs in sorted(groups.items()):
        for clock in ("native_ns", "wall_ns"):
            paired = stats.paired_clock(pairs, clock)
            yield [key, clock, paired["right_faster"], paired["right_slower"], paired["ties"],
                   *distribution(x[clock] for x, _ in pairs),
                   *distribution(y[clock] for _, y in pairs)]


def http_budget(runs, records):
    # Partition the time of both sweeps at identical positions, including all failures.
    pairs = list(zip(runs[3], runs[2], strict=True))
    groups = defaultdict(list)
    for x, y in pairs:
        ex.need(x["issued"] and y["issued"], "incomplete HTTP exposure")
        if y["status"] == "client_timeout":
            group = "v5_ok_seg_deadline" if x["status"] == "ok" else "v5_failed_seg_deadline"
        elif y["status"] == x["status"] == "ok":
            group = "both_ok"
        else:
            ex.need("ok" not in (x["status"], y["status"]), "new HTTP transition")
            group = "remaining_failures"
        groups[group].append((x, y))
    times = [records[j]["elapsed_ns"] for j in (3, 2)]
    rest = times.copy()
    for key, group in sorted(groups.items()):
        left, right = (sum(x["wall_ns"] for x in rows) for rows in zip(*group, strict=True))
        rest[0] -= left
        rest[1] -= right
        yield [key, len(group), left, right, right-left]
    ex.need(min(rest) >= 0, "negative non-exchange time")
    yield ["outside_exchanges", "-", *rest, rest[1]-rest[0]]
    yield ["elapsed", len(pairs), *times, times[1]-times[0]]


def workloads(runs):
    groups = defaultdict(list)
    for four in zip(*runs, strict=True):
        groups[four[0]["case"].split("/")[0]].append(four)
    for key, group in sorted(groups.items()):
        v5id, segid, seg, v5 = zip(*group, strict=True)
        yield [key, len(group), sum(x["status"] == "ok" for x in v5id),
               sum(x["issued"] for x in segid), sum(x["status"] == "ok" for x in segid),
               sum(x["status"] == "ok" for x in v5), sum(x["status"] == "ok" for x in seg),
               sum(x["status"] == "client_timeout" for x in seg),
               sum(x["status"] == "ok" and y["status"] == "client_timeout"
                   for x, y in zip(v5, seg, strict=True))]


def transitions(runs, pairs):
    for pair in pairs:
        i, j = pair["slots"]
        group = defaultdict(list)
        for x, y in zip(runs[i], runs[j], strict=True):
            group[x["status"], y["status"]].append((x, y))
        for (x, y), group_rows in sorted(group.items()):
            attempted = sum(l["issued"] and r["issued"] for l, r in group_rows)
            ex.need(pair["attempt_transitions"].get(x+"->"+y, 0) == attempted, "joint count")
            yield [LABELS[i], LABELS[j], x, y, len(group_rows), attempted,
                   sum(ex.grade(l) == "primary" for l, _ in group_rows),
                   sum(ex.grade(l) == "secondary" for l, _ in group_rows),
                   sum(l["status"] == "ok" and l["native_ns"] < 10_000_000 for l, _ in group_rows)]


def targets(runs, refs):
    prior = ex.parse(ex.read(DATA / "reference.json", REFERENCE))
    ex.need(prior["assigned"] == len(refs) and prior["authority"] == Counter(
            q["authority"] for q in refs), "reference inventory")
    ex.need(sum(prior["jena_direct"].values()) == sum(prior["direct_by_family"].values())
            == prior["direct_cases"] and sum(prior["by_source"].values()) ==
            prior["authority"]["v3"] + prior["authority"]["hdt"], "reference totals")
    for key in ("mapped_60s", "original_60s"):
        ex.need(sum(prior[key].values()) == len(refs), "reference sweep")
    focus = ex.read(DATA / "targets.tsv", TARGETS)
    for q in csv.DictReader(focus.decode().splitlines(), delimiter="\t"):
        i = int(q["position"]) - 1
        ex.need(all(refs[i][key] == q[key] for key in ("case", "authority")), "target identity")
        outcomes = []
        for run in runs:
            x = run[i]
            if x["status"] == "ok":
                ex.need(str(x["rows"]) == q["reference_rows"] and
                        str(x.get("blank_nodes", 0)) == q["expected_blanks"] and
                        ex.grade(x) in ("primary", "secondary"), "target shape or grade")
            outcomes.append(ex.grade(x) if x["status"] == "ok" else x["status"])
        yield [q["position"], q["case"], q["authority"], q["reference_rows"], *outcomes]


def check_halt(runs, sweeps):
    row = runs[1][136]
    ex.need(row["case"] == "multiple_bgps/224" and row["status"] == "transport_error" and
            row["worker_exit"] == sweeps[1]["segments"][-1]["exit"] == -6 and
            row["guard"] == sweeps[1]["outcome"] == "monitor_error", "halt")
    ex.need(runs[1][137]["case"] == "c2rpqs/440" and
            all(r["status"] == "unissued" and r["reason"] == "monitor_error"
                for r in runs[1][137:]), "unissued suffix")
    ex.need(runs[0][136]["reported_rows"] == 18_712_619 and
            runs[0][136]["status"] == "oversized_rows" and
            runs[2][136]["status"] == runs[3][136]["status"] == "oversized_bytes",
            "other arms on the halt case")


def tables(census, meta, runs, refs):
    check_halt(runs, meta["sweeps"])
    clocks = "n sum p50 p95 p99".split()
    outcomes, resources, starts, coverage = [], [], [], []
    for label, run, rec, sweep in zip(LABELS, runs, meta["sweeps"], census["sweeps"], strict=True):
        starts.append(ledger(run, rec, meta["design"]["limits"]))
        resources.append(storage(meta["design"], rec, label, sweep["layout"]))
        for status, count in sorted(sweep["status"].items()):
            group = [x for x in run if x["status"] == status]
            outcomes.append([label, status, count, sum(x["aborted"] for x in group),
                             *distribution(x["wall_ns"] for x in group if x["issued"]),
                             *distribution(x["native_ns"] for x in group if x["native_ns"] is not None)])
        ok, attempted, assigned = sweep["delivered"], sweep["attempted"], sweep["assigned"]
        rate = sweep["observed_per_second"]
        coverage.append([label, assigned, attempted, sweep["unissued_tail"], ok,
                         sweep["grades"]["primary"], sweep["grades"].get("secondary", 0),
                         f"{100*ok/assigned:.3f}", f"{100*ok/attempted:.3f}",
                         sweep["elapsed_ns"], rate["attempted"], rate["delivered"]])
    yield "coverage", "arm assigned attempted unissued ok primary secondary pct_assigned pct_attempted elapsed_ns attempted_s ok_s", coverage
    yield "resources", "arm bytes bytes_per_triple pages resident_end peak_rss_bytes sampled_scratch_bytes starts ready_sum_ns", resources
    yield "outcomes", "arm status assigned aborts " + " ".join(
        k+"_"+p for k in ("wall", "api") for p in clocks), outcomes
    yield "http", "cohort clock seg_faster seg_slower ties " + " ".join(
        k+"_"+p for k in ("v5", "seg") for p in clocks), http_pairs(runs, starts)
    yield "transitions", "left right left_status right_status assigned joint_attempted left_primary left_secondary left_ok_api_lt10ms", transitions(runs, census["pairs"])
    yield "http_budget", "cohort positions v5_ns seg_ns seg_minus_v5_ns", http_budget(runs, meta["sweeps"])
    yield "workloads", "family assigned ids_v5_ok ids_seg_attempted ids_seg_ok http_v5_ok http_seg_ok http_seg_client_timeout http_v5_only", workloads(runs)
    yield "focus", "position case authority expected_rows " + " ".join(LABELS), targets(runs, refs)


def main():
    census, meta, runs, refs = load()
    for name, header, rows in tables(census, meta, runs, refs):
        lines = ["\t".join(header.split())]
        for row in rows:
            ex.need(len(row) == len(header.split()), "bad table width")
            lines.append("\t".join(map(str, row)))
        data = ("\n".join(lines) + "\n").encode()
        if sys.argv[1:] == ["--print", name]:
            sys.stdout.buffer.write(data)
            return
        if len(sys.argv) == 1:
            ex.read(ROOT / (name + ".tsv"), sha256(data).hexdigest())
    ex.need(len(sys.argv) == 1, "usage: verify.py [--print TABLE]")
    print("Verified both summaries, process records, 16 targets and eight tables.")
    print("Assignment counts", census["observed"])
    print("Four-way intersection", census["four_way"])
    print("All assignment outcomes", dict(sorted(Counter(
        row["status"] for run in runs for row in run).items())))


if __name__ == "__main__":
    main()
