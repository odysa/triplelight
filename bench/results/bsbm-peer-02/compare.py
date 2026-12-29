"""Paired estimates and arithmetic sensitivity on complete serial blocks."""
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import combinations
from math import prod
from statistics import median

from ledger import ARMS, ORDERS, PAIR, TRIALS, TRIPLES, WORK, labels, require

COMPARISONS = ('O/P', 'O/F', 'F/P')
PHASES = ('first', 'warm', 'six')


def dec(value):
    return round(float(value), 10)


def nearest(samples):
    values = sorted(samples)
    return dict(count=len(values), **{f'p{p}_ns': values[(len(values) * p - 1) // 100]
                                     for p in (50, 95, 99)})


def arm_stats(jobs, arm):
    group = [jobs[key] for key in WORK if key.endswith(arm)]
    wall = sum(j.wall for j in group)
    calls = [x for j in group for x in j.calls]
    native = sum(x.ns for x in calls)
    selected = sum(x.ns for x in calls if x.label in PAIR)
    return dict(assigned=len(calls), matched=len(calls), returned_rows=sum(x.rows for x in calls),
                native_sum_ns=native, first_sum_ns=sum(x.ns for x in calls if x.ordinal == 1),
                selected_pair_ns=selected, selected_pair_share=dec(selected / native),
                worker_wall_ns=wall, calls_per_worker_second=dec(len(calls) * 10**9 / wall),
                median_open_ns=median(j.opening for j in group),
                max_rss_kib=max(j.rss_kib for j in group),
                max_cgroup_bytes=max(j.peak_bytes for j in group),
                native_all=nearest(x.ns for x in calls),
                native_first=nearest(x.ns for x in calls if x.ordinal == 1),
                native_3_to_6=nearest(x.ns for x in calls if x.ordinal >= 3))


def geometry(values):
    with localcontext() as ctx:
        ctx.prec = 55
        product = prod(values)
        value = Decimal(product.numerator) / product.denominator
        return float(value ** (Decimal(1) / len(values)))


def breakdown(job, queries):
    by_label = {}
    for label in queries:
        ns = [x.ns for x in job.calls if x.label == label]
        require(len(ns) == 6, 'label repetitions')
        warm = sorted(ns[2:])
        by_label[label] = dict(first=ns[0], warm=Fraction(warm[1] + warm[2], 2), six=sum(ns))
    first = sum(r['first'] for r in by_label.values())
    native = sum(r['six'] for r in by_label.values())
    drop = sum(x.drop for x in job.calls)
    return dict(labels=by_label, wall=job.wall, native=native, opening=job.opening, first=first,
                later=native - first, drop=drop, remaining=job.wall - job.opening - native - drop)


def block(left, right, queries):
    paired = {name: Fraction(left[name], right[name]) for name in ('wall', 'native', 'opening')}
    for phase in PHASES:
        q = [Fraction(left['labels'][label][phase], right['labels'][label][phase]) for label in queries]
        paired[phase + '_geo'] = geometry(q)
        paired[phase + '_wins'] = sum(v > 1 for v in q)
        paired[phase + '_ties'] = sum(v == 1 for v in q)
    for component in ('wall', 'opening', 'first', 'later', 'drop', 'remaining'):
        paired[component + '_difference_ns'] = left[component] - right[component]
    return paired


def contrast(rows):
    result = {name + '_median': dec(median(r[name] for r in rows))
              for name in ('wall', 'native', 'opening', 'first_geo', 'warm_geo', 'six_geo')}
    signs = [(r['wall'] > 1) - (r['wall'] < 1) for r in rows]
    counts = {k: sum(r[k] for r in rows) for k in rows[0] if k.endswith(('_wins', '_ties'))}
    parts = {k.removesuffix('_difference_ns'): sum(r[k] for r in rows)
             for k in rows[0] if k.endswith('_difference_ns')}
    require(sum(v for k, v in parts.items() if k != 'wall') == parts['wall'], 'signed accounting')
    return dict(result, **counts, wall_signs=signs, wall_wins=signs.count(1),
                wall_ties=signs.count(0), sums_of_differences_ns=parts)


def arithmetic(workers, queries):
    for size in (0, 1, 2):
        for omitted in combinations(queries, size):
            values = []
            for i in range(1, 7):
                def keep(arm):
                    w = workers[f'b{i}-{arm}']
                    return w['wall'] - sum(w['labels'][q]['six'] for q in omitted)

                values.append(Fraction(keep('O'), keep('P')))
            yield omitted, values, median(values)


def screens(rows):
    result = {}
    for size in (0, 1, 2):
        values = [m for omitted, _, m in rows if len(omitted) == size]
        result[str(size)] = dict(count=len(values), below_one=sum(x < 1 for x in values),
                                 equal_one=sum(x == 1 for x in values),
                                 above_one=sum(x > 1 for x in values),
                                 minimum=dec(min(values)), maximum=dec(max(values)))
    (_, values, m), = [row for row in rows if row[0] == PAIR]
    return dict(subsets=result, selected=dict(labels=list(PAIR), blocks=list(map(dec, values)),
                                             median=dec(m)))


def trial_stats(jobs):
    gates = sum(len(jobs['gate-' + a].calls) for a in ARMS)
    arms = {a: arm_stats(jobs, a) for a in ARMS}
    assigned = sum(info['assigned'] for info in arms.values())
    coverage = dict(assigned=assigned, matched=assigned, timeout=0, oom=0, wrong=0, error=0, missing=0)
    intervals = {name: jobs[name].wall for name in ('build', 'load', 'optimize')}
    rates = {name: dec(TRIPLES * 10**9 / ns) for name, ns in (
        ('build', intervals['build']), ('load', intervals['load']),
        ('load_and_optimize', intervals['load'] + intervals['optimize']))}
    return dict(workload=coverage, count_gates=dict(assigned=gates, matched=gates),
                input_triples_per_second=rates, arms=arms)


def report(trials):
    rows, estimates = [], {}
    result = dict(primary='median of six O/P worker ratios', trials=estimates)
    influence = []
    for trial in TRIALS:
        queries = labels(trial)
        jobs = trials[trial]
        workers = {name: breakdown(jobs[name], queries) for name in WORK}
        study = estimates[trial] = trial_stats(jobs)
        study['comparisons'] = {}
        for key in COMPARISONS:
            a, b = key.split('/')
            group = []
            for i, order in enumerate(ORDERS, 1):
                r = block(workers[f'b{i}-{a}'], workers[f'b{i}-{b}'], queries)
                group.append(r)
                rows.append(dict(trial=trial, block=i, order=order, ratio=key, **r))
            summary = contrast(group)
            summary['label_block_pairs'] = 6 * len(queries)
            study['comparisons'][key] = summary
        if trial == 'full':
            influence = list(arithmetic(workers, queries))
            result['fixed_trace'] = screens(influence)
    require(len(rows) == 36 and len(influence) == 211, 'block coverage')
    return result, rows, influence


def formatted(value):
    if isinstance(value, (Fraction, float)):
        return f'{float(value):.10f}'
    return str(value)


def tsv(columns, rows):
    lines = ['\t'.join(columns)]
    for row in rows:
        require(len(row) == len(columns), 'derived column count')
        lines.append('\t'.join(map(formatted, row)))
    return ('\n'.join(lines) + '\n').encode('ascii')


def block_table(rows):
    return tsv(rows[0].keys(), [list(row.values()) for row in rows])


def omission_table(influence):
    header = ('omit_1', 'omit_2', 'block_1', 'block_2', 'block_3', 'block_4', 'block_5', 'block_6', 'median')
    return tsv(header, [[*q, *(['-'] * (2 - len(q))), *ratios, m] for q, ratios, m in influence])
