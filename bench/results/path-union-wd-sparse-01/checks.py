"""Reconstruct the registered design and component accounting from the redacted observations."""

from collections import Counter
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PHASES = ("pilot", "diagnostic", "timed", "confirm")
APIS = ("rust", "http")
ARMS = ("off", "raw", "dense", "sparse")
LABELS = dict(off="Off", raw="Raw", dense="Dense", sparse="Sparse")
PASSES = ("first", "repeat")
CASES = dict(target=235, c1=30, c2=46, c3=204)
BUDGETS = (1, 2, 4, 1024)
EXITS = dict(pilot=0, diagnostic=3, timed=3, confirm=0)
SIZES = dict(
    pilot=(2, 2, 2),
    diagnostic=(56, 56, 42),
    timed=(128, 256, 192),
    confirm=(24, 24, 24),
)
HDT = "f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5"
TYPED = "c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3"
BASE = "c70db09a0247c7dffbc7c144d10b157cda04bc6e"
ARCHIVE = "db1f74d5d73c3858252e398d8d404e1611b00d1a1164512554a654a526599d1f"
DIFF = "4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935"
CHANGES = "56aed4f22553ad77f81120b6d0099081433c3abaaa80aa86405f8151cc0dfbe3"
PINS = {
    "calls": "0db9b4b6e1f73dd94be531878c0afa4901eaae7be3cfb39985f852860b814fbf",
    "workers": "8a6e227df6c71b1420416f8a37c69a0a08cdeb265a1a4b218e240c1dda421b7b",
    "traces": "064f26676c9f33af73f98ee98ceaecd9174ec5b957ca469e1e34442681e4b0c4",
    "phases": "f63de9dcbd7b45ae08fb4deac651b374aee74207c8258c1f39af03493d32bbd2",
}
HEADERS = dict(
    calls="phase unit block case api arm sample budget_mib status rows bytes failure_http native_ns wall_ns",
    workers="phase unit ready_ns resident_pages exit_code peak_rss_kib cgroup_peak_bytes user_us system_us major_faults minor_faults inblock oublock",
    traces=(
        "phase unit mode decision arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows "
        "id_capacity id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes "
        "domain_complete active_peak depth_peak bucket_peak stack_full"
    ),
    phases="phase workers assigned matches memory_limits accepted declined blocked acquisition_exit audit_exit",
)
WORD = set("phase case api arm sample status mode decision".split())
PROBES = ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks")
N = 179616
MIB = 1 << 20
SLOT = 14
CEILING = 65535


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def decode(name, payload):
    lines = payload.decode("ascii").split("\n")
    need(lines[-1] == "" and lines[0] == HEADERS[name].replace(" ", "\t"), "schema")
    keys = HEADERS[name].split()
    for row in lines[1:-1]:
        values = {}
        for k, v in zip(keys, row.split("\t"), strict=True):
            if k in WORD:
                need(re.fullmatch(r"[A-Za-z0-9_]+", v), "text token")
                values[k] = v
            elif v == "-":
                values[k] = None
            else:
                n = int(v)
                need(
                    str(n) == v and (-15 if k == "exit_code" else 0) <= n < 2**64,
                    "integer",
                )
                values[k] = n
        yield values


def read():
    result = {}
    for name, pin in PINS.items():
        raw = (HERE / "data" / (name + ".tsv")).read_bytes()
        need(sha256(raw).hexdigest() == pin, "observation commitment")
        result[name] = list(decode(name, raw))
    return result


def order():
    rows = []
    for i in range(4):
        row = tuple(ARMS[(i + j) % 4] for j in (0, 1, -1, 2))
        rows.extend([row, row[::-1]])
    rows *= 2
    for col in zip(*rows, strict=True):
        need(Counter(col) == Counter(ARMS * 4), "position imbalance")
    need(
        Counter(pair for row in rows for pair in zip(row, row[1:]))
        == Counter({edge: 4 for edge in permutations(ARMS, 2)}),
        "adjacency imbalance",
    )
    return rows


def schedule():
    timed = order()
    single = ("target", 1, ("sparse",))
    conditions = [("target", b) for b in BUDGETS] + [
        (key, 1024) for key in CASES if key != "target"
    ]
    experiments = dict(
        pilot=[single],
        diagnostic=[
            (case, budget, timed[2 * i]) for i, (case, budget) in enumerate(conditions)
        ],
        timed=[("target", 1024, row) for row in timed],
        confirm=[single] * 12,
    )
    for phase in PHASES:
        seq = 0
        for i, (case, budget, row) in enumerate(experiments[phase], 1):
            for api in APIS if i % 2 else APIS[::-1]:
                for arm in row if api == "rust" else row[::-1]:
                    seq += 1
                    yield dict(
                        phase=phase,
                        unit=seq,
                        block=i if phase in ("timed", "confirm") else 0,
                        case=case,
                        api=api,
                        arm=arm,
                        budget_mib=budget,
                    )


