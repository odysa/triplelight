"""Restore exact historical query kits and API collector using synthetic inputs."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OLD, FIX, API = "jointqueries1298", "jointqueries1314", "jointapi1312"
PINS = {
    OLD: "3f407eabf46913994dee6df688cc58bd2cf29538c390392af5645f3f94a33ccd",
    FIX: "40375442385edae3ab5b0d81652c5e5c906b589339d14e2eacd98df01c251039",
    API: "d3152a2903e4ef456fd5112ff3387c8076d92baa9207e30e02f1ed56d1140cd8",
}
OLD_TOKEN = b"dict(manifest=commitment, files=len(outputs), **summary)"
FIX_TOKEN = b"dict(manifest=commitment, output_files=len(outputs), **summary)"


def require(test, what):
    if not test:
        raise ValueError(what)


def sha(data):
    return sha256(data).hexdigest()


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1 << 20,
            "unexpected file")
    return path.read_bytes()


def manifest(files):
    return "".join(f"{sha(files[k])}  {k}\n" for k in sorted(files)).encode()


def check(expected=None):
    files = {}
    for path in HERE.rglob("*"):
        require(not path.is_symlink(), "linked source")
        if path.is_dir():
            require(path.relative_to(HERE).as_posix() in ("api", "oracle"), "subdirectory")
        elif path != HERE/"SHA256SUMS":
            files[path.relative_to(HERE).as_posix()] = read(path)
    receipt = read(HERE/"SHA256SUMS")
    require(manifest(files) == receipt and (not expected or sha(receipt) == expected),
            "source inventory")
    for name, mark in PINS.items():
        inventory = files[name+".sha256"]
        require(sha(inventory) == mark, "historical manifest")
        signed = {line[66:]: line[:64] for line in inventory.decode().splitlines()}
        if name == FIX:
            continue
        prefix = "api/" if name == API else "oracle/"
        src = {k[len(prefix):]: v for k, v in files.items() if k.startswith(prefix)}
        require(set(src) == {k for k in signed if k.endswith((".py", ".md"))}
                and all(sha(v) == signed[k] for k, v in src.items()), "source drift")
    return sha(receipt)


def restore_bytes(expected=None):
    check(expected)
    sys.path[:0] = [str(HERE/"oracle"), str(HERE/"api")]
    import fixtures
    require(Path(fixtures.__file__) == HERE/"oracle/fixtures.py", "oracle origin")
    synth = fixtures.produce()
    old = {f.name: read(f) for f in (HERE/"oracle").iterdir()}
    old.update(synth)
    require(old["verify.py"].count(OLD_TOKEN) == 1, "patch site")
    fixed = {**old, "verify.py": old["verify.py"].replace(OLD_TOKEN, FIX_TOKEN)}
    api = {f.name: read(f) for f in (HERE/"api").iterdir()}
    kits = {OLD: old, FIX: fixed, API: api}
    for name, files in kits.items():
        inventory = manifest(files)
        require(sha(inventory) == PINS[name] and read(HERE/(name+".sha256")) == inventory,
                "postimage drift")
        files["SHA256SUMS"] = inventory
    return kits


def verify(root, kits, standalone=True):
    if standalone:
        require({p.name for p in root.iterdir()} == set(kits), "outer inventory")
    for name, files in kits.items():
        sub = root/name
        require(not sub.is_symlink() and {p.name for p in sub.iterdir()} == set(files), "kit names")
        for rel, data in files.items():
            require(read(sub/rel) == data, "kit bytes")


def restore(root, kits):
    require(root.parent.is_dir() and not root.exists() and not root.is_symlink()
            and not root.resolve().is_relative_to(HERE), "fresh, external root required")
    root.mkdir(mode=0o700)
    for name, files in kits.items():
        sub = root/name
        sub.mkdir(mode=0o700)
        for rel, data in files.items():
            with (sub/rel).open("xb") as output:
                output.write(data)
    verify(root, kits)


def main():
    require(sys.version_info >= (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode, "Python 3.12+ -IBS required")
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--pin")
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("check")
    for key in ("restore", "verify"):
        sub.add_parser(key).add_argument("folder", type=Path)
    args = cli.parse_args()
    kits = restore_bytes(args.pin)
    if args.action == "restore":
        restore(args.folder, kits)
    elif args.action == "verify":
        verify(args.folder, kits)
    print("Source manifest", check(args.pin))
    for key, files in kits.items():
        print(key, len(files), PINS[key])


if __name__ == "__main__":
    main()
