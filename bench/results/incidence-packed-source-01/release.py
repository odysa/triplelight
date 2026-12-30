"""Verify the release and restore the exact closed historical acquisition kit."""
from hashlib import sha256
import gzip
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parent
KIT = ROOT / 'acquisition'
SOURCE = '194ad9940296108cb60a6a5baf0404a80eca8cb4fabfa38a50edbfef42815c81'
PRIOR = '9c2eb99947cfc3914be10b2b10aa2b97d1dc94d6a5e5353064933932ac4d442a'
ORACLE = '0735529c9fa87f55baa2d869250e640c500b1189170935fb83421dffd290f8c3'
ACQUISITION = 'fd0ee75e5195b076921c7d9198f5b5dec8500eeaa5f03275d5dcf1ad4b92b1ec'
GUARD = 'cbe0b6184d1c053b98c2060a7da0be6843e5e461f3e9e037cb156193d21e9521'
ARCHIVE = '005b925f79c1004b9b5f1c11e28b8a7a8c7b7f8117952dadfc042f7429348a64'
ARCHIVE_NAME = 'guard.tsv.gz'


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_size < 4 << 20, f"expected a small file: {path}")
    return path.read_bytes()


def listing(manifest, pin=None):
    data = read(manifest)
    need(pin is None or digest(data) == pin, f"manifest {manifest.name}")
    files = {}
    for line in data.decode('ascii').splitlines(keepends=True):
        match = re.fullmatch(r'([0-9a-f]{64})  ([a-zA-Z0-9_./-]+)\n', line)
        need(match, "invalid checksum entry")
        mark, name = match.groups()
        need(name not in files and all(p not in ('', '.', '..') for p in name.split('/')),
             "duplicate or unsafe filename")
        files[name] = mark
    need(files, "empty checksum list")
    return files


def inventory(path, name, pin=None):
    files = listing(path/name, pin)
    for child in path.rglob('*'):
        mode = child.lstat().st_mode
        relative = child.relative_to(path).as_posix()
        if stat.S_ISDIR(mode):
            need(any(k.startswith(relative + '/') for k in files), f"extra directory {relative}")
        else:
            need(stat.S_ISREG(mode) and (relative in files or relative == name), f"extra {relative}")
    for relative, expected in files.items():
        need(digest(read(path/relative)) == expected, f"modified {relative}")


def archived_files():
    files = listing(KIT/'SHA256SUMS', ACQUISITION)
    need(files.pop(ARCHIVE_NAME) == ARCHIVE, "archive commitment")
    need(files['candidate.sha256'] == SOURCE, "candidate source")
    need({p.name for p in KIT.iterdir()} == files.keys() | {'SHA256SUMS'}, "acquisition roster")
    contents = {'SHA256SUMS': read(KIT/'SHA256SUMS')}
    for name, mark in files.items():
        raw = read(KIT/name)
        # The archived checker ends with a second LF.
        if name == 'audit.py':
            raw += b'\n'
        need(digest(raw) == mark, f"archived {name}")
        contents[name] = raw
    return contents


def verify():
    inventory(ROOT, 'SHA256SUMS')
    inventory(ROOT/'candidate', 'SOURCE.sha256', SOURCE)
    inventory(ROOT/'prior', 'SOURCE.sha256', PRIOR)
    inventory(ROOT/'oracle', 'SHA256SUMS', ORACLE)
    archived_files()


def fresh(path):
    need(path == path.resolve() and not path.is_relative_to(ROOT), "fresh external absolute path")
    path.mkdir(mode=0o700)


def validate_guard(guard):
    candidate = read(guard)
    if digest(candidate) == GUARD:
        # Normalize the gzip OS byte to the original acquisition platform.
        blob = gzip.compress(candidate, compresslevel=9, mtime=0)
        candidate = blob[:9] + b'\x13' + blob[10:]
    need(digest(candidate) == ARCHIVE, "exact archived guard required, check zlib version")
    need(digest(gzip.decompress(candidate)) == GUARD, "incorrect guard payload")
    return candidate


def restore(guard, destination):
    contents = archived_files() | {ARCHIVE_NAME: validate_guard(guard)}
    fresh(destination)
    for name, data in contents.items():
        with (destination/name).open('xb') as out:
            out.write(data)
    inventory(destination, 'SHA256SUMS', ACQUISITION)
    print(ACQUISITION)


def main():
    verify()
    if sys.argv[1:] == ['check']:
        print('verified candidate, earlier guard, independent oracle and acquisition source')
    elif len(sys.argv) == 4 and sys.argv[1] == 'restore':
        restore(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit('usage: release.py check | restore GUARD FRESH_ABSOLUTE_DIR')


if __name__ == '__main__':
    main()
