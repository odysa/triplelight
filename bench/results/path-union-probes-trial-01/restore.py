"""Restore the two independent probe-study drivers from the HTTPS G/E driver."""

import argparse
from hashlib import sha256
import json
import lzma
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
HTTPS = "1c7ecf0c0b6220ef7a1725047a7d12f8a737d290a95b0605dfc137ca0e27da60"
DELTAS = "8654f278afd4c520719ca3ca6629678d6a5e4359bebd6d9f38a21d37d29c36ad"
GE = "dbd1e1b4d63cd68c36eef6a5d1f62a136851da90c124f566120af08faf2d184d"
KITS = {
    "EJ": "8a626ece80aaf20d50e6a6d8da56274263e70be5bb341d0be999ceea37c623d8",
    "EM": "077fe09d762042f9a32a0cead3d9e50947f0c0eb7998233bf373ee0aa79d08e4",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def checked(path, expected):
    require(path.is_file() and not path.is_symlink(), path.name + " file type")
    data = path.read_bytes()
    require(digest(data) == expected, path.name + " checksum")
    return data


def unpack(path, expected):
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    data = reader.decompress(checked(path, expected), 256 << 10)
    require(reader.eof and not reader.unused_data, "archive framing")
    obj = json.loads(data)
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n"
    require(canonical.encode() == data, "archive encoding")
    return obj


def manifest(files):
    return "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()


def parent(results):
    helper = results / "path-union-https-trial-01" / "restore.py"
    checked(helper, HTTPS)
    api = runpy.run_path(str(helper))
    files = api["update"]("GE", api["original"](results, "GE"))
    require(digest(files.pop("SHA256SUMS")) == GE == digest(manifest(files)), "G/E inventory")
    return files


def edit(data, changes, reverse):
    """Apply exact character offsets in both directions. No searching for close context."""
    text = data.decode("utf-8")
    result = []
    left = right = 0
    for a, b, remove, add in changes:
        if reverse:
            a, b, remove, add = b, a, add, remove
        require(left <= a <= len(text) and a - left == b - right
                and text.startswith(remove, a) and remove != add, "driver edit")
        result.extend((text[left:a], add))
        left, right = a + len(remove), b + len(add)
    return ("".join(result) + text[left:]).encode("utf-8")


def apply(pair, original, changes):
    require(digest(manifest(original)) == GE, "driver parent")
    files = dict(original)
    for name, spans in changes.items():
        require(name in original or name == pair[1] + ".sha256", "unexpected edit path")
        old = original.get(name, b"")
        new = edit(old, spans, False)
        require(old != new and edit(new, spans, True) == old, "driver round trip")
        if new:
            files[name] = new
        else:
            require(name == "G.sha256", "unexpected deletion")
            del files[name]
    contents = manifest(files)
    require(digest(contents) == KITS[pair], pair + " driver identity")
    return files | {"SHA256SUMS": contents}


def restore(results, out):
    base = parent(results)
    patches = unpack(HERE / "drivers.xz", DELTAS)
    require(patches.keys() == KITS.keys(), "driver coverage")
    kits = {pair: apply(pair, base, patches[pair]) for pair in KITS}
    out.mkdir(mode=0o700)
    for pair, files in kits.items():
        for name, data in files.items():
            path = out / pair / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE.parent)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    restore(options.results, options.out)
