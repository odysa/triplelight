"""Validate the page-pricing inventory and replay every finite check."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent


def checked(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024:
        raise ValueError(f"Expected a small regular file at {path.name}")
    return path.read_bytes()


def inventory(expected):
    manifest = ROOT / "SHA256SUMS"
    data = checked(manifest)
    digest = sha256(data).hexdigest()
    if expected is not None and expected != digest:
        raise ValueError("Incorrect inventory digest")
    entries = [
        f"{sha256(checked(path)).hexdigest()}  {path.name}\n"
        for path in sorted(ROOT.iterdir()) if path != manifest
    ]
    if not entries or "".join(entries).encode("ascii") != data:
        raise ValueError("Inventory differs from the source directory")
    return digest


def replay():
    sys.path.insert(0, str(ROOT))
    import verify
    import certificates
    import examples

    suites = (
        ("small", verify.small),
        ("pages", verify.pages),
        ("hard", verify.hard),
        ("certificates", certificates.main),
        ("examples", examples.main),
    )
    for name, task in suites:
        output = StringIO()
        with redirect_stdout(output):
            task()
        actual = output.getvalue()
        if actual.encode("ascii") != checked(ROOT / f"{name}.tsv"):
            raise ValueError(f"Unexpected {name} result {actual!r}")
        print(actual, end="")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--pin", help="Independent SHA-256 digest of SHA256SUMS")
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        parser.error("Use python3 -IBS -Werror tests.py")
    initial = inventory(args.pin)
    replay()
    inventory(initial)
    print("inventory", initial, sep="\t")
