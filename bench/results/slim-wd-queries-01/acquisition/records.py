"""Check the pinned, anonymized schedule and arithmetic, without engine or private data."""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HEADERS = {
    "cache": (
        "worker step start_ns end_ns stock_MANIFEST stock_dictionary.unified stock_osp stock_pos "
        "stock_pso stock_spo offsets_MANIFEST offsets_dictionary.unified offsets_osp offsets_pos "
        "offsets_pso offsets_spo"
    ),
    "calls": (
        "worker sweep ordinal label exposure elapsed_ns drop_ns ok verified changed"
    ),
    "memory": (
        "job worker point members current_B peak_B limit_B swap_B group low high max oom oom_kill "
        "oom_group_kill active_file anon file file_dirty file_mapped inactive_file usage_usec "
        "user_usec system_usec nr_throttled throttled_usec"
    ),
    "passes": (
        "worker sweep calls ok verified expected_rows rows body_B elapsed_ns drop_ns changed"
    ),
    "services": (
        "job suite block position arm lead slots submit_ns start_ns end_ns receipt_ns rc abi free_B "
        "low_free_B before_logical_B before_allocated_B before_files before_used_B after_logical_B "
        "after_allocated_B after_files after_used_B"
    ),
    "workers": (
        "worker job api condition stats_files open_events close_events advice_ns previous_end_ns "
        "start_ns observed_ns observer_end_ns ready_after_ns elapsed_ns completed raw_wait_status "
        "exit peak_rss_bytes major_faults minor_faults inblock oublock user_us system_us free_B "
        "after_free_B"
    ),
}
LENGTHS = dict(cache=432, calls=45504, memory=504, passes=288, services=36, workers=144)
SIZES = {"mini": 36, "counts": 280}
ORDERS = ("SOR", "ROS", "OSR", "RSO", "ORS", "SRO")
LEADS = ("embedded", "http", "http", "embedded", "embedded", "http")
APIS = ("embedded", "http")
SWEEPS = ("fresh", "repeat")
EXPOSURES = dict(mini=dict(none=4, short=17, long=15), counts=dict(none=112, short=91, long=77))
VOLUMES = {"mini": (17258, 1423295), "counts": (280, 39689)}
PHASES = ("cold", "reopen")


def require(ok, what):
    if not ok:
        raise ValueError(what)


def digest(path):
    require(path.is_file() and not path.is_symlink(), f"not a regular file {path.name}")
    return sha256(path.read_bytes()).hexdigest()


def check_files():
    require(not (ROOT / "receipts").is_symlink(), "symlinked receipt directory")
    expected = {f"receipts/{name}.tsv" for name in HEADERS}
    expected.update(("receipts/study.json", "records.py", "metrics.py", "verify.py", "tests.py",
                     "tables.py", "README.md", "METHOD.md", "RESULTS.md"))
    manifest = ROOT / "SHA256SUMS"
    names = []
    for line in manifest.read_text("ascii").splitlines():
        h, name = line.split("  ", 1)
        require(name in expected and h == digest(ROOT / name), f"digest mismatch {name}")
        names.append(name)
    require(sorted(expected) == sorted(names), "manifest coverage")
    present = {str(p.relative_to(ROOT)) for p in (ROOT / "receipts").iterdir()}
    require(present == {k for k in expected if k.startswith("receipts/")}, "receipt inventory")


def parse(cell):
    if cell.lstrip("-").isdecimal():
        number = int(cell)
        require(cell == str(number), "noncanonical number")
        return number
    return cell


def read():
    table = {}
    for name, header in HEADERS.items():
        with (ROOT / "receipts" / (name + ".tsv")).open(encoding="ascii", newline="") as f:
            reader = csv.reader(f, delimiter="\t", strict=True)
            columns = header.split()
            require(next(reader) == columns, "schema " + name)
            table[name] = [dict(zip(columns, map(parse, row), strict=True)) for row in reader]
            require(len(table[name]) == LENGTHS[name], "length " + name)
    return json.loads((ROOT / "receipts/study.json").read_bytes()), table


def check_prior(path, study):
    for name, fingerprint in study["prior"].items():
        require(digest(path / name) == fingerprint, "prior evidence digest")
    context = json.loads((path / "revision5/receipts/context.json").read_bytes())
    for role, previous in (("patch", "patched"), ("stock", "clean")):
        for api in APIS:
            expected = study["source"]["binaries"][role][api]
            require((context["binaries"][previous + "_" + api] == expected) == (api == "http"),
                    "previous HTTP identity or replacement Rust helper")
    with (path / "billion/files.tsv").open(encoding="ascii", newline="") as f:
        files = list(csv.DictReader(f, delimiter="\t", strict=True))
    for role, previous in (("stock", "stock"), ("offsets", "compact")):
        expected = {r["file"]: {"bytes": int(r[previous + "_B"]), "sha256": r[previous + "_sha256"]}
                    for r in files}
        require(study["images"][role] == expected, "image mismatch")


