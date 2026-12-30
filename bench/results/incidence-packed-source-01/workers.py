"""Synthetic-only trace preflight and authenticated previous-generation guard."""
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release as dist
from release import GUARD, ROOT, digest, fresh, listing, need, read

dist.verify()
sys.path.insert(0, str(dist.KIT))
import checks
import gate
from gate import a, m, r


def run_trace(folder, label, binary, binary_hash, image, image_hash, arm):
    with r.immutable(binary, binary_hash, image, image_hash):
        with (folder/(label+'.tsv')).open('xb') as out, (folder/(label+'.err')).open('xb') as err:
            subprocess.run([binary, image, arm, 'trace', '1'], cwd=folder, env=r.ENV,
                           stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=240, check=True)
    need(read(folder/(label+'.err')) == b'', 'worker stderr')
    return read(folder/(label+'.tsv'))


def fixture():
    marks = listing(ROOT/'tiny.sha256')
    files, ledger, graph = gate.pilot()
    for item in ('image.coarse', 'truth.tsv'):
        need(digest(files[item]) == marks.pop(item), 'fixture identity')
    test = a.Assignment(ledger, files['truth.tsv'], files['geometry.tsv'], graph)
    tables = {}
    for arm in m.VARIANTS:
        tables[arm] = checks.encoded(checks.counts(test, arm))
        need(digest(tables[arm]) == marks.pop(arm+'.tsv'), 'tiny trace '+arm)
    need(not marks, 'tiny ledger')
    # The old trace has 36 columns and a 272-byte row. Its other fields
    # must agree with the independent Python expectations for the guard.
    old = []
    for record in a.read_rows(tables['guard'], a.HEADER):
        fields = list(record[:len(a.OLD)])
        fields[8] = a.BASE_SIZE * len(ledger)
        old.append(fields)
    tables['prior'] = m.tsv(a.OLD, old)
    return files['image.coarse'], tables


def smoke(directory):
    image, tables = fixture()
    prior, current = directory/'prior', directory/'candidate'
    out = directory/'trace-smoke'
    fresh(out)
    r.write(out/'tiny.coarse', image)
    for label, expected in tables.items():
        exe, arm = (prior, 'guard') if label == 'prior' else (current, label)
        observed = run_trace(out, label, exe, r.digest(exe), out/'tiny.coarse', a.MINI, arm)
        need(observed == expected, 'trace mismatch '+label)
    print('tiny traces match the historical candidate and earlier guard schema')


def prepare(directory, image):
    out = directory/'prior-run'
    exe = directory/'prior'
    fresh(out)
    raw = run_trace(out, 'guard', exe, r.digest(exe), image, a.IMAGE, 'guard')
    need(digest(raw) == GUARD, 'guard trace differs from historical data')
    print(GUARD)


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    if args == ['offline']:
        fixture()
        print('tiny images and eight independently reconstructed trace hashes match')
    elif len(args) == 2 and args[0] == 'smoke':
        smoke(Path(args[1]))
    elif len(args) == 3 and args[0] == 'guard':
        prepare(Path(args[1]), Path(args[2]))
    else:
        sys.exit('usage: workers.py offline | smoke BUILD | guard BUILD VERIFIED_IMAGE')


if __name__ == '__main__':
    main()
