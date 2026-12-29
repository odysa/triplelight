"""Strict replay of the eight-mode crossover schedule and resource receipts.

The clock, cgroup and residency checks extend slim-wd-queries-01/acquisition.
The reader requires explicit request identities, order, durations and outcomes.
"""

from collections import Counter
import csv
from hashlib import sha256
import json
import lzma
import math
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
HEADERS = {
    "cache": (
        "worker step start_ns end_ns stock_MANIFEST stock_dictionary.unified stock_osp stock_pos "
        "stock_pso stock_spo offsets_MANIFEST offsets_dictionary.unified offsets_osp offsets_pos "
        "offsets_pso offsets_spo"
    ),
    "calls": "worker sweep ordinal label exposure elapsed_ns drop_ns ok verified changed",
    "memory": (
        "job worker point members current_B peak_B limit_B swap_B group low high max oom oom_kill "
        "oom_group_kill active_file anon file file_dirty file_mapped inactive_file usage_usec "
        "user_usec system_usec core_sched.force_idle_usec nr_periods nr_throttled throttled_usec nr_bursts burst_usec"
    ),
    "passes": "worker sweep calls ok verified expected_rows rows body_B elapsed_ns drop_ns changed",
    "services": (
        "job suite block position arm lead slots submit_ns start_ns end_ns receipt_ns rc abi free_B "
        "low_free_B before_logical_B before_allocated_B before_files before_used_B after_logical_B "
        "after_allocated_B after_files after_used_B utc_start_ns utc_end_ns launch_sha256 receipt_sha256 "
        "start_sha256 result_sha256 scratch_sha256 stdout_sha256 stderr_sha256"
    ),
    "workers": (
        "worker job api condition stats_files open_events close_events advice_ns previous_end_ns "
        "start_ns observed_ns observer_end_ns ready_after_ns elapsed_ns completed raw_wait_status "
        "exit peak_rss_bytes major_faults minor_faults inblock oublock user_s sys_s free_B after_free_B "
        "utc_start_ns evidence_sha256 before_sha256 worker_sha256 launch_sha256 stdout_sha256 stderr_sha256 "
        "http_sha256"
    ),
    "phases": (
        "job condition utc_start_ns utc_end_ns index_sha256 plan_sha256 trial_sha256 verified_stream_sha256"
    ),
}
LENGTHS = dict(cache=1536, calls=161792, memory=1792, passes=1024, services=128, workers=512, phases=256)
SIZES = {"mini": 36, "counts": 280}
MODES = dict(S="stock", O="offsets", D="scalar", H="sham", F="fold", G="group", C="cuts", B="both")
ORDERS = ("OHSCFDGB", "BGDFCSHO", "CDHBOGSF", "FSGOBHDC", "GFBSDOCH", "HCODSBFG", "SOFHGCBD", "DBCGHFOS")
LEADS = ("embedded", "http", "http", "embedded") * 2
APIS = ("embedded", "http")
SWEEPS = ("fresh", "repeat")
EXPOSURES = dict(mini=dict(none=4, short=17, long=15), counts=dict(none=112, short=91, long=77))
VOLUMES = {"mini": (17258, 1423295), "counts": (280, 39689)}
PHASES = ("cold", "reopen")
PRIVATE = {
    "registration": "7662349e6622aec69641abf21df58bcb8bd553565f8aa89fff7ebb45264b697b",
    "final": "eff6e1694eacfc47cd9dc68b967f1fe8b149940e9e25cd5562d9982f1998b129",
    "audited": "438040a22ec877a706fbd9883ca595efcc190076005f837abe1a643d18934eae",
    "pairs": "84ff455ee6acf6b7aa493036dd72dee4c5f4da907c8243fb6a78fc64078a5558",
    "summary": "d6434c23384dd61902b05d3ee8c8effc553c989bca40ec36e5b405db069659ab",
}
TEXT = frozenset(("step", "exposure", "point", "suite", "arm", "lead", "api", "condition"))


def require(ok, what):
    if not ok:
        raise ValueError(what)


