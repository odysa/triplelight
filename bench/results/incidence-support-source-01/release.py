"""Restore the historical source and collector inventories into a fresh workspace."""
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

ROOT = Path(__file__).resolve().parent
ARCHIVES = {
    "census": "0a4f9a3473750cf0f56a6d8943b8e972a9af9a2afe5b1cb94fb03bf59b346364",
    "oracle": "9bc041d248bd2d5e1eb417744393ac6387c8ac1e2a3b4ceeb81f32d8c13a36c3",
    "study": "2a2fd989361eb16aa788f00e83010299694143e72c4fd4a6145932f6a954d4bb",
}
# Historical documentation only. The driver never accesses this location.
ARCHIVED_SCRATCH = PurePosixPath("/", "tmp", "tl-vldb12")
MANIFEST = "SHA256SUMS"
SIZE_LIMIT = 1 << 20


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= SIZE_LIMIT, f"unexpected file {path}")
    data = path.read_bytes()
    require(len(data) == info.st_size, f"short file {path}")
    return data


def parse(raw):
    files = {}
    for row in raw.decode('ascii').splitlines(keepends=True):
        match = re.fullmatch(r'([0-9a-f]{64})  ([a-zA-Z0-9_./-]+)\n', row)
        require(match, "checksum syntax")
        value, name = match.groups()
        parts = name.split('/')
        require(name not in files and all(part not in ('', '.', '..') for part in parts),
                "duplicate or unsafe name")
        files[name] = value
    require(files and MANIFEST not in files, "invalid checksum roster")
    return files


def match_tree(root, wanted):
    """Reject symbolic links, unnamed files and extra directories."""
    expected = set(wanted)
    directories = {str(p) for k in expected for p in Path(k).parents if p != Path(".")}
    require(stat.S_ISDIR(root.lstat().st_mode), "not a directory")
    for path in root.rglob("*"):
        key = path.relative_to(root).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            require(key in directories, f"extra directory {key}")
        else:
            require(stat.S_ISREG(mode) and key in expected, f"unexpected file {key}")
            expected.remove(key)
    require(not expected, f"missing files {sorted(expected)}")


def package():
    """Authenticate the outer release and reconstruct all original bytes in memory."""
    listed = parse(read(ROOT/MANIFEST))
    match_tree(ROOT, set(listed) | {MANIFEST})
    inputs = {}
    total = 0
    for key, mark in listed.items():
        data = read(ROOT/key)
        total += len(data)
        require(total <= SIZE_LIMIT and digest(data) == mark, "package "+key)
        inputs[key] = data

    files = {}
    for label, mark in ARCHIVES.items():
        archive = label+"/"+MANIFEST
        raw = inputs[archive]
        require(digest(raw) == mark, "historical manifest "+label)
        files[archive] = raw
        subtree = {archive}
        for name, expected in parse(raw).items():
            original = label+"/"+name
            public = original+".in" if name == "README.md" else original
            subtree.add(public)
            body = inputs[public]
            if original == "study/run.py":
                body += b"\n"
            if original == "study/README.md":
                token = b"@ARCHIVED_SCRATCH@"
                require(body.count(token) == 1, "historical documentation")
                body = body.replace(token, str(ARCHIVED_SCRATCH).encode("ascii"))
            require(digest(body) == expected, "archive "+original)
            files[original] = body
        require(subtree == {n for n in inputs if n.startswith(label+"/")}, "extra archive file")
    return files


def canonical_external(path):
    require(path.is_absolute() and path == path.resolve() and not path.is_relative_to(ROOT),
            "use a canonical absolute path outside the source kit")


def verify(path, files):
    canonical_external(path)
    match_tree(path, files)
    for name, original in files.items():
        require(read(path/name) == original, "changed staged file "+name)


def restore(path, files):
    canonical_external(path)
    path.mkdir(mode=0o700)
    for name, content in files.items():
        file = path/name
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with file.open("xb") as stream:
            stream.write(content)
    verify(path, files)


def main():
    os.umask(0o077)
    files = package()
    args = sys.argv[1:]
    if len(args) == 2 and args[0] in ("restore", "verify"):
        operation = restore if args[0] == "restore" else verify
        operation(Path(args[1]), files)
    elif args != ["check"]:
        sys.exit("usage: release.py check | restore FRESH_DIR | verify RESTORED_DIR")
    print(f"{len(files)} original files verified across {len(ARCHIVES)} manifests")


if __name__ == "__main__":
    main()
