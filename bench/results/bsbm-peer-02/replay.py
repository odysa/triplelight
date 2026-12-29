#!/usr/bin/env python3
"""Verify the Explore data files, replay all public calculations and regenerate the figure in memory."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import block_table, omission_table, report
from figure import render
from ledger import HERE, TRIALS, read, require

FILES = {'README.md', 'METHODS.md', 'ledger.py', 'compare.py', 'figure.py', 'replay.py', 'test_replay.py',
         'reference.tsv', 'processes.tsv', 'calls.tsv.gz', 'results.json', 'blocks.tsv',
         'omissions.tsv', 'mix.svg'}


def manifest(expected):
    body = (HERE / 'SHA256SUMS').read_bytes()
    if expected is not None:
        require(sha256(body).hexdigest() == expected, 'unexpected manifest')
    verified = set()
    for line in body.decode('ascii').splitlines():
        key, name = line.split('  ', 1)
        require(name in FILES and name not in verified, 'unexpected file entry')
        entry = HERE / name
        require(entry.is_file() and not entry.is_symlink(), 'missing or linked artifact')
        require(sha256(entry.read_bytes()).hexdigest() == key, 'material changed ' + name)
        verified.add(name)
    require(verified == FILES, 'incomplete manifest')


def products(trials):
    stats, rows, effects = report(trials)
    return {
        'results.json': (json.dumps(stats, sort_keys=True, indent=2, allow_nan=False) + '\n').encode(),
        'blocks.tsv': block_table(rows),
        'omissions.tsv': omission_table(effects),
        'mix.svg': render(stats, rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--pin', help='external SHA-256 of SHA256SUMS')
    parser.add_argument('--oracle', type=Path, help='optional matching repository oracle.tsv')
    parser.add_argument('--emit', choices=['results.json', 'blocks.tsv', 'omissions.tsv', 'mix.svg'])
    args = parser.parse_args()
    manifest(args.pin)
    output = products(read(args.oracle.read_bytes() if args.oracle else None))
    for name, blob in output.items():
        require((HERE / name).read_bytes() == blob, 'derived output differs ' + name)
    if args.emit:
        sys.stdout.buffer.write(output[args.emit])
        return
    stats = json.loads(output['results.json'])
    for trial in TRIALS:
        data = stats['trials'][trial]
        c = data['comparisons']['O/P']
        print(trial, data['workload']['matched'], 'SELECT and', data['count_gates']['matched'],
              'COUNT grades matched. Median O/P', f"{c['wall_median']:.6f}", 'P faster in',
              c['wall_wins'], 'of 6 blocks.')
    print('Computed median after subtraction', stats['fixed_trace']['selected']['median'])
    print('All published tables and the SVG reproduced.')


if __name__ == '__main__':
    main()
