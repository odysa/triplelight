"""Score registered order reversals using exact rational comparisons."""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from math import prod

from receipts import (
    ACTIONS,
    APIS,
    ARMS,
    BLOCKS,
    KEYS,
    PROJECTS,
    ROSTERS,
    require,
    schedule,
    tsv,
)

PAIRS = ("LM", "MF", "MW", "FW", "LF", "LW")
PHASES = ("first", "repeat")
SEVERE = Q(3, 2)
BAND = Q(21, 20)
PROJECT_KEYS = {p: [q for q in KEYS if q.split("-")[2] == p] for p in PROJECTS}
STRICT = [q for q in KEYS if "-rust-04-" not in q and "-rust-05-" not in q]


def root(value, k=1):
    """Only formatting uses a decimal root. Gate products remain exact."""
    with localcontext() as ctx:
        ctx.prec = 42
        result = Decimal(value.numerator) / value.denominator
        if k == 6:
            return result ** (Decimal(1) / 6)
        require(k in (1, 2, 4, 8), "unexpected order length")
        while k > 1:
            result = result.sqrt()
            k //= 2
        return result


def show(value):
    if isinstance(value, Q):
        value = root(value)
    if isinstance(value, Decimal):
        return format(value, ".6f")
    if isinstance(value, bool):
        return int(value)
    return value


