"""Paired fixed-roster summaries. Decisions use integer data and exact fractions."""

from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from fractions import Fraction
from math import prod

from receipts import ACTIONS, APIS, ARMS, BLOCKS, FORMS, KEYS, PROJECTS, require, tsv

PRIMARY = ("FW", "MW")
PAIRS = (*PRIMARY, "MF", "WA", "FA", "MA")
PASSES = ("first", "repeat")
GROUPS = {p: [k for k in KEYS if k.split("-")[2] == p] for p in PROJECTS}
GROUPS["strict"] = [k for k in KEYS if "-rust-04-" not in k and "-rust-05-" not in k]
GROUPS.update({f: [k for k in KEYS if k[0] == f] for f in FORMS})
Q = (50, 95, 99)
METRICS = ("total", "p50", "p95", "p99", "rss", "strict", *PROJECTS)
THRESHOLD = Fraction(21, 20)


def nearest(samples, p):
    return sorted(samples)[(p * len(samples) - 1) // 100]


def median(values):
    ordered = sorted(values)
    require(len(ordered) == 8, "need eight blocks")
    return (Fraction(ordered[3]) + ordered[4]) / 2


def mean_ratio(values):
    """Displayed geometric mean only. Keep comparisons exact at equality."""
    product = prod(values, start=Fraction(1))
    with localcontext() as ctx:
        ctx.prec = 36
        return (Decimal(product.numerator) / product.denominator) ** (Decimal(1) / len(values))


def screen(ratios, blocks):
    failures = []
    for metric in ("total", *PROJECTS, "p99", "rss"):
        product = prod(ratios[metric][b] for b in blocks)
        limit = (Fraction(9, 10) if metric == "total" else THRESHOLD) ** len(blocks)
        if product > limit or product == limit and metric not in ("p99", "rss"):
            failures.append(metric)
    return "+".join(failures) if failures else "-"


def fmt(x):
    if isinstance(x, Fraction):
        x = Decimal(x.numerator) / x.denominator
    return f"{x:.6f}" if isinstance(x, Decimal) else x


def export(records):
    header = " ".join(records[0].keys())
    require(all(" ".join(r.keys()) == header for r in records), "column order")
    return tsv(header, ([fmt(x) for x in row.values()] for row in records))


def measure(trial, api, sample, arm, b):
    times = trial.clocks[api, sample, arm, b]
    wall, rss = trial.workers[api, arm, b]
    return dict(
        total=sum(times.values()),
        rss=rss,
        wall=wall,
        **{f"p{p}": nearest(times.values(), p) for p in Q},
        **{key: sum(times[k] for k in keys) for key, keys in GROUPS.items()},
    )


def absolute(trial, api, sample, arm, folds):
    values = [v for b in BLOCKS for v in trial.clocks[api, sample, arm, b].values()]
    count = len(values)
    require(count == 1280, "timed coverage")
    rss = [r["rss"] for r in folds]
    throughput = Fraction(2560 * 10**9, sum(r["wall"] for r in folds))
    return dict(
        api=api,
        phase=PASSES[sample],
        arm=arm,
        verified=count,
        timeouts=0,
        other_failures=0,
        total_s=Fraction(sum(values), 10**9),
        serial_qps=Fraction(count * 10**9, sum(values)),
        **{f"p{p}_ms": Fraction(nearest(values, p), 10**6) for p in Q},
        max_ms=Fraction(max(values), 10**6),
        worker_qps=throughput,
        median_peak_bytes=int(median(rss)),
        max_peak_bytes=max(rss),
    )


def symmetry(api, sample, arm, folds):
    result = {}
    within = True
    for pair in ("ti", "rs", "tr", "is"):
        ratios = [Fraction(row[pair[0]], row[pair[1]]) for row in folds]
        result[pair] = mean_ratio(ratios)
        if pair in ("ti", "rs"):
            within &= THRESHOLD**-8 <= prod(ratios) <= THRESHOLD**8
    return dict(api=api, phase=PASSES[sample], arm=arm, **result, within_5pct=int(within))


def cases(trial, api, sample, pair):
    """Slower request forms and net losing actions have different denominators."""
    ident = {"api": api, "phase": PASSES[sample], "pair": pair}
    per_form = []
    per_action = []
    spikes = []
    for action in ACTIONS:
        extra = [0] * 8
        for shape in FORMS:
            key = shape + "-" + action
            left, right = ([trial.clocks[api, sample, arm, b][key] for b in BLOCKS] for arm in pair)
            ratios = [Fraction(left[b], right[b]) for b in BLOCKS]
            for b in BLOCKS:
                extra[b] += left[b] - right[b]
                if ratios[b] > Fraction(3, 2):
                    spikes.append(
                        dict(
                            **ident,
                            key=key,
                            block=b,
                            candidate_ns=left[b],
                            control_ns=right[b],
                            ratio=ratios[b],
                        )
                    )
            ratio = median(ratios)
            per_form.append(
                dict(
                    **ident,
                    key=key,
                    median_ratio=ratio,
                    slower_blocks=sum(x > 1 for x in ratios),
                    above_1_5=sum(x > Fraction(3, 2) for x in ratios),
                    worst_ratio=max(ratios),
                    candidate_median_ns=median(left),
                    control_median_ns=median(right),
                    excess_ns=sum(left) - sum(right),
                )
            )
        per_action.append(
            dict(
                **ident,
                action=action,
                slower_blocks=sum(x > 0 for x in extra),
                excess_ns=sum(extra),
                **{f"b{i}": x for i, x in enumerate(extra)},
            )
        )
    return per_form, per_action, spikes


def comparison(api, sample, pair, folds, forms, actions):
    """Apply the full screen, then delete each block once for sensitivity only."""
    a, z = pair
    ident = {"api": api, "phase": PASSES[sample], "pair": pair}
    ratios = {k: [Fraction(folds[a][b][k], folds[z][b][k]) for b in BLOCKS] for k in METRICS}
    blocks = []
    for b in BLOCKS:
        keep = [j for j in BLOCKS if j != b]
        blocks.append(
            dict(
                **ident,
                block=b,
                candidate_ns=folds[a][b]["total"],
                control_ns=folds[z][b]["total"],
                **{k: ratios[k][b] for k in METRICS},
                without_total=mean_ratio([ratios["total"][j] for j in keep]),
                without_failed=screen(ratios, keep),
            )
        )
    failed = screen(ratios, BLOCKS)
    medians = [x["median_ratio"] for x in forms]
    require((len(medians), len(actions)) == (160, 40), "loss denominators")
    summary = dict(
        **ident,
        primary=int(pair in PRIMARY),
        passed=int(failed == "-"),
        failed=failed,
        **{k: mean_ratio(r) for k, r in ratios.items()},
        wins=sum(x < 1 for x in ratios["total"]),
        losses=sum(x > 1 for x in medians),
        severe=sum(x > Fraction(3, 2) for x in medians),
        worst=max(medians),
        negative_actions=sum(x["excess_ns"] > 0 for x in actions),
        slower_observations=sum(x["slower_blocks"] for x in forms),
        observations_over_1_5=sum(x["above_1_5"] for x in forms),
        loo_failed=sum(x["without_failed"] != "-" for x in blocks),
    )
    require(
        sum(x["excess_ns"] for x in forms)
        == sum(x["excess_ns"] for x in actions)
        == sum(x["candidate_ns"] - x["control_ns"] for x in blocks),
        "loss accounting",
    )
    return summary, blocks


@dataclass
class Report:
    diagnostics: bytes
    screens: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    latency: list = field(default_factory=list)
    forms: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    symmetries: list = field(default_factory=list)
    spikes: list = field(default_factory=list)

    def tables(self):
        return {
            "diagnostics.tsv": self.diagnostics,
            "screens.tsv": export(self.screens),
            "blocks.tsv": export(self.blocks),
            "latency.tsv": export(self.latency),
            "symmetry.tsv": export(self.symmetries),
            "spikes.tsv": export(self.spikes),
            "losses.tsv": export([x for x in self.forms if x["median_ratio"] > 1]),
            "action-losses.tsv": export([x for x in self.actions if x["excess_ns"] > 0]),
        }

    def details(self):
        return {"all-forms.tsv": export(self.forms), "all-actions.tsv": export(self.actions)}


def summarize(trial):
    report = Report(trial.diagnostics)
    for api in APIS:
        for sample in range(2):
            folds = {}
            for arm in ARMS:
                stats = [measure(trial, api, sample, arm, b) for b in BLOCKS]
                folds[arm] = stats
                report.latency.append(absolute(trial, api, sample, arm, stats))
                report.symmetries.append(symmetry(api, sample, arm, stats))
            for pair in PAIRS:
                forms, actions, spikes = cases(trial, api, sample, pair)
                row, blocks = comparison(api, sample, pair, folds, forms, actions)
                require(len(spikes) == row["observations_over_1_5"], "spike coverage")
                report.spikes.extend(spikes)
                report.screens.append(row)
                report.blocks.extend(blocks)
                report.forms.extend(forms)
                report.actions.extend(actions)
    return report
