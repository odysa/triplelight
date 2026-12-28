"""Pure accounting for the separately registered PSO crossover. Python 3.12, standard library."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import permutations, product
import json
import math
import re
from statistics import median

__all__ = ['merge']
_LAYOUTS = tuple(f'{d}_{p}' for d in ('uniform', 'skew')
                 for p in ('alternate', 'partial', 'cluster'))
_PLAN = '83e8542ea0ae7889b7c91377b1bea6db54c896ad814be371720d95cef66ceda1'
_ORACLE = 'b1f0506f77e89608dfba1915a36f49c28126032257a9cf5c4b1eb0ffe2301e69'
_MIRRORS = ((0, 4), (1, 3), (2, 5))
_MODES = ('ids', 'http')
_ARMS = ('main', 'off', 'fence')
_CONTRASTS = (('main', 'off'), ('off', 'fence'), ('main', 'fence'))
_CACHES = ('first', 'repeat')
_BLOCKS = range(6)
_PHASES = range(4)
_SETTINGS = ('platform', 'cache_mib', 'memory_mib', 'max_bytes', 'timeout_s',
             'grace_s', 'startup_s', 'rayon_threads', 'id_row_cap')
_COST = ('peak_bytes', 'cpu_us', 'user_us', 'system_us', 'startup_ns', 'session_ns',
         'minflt', 'majflt', 'inblock', 'oublock', 'nvcsw', 'nivcsw')


def _digest(obj):
    stable = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
    return sha256(stable.encode('ascii')).hexdigest()


def _nat(value):
    return type(value) is int and 0 <= value < 1 << 64


def _pos(value):
    return _nat(value) and value > 0


def _sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _design(plan):
    _require(type(plan) is list and len(plan) == 216, 'expected 216 sessions')
    _require(_digest(plan) == _PLAN, 'assignment differs from registration')
    ids, cells, groups = set(), {}, defaultdict(list)
    for i, rec in enumerate(plan):
        _require(type(rec) is dict, 'invalid assignment')
        name, b, pos = rec.get('id'), rec.get('block'), rec.get('position')
        layout, api, arm = rec.get('layout'), rec.get('mode'), rec.get('arm')
        phases = rec.get('phases')
        _require(type(name) is str and name and name not in ids, 'duplicate or missing id')
        _require(layout in _LAYOUTS and api in _MODES and arm in _ARMS and
                 _nat(b) and b < 6 and _nat(pos) and pos < 3, 'invalid assignment labels')
        _require(type(phases) is list and len(phases) == 4 and
                 all(_nat(p) for p in phases) and sorted(phases) == list(_PHASES),
                 'expected a permutation of [0,1,2,3]')
        key = (layout, api, b)
        triplet = groups[key]
        _require(len(triplet) == pos and (not triplet or phases == triplet[0]['phases']),
                 'position or phases differ from matched order')
        _require((*key, arm) not in cells, 'duplicate block arm')
        ids.add(name)
        triplet.append(rec)
        cells[(*key, arm)] = dict(rec, ordinal=i)
    orders = {k: tuple(r['arm'] for r in rows) for k,rows in groups.items()}
    for layout, api in product(_LAYOUTS, _MODES):
        _require({orders.get((layout,api,b)) for b in _BLOCKS} == set(permutations(_ARMS)),
                 'missing Williams permutation')
    return ids, cells, orders


def _expect(expected):
    _require(type(expected) is dict and type(expected.get('files')) is dict
             and type(expected.get('answers')) is list, 'missing oracle')
    _require(_digest(expected) == _ORACLE, 'oracle differs from registration')
    files = expected['files']
    for f in [f'q{i}.rq' for i in _PHASES] + [f'{d}.nt' for d in _LAYOUTS]:
        meta = files.get(f)
        _require(type(meta) is dict and _pos(meta.get('bytes')) and _sha(meta.get('sha256')),
                 'unbound fixture file')
    raw = [files[f'q{p}.rq']['sha256'] for p in _PHASES]
    _require(len(set(raw)) == 4 and len({files[d+'.nt']['sha256'] for d in _LAYOUTS}) == 6,
             'reused fixture identity')
    bags = {}
    for row in expected['answers']:
        _require(type(row) is dict, 'invalid oracle row')
        layout, p, h = row.get('layout'), row.get('phase'), row.get('bag_sha256')
        _require(layout in _LAYOUTS and _nat(p) and p < 4 and (layout,p) not in bags
                 and _nat(row.get('rows')) and row['rows'] == 40960 and _sha(h), 'oracle cell')
        bags[layout,p] = h
    _require(len(bags) == 24 and len(set(bags.values())) == 4, 'incomplete oracle')
    for p in _PHASES:
        _require(len({bags[d,p] for d in _LAYOUTS}) == 1, 'layout-dependent answers')
    return raw, bags


def _session_problems(r, assignment):
    api = assignment['mode']
    desired = {'TL_MERGE_SIP': 'fence'} if assignment['arm'] == 'fence' else {}
    if (r.get('schema') != 'pso-worker-1' or r.get('mode') != api or
            r.get('clock') != api+'_ns' or r.get('controls') != desired):
        yield 'worker_identity'
    if any(not _pos(r.get(k)) or r[k] != n for k,n in
           (('triples', 227328), ('rows', 40960), ('id_row_cap', 100000))):
        yield 'wrong_limits'
    if (r.get('platform') not in ('darwin', 'linux')
            or not all(_pos(r.get(k)) for k in ('cache_mib', 'memory_mib', 'max_bytes', 'rayon_threads'))
            or not all(type(r.get(k)) in (int,float) and 0 <= r[k] <= 86400
                       for k in ('timeout_s', 'grace_s', 'startup_s'))
            or min(r['timeout_s'], r['startup_s']) <= 0):
        yield 'settings'
    if tuple(r.get(k) for k in _SETTINGS[1:]) != (256, 1024, 32 << 20, 60, 2, 30, 1, 100000):
        yield 'unregistered_settings'
    stop, exit_code = ('eof',0) if api == 'ids' else ('SIGTERM',-15)
    if (r.get('status') != 'ok' or r.get('transport_ok') is not True or
            not _pos(r.get('pid')) or type(r.get('exit_code')) is not int or
            r.get('exit_code') != exit_code or r.get('stop') != stop):
        yield 'worker_lifecycle'
    if (not all(_nat(r.get(k)) for k in _COST)
            or not all(r[k] > 0 for k in ('peak_bytes', 'cpu_us', 'startup_ns', 'session_ns'))
            or abs(r['user_us'] + r['system_us'] - r['cpu_us']) > 1):
        yield 'worker_resources'


def _call_problems(c, proof, slot, phase, layout, api, cap, inputs, bags, wires, decoded):
    if c.get('status') != 'ok':
        yield 'not_completed'
        return
    if (not _nat(c.get('slot')) or c['slot'] != slot or
            not _nat(c.get('case')) or c['case'] != phase or
            c.get('input_sha256') != inputs[phase]):
        yield 'phase_identity'
    wire = c.get('query_sha256')
    if not _sha(wire) or wires.setdefault(phase, wire) != wire:
        yield 'wire_identity'
    h = c.get('sha256')
    if (not _sha(h) or not _pos(c.get('bytes')) or not _pos(cap) or c['bytes'] > cap or
            c.get('file') != f'{slot:03d}.srj'):
        yield 'body_metadata'
    elif decoded.setdefault(h, (bags[layout,phase], c['bytes'])) != (bags[layout,phase], c['bytes']):
        yield 'inconsistent_body_identity'
    if (proof.get('layout') != layout or not _nat(proof.get('phase')) or proof['phase'] != phase
            or not _nat(proof.get('rows')) or proof['rows'] != 40960
            or proof.get('bag_sha256') != bags[layout,phase] or proof.get('sha256') != h
            or proof.get('ok', True) is not True or proof.get('verified', True) is not True
            or proof.get('status', 'ok') != 'ok'):
        yield 'answer_evidence'
    t = c.get(api+'_ns')
    if not _pos(t) or not _pos(c.get('wall_ns')) or t > c['wall_ns'] or 'failure_ns' in c:
        yield 'invalid_clock'
    if api == 'ids':
        if ('http_ns' in c or 'http_status' in c or 'framing' in c
                or not _nat(c.get('id_rows')) or c['id_rows'] != 40960
                or not _pos(c.get('declared_bytes')) or c['declared_bytes'] != c.get('bytes')):
            yield 'ids_protocol'
    elif ('ids_ns' in c or 'id_rows' in c or 'declared_bytes' in c
          or not _nat(c.get('http_status')) or c['http_status'] != 200
          or c.get('framing') not in ('length','chunked')):
        yield 'http_protocol'


def _status(item):
    value = item.get('status', 'missing')
    if isinstance(value, str) and re.fullmatch('[a-z0-9_]{1,60}', value):
        return value
    return 'malformed'


def _proofs(entry, problems):
    records = entry.get('proofs')
    out = {}
    if type(records) is not list:
        problems.append('no_proofs')
        return out
    for p in records:
        i = p.get('slot') if type(p) is dict else None
        if not _nat(i) or i >= 8 or i in out:
            problems.append('duplicate_or_invalid_proof_slot')
            continue
        out[i] = p
    if len(out) != 8:
        problems.append('proof_count')
    return out


def _audit(plan, ids, observed, inputs, bags):
    _require(type(observed) is list, 'need an ordered observation list')
    entries, reports, decoded, wires, issues = {}, {}, {}, {}, []
    for i, entry in enumerate(observed):
        name = entry.get('id') if type(entry) is dict else None
        if type(name) is not str or name not in ids or name in entries:
            issues.append(dict(index=i, problem='duplicate_or_unknown_observation'))
        else:
            entries[name] = entry
    if list(entries) != [p['id'] for p in plan if p['id'] in entries]:
        issues.append(dict(problem='observation_order'))
    settings = None
    clean = accepted = 0
    coverage = defaultdict(Counter)
    for p in plan:
        name, layout, api, arm = p['id'], p['layout'], p['mode'], p['arm']
        item = entries.get(name, {})
        r = item.get('report')
        r = r if type(r) is dict else {}
        reports[name] = r
        problems = list(_session_problems(r,p))
        if r:
            config = {k:r.get(k) for k in _SETTINGS}
            if settings is None:
                settings = config
            elif config != settings:
                problems.append('settings_drift')
        records = r.get('calls')
        records = records if type(records) is list else []
        if len(records) != 8:
            problems.append('request_count')
        proofs = _proofs(item, problems)
        failures = []
        wall = 0
        for i,phase in enumerate(p['phases']*2):
            c = records[i] if i < len(records) and type(records[i]) is dict else {}
            why = list(_call_problems(c, proofs.get(i,{}), i, phase, layout, api,
                                      r.get('max_bytes'), inputs, bags, wires, decoded))
            coverage[layout,api,arm,_CACHES[i//4]][_status(c)] += 1
            if why:
                failures.append(dict(slot=i, phase=phase, status=_status(c), reasons=why))
            else:
                accepted += 1
                wall += c['wall_ns']
        if not failures and 'worker_resources' not in problems and wall + r['startup_ns'] > r['session_ns']:
            problems.append('session_shorter_than_calls')
        if problems or failures:
            issues.append(dict(id=name, worker_status=_status(r), problems=problems, slots=failures))
        else:
            clean += 1
    if len(set(wires.values())) != 4:
        issues.append(dict(problem='missing_or_aliased_wire_queries'))
    stats = [dict(layout=d, mode=m, arm=a, cache=c, assigned=24, statuses=dict(counts))
             for (d,m,a,c),counts in sorted(coverage.items())]
    passed = clean == 216 and accepted == 1728 and not issues
    return dict(passed=passed, assigned_sessions=216, clean_sessions=clean, assigned_calls=1728,
                valid_calls=accepted, coverage=stats, issues=issues), reports


def _series(a):
    values = sorted(a)
    n, total = len(values), sum(values)
    ranks = {f'p{p}_ns': values[(n*p+99)//100-1] for p in (50,95,99)}
    return dict(n=n, total_ns=total, active_qps=1e9*n/total, rows_per_s=40960e9*n/total,
                **ranks)


def _compare(x, y):
    left, right = _series(x), _series(y)
    a, b = left['total_ns'], right['total_ns']
    lost = [k for k in ('total_ns','p50_ns','p95_ns','p99_ns') if right[k] > left[k]]
    if b > a:
        lost.extend(('active_qps','rows_per_s'))
    return dict(reference=left, candidate=right, speedup=a/b, delta_ns=b-a,
                change_pct=100*(b-a)/a, adverse=lost,
                slower_calls=sum(i < j for i,j in zip(x,y,strict=True)),
                tied_calls=sum(i == j for i,j in zip(x,y,strict=True)))


def _increases(x, y, fields):
    return {k: [x[k], y[k]] for k in fields if y[k] > x[k]}


def _sensitivity(blocks):
    sums = {r['block']:(sum(r['a_ns']), sum(r['b_ns'])) for r in blocks}
    def ratio(subset):
        return sum(sums[b][0] for b in subset) / sum(sums[b][1] for b in subset)

    leave = [ratio([j for j in _BLOCKS if j != i]) for i in _BLOCKS]
    by_order = {tuple(r['order']):r for r in blocks}
    reversals = []
    for order,row in by_order.items():
        other = by_order[order[::-1]]
        if row['block'] < other['block']:
            reversals.append(dict(blocks=[row['block'],other['block']],
                                  geometric_speedup=math.sqrt(row['speedup']*other['speedup'])))
    split = []
    for axis in ('candidate_position','candidate_predecessor','candidate_first','adjacent'):
        groups = defaultdict(list)
        for r in blocks:
            groups[r[axis]].append(r['block'])
        for value,subset in groups.items():
            split.append(dict(axis=axis, value=value, blocks=subset, speedup=ratio(subset)))
    ratios = [r['speedup'] for r in blocks]
    return dict(phase_start_counts=[sum(r['phases'][0] == p for r in blocks) for p in _PHASES],
                block_speedup_median=median(ratios),
                block_speedup_geometric=math.prod(ratios)**(1/len(ratios)),
                slower_blocks=sum(x < y for x,y in sums.values()),
                tied_blocks=sum(x == y for x,y in sums.values()),
                leave_one_block_out=leave, min_leave_out=min(leave), max_leave_out=max(leave),
                reversed_order_pairs=reversals, order_splits=split)


def _window(cells, reports, orders, layout, mode, cache, reference, candidate):
    clock = mode + '_ns'
    offset = 4 * _CACHES.index(cache)
    blocks, losses = [], []
    for block in _BLOCKS:
        key = (layout,mode,block)
        a, b = cells[(*key,reference)], cells[(*key,candidate)]
        order = orders[key]
        pa, pb = a['position'], b['position']
        xs, ys = [], []
        for j,phase in enumerate(a['phases']):
            slot = offset+j
            x = reports[a['id']]['calls'][slot]
            y = reports[b['id']]['calls'][slot]
            xs.append(x[clock])
            ys.append(y[clock])
            worse = _increases(x, y, (clock, 'wall_ns', 'bytes'))
            if worse:
                losses.append(dict(block=block, slot=slot, phase=phase, higher=worse))
        delta = sum(ys) - sum(xs)
        blocks.append(dict(block=block, order=list(order), phases=a['phases'],
                           reference_id=a['id'], candidate_id=b['id'],
                           candidate_position=pb, candidate_first=pb < pa,
                           adjacent=abs(a['ordinal']-b['ordinal']) == 1,
                           interposed_sessions=abs(a['ordinal']-b['ordinal'])-1,
                           candidate_predecessor=order[pb-1] if pb else 'none',
                           a_ns=xs, b_ns=ys, delta_ns=delta, speedup=sum(xs)/sum(ys),
                           change_pct=100*delta/sum(xs)))

    def select(phase=None, position=None, skip_first=False):
        left, right = [], []
        for r in blocks:
            for j,p in enumerate(r['phases']):
                if ((phase is not None and p != phase) or
                        (position is not None and j != position) or (skip_first and j == 0)):
                    continue
                left.append(r['a_ns'][j])
                right.append(r['b_ns'][j])
        return _compare(left, right)

    total = select()
    for arm,field in ((reference, 'reference'),(candidate, 'candidate')):
        rows = [row for block in _BLOCKS
                for row in reports[cells[layout,mode,block,arm]['id']]['calls'][offset:offset+4]]
        summary = total[field]
        summary['result_bytes'] = sum(row['bytes'] for row in rows)
        summary['wire_wall_ns'] = sum(row['wall_ns'] for row in rows)
        if mode == 'http':
            summary['payload_bytes_per_s'] = 1e9*summary['result_bytes']/summary['total_ns']
    for k in ('result_bytes','wire_wall_ns'):
        if total['candidate'][k] > total['reference'][k]:
            total['adverse'].append(k)
    if mode == 'http' and total['candidate']['payload_bytes_per_s'] < total['reference']['payload_bytes_per_s']:
        total['adverse'].append('payload_bytes_per_s')
    return dict(layout=layout, mode=mode, clock=clock, cache=cache,
                reference=reference, candidate=candidate, aggregate=total,
                blocks=blocks, losses=losses, sensitivity=_sensitivity(blocks),
                by_phase=[dict(phase=p, **select(phase=p)) for p in _PHASES],
                by_position=[dict(position=p, **select(position=p)) for p in _PHASES],
                omit_first_position=select(skip_first=True))


def _lifetime(rows):
    peaks = [r['peak_bytes'] for r in rows]
    sums = {k:sum(r[k] for r in rows) for k in _COST if k != 'peak_bytes'}
    return dict(n=len(rows), max_peak_bytes=max(peaks), median_peak_bytes=median(peaks),
                whole_session_qps=1e9*8*len(rows)/sums['session_ns'], **sums)


def _resources(cells, reports, layout, mode, reference, candidate):
    left, right, blocks = [], [], []
    for block in _BLOCKS:
        x, y = (cells[layout,mode,block,k]['id'] for k in (reference,candidate))
        a, b = reports[x], reports[y]
        left.append(a)
        right.append(b)
        blocks.append(dict(block=block, reference_id=x, candidate_id=y,
                           a={k:a[k] for k in _COST}, b={k:b[k] for k in _COST},
                           higher=_increases(a,b,_COST),
                           whole_session_speedup=a['session_ns']/b['session_ns']))
    a, b = _lifetime(left), _lifetime(right)
    lost = _increases(a, b, [k for k in a if k not in ('n', 'whole_session_qps')])
    return dict(layout=layout, mode=mode, reference=reference, candidate=candidate, blocks=blocks,
                aggregate=dict(reference=a, candidate=b, higher=lost,
                               whole_session_speedup=a['session_ns']/b['session_ns'],
                               throughput_loss=b['session_ns'] > a['session_ns']))


def _mirror_estimate(ratios):
    """Ratios use candidate time divided by reference time throughout."""
    logs = [math.log(v) for v in ratios]
    paired = [(logs[i] + logs[j]) / 2 for i, j in _MIRRORS]
    return dict(
        by_block=ratios,
        by_mirror=[math.exp(v) for v in paired],
        geometric_ratio=math.exp(sum(paired) / 3),
        leave_pair_out=[math.exp((sum(paired) - v) / 2) for v in paired],
        higher_blocks=sum(v > 1 for v in ratios),
    )


def _paired_costs(cells, reports, layout, mode, clock, cache):
    def cost(row):
        report = reports[row['id']]
        if clock == 'session_ns':
            return report[clock]
        offset = 4 * _CACHES.index(cache)
        return sum(c[clock] for c in report['calls'][offset:offset + 4])

    off, fence, gaps = [], [], []
    for b in _BLOCKS:
        o, f = (cells[layout,mode,b,a] for a in ('off', 'fence'))
        off.append(cost(o))
        fence.append(cost(f))
        gaps.append(f['ordinal'] - o['ordinal'])

    def ratio(test):
        included = [i for i in _BLOCKS if test(gaps[i])]
        return sum(fence[i] for i in included) / sum(off[i] for i in included)

    estimate = _mirror_estimate([f / o for f, o in zip(fence, off, strict=True)])
    return dict(
        layout=layout, off_ns=off, fence_ns=fence, signed_gap=gaps,
        ratio_of_sums=sum(fence) / sum(off),
        adjacent_ratio=ratio(lambda x: abs(x) == 1),
        separated_ratio=ratio(lambda x: abs(x) == 2),
        fence_first_ratio=ratio(lambda x: x < 0),
        off_first_ratio=ratio(lambda x: x > 0),
        **estimate,
    )


def _crossover(cells, reports):
    contrasts = []
    for degree, mode in product(('uniform', 'skew'), _MODES):
        clocks = [(mode + '_ns', c) for c in _CACHES] + [('wall_ns', c) for c in _CACHES]
        for clock, cache in clocks + [('session_ns', 'whole')]:
            costs = {
                placement: _paired_costs(
                    cells, reports, f'{degree}_{placement}', mode, clock, cache
                )
                for placement in ('alternate', 'partial', 'cluster')
            }
            ratios = [a / b for a, b in zip(
                costs['cluster']['by_block'], costs['partial']['by_block'], strict=True
            )]
            contrasts.append(dict(
                degree=degree, mode=mode, clock=clock, cache=cache,
                placements=costs, cluster_over_partial=_mirror_estimate(ratios),
            ))
    return dict(
        ratio='fence_time_over_off_time', mirrors=[list(pair) for pair in _MIRRORS],
        contrasts=contrasts,
    )


def merge(plan, observed, expected):
    """Validate the complete panel first. Trust case proof issuance to the independent verifier."""
    ids, cells, orders = _design(plan)
    inputs, bags = _expect(expected)
    pins = dict(plan=_digest(plan), observed=_digest(observed), expected=_digest(expected))
    gate, reports = _audit(plan, ids, observed, inputs, bags)
    out = dict(schema='pso-crossover-merge-1', canonical_sha256=pins, gate=gate, analysis=None)
    if not gate['passed']:
        return out
    timings, workers = [], []
    for layout,mode,(a,b) in product(_LAYOUTS, _MODES, _CONTRASTS):
        workers.append(_resources(cells, reports, layout, mode, a, b))
        for cache in _CACHES:
            timings.append(_window(cells, reports, orders, layout, mode, cache, a, b))
    out['analysis'] = dict(latency=timings, lifetime=workers, crossover=_crossover(cells, reports))
    return out
