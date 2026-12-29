"""Independent reduction of paired time sums. The private audit also checks the original row order."""

from collections import defaultdict
from hashlib import sha256
import json
from math import prod

from records import SIZES, SWEEPS, LEADS, ORDERS, require

ARMS = {"S": "stock", "O": "offsets", "R": "reuse"}
COMPARISONS = ("OS", "RO", "RS")
STATISTICS = ("p50", "p95", "p99")


def gm(ratios):
    values = tuple(ratios)
    return prod(values) ** (1 / len(values))


def ranks(sample):
    data = sorted(sample)
    return {f"p{q}": data[(len(data) * q - 1) // 100] for q in (50, 95, 99)}


def clock(call_sets):
    data = [item["elapsed_ns"] for block in range(6) for item in call_sets[block]]
    return dict(calls=len(data), sum_ns=sum(data), latency_ns=ranks(data), serial_qps=10**9 * len(data) / sum(data))


def process(workers, suite):
    require(len(workers) == 6, "process count")
    times = [w["elapsed_ns"] for w in workers]
    rss = [w["peak_rss_bytes"] for w in workers]
    return dict(processes=len(times), process_wall_ns=ranks(times),
                startup_ns=ranks(w["ready_after_ns"] for w in workers), rss_B=ranks(rss), max_rss_B=max(rss),
                cpu_s=sum(w["user_us"] + w["system_us"] for w in workers) / 10**6,
                major_faults=sum(w["major_faults"] for w in workers),
                minor_faults=sum(w["minor_faults"] for w in workers),
                lifecycle_qps=2 * SIZES[suite] * len(times) * 10**9 / sum(times))


def line(*values):
    return ("\t".join(map(str, values)) + "\n").encode("ascii")


def paired(cells, key, comparison, output, names=None):
    first, second = comparison
    prefix = (*key, ARMS[first], ARMS[second])
    totals, ratios, deltas = [], [], []
    changes = defaultdict(int)
    controls = defaultdict(list)
    by_lead, by_position = defaultdict(list), defaultdict(list)
    for block, (lead, order) in enumerate(zip(LEADS, ORDERS, strict=True)):
        sums = defaultdict(lambda: [0, 0])
        x, y = 0, 0
        for i, (a, b) in enumerate(zip(cells[first][block], cells[second][block], strict=True)):
            require((a["label"], a["exposure"]) == (b["label"], b["exposure"]), "unpaired observation")
            label = a["label"]
            if names is not None:
                label = names[key[0]][label]
            u, v = a["elapsed_ns"], b["elapsed_ns"]
            x += u
            y += v
            changes[label] += u - v
            deltas.append(u - v)
            subtotal = sums[a["exposure"]]
            subtotal[0] += u
            subtotal[1] += v
            output.extend(line(*prefix, block, lead, i, label, u, v, u - v))
        for exposure, (u, v) in sums.items():
            controls[exposure].append(u / v)
        totals.append(dict(block=block, candidate_ns=x, control_ns=y, ratio=x / y))
        ratios.append(x / y)
        by_lead[lead].append(x / y)
        position = "earlier" if order.index(first) < order.index(second) else "later"
        by_position[position].append(x / y)
    leave_out = [gm(ratios[:i] + ratios[i+1:]) for i in range(6)]
    losses = sorted(((k, v) for k, v in changes.items() if v > 0), key=lambda p: (-p[1], p[0]))
    main = dict(blocks=totals, balanced_time_ratio=gm(ratios), slower_blocks=sum(r > 1 for r in ratios),
                reverse_pair_ratios=[gm(ratios[j:j+2]) for j in (0, 2, 4)],
                leave_one_block_range=[min(leave_out), max(leave_out)],
                by_leading_api={k: gm(v) for k, v in by_lead.items()},
                slower_calls=sum(d > 0 for d in deltas), faster_calls=sum(d < 0 for d in deltas),
                ties=deltas.count(0), slower_cases=len(losses), worst_case_total_delta_ns=losses[:10])
    checks = dict(by_exposure={k: gm(v) for k, v in controls.items()},
                  by_arm_position={k: gm(v) for k, v in by_position.items()},
                  total_delta_by_label_ns=dict(changes))
    return main, checks


def reduce(table, names=None):
    workers = defaultdict(lambda: defaultdict(list))
    calls = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    peaks = defaultdict(list)
    for service in table["services"]:
        j = service["job"]
        arm, suite = service["arm"], service["suite"]
        peaks[suite + "/" + ARMS[arm]].append(table["memory"][j*14+13]["peak_B"])
        for worker in table["workers"][4*j:4*j+4]:
            key = suite, worker["condition"], worker["api"]
            workers[key][arm].append(worker)
    for r in table["calls"]:
        w = table["workers"][r["worker"]]
        s = table["services"][w["job"]]
        key = s["suite"], w["condition"], w["api"], SWEEPS[r["sweep"]]
        calls[key][s["arm"]][s["block"]].append(r)
    require(len(calls) == 16 and len(workers) == 8, "cell coverage")
    pairs = bytearray(line("suite", "condition", "api", "pass", "candidate", "control", "block", "first_api",
                           "ordinal", "id" if names is not None else "label", "candidate_ns", "control_ns", "delta_ns"))
    observations, diagnostics = {}, {}
    for key, cells in sorted(calls.items()):
        rates = {mode: clock(cells[arm]) for arm, mode in ARMS.items()}
        contrasts = {}
        for comparison in COMPARISONS:
            a, b = map(ARMS.get, comparison)
            main, checks = paired(cells, key, comparison, pairs, names)
            main["pooled_latency_ratios"] = {p: rates[a]["latency_ns"][p] / rates[b]["latency_ns"][p]
                                              for p in STATISTICS}
            contrasts[a + "/" + b] = main
            diagnostics["/".join((*key, comparison))] = checks
        observations["/".join(key)] = dict(by_mode=rates, contrasts=contrasts)
    processes = {"/".join(key): {name: process(group[arm], key[0]) for arm, name in ARMS.items()}
                 for key, group in workers.items()}
    registered = dict(observations=observations, processes=processes,
                      unit_memory_peak_B={k: max(v) for k, v in peaks.items()},
                      pairs_sha256=sha256(pairs).hexdigest())
    return registered, diagnostics, bytes(pairs)


def serialize(value):
    """Use nine significant digits for rates and ratios, keeping integer counters exact."""
    def canonical(node):
        if isinstance(node, float):
            return float(format(node, ".9g"))
        if isinstance(node, dict):
            return {str(k): canonical(v) for k, v in node.items()}
        if isinstance(node, (tuple, list)):
            return [canonical(v) for v in node]
        return node

    return (json.dumps(canonical(value), indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
