"""Render every preregistered cell and the post hoc controls from the receipts."""

from collections import defaultdict

from metrics import ARMS, COMPARISONS, STATISTICS, gm
from records import APIS, PHASES, SIZES, SWEEPS


def table(out, heading, rows):
    out.append("| " + " | ".join(heading) + " |")
    out.append("|" + "---|" * len(heading))
    out.extend("| " + " | ".join(map(str, row)) + " |" for row in rows)
    out.append("")


def fmt(values):
    return " / ".join(f"{n:.4f}" for n in values)


def points(record):
    return fmt(record[k] / 10**6 for k in STATISTICS)


def requests(out, suite, report, diagnostics):
    cells, effects, order, checks = [], [], [], []
    for phase in PHASES:
        for api in APIS:
            for sweep in SWEEPS:
                key = "/".join((suite, phase, api, sweep))
                label = key.split("/", 1)[1].replace("/", " ")
                group = report["observations"][key]
                for arm, name in ARMS.items():
                    data = group["by_mode"][name]
                    cells.append((label, arm, data["calls"], points(data["latency_ns"]),
                                  f'{data["sum_ns"] / 10**9:.4f}', f'{data["serial_qps"]:.3f}'))
                for code in COMPARISONS:
                    comparison = "/".join(code)
                    effect = group["contrasts"]["/".join(ARMS[k] for k in code)]
                    extra = diagnostics[key + "/" + code]
                    calls = " / ".join(str(effect[k]) for k in ("slower_calls", "ties", "faster_calls"))
                    tails = fmt(effect["pooled_latency_ratios"][p] for p in STATISTICS)
                    effects.append((label, comparison, f'{effect["balanced_time_ratio"]:.4f}', tails,
                                    effect["slower_blocks"], calls, effect["slower_cases"]))
                    lead = fmt(effect["by_leading_api"][a] for a in APIS)
                    order.append((label, comparison, fmt(effect["reverse_pair_ratios"]), lead,
                                  fmt(effect["leave_one_block_range"])))
                    controls = fmt(extra["by_exposure"][ex] for ex in ("none", "short", "long"))
                    position = fmt(extra["by_arm_position"][p] for p in ("earlier", "later"))
                    worst = effect["worst_case_total_delta_ns"]
                    loss = f'{worst[0][0]} (+{worst[0][1] / 10**6:.4f})' if worst else "none"
                    checks.append((label, comparison, controls, position, loss))
    out.extend(["### Request clocks", ""])
    table(out, ("Process, API, pass", "Arm", "Calls", "p50 / p95 / p99 ms", "Total s", "Serial QPS"), cells)
    out.extend(["### Matched contrasts", "",
                "Ratios above one indicate more time. Block losses count slower total times. "
                "Case losses sum the six signed time differences for each anonymous label before counting positive sums.",
                ""])
    table(out, ("Process, API, pass", "Ratio", "GM", "p50 / p95 / p99 ratios", "Blocks lost",
                "Calls slower / tied / faster", "Cases lost"), effects)
    out.extend(["### Reversal and omission checks", "",
                "Pair means follow blocks 0–1, 2–3, 4–5. Leading API means compare the three blocks per lead. "
                "The omission range drops one whole block at a time.", ""])
    table(out, ("Process, API, pass", "Ratio", "Pair means", "Embedded / HTTP lead", "Omit one, min / max"),
          order)
    out.extend(["### Exploratory checks and worst regressions", "",
                "Exposure groups use written predicate–object terms and historical posting bounds. "
                "The position split uses whether the numerator arm ran before or after the denominator arm. "
                "The last column reports the largest increase in six-block total time.", ""])
    table(out, ("Process, API, pass", "Ratio", "None / short / long", "Earlier / later", "Label (+ms)"),
          checks)


def shares(out, suite, raw):
    totals = defaultdict(lambda: [0, 0])
    for row in raw["calls"]:
        w = raw["workers"][row["worker"]]
        s = raw["services"][w["job"]]
        if s["suite"] == suite:
            key = w["condition"], w["api"], row["sweep"], s["arm"], s["block"]
            pair = totals[key]
            pair[0] += row["elapsed_ns"] if row["exposure"] == "none" else 0
            pair[1] += row["elapsed_ns"]
    out.extend(["### Time spent on cases with no written direct POS", "",
                "Each range gives the smallest and largest share across the six full passes of the indicated "
                "type. The last column gives a conditional lower bound on the time ratio if only "
                "directly exposed requests could improve, with all other times fixed. It takes the "
                "geometric mean of the six shares separately for each arm. These are exploratory bounds.", ""])
    rows = []
    for phase in PHASES:
        for api in APIS:
            for i, sweep in enumerate(SWEEPS):
                ranges, floors = [], []
                for arm in ARMS:
                    ns = [totals[phase, api, i, arm, block] for block in range(6)]
                    ratios = [control / total for control, total in ns]
                    ranges.append(f"{100 * min(ratios):.3f}–{100 * max(ratios):.3f}")
                    floors.append(gm(ratios))
                rows.append((f"{phase} {api} {sweep}", *ranges, fmt(floors)))
    table(out, ("Process, API, pass", "S %", "O %", "R %", "Floors S / O / R"), rows)


