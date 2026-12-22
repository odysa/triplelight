#!/usr/bin/env python3
"""Prepare an isolated pair of name-pinned Linux releases for the result-interface harness."""
import argparse
from hashlib import sha256
from pathlib import Path
import tarfile

import owned_lexical as lex
from audit_pack import parse, require, sha
from owned_protocol import BINARY, revision
from owned_releases import canonical, checksum, options, releases, selector_key
from prepare import digest


def source(folder, label):
    commit, expected = (folder / (label + ".ready")).read_text().split()
    revision(commit)
    require(sha(expected), "archive digest syntax")
    path = folder / (label + ".tar.gz")
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    require(h.hexdigest() == expected, "archive changed")
    return path, commit, expected


def worker(tar, member, destination, archive, *, selector=False):
    entries = [m for m in tar if m.name == member]
    require(len(entries) == 1 and entries[0].isfile(), "expected one regular worker " + member)
    payload = tar.extractfile(entries[0]).read()
    require(payload.startswith(b"\x7fELF"), "expected a Linux executable")
    if selector:
        selector_key(payload)
    with destination.open("xb") as stream:
        stream.write(payload)
    destination.chmod(0o700)
    return dict(archive_sha256=archive, binary_sha256=digest(payload))


def install(folder, output, label, *, selector=False):
    root = output / label
    root.mkdir()
    path, commit, archive = source(folder, label)
    workers = {}
    with tarfile.open(path, "r:gz") as tar:
        if selector:
            pins = [x for x in tar if x.name == label + "/revision"]
            require(len(pins) == 1 and pins[0].isfile()
                    and tar.extractfile(pins[0]).read().decode("ascii").strip() == commit,
                    "selector release revision drift")
        for mode, name in BINARY.items():
            member = label + "/" + name
            if label == "fresh1" and mode == "owned" and member not in tar.getnames():
                owned_path, owned_commit, owned_sha = source(folder, "owned1")
                require(owned_commit == commit, "different owned source commit")
                with tarfile.open(owned_path, "r:gz") as extra:
                    workers[mode] = worker(extra, name, root / name, owned_sha)
            else:
                workers[mode] = worker(tar, member, root / name, archive, selector=selector)
    return dict(label=label, revision=commit, workers=workers)


def prepare(folder, output, base, settings, expected):
    raw = settings.read_bytes()
    flags = parse(raw)
    require(base in {"sysref1", "fresh1", "sys1", lex.LABEL} and canonical(flags) == raw and checksum(flags) == expected,
            "invalid base, settings hash or encoding")
    query = options(flags)
    require((base == lex.LABEL) == (flags.get("contrast") == "lexical"), "wrong lexical comparison")
    require("contrast" not in flags or base in ("sys1", lex.LABEL), "selection contrast needs identical binaries")
    output.mkdir(mode=0o700)
    target = lex.LABEL if base == lex.LABEL else "sys1"
    integrated = install(folder, output, target, selector="TL_CRJ_SELECT" in query)
    control = integrated if base == target else install(folder, output, base)
    data = dict(base=control, integrated=integrated)
    releases(data)
    (output / "releases.json").write_bytes(canonical(data))
    (output / "settings.json").write_bytes(raw)
    return checksum(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory containing archive and .ready pairs")
    parser.add_argument("output", type=Path, help="new destination directory")
    parser.add_argument("--base", choices=("sysref1", "fresh1", "sys1", lex.LABEL), required=True)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--settings-sha256", required=True)
    args = parser.parse_args()
    print(prepare(args.folder, args.output, args.base, args.settings, args.settings_sha256))


if __name__ == "__main__":
    main()