def digest(path):
    require(path.is_file() and not path.is_symlink(), "regular file required")
    return sha256(path.read_bytes()).hexdigest()


def check_files():
    expected = {f"receipts/{name}.tsv.xz" for name in HEADERS}
    expected.update(("records.py", "identity.py", "metrics.py", "verify.py", "tests.py", "README.md",
                     "receipts/study.json", "receipts/replay.json"))
    manifest = ROOT / "SHA256SUMS"
    require(not manifest.is_symlink() and not (ROOT / "receipts").is_symlink(), "symlink")
    names = []
    for line in manifest.read_text("ascii").splitlines():
        h, name = line.split("  ", 1)
        require(name in expected and h == digest(ROOT / name), "digest mismatch")
        names.append(name)
    require(sorted(expected) == sorted(names), "manifest coverage")
    present = {str(p.relative_to(ROOT)) for p in (ROOT / "receipts").iterdir()}
    require(present == {k for k in expected if k.startswith("receipts/")}, "receipt inventory")


def parse(table, field, cell):
    if cell == "-":
        require(field in {"worker", "http_sha256", "drop_ns", "advice_ns", "previous_end_ns"}, "missing field")
        return cell
    if field in TEXT or (field == "sweep" and table == "passes"):
        return cell
    if field.endswith("_sha256"):
        require(re.fullmatch("[a-f0-9]{64}", cell), "invalid digest")
        return cell
    if field in {"user_s", "sys_s"}:
        value = float(cell)
        require(math.isfinite(value) and value >= 0 and str(value) == cell, "invalid CPU time")
        return value
    value = int(cell)
    require(str(value) == cell and (field == "exit" or value >= 0), "invalid integer")
    return value


def read():
    table = {}
    for name, header in HEADERS.items():
        columns = header.split()
        data = []
        with lzma.open(ROOT / "receipts" / (name + ".tsv.xz"), "rt", encoding="ascii", newline="") as f:
            require(next(f) == "\t".join(columns) + "\n", "schema " + name)
            for line in f:
                require(len(data) < LENGTHS[name] and line.endswith("\n") and len(line) < 2048, "table length")
                data.append({k: parse(name, k, x) for k, x in zip(columns, line[:-1].split("\t"), strict=True)})
        require(len(data) == LENGTHS[name], "record count")
        table[name] = data
    return json.loads((ROOT / "receipts/study.json").read_bytes()), table