def lifecycle(out, suite, report, raw):
    services = defaultdict(list)
    rss = []
    for service in raw["services"]:
        if service["suite"] == suite:
            services[service["arm"]].append(service)
    for phase in PHASES:
        for api in APIS:
            key = "/".join((suite, phase, api))
            for arm, name in ARMS.items():
                row = report["processes"][key][name]
                rss.append((phase, api, arm, points(row["startup_ns"]), points(row["process_wall_ns"]),
                            f'{row["max_rss_B"] / 1024**2:.2f}', f'{row["lifecycle_qps"]:.3f}'))
    out.extend(["### Process lifecycle", "",
                "Each row contains six processes, each executing two complete passes. "
                "Both the p95 and p99 select the maximum at this sample size. "
                "Readiness is inside wall time. RSS is the child peak from the operating system.", ""])
    table(out, ("Start", "API", "Arm", "Ready p50 / p95 / p99 ms", "Wall p50 / p95 / p99 ms", "Max RSS MiB",
                "Lifecycle QPS"), rss)
    units = []
    for arm, name in ARMS.items():
        jobs = services[arm]
        inside = sum(j["end_ns"] - j["start_ns"] for j in jobs)
        outer = sum(j["receipt_ns"] - j["submit_ns"] for j in jobs)
        peak = report["unit_memory_peak_B"][suite + "/" + name]
        units.append((arm, len(jobs), f"{inside / 10**9:.3f}", f"{outer / 10**9:.3f}", f"{peak:,}"))
    out.extend(["### Service scope", "",
                "The inner sum includes cache preparation and all four processes per service. "
                "The outer sum runs from the launch record to the receipt, including the surrounding checks. "
                "The memory column takes the maximum of the service peaks and can include file cache.", ""])
    table(out, ("Arm", "Services", "Inner sum s", "Outer sum s", "Peak bytes"), units)


def pages(out, study, raw):
    scans = {r["worker"]: r for r in raw["cache"] if r["step"] == "before"}
    out.extend(["## File residency at reopen", "",
                "Minima and maxima across the six reopen scans in each row, in percent of each file’s pages. "
                "Each active manifest had one page. All 72 prelaunch cold scans and their 72 preceding readbacks "
                "showed zero resident pages on both images. All 72 reopen scans showed zero on the idle image. "
                "Gap is from the preceding child’s exit observation to worker start, including cache surveys.", ""])
    cols = ("MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp")
    rows = []
    for suite in SIZES:
        for api in APIS:
            for arm in ARMS:
                workers = []
                for w in raw["workers"]:
                    s = raw["services"][w["job"]]
                    if (s["suite"], s["arm"], w["api"], w["condition"]) == (suite, arm, api, "reopen"):
                        workers.append(w)
                image = "stock" if arm == "S" else "offsets"
                cells = []
                for name in cols:
                    pages = (study["images"][image][name]["bytes"] + 4095) // 4096
                    share = [100 * scans[w["worker"]][image + "_" + name] / pages for w in workers]
                    cells.append(f"{min(share):.2f}–{max(share):.2f}")
                gap = [(w["start_ns"] - w["previous_end_ns"]) / 10**9 for w in workers]
                rows.append((suite, api, arm, *cells, f"{min(gap):.3f}–{max(gap):.3f}"))
    table(out, ("Panel", "API", "Arm", "Manifest", "Dictionary", "SPO", "POS", "PSO", "OSP", "Gap s"), rows)


def render(study, raw, registered, diagnostics):
    out = ["# WDBench no-statistics acquisition tables", "",
           "The [study guide](README.md) defines the arms, timers, populations and limitations. "
           "All comparisons use S for stock, O for compact offsets and R for compact offsets with range reuse. "
           "GM is the geometric mean of six block time ratios. Each numerator and denominator is a sum of "
           "request times on exactly the same ordered roster. Pooled percentiles use nearest ranks. "
           "The [method](METHOD.md) describes the independent audit and anonymization.", ""]
    for suite, title in (("mini", "Mini, 36 original SELECTs"), ("counts", "Counts, 280 rewritten statements")):
        out.extend(["## " + title, ""])
        lifecycle(out, suite, registered, raw)
        requests(out, suite, registered, diagnostics)
        shares(out, suite, raw)
    pages(out, study, raw)
    return "\n".join(out).encode("utf-8")
