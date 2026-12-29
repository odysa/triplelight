"""Recover three exact HTTPS study drivers from pinned local sibling packets."""

import argparse
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
KITS = {
    "KG": ("969795f1323fab6b0f09e05c8e848dee92e28b09a712c5b9a0feb510b98a6bd2",
           "5ad51b12fabe4854452c44386a6471d3616c8dde1ce2b0d4616f3b775f62fedc"),
    "GH": ("a54e47a5b16e484718cc20bc8139afb328e215669ec60e715d3d431a14e6468c",
           "b4bffcf8b2be4f6f2cee3e4ac471021fead7261ccdfde0d5a87b85939610fa8c"),
    "GE": ("bfc51cff42e065f0c1f908351222ecb0317316e7d785af7bed3eb5eed3658927",
           "dbd1e1b4d63cd68c36eef6a5d1f62a136851da90c124f566120af08faf2d184d"),
}
# Graph and canonical query/answer file digests, original then revised.
FIXTURES = {
    "fan": (
        ("c3238427fceb835153f17baf132420d1dcece8a045b4716f00c979bd5f1f61c3",
         "97fe3d0a45a1f758b58157294e0dda67e79e592c645954484378e64c86f91a99"),
        ("b3d464432636cde524e975d1b5365ad0a148a257e2d529bdc4f4e38d3b7cb3cb",
         "2800d3d488905275ceb471e8334cbf35c7ca66b2d761b089a9934b851fa4e23f")),
    "nested": (
        ("30bd057a16e4d2de59fa78392ffb1fa4b18887e8aa1e68196713c5cd31b504bc",
         "3b1fa68a4604e6d08697fce738c5f9a7512dbfcb6ccd873148e74f3fb4786696"),
        ("aa88e1735a3c10c4f491527c8330dc7d9c4ff0b9e77379b304368829bd84859d",
         "3d8ab04f1d4fba1aa27de4cceec9cb0d2fee56484d8f490a8694b57da17d8927")),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def manifest(files):
    return "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()


def checked(path, pin):
    require(path.is_file() and not path.is_symlink(), "expected regular file " + path.name)
    data = path.read_bytes()
    require(digest(data) == pin, "input pin for " + path.name)
    return data


def original(results, pair):
    if pair == "KG":
        base = overlay = results / "path-union-gabow-01" / "kit"
    else:
        root = results / "path-union-age-trial-01"
        base, overlay = root / "common", root / "variants" / pair[1]
    # Authenticate the entire list before parsing any relative filenames.
    listing = checked(overlay / "SHA256SUMS", KITS[pair][0])
    data = {}
    for row in listing.decode("ascii").splitlines():
        pin, key = row.split("  ")
        parent = overlay if key in ("binding.py", pair[1] + ".sha256") else base
        data[key] = checked(parent / key, pin)
    require(listing == manifest(data), "source inventory")
    return data


def prefixes(profile):
    return [(f"<urn:{x}:".encode(), f"<https://example.org/arm/{x}/".encode())
            for x in ("u" if profile == "fan" else "ab")]


def edits(profile):
    old, new = (56997876, 96791076) if profile == "fan" else (58117471, 106113271)
    result = {
        profile + ".py": prefixes(profile),
        "tests.py": [(f"{old:_}".encode(), f"{new:_}".encode())],
        "README.md": [(f"{old:,}".encode(), f"{new:,}".encode())],
        "protocol.py": [(a.encode(), b.encode()) for a, b in FIXTURES[profile]],
    }
    if profile == "nested":
        result["witness.py"] = prefixes(profile)[:1]
        result["README.md"].append((
            b"The expected work tree fits within 110 MB per kit.",
            b"The revised RDF is larger. Budget additional space for snapshots and captures."))
        result["tests.py"].append((
            b'with self.assertRaises(ValueError):\n'
            b'            list(witness.components(data[:100].replace(b"urn:a:a", b"urn:a:x")))',
            b'guard = data[:data.index(b"\\n", data.index(b"\\n") + 1) + 1]\n'
            b'        self.assertEqual(len(list(witness.components(guard))), 1)\n'
            b'        with self.assertRaisesRegex(ValueError, "guard triple"):\n'
            b'            bad_guard = guard.replace(b"<https://example.org/arm/a/a>", b"<https://example.org/arm/a/x>")\n'
            b'            list(witness.components(bad_guard))'))
    return result


def rewrite(data, changes):
    revised = data
    for old, new in changes:
        require(old in revised and new not in revised, "missing or colliding replacement")
        revised = revised.replace(old, new)
    inverse = revised
    for old, new in reversed(changes):
        inverse = inverse.replace(new, old)
    require(inverse == data, "non-reversible replacement")
    return revised


def update(pair, files):
    before, after = KITS[pair]
    require(digest(manifest(files)) == before, "historical kit")
    updated = dict(files)
    for name, changes in edits("fan" if pair == "KG" else "nested").items():
        updated[name] = rewrite(files[name], changes)
    listing = manifest(updated)
    require(digest(listing) == after, "HTTPS kit")
    return updated | {"SHA256SUMS": listing}


def restore(results, out):
    """Validate all three kits before creating any files."""
    kits = {pair: update(pair, original(results, pair)) for pair in KITS}
    out.mkdir(mode=0o700)
    for pair, files in kits.items():
        for name, data in files.items():
            path = out / pair / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE.parent, help="sibling results root")
    parser.add_argument("--out", type=Path, required=True, help="new directory")
    args = parser.parse_args()
    restore(args.results, args.out)
