"""Optional private reproduction. Emit no raw identifiers or file paths."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay


def observe(samples, arm, profile):
    answers, frames = [], []
    for i, sample in enumerate(samples, 1):
        trace, tape = sample['trace'], sample['crj_tape']
        replay.check(trace['error'] is None and not trace['handoffs'] and 'physical' not in trace)
        sites = []
        for dispatch, clocks in zip(trace['batches'], tape['batches'], strict=True):
            replay.check(dispatch['strategy'] == arm and not dispatch['fallback'])
            replay.check(clocks.get('trace_profile') == ('expanded-v1' if profile == 'expanded' else None))
            sites.append([dispatch['reason'], dispatch['plus'], dispatch['inverse'], clocks['predicate_known'],
                          clocks['trace_omitted'], clocks.get('trace_status')])
        batch, = [b for b in trace['batches'] if b['eligible']]
        shape = [batch[k] for k in ('rows','sources','targets','pairs','events','edges','rounds')]
        replay.check(tape['records'] in (0, 1) and bool(tape['bytes']) == bool(tape['records']))
        frames.append([i, arm, shape, sites, tape['records'], tape['sha256'] if tape['records'] else None])
        answers.append([i, sample['status'], sample['reference'], sample['id_rows'], sample.get('typed')])
    return replay.commitment(answers), replay.commitment(frames)


def controls(m, receipt, cap, arm):
    replay.check(m['crj'] == arm and m['requested_anchor'] == 'baseline' and m['stats'] is False)
    replay.check(m['reference_sha256'] == receipt['reference_sha256'] and m['blank_node_check'] == 'isolated-v1'
                 and m['cross_variant'] is False and m['reference_variant'] == 'derived-55-v1')
    replay.check((m['max_rows'], m['max_bytes']) == replay.LIMITS[cap])
    replay.check(m['cgroup_v2'] == {'memory.max': 12288 << 20, 'memory.swap.max':0, 'memory.oom.group':1})
    replay.check([m[k] for k in ('cache_mib','memory_mib','timeout_s','grace_s','rayon_num_threads')]
                 == [6144, 1024, 60, 2, '4'])


def recheck(repo, folders, v3, frozen):
    replay.run(repo)
    from bench.vldb.crj.prefixes import subset
    receipt = json.loads((replay.HERE/'receipt.json').read_bytes())
    raw = v3.read_bytes()
    replay.check(replay.digest(raw) == receipt['reference_sha256'])
    ref = json.loads(raw)
    order, old = replay.history(repo)
    replay.check(all(ref['answers'][key] == old['paired'][key]['typed'] for key in order))
    slots = [(p,c,arm) for p,c,first in replay.GRID
             for arm in sorted(replay.ARMS, key=lambda x: x != first)]
    boots, workers = set(), {}
    for (profile,cap,arm), folder in zip(slots, folders, strict=True):
        m, samples = subset.load(folder)
        controls(m, receipt, cap, arm)
        replay.check(all(ref['query_sha256'][k] == m['query_sha256'][k] for k in order))
        boots.add(m['boot'])
        binary = m['binaries']['ids']
        replay.check(workers.setdefault(profile, binary) == binary)
        with (folder.with_name(folder.name + '.private')/'events.trace').open('rb') as stream:
            result = subset.audit(folder, stream)
        replay.check(result['private_bytes_checked'])
        answers, frames = observe(samples, arm, profile)
        replay.check(answers == receipt['folds']['answers'][cap])
        replay.check(frames == receipt['folds']['frames'][profile][arm])
    replay.check(len(boots) == 1 and all(boots) and len(set(workers.values())) == 2)
    replay.check(not frozen or workers == receipt['worker_sha256'])


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo', type=Path, default=replay.HERE.parents[2])
    cli.add_argument('--v3', required=True, type=Path)
    cli.add_argument('--frozen-binaries', action='store_true')
    cli.add_argument('folders', type=Path, nargs=8)
    args = cli.parse_args()
    try:
        recheck(args.repo, args.folders, args.v3, args.frozen_binaries)
    except Exception:
        cli.exit(1, 'Private check failed. Retain all attempts.\n')
    print('Eight private streams checked. Operator and answer folds match on one boot.')
