"""Paired spelling estimators. Each matrix has one row per panel and eight block columns."""

from collections import defaultdict
from itertools import product
from math import exp, log
from statistics import mean, median

from observations import APIS, ARMS, BLOCKS, FAMILIES, PAIRINGS, check

FOLDS = tuple((b, 7 - b) for b in range(4))
EXCESS = (100, 105, 110, 125, 150, 200)
BUDGETS = (25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000)
CELLS = tuple(product(FAMILIES, PAIRINGS, APIS, range(2)))
TERMS = ("direct", "held", "vs_stock", "primary_spelling", "stock_choice", "average_vs_choice")


def metrics(values):
    ordered = sorted(values)
    return [sum(ordered), *(ordered[(len(ordered) * q - 1) // 100] for q in (50, 95, 99))]


def geometric(values):
    logs = [log(v) for v in values]
    return exp(sum(logs) / len(logs))


def forecast(direct, inverse):
    # The same selector applies to both held blocks. 0 means direct, including ties.
    folds = [[int(median(x[b] - y[b] for b in BLOCKS if b not in held) > 0)
              for x, y in zip(direct, inverse, strict=True)] for held in FOLDS]
    return folds + folds[::-1]


def select(direct, inverse, training, reverse=False):
    return [[(y if training[b][j] ^ reverse else x)[b] for b in BLOCKS]
            for j, (x, y) in enumerate(zip(direct, inverse, strict=True))]


def comparisons(matrix, default, own, stock, preferred):
    d, i = matrix
    yield "direct", d, i
    yield "held", select(d, i, own, True), select(d, i, own)
    yield "vs_stock", d + i, default[0] + default[1]
    yield "primary_spelling", d, preferred
    yield "stock_choice", select(d, i, stock), preferred
    combined = [[a + b for a, b in zip(x, y)] for x, y in zip(d, i)]
    yield "average_vs_choice", combined, [[2 * t for t in row] for row in preferred]


def medians(left, right):
    return [median(a / b for a, b in zip(x, y, strict=True))
            for x, y in zip(left, right, strict=True)]


def margin(left, right):
    ratios = [sum(x) / sum(y) for x, y in zip(zip(*left), zip(*right), strict=True)]
    per_panel = medians(left, right)
    return dict(r=geometric(ratios), ratios=ratios, median=median(per_panel),
                min=min(per_panel), max=max(per_panel),
                above150=sum(v > 1.5 for v in per_panel),
                below067=sum(v < 2 / 3 for v in per_panel),
                omission=[geometric(v for b, v in enumerate(ratios) if b not in held)
                          for held in FOLDS],
                liability=[sum(a > b for a, b in zip(x, y)) for x, y in zip(zip(*left), zip(*right))])


def distribution(names, left, right):
    by_block = [metrics(v) for v in zip(*left)]
    reference = [metrics(v) for v in zip(*right)]
    blocks = [[a / b for a, b in zip(x, y)] for x, y in zip(by_block, reference)]
    speed = [geometric(values) for values in zip(*blocks)]
    per_panel = medians(left, right)
    worst = max(per_panel)
    ratios = [a / b for x, y in zip(left, right) for a, b in zip(x, y)]
    return dict(ns=[median(col) for col in zip(*by_block)], byblock=by_block,
                speed=speed, blocks=blocks, loss_blocks=sum(r[0] > 1 for r in blocks),
                slow=sum(v > 1 for v in ratios), loss=sum(v > 1 for v in per_panel),
                n=len(names), max=worst, worst=names[per_panel.index(worst)],
                n_above_150=sum(v > 1.5 for v in ratios), n_above_200=sum(v > 2 for v in ratios),
                passed=speed[0] < 1 and max(speed[2:]) <= 1.05 and worst <= 1.5)


def summarize(names, folds):
    histories = defaultdict(list)
    values = []
    for fold in folds:
        for name, (x, y) in zip(names, fold, strict=True):
            histories[name.split("-")[1]].append(10 * x <= 11 * y)
            values.append((x, y))
    rates = [x / y for x, y in values]
    _, p50, p95, p99 = metrics(rates)
    return dict(n=len(values), histories=len(histories),
                history_110=mean(mean(v) for v in histories.values()),
                within={str(p): sum(100 * x <= p * y for x, y in values) for p in EXCESS},
                pooled=sum(x for x, _ in values) / sum(y for _, y in values),
                p50=p50, p95=p95, p99=p99, max=max(rates))


def robustness(names, direct, inverse, preferred):
    costs = []
    for a, b in FOLDS:
        costs.append([[max(d[a] + d[b], i[a] + i[b]), p[a] + p[b]]
                      for d, i, p in zip(direct, inverse, preferred, strict=True)])
    budgets = {}
    for us in BUDGETS:
        counts = [0, 0, 0, 0]
        for d, i in zip(direct, inverse):
            for x, y in zip(d, i):
                counts[(x > us * 1000) + 2 * (y > us * 1000)] += 1
        check(sum(counts) == len(names) * 8, "deadline denominator")
        budgets[str(us)] = counts
    return dict(full=summarize(names, costs), fold_ns=costs, deadline_us=budgets,
                omitted=[summarize(names, costs[:j] + costs[j + 1:]) for j in range(4)])


def gate(direct, held, stock_held, vs_stock):
    return 1 / 1.05 <= direct <= 1.05 and held < stock_held and vs_stock < 1


def matrices(clocks, names, forms, api, repeat):
    return {a: [[clocks[api, a, repeat, f + "-" + k] for k in names] for f in forms]
            for a in ARMS}


def contrast(names, forms, data):
    default = data["N"]
    stock = forecast(*default)
    preferred = select(*default, stock)
    arms = {}
    for arm, pair in data.items():
        training = forecast(*pair)
        terms = {term: margin(x, y)
                 for term, x, y in comparisons(pair, default, training, stock, preferred)}
        dist = {form: distribution(names, x, y)
                for form, x, y in zip(forms, pair, default, strict=True)}
        arms[arm] = dict(**terms, training=training, dist=dist,
                         robustness=robustness(names, *pair, preferred))
    m = arms["M"]
    passed = gate(m["direct"]["r"], m["held"]["r"], arms["N"]["held"]["r"], m["vs_stock"]["r"])
    return dict(cases=names, arms=arms, passed=passed)


def evaluate(cases, sessions, clocks):
    rates, group = {}, {}
    for api, arm in product(APIS, ARMS):
        subset = [s for s in sessions if s["arm"] == arm and s["api"] == api]
        values = [ns for (a, x, _, _), seq in clocks.items() if (a, x) == (api, arm) for ns in seq]
        wall = sum(s["session"] for s in subset)
        check(len(values) == 7584 and len(subset) == 8 and sum(values) <= wall,
              "throughput denominator")
        rates[api + arm] = dict(native_qps=len(values) * 1e9 / sum(values),
                                wrapper_qps=len(values) * 1e9 / wall,
                                peak=max(s["peak"] for s in subset), ns=metrics(values))
    for family, forms, api, repeat in CELLS:
        names = sorted(k for k, r in cases.items() if r["family"] == family and r["slots"])
        check(len(names) == FAMILIES[family][1], "cell count")
        key = f"{family}/{forms}/{api}/{repeat}"
        group[key] = contrast(names, forms, matrices(clocks, names, forms, api, repeat))
    joint = all(group[f"review/ti/{a}/{s}"]["passed"] for a, s in product(APIS, range(2)))
    return dict(n=sum(map(len, clocks.values())), sessions=sessions, rates=rates,
                group=group, gate=joint)
