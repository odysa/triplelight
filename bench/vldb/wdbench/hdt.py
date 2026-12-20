#!/usr/bin/env python3
"""Build an optional private HDT reverse index using a bounded disk sort."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from prepare import digest
from run import DATASET, TRIPLES

SUBJECTS = 92_498_623
ZENODO_MD5 = "c52900d339bd9fe7a9ee6130577ccd9b"


def identify(path, fixture):
    """Check the published file checksum before starting the reference engine."""
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as source:
        if path.suffix != ".hdt" or source.read(4) != b"$HDT":
            raise ValueError("expected an uncompressed .hdt")
        source.seek(0)
        while data := source.read(1 << 20):
            sha.update(data)
            md5.update(data)
    if not fixture and md5.hexdigest() != ZENODO_MD5:
        raise ValueError("wrong Zenodo HDT checksum")
    return {"hdt_sha256": sha.hexdigest(), "hdt_md5": md5.hexdigest()}


def artifacts(tool):
    files = [*(tool / "classes").glob("*.class"), *(tool / "lib").glob("*.jar")]
    hashes = {str(p.relative_to(tool)): digest(p.read_bytes()) for p in sorted(files)}
    required = {"classes/HdtReference.class", "classes/HdtIndex.class", "lib/hdt-jena-3.0.10.jar",
                "lib/jena-arq-4.3.2.jar"}
    if not required <= hashes.keys():
        raise ValueError("expected compiled HdtReference and pinned runtime dependencies")
    return hashes


def classpath(tool):
    return os.pathsep.join([str(tool / "classes"), str(tool / "lib" / "*")])


def java_command(args, scratch):
    return [args.java, "-XX:ActiveProcessorCount=2", "-XX:+ExitOnOutOfMemoryError",
            f"-Xmx{args.heap_mb}m", f"-Djava.io.tmpdir={scratch}",
            f"-XX:ErrorFile={scratch}/jvm-%p.log", "-cp", classpath(args.tool)]


def add_arguments(parser):
    parser.add_argument("store", type=Path, help="uncompressed wdbench.hdt")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--tool", required=True, type=Path, help="directory containing classes/ and lib/")
    parser.add_argument("--heap-mb", type=int, default=1536, help="Java heap cap in MiB")
    parser.add_argument("--fixture-triples", type=int, help="explicitly label and check a small fixture")


def validate(parser, args):
    args.java = shutil.which("java")
    if not args.java:
        parser.error("Java 17 or newer required")
    if args.heap_mb <= 0:
        parser.error("expected a positive heap cap")
    if args.fixture_triples is not None and args.fixture_triples < 1:
        parser.error("expected a nonempty fixture")
    args.expected_triples = args.fixture_triples or TRIPLES
    args.expected_subjects = 0 if args.fixture_triples else SUBJECTS


def identity(args):
    fixture = args.fixture_triples is not None
    return dict(dataset="fixture" if fixture else DATASET, graph_variant="fixture" if fixture else "original-hdt",
                expected_triples=args.expected_triples, expected_subjects=args.expected_subjects or None,
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), heap_mib=args.heap_mb,
                artifacts_sha256=artifacts(args.tool), **identify(args.store, fixture))


def index_digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as index:
        while chunk := index.read(1 << 20):
            sha.update(chunk)
    return sha.hexdigest()


def verify_index(directory, graph_hash):
    # The native index header only checks size and permutation. Require graph identity too.
    metadata = json.loads((directory / "receipt.json").read_text())
    if metadata["hdt_sha256"] != graph_hash:
        raise ValueError("reverse index built for another graph")
    value = index_digest(directory / "reverse.foq")
    if value != metadata["index_sha256"]:
        raise ValueError("wrong reverse index checksum")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    parser.add_argument("--chunk-kib", type=int, default=65_536, help="logical bytes per sort run, in KiB")
    parser.add_argument("--build-timeout", type=float, default=21600, help="index build deadline in seconds")
    args = parser.parse_args(argv)
    validate(parser, args)
    if args.chunk_kib < 1 or not math.isfinite(args.build_timeout) or args.build_timeout <= 0:
        parser.error("expected a positive sort chunk and finite positive timeout")
    receipt = identity(args)
    args.output.mkdir()
    with tempfile.TemporaryDirectory(prefix="sort-", dir=args.output) as scratch:
        index = Path(scratch) / "reverse.foq"
        command = java_command(args, scratch)
        command.extend(["HdtIndex", args.store, index, str(args.expected_triples),
                        str(args.expected_subjects), str(args.chunk_kib * 1024)])
        start = time.monotonic()
        subprocess.run(command, check=True, timeout=args.build_timeout, stdout=subprocess.DEVNULL)
        receipt.update(build_s=time.monotonic() - start, chunk_kib=args.chunk_kib,
                       index_bytes=index.stat().st_size, index_sha256=index_digest(index))
        index.rename(args.output / index.name)
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