def check_prior(path, study, table):
    """Cross-check the earlier experiment without access to any query text or private answers."""
    for name, pin in study["prior"].items():
        require(digest(path / name) == pin, "previous panel or acquisition changed")
    previous = json.loads((path / "acquisition/receipts/study.json").read_bytes())
    references = json.loads((path / "panel/panel.json").read_bytes())
    require(references["archive"]["graph"]["expected_triples"] == study["triples"], "graph scope")
    require(previous["images"] == study["images"], "image identity")
    require(previous["controls"] == study["controls"] and previous["policy"] == study["policy"],
            "prior controls")
    for role in ("stock", "patch"):
        require(previous["source"]["binaries"][role] == study["source"]["binaries"][role], "prior binary")
    for key in ("panel", "references"):
        require(previous["sha256"][key] == study["sha256"][key], "prior panel input")
    for name, pin in study["manifests"].items():
        if int(name[-2:]) < 6:
            require(references["sha256"]["manifests/" + name + ".json"] == pin, "prior manifest")
    observed = {}
    for line in table["calls"]:
        job = table["services"][line["worker"] // 4]
        if line["worker"] % 4 == line["sweep"] == 0 and job["position"] == 1 and job["block"] < 6:
            observed[job["suite"], job["block"], line["ordinal"]] = (line["label"], line["exposure"])
    with (path / "acquisition/receipts/calls.tsv").open(encoding="ascii") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            w = int(row["worker"])
            if w % 12 == 0 and row["sweep"] == "0":
                suite = "mini" if w < 72 else "counts"
                require(observed.pop((suite, w % 72 // 12, int(row["ordinal"]))) ==
                        (int(row["label"]), row["exposure"]), "prior order or exposure")
    require(not observed, "prior coverage")


def registration(study):
    for name, pin in PRIVATE.items():
        require(study["sha256"][name] == pin, "wrong private campaign")
    for filename, key in (("pairs.tsv", "pairs"), ("summary.json", "summary")):
        require(study["controller_hashes"]["analysis/" + filename] == PRIVATE[key], "controller receipt")
    require(study["schema"] == 1 and study["same_boot"] is True and study["cpus"] == 8, "boot or affinity")
    require(study["graph"] == "derived-55-v1" and study["triples"] == 1253567798, "graph")
    require(study["slots"] == sum(SIZES.values()) * 512 == LENGTHS["calls"], "scheduled calls")
    require(study["outcome"] == dict(blocked=0, accepted=True, errors=[], signals=[]), "campaign failure")
    require(study["controls"] == dict(cache_mib=1024, threads=4, ready_timeout=320, request_timeout=62,
                                       worker_timeout=900, http_limit_mib=32), "worker limits")
    require(study["policy"] == dict(optimizer_statistics=False, memory_mib=1024, timeout_s=60, spill=True),
            "query policy")
    require(study["page_B"] == 4096 and set(study["images"]) == {"stock", "offsets"}, "image pair")
    for files in study["images"].values():
        require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp"}, "image files")
        for item in files.values():
            require(item["bytes"] > 0 and re.fullmatch("[0-9a-f]{64}", item["sha256"]), "image descriptor")
    require(study["files"]["used_B"] == max(study["files"]["logical_B"], study["files"]["allocated_B"]),
            "retained charge")
    require(study["files"]["used_B"] + study["admin_B"] < study["cap_B"] == 5 * 1024**3
            and study["headroom_B"] == 2 * 1024**3 and study["admin_B"] == 64 * 1024**2, "disk policy")
    require(study["costs"]["natural"]["queries"] == 482 and
            study["costs"]["natural"]["estimate_B"] > study["cap_B"], "larger panel exclusion")
    require(study["estimate_B"] == study["admin_B"] + sum(study["costs"][s]["estimate_B"] for s in SIZES),
            "acquisition estimate")
    for suite, n in SIZES.items():
        item = study["costs"][suite]
        require(item["queries"] == n and item["scheduled"] == n * 512 and item["processes"] == 256,
                "enrollment")
    require(set(study["manifests"]) == {f"{s}-{b:02}" for s in SIZES for b in range(8)}, "manifest coverage")
    require(abs(study["campaign_ns"] - study["utc_elapsed_ns"]) < 10**6, "campaign clock consistency")


def memory(job, samples):
    points = [("-", "before")]
    for w in range(job * 4, job * 4 + 4):
        points.extend((w, stage) for stage in ("before", "live", "after"))
    points.append(("-", "after"))
    usage = peak = 0
    for (worker, point), sample in zip(points, samples, strict=True):
        require((sample["job"], sample["worker"], sample["point"]) == (job, worker, point), "sample order")
        require(sample["members"] == 1 + (point == "live"), "service members")
        require(sample["limit_B"] == 12 * 1024**3 and sample["swap_B"] == sample["group"] == 0, "cgroup")
        require(peak <= sample["peak_B"] <= sample["limit_B"]
                and 0 < sample["current_B"] <= sample["peak_B"], "unit peak")
        require(usage <= sample["usage_usec"] and
                abs(sample["usage_usec"] - sample["user_usec"] - sample["system_usec"]) <= 1, "unit CPU time")
        require(all(sample[k] == 0 for k in ("low", "high", "max", "oom", "oom_kill", "oom_group_kill",
                                              "nr_throttled", "throttled_usec", "nr_periods", "nr_bursts",
                                              "burst_usec", "core_sched.force_idle_usec")), "unit events")
        usage, peak = sample["usage_usec"], sample["peak_B"]


def residency(study, scan):
    totals = {}
    for image, files in study["images"].items():
        totals[image] = 0
        for name, file in files.items():
            count = scan[image + "_" + name]
            require(0 <= count <= (file["bytes"] + 4095) // 4096, "resident pages")
            totals[image] += count
    return totals


def process(study, service, w, expected, scans, previous, lower):
    worker, api, phase = expected
    require((w["worker"], w["job"], w["api"], w["condition"]) == (worker, service["job"], api, phase),
            "process order")
    require(w["stats_files"] == 0 and w["open_events"] == w["close_events"] == 6, "sidecar or access")
    status = (0, 0) if api == "embedded" else (15, -15)
    require((w["raw_wait_status"], w["exit"]) == status, "shutdown")
    require(w["completed"] == SIZES[service["suite"]] * 2, "process completion")
    require(w["peak_rss_bytes"] > 0 and w["peak_rss_bytes"] % 1024 == 0, "RSS")
    require(min(w[k] for k in ("major_faults", "minor_faults", "inblock", "oublock", "user_s", "sys_s")) >= 0,
            "child counters")
    require((w["http_sha256"] == "-") == (api == "embedded"), "HTTP transport log")
    require(min(w["free_B"], w["after_free_B"]) > 8 * 1024**3, "worker disk floor")
    require(abs(w["start_ns"] - w["utc_start_ns"]) < 10**6, "worker clock consistency")
    launch = w["start_ns"]
    done = launch + w["elapsed_ns"]
    require(launch <= w["observed_ns"] < launch + w["ready_after_ns"] < done <= w["observer_end_ns"],
            "process chronology")
    require(0 < w["ready_after_ns"] < 320 * 10**9 and w["elapsed_ns"] < 900 * 10**9, "process limits")
    active, idle = ("stock", "offsets") if service["arm"] == "stock" else ("offsets", "stock")
    if phase == "cold":
        require(w["previous_end_ns"] == "-", "cold predecessor")
        steps = ("initial", "readback", "before", "post")
    else:
        require(w["previous_end_ns"] == previous and w["advice_ns"] == "-", "reopen predecessor")
        steps = ("before", "post")
    for step in steps:
        scan = next(scans)
        require((scan["worker"], scan["step"]) == (worker, step), "scan order")
        counts = residency(study, scan)
        if step == "readback":
            require(lower <= w["advice_ns"] <= scan["start_ns"], "advice bracket")
        if step == "post":
            require(lower <= launch, "scan must finish before launch")
            lower = w["observer_end_ns"]
        require(lower <= scan["start_ns"] < scan["end_ns"] <= service["end_ns"], "scan chronology")
        lower = scan["end_ns"]
        if step != "initial":
            require(counts[idle] == 0, "inactive image residency")
            require((counts[active] == 0) == (step != "post" and phase == "cold"), "active image residency")
    return done, lower


def requests(service, w, frame, sweep, calls, rosters, strata):
    suite = service["suite"]
    n = SIZES[suite]
    key = (suite, service["block"])
    worker = w["worker"]
    require((frame["worker"], frame["sweep"]) == (worker, SWEEPS[sweep]), "sweep order")
    require(frame["ok"] == frame["verified"] == frame["calls"] == n and frame["changed"] == 0,
            "sweep agreement")
    require(frame["expected_rows"] == frame["rows"]
            and (frame["rows"], frame["body_B"]) == VOLUMES[suite], "answer volume")
    elapsed = dropped = 0
    order = []
    for i in range(n):
        call = next(calls)
        require((call["worker"], call["sweep"], call["ordinal"]) == (worker, sweep, i), "call order")
        label = call["label"]
        order.append(label)
        exposure = call["exposure"]
        require(strata[suite].setdefault(label, exposure) == exposure, "exposure drift")
        require(call["ok"] == call["verified"] == 1 and call["changed"] == 0, "call agreement")
        ns = call["elapsed_ns"]
        require(0 < ns < 62 * 10**9, "request duration")
        elapsed += ns
        if w["api"] == "embedded":
            require(type(call["drop_ns"]) is int and call["drop_ns"] >= 0, "drop duration")
            dropped += call["drop_ns"]
        else:
            require(call["drop_ns"] == "-", "HTTP drop")
    require(frame["elapsed_ns"] == elapsed and frame["drop_ns"] == (dropped if w["api"] == "embedded" else "-"),
            "sweep timers")
    require(sorted(order) == list(range(n)) and rosters.setdefault(key, order) == order, "unaligned calls")
    return elapsed + dropped


def schedule():
    for suite in SIZES:
        for block, (seq, lead) in enumerate(zip(ORDERS, LEADS, strict=True)):
            for position, arm in enumerate(seq, 1):
                yield suite, block, position, MODES[arm], lead


def check(study, table):
    registration(study)
    require({k: len(v) for k, v in table.items()} == LENGTHS, "table lengths")
    rosters, strata = {}, {suite: {} for suite in SIZES}
    scans, calls = iter(table["cache"]), iter(table["calls"])
    last = prior_bytes = prior_files = 0
    streams = {}
    for j, assignment in enumerate(schedule()):
        suite, _, _, _, lead = assignment
        job = table["services"][j]
        require(tuple(job[k] for k in ("suite", "block", "position", "arm", "lead")) == assignment,
                "arm order or API lead")
        require(job["job"] == j and job["slots"] == 8 * SIZES[suite] and job["rc"] == 0 and job["abi"] == 4,
                "service admissions")
        require(last < job["submit_ns"] <= job["start_ns"] < job["end_ns"] <= job["receipt_ns"]
                <= study["campaign_ns"], "service chronology")
        last = job["receipt_ns"]
        require(prior_bytes <= job["before_used_B"] < job["after_used_B"] <= study["files"]["used_B"]
                and job["free_B"] >= job["low_free_B"] >= study["headroom_B"], "disk samples")
        for point in ("before", "after"):
            require(job[point + "_used_B"] == max(job[point + "_logical_B"], job[point + "_allocated_B"]),
                    "disk charge")
        require(job["low_free_B"] >= 8 * 1024**3 and
                job["before_used_B"] + study["headroom_B"] < study["cap_B"] and
                job["before_used_B"] + job["free_B"] - job["low_free_B"] < study["cap_B"] - 256 * 1024**2,
                "disk headroom")
        require(prior_files <= job["before_files"] < job["after_files"] <= study["files"]["files"],
                "file census")
        prior_files = job["after_files"]
        prior_bytes = job["after_used_B"]
        require(job["utc_start_ns"] < job["utc_end_ns"] <= study["utc_elapsed_ns"] and
                all(abs(job["utc_" + k] - job[k]) < 10**6 for k in ("start_ns", "end_ns")), "service clocks")
        for idx, phase in enumerate(PHASES):
            trial = table["phases"][2*j + idx]
            require((trial["job"], trial["condition"]) == (j, phase), "phase order")
            require(job["utc_start_ns"] <= trial["utc_start_ns"] < trial["utc_end_ns"] <= job["utc_end_ns"],
                    "phase bracket")
            token = trial["verified_stream_sha256"]
            require(streams.setdefault((suite, job["block"]), token) == token, "typed stream changed")
        memory(j, table["memory"][14*j:14*j + 14])
        previous, lower = None, job["start_ns"]
        for offset in range(4):
            worker = 4*j + offset
            api = lead if offset < 2 else next(x for x in APIS if x != lead)
            w = table["workers"][worker]
            role = worker, api, PHASES[offset % 2]
            trial = table["phases"][2*j + offset%2]
            require(trial["utc_start_ns"] <= w["utc_start_ns"] < trial["utc_end_ns"], "worker phase clock")
            previous, lower = process(study, job, w, role, scans, previous, lower)
            spent = sum(requests(job, w, table["passes"][2*worker + sweep], sweep, calls, rosters, strata)
                        for sweep in range(2))
            require(w["ready_after_ns"] + spent <= w["elapsed_ns"], "child wall budget")
    require(next(calls, None) is None and next(scans, None) is None, "trailing data")
    for suite, size in SIZES.items():
        require(rosters[suite, 0] == list(range(size)), "initial anonymous labels")
        require(Counter(strata[suite].values()) == EXPOSURES[suite], "exposure panel")
        for block in range(0, 8, 2):
            require(rosters[suite, block] == rosters[suite, block + 1][::-1], "roster reversal")
