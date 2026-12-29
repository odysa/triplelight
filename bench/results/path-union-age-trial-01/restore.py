"""Materialize one exact, stand-alone historical driver in a fresh directory."""

import argparse
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOTS = {
    "H": "a54e47a5b16e484718cc20bc8139afb328e215669ec60e715d3d431a14e6468c",
    "E": "bfc51cff42e065f0c1f908351222ecb0317316e7d785af7bed3eb5eed3658927",
}


def checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"checksum mismatch in {path.name}")
    return data


def files(candidate):
    """Validate the manifest before consuming its relative paths."""
    overlay = HERE / "variants" / candidate
    manifest = checked(overlay / "SHA256SUMS", ROOTS[candidate])
    result = {"SHA256SUMS": manifest}
    for line in manifest.decode("ascii").splitlines():
        digest, name = line.split("  ")
        source = overlay if name in ("binding.py", candidate + ".sha256") else HERE / "common"
        result[name] = checked(source / name, digest)
    return result


def restore(candidate, destination):
    contents = files(candidate)
    destination.mkdir(mode=0o700)
    for name, data in contents.items():
        path = destination / name
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as out:
            out.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=ROOTS)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    restore(args.candidate, args.destination)
