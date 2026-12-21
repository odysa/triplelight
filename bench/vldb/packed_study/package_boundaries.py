#!/usr/bin/env python3
"""Package reviewed local development receipts, replacing the common boot identifier once."""
import argparse
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
from uuid import UUID, uuid4

from check_boundary_archive import verify
from check_comparison import artifacts, require


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def check(raw):
    forbidden = (b"/Users/", b"/home/", b"/private/", b"/tmp/", b"http://", b"https://",
                 b"urn:", b"SELECT ", b"WHERE {", b'"terms":', b'"graph":')
    require(not any(token in raw for token in forbidden), "inspect private fields before publishing")
    return raw


def package(args):
    data = artifacts(args.runs, ("setup.json", "frames.json", "samples.jsonl"))
    setup = json.loads(data["setup.json"])
    require(setup["system"] == "Darwin" and not setup["evict"], "development host only")
    UUID(setup["boot"])
    private, alias = setup["boot"].encode(), str(uuid4()).encode()
    root = args.output
    root.mkdir()
    for folder in ("checks", "runs", "sp2"):
        (root / folder).mkdir()
    checksums = {}
    for name, content in data.items():
        clean = check(content.replace(private, alias))
        checksums[name] = digest(clean)
        if name.endswith(".jsonl"):
            name += ".gz"
            clean = gzip.compress(clean, compresslevel=9, mtime=0)
        (root / "runs" / name).write_bytes(clean)
    (root / "runs/complete.json").write_bytes(encoded(checksums))
    (root / "checks/failures.jsonl").write_bytes(check((args.checks / "failures.jsonl").read_bytes()))
    passed = check((args.checks / "passed.jsonl").read_bytes())
    (root / "checks/passed.jsonl.gz").write_bytes(gzip.compress(passed, compresslevel=9, mtime=0))
    build = check(args.build.read_bytes())
    (root / "sp2/build.jsonl").write_bytes(build)
    (root / "sp2/chains.json").write_bytes(check(args.chains.read_bytes()))
    for key, path in (("prefixes", args.prefixes), ("pairs", args.pairs)):
        with gzip.open(path, "rb") as raw, lzma.open(root / f"sp2/{key}.jsonl.xz", "xb", preset=5) as out:
            header = raw.readline()
            require(json.loads(header)["boot"] == setup["boot"], "host rebooted")
            out.write(check(header.replace(private, alias)))
            for line in raw:
                out.write(check(line))
    manifest = dict(
        version="packed-boundaries-darwin-v1", host="Darwin shared host",
        timing_claims=False, os_cache="uncontrolled", boot_policy="pseudonymous common UUID",
        ingestion=json.loads(build.splitlines()[0])["release"]["revision"],
        run_reader=setup["commits"]["candidate"], control=setup["commits"]["main"],
        protocol=args.protocol, failures=[json.loads(row)["stage"] for row in
                                         (root / "checks/failures.jsonl").read_bytes().splitlines()],
        exceptions=(json.loads(check(args.exceptions.read_bytes())) if args.exceptions else
                    dict(synthetic=[], pairs=[], other=[])),
        sha256={str(p.relative_to(root)): digest(p.read_bytes()) for p in root.rglob("*") if p.is_file()})
    (root / "manifest.json").write_bytes(encoded(manifest))
    return verify(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("runs", "build", "chains", "prefixes", "pairs", "checks", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--protocol", required=True, help="full commit of the experimental protocol")
    parser.add_argument("--exceptions", type=Path, help="reviewed synthetic, pairs and other cost shifts")
    print(json.dumps(package(parser.parse_args()), indent=2, sort_keys=True))
