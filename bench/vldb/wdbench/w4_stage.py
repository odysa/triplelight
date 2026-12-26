"""Project a sealed W4 star block, or replay it from the four public archives."""

import argparse
import json
import os
from pathlib import Path
import sys
import zlib

from bench.vldb.wdbench import expanded_pack as pack, expanded_run as runner, gap_cache
from audit_pack import encoded, parse, require, same, sha
from paired_runs import check_attempt
from prepare import digest
from w4_compare import ORDER, compare, reconcile

COLLECTOR = pack.W4_COLLECTOR
REVISION = "2fe693511208e551342840e67dbc6b570ee99dda"
REDUCER = "62c0b4d964aff6ef59c557dc4eba6cd474d0ca696f1152e64e9aae63c34de8da"
GATE = "bcf6ffd8b9c6d0d85b3d03d21b52205f9fda7e16b5c9ea4d2b20bf596dc5dc49"
REPORTS = {"summary.json", "review.md", "cases.csv"}


def canonical(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def registration(suite):
    base = dict(chain="paid-pivots", product="anchors", sip="auto", anchor="frontier", crj="meeting")
    extras = dict(bridge="bits", closed="components", support="bits", crj_select="bound",
                  path_factor="both", disjoint="1")
    return dict(format="expanded-block-private-v1", collector_revision=REVISION, collector_sha256=COLLECTOR,
                reducer_sha256=REDUCER, suite=suite, disjoint="1", order=list(ORDER),
                schedule_sha256=runner.SCHEDULE[suite], reference_sha256=runner.V3,
                import_sha256=runner.IMPORT, requested=dict(P={**base, **dict.fromkeys(extras)}, X={**base, **extras}))


def read(root, name):
    path = root / name
    require(path.is_file() and not path.is_symlink(), "expected regular file")
    return path.read_bytes()


def payload(raw):
    # An archive can otherwise carry arbitrary data in a filename, comment,
    # extra fields, another member or trailing bytes. Require one plain stream.
    require(len(raw) >= 18 and raw[:8] == b"\x1f\x8b\x08\0\0\0\0\0"
            and raw[8] in (0, 2) and raw[9] in (3, 7, 19, 255),
            "not a plain deterministic gzip stream")
    stream = zlib.decompressobj(31)
    data = stream.decompress(raw)
    require(stream.eof and not stream.unused_data, "incomplete or extra gzip member")
    return data


def commitments(slot, archive_sha, item):
    files = {}
    for key, suffix in (("receipt", "/receipt.json"), ("samples", "/samples.jsonl"),
                        ("coverage", "/coverage.json"), ("cgroups", "/cgroups.jsonl")):
        pin = item[key + "_sha256"]
        if pin is not None:
            require(sha(pin), "bad original ledger hash")
            files[slot + suffix] = pin
    cache = item["residency"]
    require(cache is not None, "W4 requires residency sidecars")
    for phase in ("before", "after"):
        files[f"{slot}.{phase}.json"] = digest(canonical(cache[phase]))
    files[slot + ".status"] = digest(f"{cache['exit_code']}\n".encode())
    return dict(state="archived", files=files, archive_sha256=archive_sha)


def locked(root, suite, campaign, expected):
    """Reconstruct every private seal field before allowing any file into the public set."""
    require(sha(expected) and (suite != "gate" or expected == GATE), "unregistered campaign")
    require(digest(canonical(campaign)) == expected, "campaign pin")
    reg = registration(suite)
    reports = campaign["reports"]
    require(reports.keys() == REPORTS and all(map(sha, reports.values())), "private report commitments")
    slots, archives, packs = {}, {}, {}
    common = stamp = None
    for slot in ORDER:
        name = slot + ".json.gz"
        raw = read(root, name)
        pin = campaign["slots"][slot]["archive_sha256"]
        require(digest(raw) == pin, "wrong archive")
        data = payload(raw)
        pack.check(raw, COLLECTOR, pin)
        item = parse(data)
        arm, mode = slot.split("-")
        cfg = item["config"]
        require(list(cfg["binaries"]) == [mode] and cfg["suite"] == suite
                and same(cfg["requested"], reg["requested"][arm]), "wrong W4 slot")
        settings = {k: v for k, v in cfg.items() if k not in ("timestamp", "environment", "binaries", "requested")}
        require(common is None or same(settings, common), "different boot, controls or store")
        require(stamp is None or stamp <= cfg["timestamp"], "wall-clock order")
        common, stamp = settings, cfg["timestamp"]
        for row in item["samples"]:
            check_attempt(cfg, row)
        slots[slot] = commitments(slot, pin, item)
        archives[name], packs[slot] = raw, item
    gap_cache.cohort(packs)
    rebuilt = dict(registration=reg, reports=reports, slots=slots)
    require(same(campaign, rebuilt), "campaign field or original file commitment mismatch")
    return archives, packs, rebuilt


def private(root, suite, expected):
    raw = read(root, "campaign.json")
    require(digest(raw) == expected, "different private campaign")
    archives, packs, campaign = locked(root, suite, parse(raw), expected)
    signed = {}
    for name, pin in campaign["reports"].items():
        report = read(root, name)
        require(digest(report) == pin, "changed private report")
        if name == "summary.json":
            signed = parse(report)
    return archives, packs, campaign, signed


def render(suite, campaign, packs):
    reports, clean = compare(packs, suite)
    files = {key: value if isinstance(value, bytes) else canonical(value) for key, value in reports.items()}
    roster = dict(format="wdbench-w4-star-roster-v1", suite=suite, campaign_sha256=digest(canonical(campaign)),
                  seal=campaign, public_sha256={key: digest(value) for key, value in files.items()})
    files["roster.json"] = canonical(roster)
    return files, clean


def stage(root, dest, suite, expected):
    archives, packs, campaign, signed = private(root, suite, expected)
    files, clean = render(suite, campaign, packs)
    reconcile(signed, parse(files["compare.json"]), campaign)
    # Nothing from the private report directory is copied except the four verified packs.
    # Create a fresh private directory. A partial write cannot produce the final roster.
    dest.mkdir(mode=0o700)
    for name, data in {**archives, **files}.items():
        with (dest / name).open("xb") as output:
            output.write(data)
    return digest(files["roster.json"]), clean


def check(root, suite, expected):
    raw = read(root, "roster.json")
    require(sha(expected) and digest(raw) == expected, "different public roster")
    roster = parse(raw)
    archives, packs, campaign = locked(root, suite, roster["seal"], roster["campaign_sha256"])
    files, clean = render(suite, campaign, packs)
    require({p.name for p in root.iterdir()} == archives.keys() | files.keys(), "different public inventory")
    require(all(read(root, name) == data for name, data in files.items()), "public report drift")
    return expected, clean


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("stage", "check"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        cmd.add_argument("root", type=Path)
        cmd.add_argument("--suite", choices=("gate", "full"), required=True)
        if action == "stage":
            cmd.add_argument("destination", type=Path)
            cmd.add_argument("--campaign-sha256", required=True)
        else:
            cmd.add_argument("--sha256", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == "stage":
        pin, clean = stage(args.root, args.destination, args.suite, args.campaign_sha256)
    else:
        pin, clean = check(args.root, args.suite, args.sha256)
    print(json.dumps(dict(suite=args.suite, roster_sha256=pin, clean=clean)))
    return 0 if clean else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, AttributeError, TypeError, KeyError, IndexError, ValueError, zlib.error) as exc:
        print("Rejected W4 evidence (" + type(exc).__name__ + ")", file=sys.stderr)
        sys.exit(2)
