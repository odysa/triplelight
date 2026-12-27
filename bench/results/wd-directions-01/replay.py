#!/usr/bin/env python3
"""Freeze or verify the 14-slot direction study without opening any query or graph."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign as c
import profiles
import tables
from origin import digest, encode, require

REPO = Path(__file__).resolve().parents[3]
REPORTS = ("summary", "cases")
FILES = {"lock.json", "packs", *(name + ".json.gz" for name in REPORTS)}


def describe(facts):
    labels = facts.labels

    def count(axis):
        return Counter(v[axis] for v in labels.values())

    return dict(
        assignments=len(labels),
        isolated_v3=len(facts.primary),
        supplemental=len(facts.extra),
        families=count("family"),
        independent=count("reference"),
        expected_size=count("expected_size"),
        historical=count("exposure"),
        historical_with_references=Counter(labels[k]["exposure"] for k in facts.primary),
        path_intents=len(facts.sites),
        path_sites=sum(map(len, facts.sites.values())),
        historical_eligible={
            k: dict(pairs=v["pairs"], status=v["status"], rows=facts.counts.get(k))
            for k, v in facts.doc["eligible"].items()
        },
    )


def compact(report):
    return (json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def write(path, raw):
    with path.open("xb") as out:
        out.write(raw)
    return digest(raw)


def freeze(api, facts, out, packs, origin):
    """Inputs come from collect or load. An incomplete observed result remains visible."""
    reports = profiles.analyze(api, facts, packs)
    lock = c.identity(facts, origin)
    out.mkdir()
    (out / "packs").mkdir()
    files = {}
    for name, pack in packs.items():
        # Gzip filenames from third parties and metadata from source folders are never copied.
        files[name] = write(out / "packs" / (name + ".json.gz"), c.zip_bytes(api.encoded(pack)))
    hashes = {}
    for label in REPORTS:
        raw = compact(reports[label])
        archive = write(out / (label + ".json.gz"), c.zip_bytes(raw))
        hashes[label] = dict(archive_sha256=archive, content_sha256=digest(raw))
    lock.update(packs=files, reports=hashes)
    pin = write(out / "lock.json", encode(lock))
    return pin, reports["summary"]


def check(api, facts, root, pin):
    require(
        not root.is_symlink()
        and {p.name for p in root.iterdir()} == FILES
        and not any(p.is_symlink() for p in root.iterdir()),
        "unexpected evidence inventory",
    )
    path = root / "lock.json"
    require(path.stat().st_size <= 65536, "lock too large")
    raw = path.read_bytes()
    require(digest(raw) == pin, "external lock digest")
    lock = api.parse(raw)
    expected = c.identity(facts, lock["raw_index_evidence"])
    require(
        lock.keys() == expected.keys() | {"packs", "reports"}
        and set(lock["packs"]) == set(c.ORDER)
        and set(lock["reports"]) == set(REPORTS)
        and raw == encode(dict(expected, packs=lock["packs"], reports=lock["reports"])),
        "lock schema or scope",
    )
    packs, _ = c.load(api, root / "packs", lock["packs"])
    reports = profiles.analyze(api, facts, packs)
    for label in REPORTS:
        path = root / (label + ".json.gz")
        require(path.stat().st_size <= 16 << 20, "report too large")
        blob = path.read_bytes()
        body = compact(reports[label])
        require(
            lock["reports"][label] == dict(archive_sha256=digest(blob), content_sha256=digest(body))
            and c.unzip(blob, published=True) == body,
            "changed analysis",
        )
    return reports["summary"]


def headline(report, pin):
    return dict(
        lock_sha256=pin,
        scheduled=report["scheduled"],
        attempted=report["attempted"],
        common_verified={k: v["common"] for k, v in report["common"].items()},
        review={k: len(v) for k, v in report["problems"].items()},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("inventory")
    create = actions.add_parser("freeze")
    source = create.add_mutually_exclusive_group(required=True)
    source.add_argument("--packs", type=Path)
    source.add_argument("--raw", type=Path)
    create.add_argument("--out", type=Path, required=True)
    create.add_argument("--wrapper", type=Path)
    create.add_argument("--index-sha256")
    create.add_argument("--reference", type=Path)
    create.add_argument("--evidence", type=Path)
    verify = actions.add_parser("check")
    verify.add_argument("root", type=Path)
    verify.add_argument("--pin", required=True)
    verify.add_argument("--tables", action="store_true", help="emit a Markdown reading of the verified counts")
    args = parser.parse_args(argv)
    if args.action == "freeze":
        required = [args.wrapper, args.index_sha256, args.reference, args.evidence]
        if (args.raw and not all(required)) or (args.packs and any(required)):
            parser.error("use --wrapper, --index-sha256, --reference and --evidence with --raw only")
    api = c.dependencies(args.repo.resolve())
    facts = c.inventory(api)
    if args.action == "inventory":
        print(json.dumps(describe(facts), indent=2))
        return 0
    if args.action == "check":
        pin = args.pin
        report = check(api, facts, args.root, pin)
    else:
        if args.raw:
            packs, origin = c.collect(
                api, args.raw, args.index_sha256, args.reference, args.evidence, args.wrapper
            )
        else:
            packs, _ = c.load(api, args.packs)
            origin = None
        pin, report = freeze(api, facts, args.out, packs, origin)
    if args.action == "check" and args.tables:
        print("\n".join(tables.lines(report, pin)))
    else:
        print(json.dumps(headline(report, pin), sort_keys=True))
    return int(bool(report["problems"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        AttributeError,
        TypeError,
        KeyError,
        ValueError,
        IndexError,
        RecursionError,
        OverflowError,
        EOFError,
        zlib.error,
    ) as exc:
        # A private filename, UUID or fragment of an invalid sample can enter an exception message.
        print("Rejected direction evidence (" + type(exc).__name__ + ")", file=sys.stderr)
        sys.exit(2)
