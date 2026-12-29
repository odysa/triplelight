"""Reconstruct the registered design and component accounting from the redacted observations."""

from bisect import bisect_left, bisect_right
from collections import Counter
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PHASES = ("pilot", "diagnostic", "timed", "confirm")
APIS = ("rust", "http")
ARMS = ("lowlink", "gabow", "lowlink_off", "gabow_off")
ENABLED = ARMS[:2]
LABELS = dict(
    lowlink="Lowlink", gabow="Gabow", lowlink_off="Lowlink off", gabow_off="Gabow off"
)
PASSES = ("first", "repeat")
CASES = dict(target=235, c1=30, c2=46, c3=204)
BUDGETS = (1, 2, 4, 1024)
EXITS = dict(pilot=0, diagnostic=3, timed=3, confirm=0)
SIZES = dict(
    pilot=(4, 4, 4),
    diagnostic=(56, 56, 40),
    timed=(64, 128, 64),
    confirm=(48, 48, 48),
)
HDT = "f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5"
TYPED = "c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3"
BASE = "c70db09a0247c7dffbc7c144d10b157cda04bc6e"
ARCHIVE = "db1f74d5d73c3858252e398d8d404e1611b00d1a1164512554a654a526599d1f"
PINS = {
    "calls": "769baf47d0ad04bc18a174ac1a5a74cab8594e83745e42259d5a7791e913ecda",
    "workers": "eb95a6823a1a69020b9f23fa7951b0ccbbf1ddb1e7ef62e0fc3b9869759b0c5f",
    "traces": "14c2d8b4276f51db35e387d0970d8a84e22bf395a58dac874e01d07b2c65560c",
    "phases": "efb35b0aeff1e1d535573039747593a2fa91da216ce1faa4d8af40ef948d08a4",
}
HEADERS = dict(
    calls="phase unit block case api arm sample budget_mib status rows bytes failure_http native_ns wall_ns",
    workers="phase unit ready_ns resident_pages exit_code peak_rss_kib cgroup_peak_bytes user_us system_us major_faults minor_faults inblock oublock",
    traces=(
        "phase unit mode decision arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows "
        "id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes "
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
    for col in zip(*rows, strict=True):
        need(Counter(col) == Counter(ARMS * 2), "position imbalance")
    need(
        Counter(pair for row in rows for pair in zip(row, row[1:]))
        == Counter({edge: 2 for edge in permutations(ARMS, 2)}),
        "adjacency imbalance",
    )
    return rows


def schedule():
    timed = order()
    single = ("target", 1, ENABLED)
    conditions = [("target", b) for b in BUDGETS] + [
        (key, 1024) for key in CASES if key != "target"
    ]
    experiments = dict(
        pilot=[single],
        diagnostic=[
            (case, budget, timed[(2 * i) % len(timed)])
            for i, (case, budget) in enumerate(conditions)
        ],
        timed=[("target", 1024, row) for row in timed],
        confirm=[
            ("target", 1, ENABLED if i % 4 in (0, 3) else ENABLED[::-1])
            for i in range(12)
        ],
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


PAGE = 512


def paid(cap, active):
    """LP64 paged stack including its two hierarchical indexes and a header per possible page."""
    need(1 <= active <= cap, "active range")
    headers = 24 * ((cap + PAGE - 1) // PAGE)
    allocated = min(cap, PAGE * ((active + PAGE - 1) // PAGE))
    return 2 * hierarchy(cap) + headers + 8 * allocated


def bounds(n, active, charge, room):
    """Invert the observable charge, intersecting with the full-stack selection bound."""
    need(1 <= active <= n, "occupancy")
    candidates = range(active, n + 1)
    lo = bisect_left(candidates, charge, key=lambda cap: paid(cap, active))
    hi = min(
        bisect_right(candidates, charge, key=lambda cap: paid(cap, active)),
        bisect_right(candidates, room, key=lambda cap: paid(cap, cap)),
    )
    need(lo < hi, "impossible stack charge")
    return candidates[lo], candidates[hi - 1]


def sparse(arm, trace, limit):
    n, ids, stack = trace["candidates"], trace["id_bytes"], trace["stack_bytes"]
    active, depth, bucket = (
        trace[k] for k in ("active_peak", "depth_peak", "bucket_peak")
    )
    need(
        1 <= depth <= active <= min(n, depth + CASES["target"])
        and 1 <= bucket <= min(active, 64)
        and not trace["stack_full"],
        "traversal bounds",
    )
    buckets = (n + 63) // 64
    heads = (2 if arm == "lowlink" else 4) * buckets
    fixed = 2 * hierarchy(n) + heads
    need(trace["scc_bytes"] == fixed + stack, "layout or stack charge")
    room = limit - ids - fixed
    if arm == "lowlink":
        lo, rem = divmod(stack, SLOT)
        hi = lo
        need(
            not rem and active <= lo <= min(n, CEILING) and stack <= room,
            "lowlink slot charge",
        )
        need(limit != 1024 * MIB or lo == CEILING, "lowlink ceiling")
        details = dict(
            slot_bytes=SLOT,
            slots=lo,
            slot_ceiling=CEILING,
            unused_slots=lo - active,
            sufficient_depth=lo - CASES["target"],
            with_all_slots=ids + fixed + SLOT * CEILING,
            max_ids_full=limit - fixed - SLOT * CEILING,
            max_slots_without_other_charges=min(CEILING, n, room // SLOT),
            other_min=0 if lo == min(n, CEILING) else max(0, room - stack - SLOT + 1),
            other_max=room - stack,
        )
    else:
        need(arm == "gabow", "unknown membership layout")
        lo, hi = bounds(n, active, stack, room)
        need(limit != 1024 * MIB or hi == n, "Gabow capacity")
        details = dict(
            slot_bytes=8,
            paid_slot_count=min(lo, PAGE * ((active + PAGE - 1) // PAGE)),
            other_min=0 if hi == n else max(0, room - paid(hi + 1, hi + 1) + 1),
            other_max=room - paid(lo, lo),
        )
    return dict(
        buckets=buckets,
        bitmap_bytes=hierarchy(n),
        head_bytes=heads,
        fixed_bytes=fixed,
        capacity_min=lo,
        capacity_max=hi,
        active_peak=active,
        depth_peak=depth,
        bucket_peak=bucket,
        comparison_bound=bucket * trace["edge_seeks"],
        stack_full=trace["stack_full"],
        **details,
    )


def physical(job, trace):
    arm, limit = job["arm"], job["budget_mib"] * MIB
    fields = HEADERS["traces"].split()
    need(
        set(trace) == set(fields)
        and all(type(trace[k]) is int and 0 <= trace[k] < 2**64 for k in fields[4:]),
        "trace schema",
    )
    need(
        trace["mode"] == "sparse"
        and trace["arms"] == 2
        and trace["decision"] == "accepted",
        "strategy marker",
    )
    need(trace["rows"] == CASES["target"] and trace["domain_complete"] == 1, "staging")
    n, q = trace["candidates"], trace["scc_bytes"]
    count, fill, edge, reorder = (trace[k] for k in PROBES)
    need(
        n == N
        and not count
        and fill > 0
        and edge >= n
        and 0 < reorder <= CASES["target"],
        "target probes",
    )
    blocks = (n + 128) // 129
    directory = 40 << (blocks - 1).bit_length()
    ids, growth, out, peak = (
        trace[k]
        for k in ("id_bytes", "id_peak_bytes", "output_bytes", "component_peak_bytes")
    )
    need(
        directory <= ids <= directory + 8 * (n - blocks)
        and ids % 8 == growth % 8 == 0
        and max(ids, directory * 3 // 2)
        <= growth
        <= ids + max(1536, directory // 2 + 1024),
        "compressed column",
    )
    need(
        out == 32 * CASES["target"]
        and trace["fresh_bytes"] == hierarchy(n)
        and peak == max(growth, ids + q, ids + hierarchy(n) + out) <= limit,
        "component peak",
    )
    return dict(
        domain="full",
        candidates=n,
        decision=trace["decision"],
        id_bytes=ids,
        id_peak=growth,
        scc_bytes=q,
        stack_bytes=trace["stack_bytes"],
        output_bytes=out,
        subtotal=ids + q,
        component_peak=peak,
        **{k: trace[k] for k in PROBES},
        total_seeks=count + fill + edge + reorder,
        sparse=sparse(arm, trace, limit),
    )


def verify(table):
    jobs = list(schedule())
    expected, events = [], []
    for job in jobs:
        for sample in PASSES if job["phase"] == "timed" else ("trace",):
            expected.append(dict(job, sample=sample))
        if (
            job["phase"] != "timed"
            and job["arm"] in ENABLED
            and job["case"] == "target"
        ):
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
        else:
            need(
                (row["arm"] in ENABLED) == (row["status"] == "match"),
                "target or baseline outcome",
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
        shared = (
            "fill_seeks",
            "order_seeks",
            "id_bytes",
            "id_peak_bytes",
            "output_bytes",
            "fresh_bytes",
        )
        within_layout = ("edge_seeks", "active_peak", "depth_peak", "bucket_peak")
        for field in shared + within_layout:
            key = (job["api"], "both" if field in shared else job["arm"], field)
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