def service_key(row):
    return row["phase"], row["unit"]


def hierarchy(n):
    need(n > 0, "empty domain")
    words = 0
    while True:
        n = (n + 63) // 64
        words += n
        if n == 1:
            return words * 8


def sparse(trace, limit):
    """Infer only what a successful reservation and the observed traversal imply."""
    n, ids = trace["candidates"], trace["id_bytes"]
    active, depth, bucket = (
        trace[k] for k in ("active_peak", "depth_peak", "bucket_peak")
    )
    slots, rem = divmod(trace["stack_bytes"], SLOT)
    buckets = (n + 63) // 64
    fixed = 2 * hierarchy(n) + 2 * buckets
    need(
        not rem
        and 1 <= slots <= min(n, CEILING)
        and trace["scc_bytes"] == fixed + SLOT * slots,
        "slot charge",
    )
    need(
        1 <= depth <= active <= min(slots, depth + CASES["target"])
        and 1 <= bucket <= min(active, 64),
        "occupancy",
    )
    need(
        trace["stack_full"] == 0 and trace["decision"] == "accepted", "stack completion"
    )
    need(limit != 1024 * MIB or slots == CEILING, "full reservation")
    residual = limit - ids - fixed - SLOT * slots
    need(residual >= 0, "reservation overrun")
    return dict(
        buckets=buckets,
        bitmap_bytes=hierarchy(n),
        head_bytes=2 * buckets,
        fixed_bytes=fixed,
        slot_bytes=SLOT,
        slots=slots,
        slot_ceiling=CEILING,
        unused_slots=slots - active,
        active_peak=active,
        depth_peak=depth,
        bucket_peak=bucket,
        comparison_bound=bucket * trace["edge_seeks"],
        sufficient_depth=slots - CASES["target"],
        stack_full=trace["stack_full"],
        with_all_slots=ids + fixed + SLOT * CEILING,
        max_ids_full=limit - fixed - SLOT * CEILING,
        max_slots_without_other_charges=min(CEILING, n, (limit - ids - fixed) // SLOT),
        other_min=0 if slots == CEILING else max(0, residual - SLOT + 1),
        other_max=residual,
    )


def physical(job, trace):
    """The operator scope is separate from the worker, the cgroup and query completion."""
    arm, limit = job["arm"], job["budget_mib"] * MIB
    need(trace["mode"] == arm and trace["arms"] == 2, "strategy marker")
    need(trace["decision"] in ("accepted", "declined"), "admission")
    yes = trace["decision"] == "accepted"
    need(trace["rows"] == (CASES["target"] if yes else 0), "staged rows")
    extra = HEADERS["traces"].split()[12:]
    fields = {"fresh_bytes", "stack_bytes", "domain_complete"}
    if arm == "raw":
        fields.add("id_capacity")
    else:
        fields.update(
            ("id_bytes", "id_peak_bytes", "output_bytes", "component_peak_bytes")
        )
    if arm == "sparse":
        fields.update(("active_peak", "depth_peak", "bucket_peak", "stack_full"))
    need({k for k in extra if trace[k] is not None} == fields, "mode-specific counters")
    n, q = trace["candidates"], trace["scc_bytes"]
    count, fill, edge, reorder = (trace[k] for k in PROBES)
    need(
        all(type(x) is int and x >= 0 for x in (n, q, count, fill, edge, reorder)),
        "probe types",
    )
    complete = trace["domain_complete"]
    need(
        0 < n <= N
        and complete in (0, 1)
        and (not complete or n == N)
        and (complete or not q),
        "candidate domain",
    )
    need(n <= limit // (12 if arm == "raw" else 4) + 1 - complete, "collection ceiling")
    need(count or fill, "missing collection")
    need(
        (yes and complete and q > 0 and edge >= N and fill > 0 and reorder == 235)
        or (not yes and not (q or edge or reorder)),
        "observed admission shape",
    )
    growth = out = peak = None
    if arm == "raw":
        slots = trace["id_capacity"]
        ids = slots * 8
        need(
            0 < slots <= n * (1 + complete) and (not q or slots >= n), "raw allocation"
        )
        need(
            (complete and not count and slots == n)
            or (not complete and count and not fill and slots < n),
            "prefix census or complete collection",
        )
    else:
        ids, growth, out, peak = (
            trace[k]
            for k in (
                "id_bytes",
                "id_peak_bytes",
                "output_bytes",
                "component_peak_bytes",
            )
        )
        blocks = (n + 128) // 129
        directory = 40 << (blocks - 1).bit_length()
        need(
            complete and not count and directory <= ids <= directory + 8 * (n - blocks),
            "column alignment",
        )
        need(
            ids % 8 == growth % 8 == 0
            and max(ids, directory * 3 // 2)
            <= growth
            <= ids + max(1536, directory // 2 + 1024),
            "column growth",
        )
        need(
            out == (32 * 235 if yes else 0)
            and peak == max(growth, ids + q, ids + trace["fresh_bytes"] + out) <= limit,
            "peak components",
        )
    stack, h = trace["stack_bytes"], trace["fresh_bytes"]
    need(
        ids + q <= limit and h == (hierarchy(n) if q else 0), "search or bitmap charge"
    )
    if arm != "sparse":
        need(
            stack % 4 == 0
            and (16 <= stack <= 16 * n if q else stack == 0)
            and q == (4 * n + h + stack if q else 0),
            "dense state and stack",
        )
    return dict(
        domain="full" if complete else "prefix",
        candidates=n,
        decision=trace["decision"],
        id_bytes=ids,
        id_peak=growth,
        scc_bytes=q,
        stack_bytes=stack,
        output_bytes=out,
        subtotal=ids + q if q else None,
        component_peak=peak,
        **{k: trace[k] for k in PROBES},
        total_seeks=count + fill + edge + reorder,
        sparse=sparse(trace, limit) if arm == "sparse" else None,
    )


def verify(table):
    jobs = list(schedule())
    expected, events = [], []
    for job in jobs:
        for sample in PASSES if job["phase"] == "timed" else ("trace",):
            expected.append(dict(job, sample=sample))
        if job["phase"] != "timed" and job["arm"] != "off" and job["case"] == "target":
            events.append(job)
    workers, calls, traces = (table[k] for k in ("workers", "calls", "traces"))
    need(
        list(map(service_key, workers)) == list(map(service_key, jobs)),
        "worker schedule",
    )
    need(
        list(map(service_key, traces)) == list(map(service_key, events)),
        "activation coverage",
    )
    expanded = []
    for row, job in zip(workers, jobs, strict=True):
        need(row["exit_code"] == (0 if job["api"] == "rust" else -15), "exit status")
        need(
            all(type(v) is int for key, v in row.items() if key != "phase"),
            "worker counter",
        )
        need(
            0 < row["ready_ns"] <= 300_000_000_000
            and row["resident_pages"] > 0
            and 0 < row["cgroup_peak_bytes"] <= 12 * 1024 * MIB
            and row["peak_rss_kib"] > 0,
            "memory or startup",
        )
        expanded.append(dict(job, **{k: v for k, v in row.items() if k not in job}))
    by_call = {}
    for row, wanted in zip(calls, expected, strict=True):
        need(all(row[k] == v for k, v in wanted.items()), "slot assignment")
        need(0 < row["native_ns"] <= row["wall_ns"] <= 62_000_000_000, "clocks")
        if row["status"] == "match":
            need(
                row["rows"] == CASES[row["case"]]
                and 0 < row["bytes"] <= 32 * MIB
                and row["failure_http"] is None,
                "answer metadata",
            )
        else:
            need(
                row["status"] == "memory_limit"
                and row["rows"] is row["bytes"] is None
                and row["failure_http"] == (503 if row["api"] == "http" else None),
                "refusal",
            )
        if row["case"] != "target":
            need(row["status"] == "match", "unmatched control")
        elif row["phase"] == "timed" or row["arm"] == "off":
            need(
                (row["arm"] == "off") == (row["status"] == "memory_limit"),
                "observed timed cohort or baseline",
            )
        by_call[(*service_key(row), row["sample"])] = row
    probes = []
    invariants = {}
    for event, job in zip(traces, events, strict=True):
        facts = physical(job, event)
        call = by_call[(*service_key(job), "trace")]
        accepted = facts["decision"] == "accepted"
        need(
            accepted == (call["status"] == "match"),
            "observed admission and answer pairing",
        )
        if accepted:
            fixed = ["fill_seeks", "edge_seeks", "order_seeks"]
            if job["arm"] != "raw":
                fixed.extend(("id_bytes", "id_peak_bytes", "output_bytes"))
            if job["arm"] == "sparse":
                fixed.extend(("active_peak", "depth_peak", "bucket_peak"))
            for field in fixed:
                key = (job["api"], field)
                need(
                    invariants.setdefault(key, event[field]) == event[field],
                    "accepted work differs",
                )
        probes.append(dict(job, **facts))
    for phase, report in zip(PHASES, table["phases"], strict=True):
        counts = Counter(r["status"] for r in calls if r["phase"] == phase)
        states = Counter(t["decision"] for t in traces if t["phase"] == phase)
        services = sum(w["phase"] == phase for w in workers)
        need(
            (services, sum(counts.values()), counts["match"]) == SIZES[phase],
            "phase census",
        )
        need(
            report
            == dict(
                phase=phase,
                workers=services,
                assigned=sum(counts.values()),
                matches=counts["match"],
                memory_limits=counts["memory_limit"],
                accepted=states["accepted"],
                declined=states["declined"],
                blocked=0,
                acquisition_exit=0,
                audit_exit=EXITS[phase],
            ),
            "audit totals",
        )
    return expanded, probes
