"""Independent synthetic preflight. This cannot create an acquisition seal."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release

release.verify(release.ROOT)
release.acquisition()
sys.path.insert(0, str(release.ROOT/'acquisition'))
import checks
from gate import a, m, need, pilot, r


def expectations():
    files, plan, graph = pilot()
    test = a.Assignment(plan, files['truth.tsv'], files['geometry.tsv'], graph)
    tables = {}
    for arm in m.VARIANTS:
        rows = checks.counts(test, arm)
        tables[arm] = checks.encoded(rows)
        need(test.parse(tables[arm], arm, 'trace', 1)[0] == rows, 'fixture trace '+arm)
    need(len(tables) == 13 and len(test.selected) == 546, 'fixture coverage')
    return files, tables


def run(exe, pin, out, files, tables):
    need(not out.is_relative_to(release.ROOT), 'external output directory required')
    with r.attempt(out):
        for name, data in files.items():
            r.write(out/name, data)
        r.write(out/'binary.sha256', (pin+'\n').encode('ascii'))
        previous = 0
        done = set()
        for job in r.jobs('mini'):
            label, arm, kind, _, fault = job
            if kind != 'trace':
                continue
            image = (fault or 'image') + '.coarse'
            with r.immutable(exe, pin, out/image, a.sha(files[image])):
                r.capture(out, job, exe, out/image)
            raw = release.read(out/(label+'.tsv'))
            rc = r.obj(out/(label+'.rc'))
            r.validate(job, release.read(out/(label+'.launch')), rc, previous,
                       raw, release.read(out/(label+'.err')))
            previous = rc['end_ns']
            if fault is None:
                need(raw == tables[arm], 'counter mismatch '+arm)
            done.add(label)
        need(done == tables.keys() | {'fault-'+f for f in r.FAULTS}, 'missing controls')


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    if args != ['offline'] and len(args) != 3:
        sys.exit('usage: smoke.py offline | smoke.py BINARY SHA256 FRESH_ABSOLUTE_DIR')
    files, tables = expectations()
    if args != ['offline']:
        run(Path(args[0]), r.pin(args[1]), Path(args[2]), files, tables)
    for name in ('image.coarse', 'truth.tsv'):
        print(a.sha(files[name]), ' '+name)
    for arm, raw in sorted(tables.items()):
        print(a.sha(raw), ' '+arm+'.tsv')


if __name__ == '__main__':
    main()