def registration(study):
    require(study["schema"] == 1 and study["same_boot"] is True and study["cpus"] == 8,
            "boot or affinity")
    require(study["graph"] == "derived-55-v1" and study["triples"] == 1253567798, "graph")
    require(study["sha256"]["registration"] == "77cf473ed2bad31730d1b56eed858ab6e21202ad0509aa6387be8ea049c56b1c"
            and study["sha256"]["final"] == "467023e93a30b6886a2c859a14215ff732b5411dde6b9b30a7c896582454bdb9",
            "registration or final seal")
    require(study["controls"] == dict(cache_mib=1024, threads=4, ready_timeout=320, request_timeout=62,
                                       worker_timeout=900, http_limit_mib=32), "worker limits")
    require(study["policy"] == dict(optimizer_statistics=False, memory_mib=1024, timeout_s=60, spill=True),
            "query policy")
    require(study["page_B"] == 4096 and set(study["images"]) == {"stock", "offsets"}, "image pair")
    for files in study["images"].values():
        require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp"}, "image files")
    require(set(study["enrollment"]) == set(SIZES), "cohort set")
    require(study["subsets"]["all"]["queries"] == 2658 and study["subsets"]["natural"]["queries"] == 482,
            "outside registration")
    for suite, size in SIZES.items():
        info = study["subsets"][suite]
        n = size * 144
        require(info["queries"] == size and info["with_mandatory"] == size - EXPOSURES[suite]["none"]
                and info["with_optional_only"] == 0, "membership")
        require(study["enrollment"][suite] == dict(planned=n, planned_workers=72, observed_workers=72,
                started=18, statuses={"ok": n}, verified=n, verified_arms=18, worker_timeouts=0,
                not_started=0, nonzero_services=0), "acceptance ledger")
    require(study["slots"] == sum(SIZES.values()) * 144 == LENGTHS["calls"], "coverage")
    require(study["files"]["used_B"] <= study["cap_B"] == 5 * 1024**3, "disk policy")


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
        require(usage <= sample["usage_usec"], "unit CPU time")
        require(all(sample[k] == 0 for k in ("low", "high", "max", "oom", "oom_kill", "oom_group_kill",
                                              "nr_throttled", "throttled_usec")), "unit events")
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
    require(min(w[k] for k in ("major_faults", "minor_faults", "inblock", "oublock", "user_us", "system_us")) >= 0,
            "child counters")
    launch = w["start_ns"]
    done = launch + w["elapsed_ns"]
    require(launch <= w["observed_ns"] < launch + w["ready_after_ns"] < done <= w["observer_end_ns"],
            "process chronology")
    require(0 < w["ready_after_ns"] < 320 * 10**9 and w["elapsed_ns"] < 900 * 10**9, "process limits")
    active, idle = ("stock", "offsets") if service["arm"] == "S" else ("offsets", "stock")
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
            require(call["drop_ns"] >= 0, "drop duration")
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
                yield suite, block, position, arm, lead


def check(study, table):
    registration(study)
    require({k: len(v) for k, v in table.items()} == LENGTHS, "table lengths")
    rosters, strata = {}, {suite: {} for suite in SIZES}
    scans, calls = iter(table["cache"]), iter(table["calls"])
    last = prior_bytes = 0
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
        prior_bytes = job["after_used_B"]
        memory(j, table["memory"][14*j:14*j + 14])
        previous, lower = None, job["start_ns"]
        for offset in range(4):
            worker = 4*j + offset
            api = lead if offset < 2 else next(x for x in APIS if x != lead)
            w = table["workers"][worker]
            role = worker, api, PHASES[offset % 2]
            previous, lower = process(study, job, w, role, scans, previous, lower)
            spent = sum(requests(job, w, table["passes"][2*worker + sweep], sweep, calls, rosters, strata)
                        for sweep in range(2))
            require(w["ready_after_ns"] + spent <= w["elapsed_ns"], "child wall budget")
    require(next(calls, None) is None and next(scans, None) is None, "trailing data")
    for suite, size in SIZES.items():
        require(rosters[suite, 0] == list(range(size)), "initial anonymous labels")
        require(Counter(strata[suite].values()) == EXPOSURES[suite], "exposure panel")
        for block in range(0, 6, 2):
            require(rosters[suite, block] == rosters[suite, block + 1][::-1], "roster reversal")
