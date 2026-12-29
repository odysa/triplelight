"""Public projections of a closed trial. Check the schedule and aggregate receipts."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORTS = {
    "pilot": "76c593da57ec488072cc1b6f2644775a67c311d39847daf60024d5b794d7dd1f",
    "diagnostic": "19f41618737a989524ef2f74dff371540835af4db9cdd560c493c398d394126b",
    "timed": "152f4b3a1b6d7ade5ac8df45fa9ab0daa98ba0816f62fa4fe3d18a7a49b44a40",
}
TYPED = "c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3"
ROWS = {"T": 235, "A": 30, "B": 46, "D": 204}
ARMS = "SUPC"
API = {"ids": "Rust IDs", "http": "HTTP"}
ORDERS = ("SUCP", "UPSC", "PCUS", "CSPU")
MODES = {"P": "packed", "C": "compact"}
BUDGET = 1 << 30
PROBES = ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks")
HEADERS = {
    "calls": "phase unit block case api arm sample status rows bytes http_failure native_ns wall_ns",
    "workers": ("phase unit ready_ns resident_after_pages exit_code peak_rss_kib cgroup_peak_bytes "
                "user_us system_us major_faults minor_faults inblock oublock"),
    "traces": "phase unit mode status arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows",
}
TEXT = {"phase", "case", "api", "arm", "sample", "status", "mode"}
FILES = {"README.md", "RESULTS.md", "completion.svg", "checks.py", "verify.py", "render.py",
         "tests.py", "data/reports.json", *("data/"+name+".tsv" for name in HEADERS)}


def require(ok, what):
    if not ok:
        raise ValueError(what)


def source(folder):
    expected = "case\trows\n" + "".join(f"{q}\t{n}\n" for q, n in ROWS.items())
    require((folder/"answers.tsv").read_bytes() == expected.encode("ascii"), "source cardinalities")
    require((folder/"answers.sha256").read_bytes() == (TYPED+"\n").encode("ascii"), "typed commitment")


def manifest():
    seen = set()
    for line in (HERE/"SHA256SUMS").read_text("ascii").splitlines():
        digest, name = line.split("  ", 1)
        require(name in FILES and name not in seen, "manifest inventory")
        path = HERE/name
        require(path.resolve() == path and sha256(path.read_bytes()).hexdigest() == digest, "changed "+name)
        seen.add(name)
    require(seen == FILES, "manifest coverage")
    require({f"data/{p.name}" for p in (HERE/"data").iterdir()} ==
            {p for p in FILES if p.startswith("data/")}, "data inventory")


def parse(key, text):
    if key in TEXT:
        return text
    if text == "-":
        require(key in ("rows", "bytes", "http_failure"), "missing field")
        return None
    value = int(text)
    require(str(value) == text and (value >= 0 or key == "exit_code"), "numeric field")
    return value


def read():
    table = {}
    for name, header in HEADERS.items():
        keys = header.split()
        rows = []
        with (HERE/"data"/(name+".tsv")).open(encoding="ascii", newline="") as stream:
            require(next(stream, "") == "\t".join(keys)+"\n", "TSV header")
            for line in stream:
                require(line.endswith("\n") and len(line) < 1024, "line framing")
                rows.append({k: parse(k, v) for k, v in zip(keys, line[:-1].split("\t"), strict=True)})
        table[name] = rows
    raw = (HERE/"data"/"reports.json").read_bytes()
    reports = json.loads(raw)
    require((json.dumps(reports, sort_keys=True, indent=2)+"\n").encode() == raw, "report syntax")
    table["reports"] = reports
    return table


def schedule():
    """Case order follows the same four rotations as the ID treatment sequence."""
    aliases = dict(zip(ARMS, ROWS, strict=True))
    for phase in REPORTS:
        unit = 0
        blocks = (1, 2, 3, 4) if phase == "timed" else (0,)
        for block in blocks:
            if block:
                arms = ORDERS[block-1]
                cases = [aliases[a] for a in arms]
            elif phase == "diagnostic":
                arms, cases = "PCSU", list(ROWS)
            else:
                arms, cases = "C", ["T"]
            for i, case in enumerate(cases):
                order = list(API) if (block+i) % 2 else list(reversed(API))
                for api in order:
                    for arm in arms if api == "ids" else arms[::-1]:
                        unit += 1
                        yield dict(phase=phase, unit=unit, block=block, case=case, api=api, arm=arm)


def worker(row, job):
    require((row["phase"], row["unit"]) == (job["phase"], job["unit"]), "worker order")
    require(row["exit_code"] in ((0,) if job["api"] == "ids" else (0, -15)), "worker exit")
    require(0 < row["ready_ns"] <= 300_000_000_000 and row["resident_after_pages"] > 0, "launch")
    require(row["peak_rss_kib"] > 0 and row["cgroup_peak_bytes"] > 0, "measured peaks")


def call(row, job, sample):
    require(all(row[k] == v for k, v in job.items()) and row["sample"] == sample, "assignment")
    require(0 < row["native_ns"] <= row["wall_ns"], "clock order")
    if row["status"] == "match":
        require(row["rows"] == ROWS[job["case"]] and row["http_failure"] is None
                and row["bytes"] is not None and 0 < row["bytes"] <= 32 << 20, "graded response")
    else:
        require(row["status"] == "memory_limit" and row["rows"] is row["bytes"] is None,
                "failure with answer credit")
        require(row["http_failure"] == (503 if job["api"] == "http" else None), "HTTP failure")


def trace(row, job, response):
    require((row["phase"], row["unit"]) == (job["phase"], job["unit"]), "trace assignment")
    require(row["mode"] == MODES[job["arm"]] and row["status"] == "accepted"
            and row["arms"] == 2, "strategy activation")
    n = row["candidates"]
    require(row["rows"] == response["rows"] == ROWS["T"] <= n <= 33_580_954, "trace domain")
    require(row["scc_bytes"] == n * (28 if job["arm"] == "P" else 20)
            and row["scc_bytes"] + 8*n <= BUDGET, "scratch charge")
    require(row["count_seeks"] == row["fill_seeks"] and min(row[k] for k in PROBES) > 0, "probe counts")


def validate(table):
    reports = table["reports"]
    require(set(reports) == set(REPORTS) and len({r["pin"] for r in reports.values()}) == 1,
            "common registration")
    for phase, digest in REPORTS.items():
        canonical = json.dumps(reports[phase], sort_keys=True, separators=(",", ":"))+"\n"
        require(sha256(canonical.encode()).hexdigest() == digest, "private report commitment")
    require([len(table[k]) for k in HEADERS] == [290, 162, 6], "trial coverage")
    calls = iter(table["calls"])
    traces = iter(table["traces"])
    outcomes = {p: Counter() for p in REPORTS}
    activations = {p: Counter() for p in REPORTS}
    services = Counter()
    for job, row in zip(schedule(), table["workers"], strict=True):
        phase = job["phase"]
        services[phase] += 1
        worker(row, job)
        for sample in (("cold", "repeat") if phase == "timed" else ("trace",)):
            r = next(calls)
            call(r, job, sample)
            outcomes[phase][r["status"]] += 1
            if sample == "trace" and job["case"] == "T" and job["arm"] in MODES:
                event = next(traces)
                trace(event, job, r)
                activations[phase][event["status"]] += 1
    require(next(calls, None) is next(traces, None) is None, "extra rows")
    for phase, report in reports.items():
        require(report["complete"] is True and not report["issues"] and report["phase"] == phase,
                "structural audit")
        require(services[phase] == report["services"] and outcomes[phase].total() == report["assigned"]
                and dict(outcomes[phase]) == report["outcomes"]
                and dict(activations[phase]) == report["target_trace"], "census mismatch")


def registered(calls):
    """Reproduce the numeric fingerprint of the registered auditor before presentation filters."""
    from itertools import combinations
    from statistics import geometric_mean

    groups = {}
    for row in calls:
        if row["phase"] == "timed":
            key = (row["api"], row["case"], row["sample"])
            groups.setdefault(key, {}).setdefault(row["arm"], []).append(row)
    cells, ratios = [], []
    for key, arms in groups.items():
        eligible = {}
        for a, rows in arms.items():
            outcomes = dict(Counter(r["status"] for r in rows))
            times = []
            if outcomes == {"match": 4}:
                for field in ("native_ns", "wall_ns"):
                    values = [r[field] for r in rows]
                    ordered = sorted(values)
                    rate = format(4e9/sum(values), ".10g")
                    # Nearest ranks 95 and 99 are both the maximum of four.
                    times.append([field, values, ordered[1], ordered[3], ordered[3], rate])
                    eligible[a, field] = values
            cells.append([*key, a, outcomes, times])
        for b, a in combinations(ARMS, 2):
            for field in ("native_ns", "wall_ns"):
                if (a, field) in eligible and (b, field) in eligible:
                    values = [x/y for x, y in zip(eligible[a, field], eligible[b, field], strict=True)]
                    ratios.append([*key, a, b, field, [format(v, ".10g") for v in values],
                                   format(geometric_mean(values), ".10g"), sum(v > 1 for v in values)])
    canonical = json.dumps([sorted(cells), sorted(ratios)], sort_keys=True, separators=(",", ":"))+"\n"
    require(len(cells) == 64 and len(ratios) == 152 and sha256(canonical.encode()).hexdigest() ==
            "e53aeb551849d3c940888610c5d987e324dde1e85c19c1d3f55fa4e6505779cd",
            "registered numeric projection")
