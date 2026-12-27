"""Recompute anonymous operator and answer commitments from registered public cuts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PIN = '3bb2d3d5a8d98afd9a9635a23b1fc3b2d8d74d789a535096a62cf65a8655a681'
REFERENCE = '8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da'
ARMS = ('paired', 'meeting')
BUDGETS = {'standard': (4096, 65536), 'expanded': (524288, 1048576)}
LIMITS = {'primary': (100000, 33554432), 'high': (1000000, 536870912)}
GRID = (('standard', 'primary', 'paired'), ('expanded', 'primary', 'meeting'),
        ('expanded', 'high', 'paired'), ('standard', 'high', 'meeting'))


def check(condition):
    if not condition:
        raise ValueError('evidence differs from the registered check')


def digest(raw):
    return sha256(raw).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def commitment(data):
    return digest(canonical(data))


def history(repo):
    sys.path.insert(0, str(repo.resolve()))
    from bench.vldb.crj.prefixes import subset
    panel = subset.PANEL.read_bytes()
    check(digest(panel) == subset.PIN and digest(subset.REFERENCE.read_bytes()) == REFERENCE)
    order = list(json.loads(panel)['query_sha256'])
    check(len(order) == 10)
    old = {arm: subset.certified(arm) for arm in ARMS}
    check(all(set(h) == set(order) for h in old.values()))
    return order, old


def expected(order, old):
    # Fold the original horizon separately for each evidence channel. Order
    # is significant even when two different cases share a transcript.
    frames, answers = {}, {}
    for cap, (limit, _) in LIMITS.items():
        vector = []
        for i, key in enumerate(order, 1):
            typed = old['paired'][key]['typed']
            check(typed == old['meeting'][key]['typed'])
            ok = typed[0] <= limit
            vector.append([i, 'ok' if ok else 'oversized_rows', 'match' if ok else 'incomplete',
                           typed[0], typed if ok else None])
        answers[cap] = commitment(vector)
    for profile, (pairs, events) in BUDGETS.items():
        frames[profile] = {}
        for arm in ARMS:
            vector = []
            for i, key in enumerate(order, 1):
                h = old[arm][key]
                fit = h['pairs'] <= pairs and h['events'] <= events
                shape = [h[k] for k in ('rows','sources','targets','pairs','events','edges','rounds')]
                state = 'complete' if profile == 'expanded' else None
                sites = [['eligible', i != 1, False, True, not fit, state]]
                if i == 4:
                    sites.append(['fixed', True, False, True, True, 'declined' if state else None])
                vector.append([i, arm, shape, sites, int(fit), h['trace_sha256'] if fit else None])
            frames[profile][arm] = commitment(vector)
    return dict(answers=answers, frames=frames)


def validate(receipt, order, old):
    from bench.vldb.crj.prefixes import subset
    check(receipt['format'] == 'wd-tape-01' and receipt['panel_sha256'] == subset.PIN)
    check(receipt['store_sha256'] == subset.MANIFEST and receipt['grid'] == list(map(list, GRID)))
    check(receipt['caps'] == {k:list(v) for k,v in LIMITS.items()})
    check(receipt['attested'] == dict(boots=1, starts=8, private_rechecks=8, initially_cold=8,
                                      tracked_files=6, oom_kills=0))
    check(receipt['folds'] == expected(order, old))
    for arm in ARMS:
        data = [old[arm][k] for k in order]
        check(data[3]['trace_sha256'] == data[7]['trace_sha256'])
        check(data[3]['rows'] != data[7]['rows'] and data[3]['typed'] != data[7]['typed'])
        check((data[5]['pairs'], data[5]['typed'][0]) == (413014,709993))
        check((data[6]['pairs'], data[6]['bound']['positive'], data[6]['typed'][0]) == (28,0,0))


def coverage(order, old):
    h = old['paired']
    masks = {}
    for profile, cap, _ in GRID:
        p, e = BUDGETS[profile]
        a = {k for k in order if h[k]['typed'][0] <= LIMITS[cap][0]}
        fitted = [{k for k in order if arm[k]['pairs'] <= p and arm[k]['events'] <= e}
                  for arm in old.values()]
        check(fitted[0] == fitted[1])
        masks[profile, cap] = a, fitted[0]
    small = set(order) - {order[5]}
    for (profile, cap), (answers, tapes) in masks.items():
        check(answers == (small if cap == 'primary' else set(order)))
        check(tapes == (small if profile == 'standard' else set(order)))
    return masks


def tables(order, old):
    from bench.vldb.crj.prefixes import prices
    catalog = prices.catalog()
    masks = coverage(order, old)
    lines = ['| Recorder | Result cap | First policy | Typed | Rows | Matched tapes | Both |',
             '|---|---|---|---:|---:|---:|---:|']
    both = typed = tapes = 0
    for profile, cap, first in GRID:
        a, t = masks[profile, cap]
        n = sum(old['paired'][k]['typed'][0] for k in a)
        lines.append(f'| {profile} | {cap} | {first} | {len(a)} | {n:,} | {len(t)} | {len(a & t)} |')
        both += 2 * len(a & t)
        typed += 2 * len(a)
        tapes += 2 * len(t)
    check((typed, tapes, both) == (76, 76, 74))
    lines += ['', '| Position | Paired E | Meeting E | Paired U | Meeting U |',
              '|---|---:|---:|---:|---:|']
    small, full = (masks[profile, 'high'][1] for profile in BUDGETS)
    groups = [(str(i), [key]) for i, key in enumerate(order, 1)] + [('Nine', small), ('Ten', full)]
    for title, keys in groups:
        cells = []
        for price in ('events', 'cells'):
            for arm in ARMS:
                costs = [catalog[arm, k]['prices'][price] for k in keys]
                paid = sum(x['paid'] for x in costs)
                opt = sum(x['historical_opt'] for x in costs)
                check(0 < opt <= paid and (price != 'events' or paid <= 2 * opt))
                if title == 'Nine':
                    check(paid < 2 * opt)
                if price == 'cells' and title in ('5','7'):
                    check(paid > 2 * opt)
                if price == 'cells' and title == 'Ten':
                    check(paid > 5 * opt)
                cells.append(f'{paid}/{opt}')
        lines.append('| ' + ' | '.join([title, *cells]) + ' |')
    return '\n'.join(lines)


def run(repo, mixed_only=False):
    raw = (HERE/'receipt.json').read_bytes()
    check(digest(raw) == PIN)
    order, old = history(repo)
    validate(json.loads(raw), order, old)
    sys.path.insert(0, str(HERE))
    from mixed import check_frontier
    lower = check_frontier(order, old)
    if mixed_only:
        return lower
    block = tables(order, old)
    body = (HERE/'README.md').read_text()
    check(body.count('<!-- begin verified tables -->\n'+block+'\n<!-- end verified tables -->') == 1)
    check(all(line in body for line in lower.splitlines()))
    return block+'\n\n'+lower


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo', type=Path, default=HERE.parents[2])
    cli.add_argument('--mixed-only', action='store_true', help='omit the distinct-only ledger')
    args = cli.parse_args()
    try:
        print(run(args.repo, args.mixed_only))
    except Exception:
        cli.exit(1, 'Registered evidence failed verification.\n')
