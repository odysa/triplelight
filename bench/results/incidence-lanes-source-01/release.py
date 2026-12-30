"""Restore the lane worker and the closed acquisition kit from pinned inputs."""
import argparse
import gzip
from hashlib import sha256
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parent
PACKED = ROOT.parent / 'incidence-packed-source-01'
KIT = 'c32d800588d8efc0fbaee35265b0c1a8a848898496ec5a35d63a0b97b17aa1b7'
SOURCE = 'a6d4e435493e17b10a67e2b990c34b7035d4d49099cfd8d62b653d9bb4ec6e01'
BASE = '194ad9940296108cb60a6a5baf0404a80eca8cb4fabfa38a50edbfef42815c81'
PRIOR = 'cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930'
CONTROLS = ('guard', 'stream', 'anchors', 'joint')


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def read(path, pin=None):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_size < 4 << 20, f"small regular file required {path}")
    data = path.read_bytes()
    need(pin is None or digest(data) == pin, f"changed file {path.name}")
    return data


def listing(data):
    files = {}
    for entry in data.decode('ascii').splitlines(keepends=True):
        match = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_./-]+)\n', entry)
        need(match, "invalid checksum record")
        mark, name = match.groups()
        need(name not in files and all(part not in ('', '.', '..') for part in name.split('/')),
             "duplicate or unsafe filename")
        files[name] = mark
    need(files, "empty inventory")
    return files


def verify(root, manifest='SHA256SUMS', pin=None):
    files = listing(read(root/manifest, pin))
    seen = set()
    for child in root.rglob('*'):
        name = child.relative_to(root).as_posix()
        if stat.S_ISDIR(child.lstat().st_mode):
            need(any(f.startswith(name + '/') for f in files), f"extra directory {name}")
        else:
            need(name == manifest or name in files, f"extra file {name}")
            read(child, files.get(name))
            seen.add(name)
    need(seen == files.keys() | {manifest}, "missing inventory members")


def source(base):
    current = ROOT/'candidate'
    prior = base/'candidate'
    need(prior.resolve(strict=True) == prior, "physical absolute packed source path required")
    old = listing(read(prior/'SOURCE.sha256', BASE))
    files = {'SOURCE.sha256': read(current/'SOURCE.sha256', SOURCE)}
    for name, mark in listing(files['SOURCE.sha256']).items():
        origin = prior if old.get(name) == mark else current
        need((origin/name).resolve(strict=True) == origin/name, "source link")
        files[name] = read(origin/name, mark)
    return files


def acquisition():
    root = ROOT/'acquisition'
    files = {'SHA256SUMS': read(root/'SHA256SUMS', KIT)}
    roster = listing(files['SHA256SUMS'])
    archived = {f'prior.{arm}.tsv.gz' for arm in CONTROLS}
    need(archived <= roster.keys(), "missing prior commitments")
    need(roster['candidate.sha256'] == SOURCE and roster['prior.sha256'] == PRIOR, "lineage")
    need({p.name for p in root.iterdir()} == (roster.keys() - archived) | files.keys(), "roster")
    for name in roster.keys() - archived:
        data = read(root/name)
        if name == 'audit.py':
            data += b'\n'
        if name == 'README.md':
            original = Path('/', 'private', 'tmp').as_posix().encode()
            data = data.replace(b'the physical temporary directory', original)
        need(digest(data) == roster[name], f"historical bytes {name}")
        files[name] = data
    raw = listing(files['prior.sha256'])
    controls = {arm: (raw[arm+'.tsv'], roster[f'prior.{arm}.tsv.gz']) for arm in CONTROLS}
    return files, controls


def archive(data, raw_pin, gzip_pin):
    if digest(data) == raw_pin:
        encoded = gzip.compress(data, compresslevel=9, mtime=0)
        # The gzip header's OS byte depends on the producing platform and Python.
        for os_byte in (19, 3, 255):
            data = encoded[:9] + bytes([os_byte]) + encoded[10:]
            if digest(data) == gzip_pin:
                break
    need(digest(data) == gzip_pin, "exact control archive required, check input and zlib")
    need(digest(gzip.decompress(data)) == raw_pin, "control payload mismatch")
    return data


def add_controls(files, controls, path):
    need(path.resolve(strict=True) == path and path.is_dir(), "physical absolute control directory")
    for arm, pins in controls.items():
        name = f'prior.{arm}.tsv.gz'
        options = [p for p in (path/(arm+'.tsv'), path/name) if p.exists() or p.is_symlink()]
        need(len(options) == 1, f"need one raw or archived control for {arm}")
        files[name] = archive(read(options[0]), *pins)


def write(root, files):
    root.mkdir(mode=0o700)
    for name, data in sorted(files.items()):
        path = root/name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default=PACKED, type=Path, help='packed source packet root')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('check')
    commands.add_parser('source').add_argument('destination', type=Path)
    full = commands.add_parser('restore')
    full.add_argument('controls', type=Path)
    full.add_argument('destination', type=Path)
    args = parser.parse_args()
    verify(ROOT)
    worker = source(args.base)
    kit, controls = acquisition()
    if args.action == 'check':
        print('verified release, worker and collector sources excluding four external controls')
        return
    protected = [ROOT, args.base]
    if args.action == 'restore':
        add_controls(kit, controls, args.controls)
        protected.append(args.controls)
    out = args.destination
    need(out.resolve() == out and all(not out.is_relative_to(root) for root in protected),
         "external physical absolute destination required")
    out.mkdir(mode=0o700)
    write(out/'candidate', worker)
    verify(out/'candidate', 'SOURCE.sha256', SOURCE)
    print(SOURCE, ' candidate/SOURCE.sha256')
    if args.action == 'restore':
        write(out/'acquisition', kit)
        verify(out/'acquisition', 'SHA256SUMS', KIT)
        print(KIT, ' acquisition/SHA256SUMS')


if __name__ == '__main__':
    main()