def render(records):
    fields = list(records[0])
    require(all(list(x) == fields for x in records), "inconsistent report columns")
    return tsv(" ".join(fields), ([show(v) for v in row.values()] for row in records))


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    require(n in (4, 8), "median sample count")
    return Q(ordered[n // 2 - 1] + ordered[n // 2], 2)


def ranks(values):
    x = sorted(values)
    return {"p" + str(q): x[(len(x) * q - 1) // 100] for q in (50, 95, 99)}


def verdict(values, n):
    """A list of misses, in the order in the registration."""
    require(n in (6, 8), "number of blocks")
    miss = ["all"] if values["total"] >= Q(9, 10) ** n else []
    miss.extend(p for p in PROJECTS if values[p] >= BAND**n)
    miss.extend(k for k in ("p99", "rss") if values[k] > BAND**n)
    return ",".join(miss) or "-"


def inside(product, n):
    return BAND ** (-n) <= product <= BAND**n


def tally(prefix, x, point=1):
    result = Counter("wins" if v < point else "losses" if v > point else "ties" for v in x)
    return {prefix + k: result[k] for k in ("wins", "ties", "losses")}


def aggregate(trial, api, s, arm):
    data = []
    samples = []
    processes = [trial.workers[api, arm, b] for b in BLOCKS]
    for b in BLOCKS:
        row = trial.clocks[api, s, arm, b]
        x = list(row.values())
        samples.extend(x)
        data.append(
            dict(
                total=sum(x),
                **ranks(x),
                rss=processes[b][1],
                strict=sum(row[k] for k in STRICT),
                **{p: sum(row[k] for k in labels) for p, labels in PROJECT_KEYS.items()},
            )
        )
    require(len(samples) == 1280 and len(STRICT) == 144, "registered assignment")
    stats = dict(
        api=api,
        phase=PHASES[s],
        arm=arm,
        verified=len(samples),
        timeouts=0,
        other_failures=0,
        total_ns=sum(samples),
        serial_qps=Q(len(samples) * 10**9, sum(samples)),
        **{k + "_ns": v for k, v in ranks(samples).items()},
        max_ns=max(samples),
        worker_qps=Q(2560 * 10**9, sum(wall for wall, _ in processes)),
        median_peak_bytes=median([rss for _, rss in processes]),
        max_peak_bytes=max(rss for _, rss in processes),
    )
    return data, stats


def products(values):
    return [values[2 * i] * values[2 * i + 1] for i in ROSTERS]


def paired_power(values):
    """Fourth power of the median ratio on the paired log scale."""
    _, a, b, _ = sorted(products(values))
    return a * b


def ordering(values, early):
    return ([values[i] for i in BLOCKS if early[i]], [values[i] for i in BLOCKS if not early[i]])


def position_info():
    positions = {}
    leaders = {}
    for stage, api, arm, b, pos in schedule():
        if stage == "timed":
            positions[api, arm, b] = pos
            leaders.setdefault(b, api)
    for api in APIS:
        for leading in APIS:
            lines = [
                sorted(ARMS, key=lambda m: positions[api, m, b])
                for b in BLOCKS
                if leaders[b] == leading
            ]
            for column in zip(*lines, strict=True):
                require(len(column) == 4 and set(column) == set(ARMS), "position balance")
            require(
                len({(a, b) for line in lines for a, b in zip(line, line[1:])}) == 12,
                "adjacency balance",
            )
    return positions, [leaders[b] == "ids" for b in BLOCKS]


@dataclass
class Report:
    diagnostics: bytes
    latency: list = field(default_factory=list)
    screens: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    rosters: list = field(default_factory=list)
    requests: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    spikes: list = field(default_factory=list)
    adverse: list = field(default_factory=list)
    sensitivity: list = field(default_factory=list)

    def tables(self):
        require(
            len(self.screens) == 24
            and len(self.blocks) == 192
            and len(self.rosters) == 96
            and len(self.requests) == 3840
            and len(self.actions) == 960,
            "report coverage",
        )
        return {
            "latency.tsv": render(self.latency),
            "screens.tsv": render(self.screens),
            "blocks.tsv": render(self.blocks),
            "rosters.tsv": render(self.rosters),
            "losses.tsv": render([r for r in self.requests if r["loss"] or r["paired_loss"]]),
            "action-losses.tsv": render([r for r in self.actions if r["excess_ns"] > 0]),
            "spikes.tsv": render(self.spikes),
            "adverse.tsv": render(self.adverse),
            "sensitivity.tsv": render(self.sensitivity),
            "diagnostics.tsv": self.diagnostics,
        }


def query_effects(report, identity, clocks, early):
    """Count all calls and keep each slow query and every net action loss."""
    shifts = {name: [0] * 8 for name in ACTIONS}
    clock_counts = Counter()
    ordinary = []
    matched = []
    both = constant = opposite = severe = 0
    for key in KEYS:
        left, right = ([row[key] for row in series] for series in clocks)
        ratios = [Q(a, b) for a, b in zip(left, right, strict=True)]
        for i, r in enumerate(ratios):
            shifts[key[2:]][i] += left[i] - right[i]
            if r > SEVERE:
                severe += 1
                report.spikes.append(
                    dict(
                        **identity,
                        key=key,
                        block=i,
                        candidate_ns=left[i],
                        control_ns=right[i],
                        ratio=r,
                    )
                )
        clock_counts.update(tally("call_", ratios))
        med = median(ratios)
        med4 = paired_power(ratios)
        early_med, late_med = map(median, ordering(ratios, early))
        agreed = min(early_med, late_med) > 1
        paired = products(ratios)
        both += agreed
        constant += min(paired) > 1
        opposite += min(early_med, late_med) < 1 < max(early_med, late_med)
        ordinary.append(med)
        matched.append(med4)
        report.requests.append(
            dict(
                **identity,
                key=key,
                median_ratio=med,
                loss=med > 1,
                paired_ratio=root(med4, 4),
                paired_loss=med4 > 1,
                earlier=early_med,
                later=late_med,
                both_orders_loss=agreed,
                adverse_pairs=sum(p > 1 for p in paired),
                slower_blocks=sum(r > 1 for r in ratios),
                above_1_5=sum(r > SEVERE for r in ratios),
                worst_ratio=max(ratios),
                candidate_median_ns=median(left),
                control_median_ns=median(right),
                excess_ns=sum(left) - sum(right),
            )
        )
    totals = []
    for key, v in shifts.items():
        totals.append(sum(v))
        report.actions.append(
            dict(
                **identity,
                action=key,
                slower_blocks=sum(x > 0 for x in v),
                excess_ns=sum(v),
                **{f"b{i}": x for i, x in enumerate(v)},
            )
        )
    counts = dict(
        **clock_counts,
        **tally("ordinary_", ordinary),
        **tally("paired_", matched),
        **tally("action_", totals, 0),
    )
    require(sum(clock_counts.values()) == 1280 and len(totals) == 40, "incomplete losses")
    report.adverse.append(
        dict(
            **identity,
            **counts,
            calls_over_1_5=severe,
            ordinary_over_1_5=sum(v > SEVERE for v in ordinary),
            paired_over_1_5=sum(v > SEVERE**4 for v in matched),
            both_orders=both,
            losing_every_pair=constant,
            opposite_orders=opposite,
            worst_median=max(ordinary),
            worst_paired=root(max(matched), 4),
        )
    )
    return sum(totals)


def evaluate(report, trial, api, s, pair, stats, layout):
    a, b = pair
    label = dict(api=api, phase=PHASES[s], pair=pair)
    positions, lead = layout
    earlier = [positions[api, a, i] < positions[api, b, i] for i in BLOCKS]
    require(all(earlier[i] != earlier[i ^ 1] for i in BLOCKS), "reversed arm positions")
    series = [[trial.clocks[api, s, arm, i] for i in BLOCKS] for arm in pair]
    net = query_effects(report, label, series, earlier)
    metrics = {k: [] for k in stats[a][0]}
    for i in BLOCKS:
        x, y = stats[a][i], stats[b][i]
        row = {k: Q(x[k], y[k]) for k in metrics}
        for k, r in row.items():
            metrics[k].append(r)
        report.blocks.append(
            dict(
                **label,
                block=i,
                candidate_first=earlier[i],
                candidate_ns=x["total"],
                control_ns=y["total"],
                candidate_p99_ns=x["p99"],
                control_p99_ns=y["p99"],
                **row,
            )
        )
    total = metrics["total"]
    paired = products(total)
    sums = {m: sum(row["total"] for row in stats[m]) for m in pair}
    require(net == sums[a] - sums[b], "inconsistent action sums")
    full = {k: prod(v) for k, v in metrics.items()}
    failed = verdict(full, 8)
    report.screens.append(
        dict(
            **label,
            primary=pair == "LM",
            passed=failed == "-",
            failed=failed,
            **{k: root(v, 8) for k, v in full.items()},
            **tally("block_", total),
            sum_ratio=Q(sums[a], sums[b]),
            excess_ns=net,
        )
    )
    without = []
    for j in ROSTERS:
        excluded = {k: prod(x for i, x in enumerate(v) if i // 2 != j) for k, v in metrics.items()}
        ratio = root(excluded["total"], 6)
        without.append(ratio)
        report.rosters.append(
            dict(
                **label,
                roster=j,
                first=total[2 * j],
                reversed=total[2 * j + 1],
                paired=root(paired[j], 2),
                in_band=inside(paired[j], 2),
                without_total=ratio,
                without_p99=root(excluded["p99"], 6),
                without_rss=root(excluded["rss"], 6),
                without_failed=verdict(excluded, 6),
                without_in_band=inside(excluded["total"], 6),
            )
        )
    first, last = (root(prod(g), 4) for g in ordering(total, earlier))
    ids, http = (root(prod(g), 4) for g in ordering(total, lead))
    report.sensitivity.append(
        dict(
            **label,
            earlier=first,
            later=last,
            ids_leads=ids,
            http_leads=http,
            **tally("roster_", paired),
            without_min=min(without),
            without_max=max(without),
            in_band=inside(full["total"], 8),
        )
    )


def score(trial):
    result = Report(trial.diagnostics)
    layout = position_info()
    for api in APIS:
        for s in range(2):
            stats = {}
            for arm in ARMS:
                stats[arm], summary = aggregate(trial, api, s, arm)
                result.latency.append(summary)
            for pair in PAIRS:
                evaluate(result, trial, api, s, pair, stats, layout)
    return result
