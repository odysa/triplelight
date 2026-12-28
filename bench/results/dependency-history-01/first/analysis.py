"""Recompute the frozen four-setting contrasts from paired integer durations."""

from itertools import permutations, product
from math import exp, log
from statistics import median

from readings import APIS, ARMS, FAMILIES, FORMS, check

BLOCKS = range(8)
PAIRS = ("SN", "MP", "SM")
CELLS = tuple(product(FAMILIES, FORMS, APIS, range(2)))


def metrics(values):
    ordered = sorted(values)
    return [sum(ordered), *(ordered[(len(ordered) * q - 1) // 100] for q in (50, 95, 99))]


def geometric(values):
    logs = [log(x) for x in values]
    return exp(sum(logs) / len(logs))


def limits(speed, worst):
    total, _, p95, p99 = speed
    return total < 1 and p95 <= 1.05 and p99 <= 1.05 and worst <= 1.5


def labels(cases, family, form):
    selected = sorted(f"{form}-{k}" for k, r in cases.items()
                      if r["family"] == family and r["slots"])
    check(len(selected) == FAMILIES[family][1], "cell denominator")
    return selected


def matrix(clocks, api, arm, repeat, names):
    return [[clocks[api, b, arm, repeat, name] for name in names] for b in BLOCKS]


def panel_ratios(left, right):
    for x, y in zip(zip(*left), zip(*right), strict=True):
        yield [a / b for a, b in zip(x, y, strict=True)]


def compare(names, left, right):
    blocks = [[x / y for x, y in zip(metrics(a), metrics(b), strict=True)]
              for a, b in zip(left, right, strict=True)]
    speed = [geometric(metric) for metric in zip(*blocks)]
    per_panel = [median(values) for values in panel_ratios(left, right)]
    worst = max(per_panel)
    return dict(speed=speed, blocks=blocks, loss_blocks=sum(v[0] > 1 for v in blocks),
                slow=sum(a > b for x, y in zip(left, right) for a, b in zip(x, y)),
                loss=sum(r > 1 for r in per_panel), n=len(names), max=worst,
                worst=names[per_panel.index(worst)], passed=limits(speed, worst))


def rates(sessions, clocks):
    result = {}
    for api, arm in product(APIS, ARMS):
        group = [s for s in sessions if (s["api"], s["arm"]) == (api, arm)]
        samples = [v for (a, _, x, _, _), v in clocks.items() if (a, x) == (api, arm)]
        check(len(group) == 8 and len(samples) == 3792, "throughput denominator")
        requests = len(samples) * 1e9
        result[api + arm] = dict(native_qps=requests / sum(samples),
                                 wrapper_qps=requests / sum(s["session"] for s in group),
                                 peak=max(s["peak"] for s in group))
    return result


def evaluate(cases, sessions, clocks):
    absolute, contrasts = {}, {}
    for family, form, api, repeat in CELLS:
        cell = f"{family}/{form}/{api}/{repeat}"
        names = labels(cases, family, form)
        runs = {a: matrix(clocks, api, a, repeat, names) for a in ARMS}
        absolute[cell] = {a: [median(m) for m in zip(*map(metrics, runs[a]))] for a in ARMS}
        for a, b in permutations(ARMS, 2):
            contrasts[f"{cell}/{a}{b}"] = compare(names, runs[a], runs[b])
    primary = {f"{f}/{pair}": all(contrasts[f"review/{f}/{a}/{p}/{pair}"]["passed"]
                                  for a, p in product(APIS, range(2)))
               for f, pair in product(FORMS, PAIRS)}
    return dict(n=len(clocks), sessions=sessions, rates=rates(sessions, clocks),
                absolute=absolute, contrasts=contrasts, primary=primary)
