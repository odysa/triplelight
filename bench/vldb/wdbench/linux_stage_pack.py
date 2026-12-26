"""Export or replay path-free Linux HDT build and verification evidence."""
import argparse
import gzip
import json
from pathlib import Path
import re
import sys
import zlib

import check_coded_spo as coded
from check_coded_spo import counts, decode, require
from linux_stage import BUILD_FLAGS, PUBLISHED, ROWS
import linux_stage_audit as audit
from linux_stage_audit import digest, hashed, uint


FORMAT = "wdbench-linux-import-v1"
ROLES = ("baseline", "control", "candidate")
STAGES = ("build", "verify")
IMPORTER = "triplelight-import-hdt"
BINARIES = {IMPORTER, "triplelight", "wdbench-ids"}
MAPPING = "27ca309319c4a0b099924f1a90e5c41442b5a8a3472235718bd34eac270f443f"
GROUPS = 825_288_511
STAGE_FIELDS = {"build", "verify", "binaries", "importer_revision", "worker_revision",
                "source_sha256", "store", "manifest_hex", "published_bytes", "verified_bytes",
                "trace", "build_env"}
FEED = dict(schema="native-feed-v1", order="spo", encoding="u64le[3]", rows=ROWS, sample=100_000_000)


def protocol():
    raw = Path(__file__).with_name("variant.json").read_bytes()
    require(digest(raw) == MAPPING, "mapping commitment")
    variant = decode(raw)
    require(variant["expected_triples"] == ROWS, "mapped row count")
    return dict(dataset=variant["dataset"], variant=variant["variant"], hdt_sha256=variant["hdt_sha256"],
                mapping_sha256=MAPPING, triples=ROWS, predicate_groups=GROUPS, index_workers=1, verify_cache_mib=128)


def checksums(path, names):
    result = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64}) [ *](.+)", line)
        require(match, "checksum format")
        name = Path(match[2]).name
        require(name not in result, "duplicate filename in checksums")
        result[name] = match[1]
    require(result.keys() == names, "incomplete checksum set")
    return result


def revision(path):
    raw = path.read_bytes()
    require(re.fullmatch(b"[a-f0-9]{40}\n", raw), "full revision required")
    return raw[:-1].decode()


def collect_arm(root, role, raw, epoch):
    proof, trace = coded.build((root / "build.json", root / "build.log", root / "store.sha256"),
                               role, (root / "verify.json", root / "verify.log"))
    checked = proof["verified"]
    log = (root / "build.log").read_bytes()
    require(digest(log) == proof["log_sha256"], "changed import transcript")
    lines = log.decode().splitlines()
    marker = f"{GROUPS} predicate groups, {ROWS} triples"
    require(lines.count(marker) == 1 and lines.index(marker) > lines.index(coded.IMPORT[1]), "HDT group count")
    result = {}
    for kind, detail in (("build", proof), ("verify", checked)):
        require(digest(raw[kind]) == detail["receipt_sha256"], "changed stage receipt")
        data = decode(raw[kind])
        if kind == "build":
            require(Path(data["command"][1]).name == "wdbench.hdt", "unexpected HDT filename")
            result["build_env"] = data.get("build_env")
        result[kind] = audit.project(data, detail, epoch)
    return dict(**result, binaries=checksums(root / "bin.sha256", BINARIES),
                importer_revision=revision(root / "importer.sha"), worker_revision=revision(root / "worker.sha"),
                source_sha256=checksums(root / "hdt.sha256", {"wdbench.hdt"})["wdbench.hdt"],
                store=proof["store_hashes"], manifest_hex=(root / "MANIFEST").read_bytes().hex(),
                published_bytes=proof.get("published_bytes"), verified_bytes=checked.get("store_sizes"), trace=trace)


def collect(roots, sample_log=None):
    require(roots and roots.keys() <= set(ROLES), "select one or more measured arms")
    raw = {name: {s: (root / (s + ".json")).read_bytes() for s in STAGES} for name, root in roots.items()}
    epoch = min(decode(files["build"])["started_ns"] for files in raw.values())
    arms = {name: collect_arm(root, name, raw[name], epoch) for name, root in roots.items()}
    feed = None
    if sample_log is not None:
        require("baseline" in roots, "the sample belongs to the baseline")
        checksum = checksums(roots["baseline"] / "sample100.sha256", {"sample100.spo"})
        blob = sample_log.read_bytes()
        feed = dict(log_sha256=digest(blob), sample_sha256=checksum["sample100.spo"], record=decode(blob))
    report = dict(format=FORMAT, protocol=protocol(), arms=arms, sample100=feed)
    # Validate every retained field before the private-to-public handoff.
    replay(report)
    return report


def inventory(arm, role):
    files = arm["store"]
    values = "values" in files
    require(files.keys() == (PUBLISHED if values else PUBLISHED - {"values"})
            and all(map(hashed, files.values())), "store checksum set")
    manifest = bytes.fromhex(arm["manifest_hex"])
    header = b"RDFSNAP8" if values else b"RDFSNAP6"
    require(manifest.hex() == arm["manifest_hex"] and manifest.startswith(header + b"\x1d\x00")
            and len(manifest) == 10 + 32 * (len(files) - 1) and digest(manifest) == files["MANIFEST"],
            "store manifest identity")
    require(role != "baseline" or not values, "expected six-file baseline")
    sizes = [arm[k] for k in ("published_bytes", "verified_bytes") if arm[k] is not None]
    require(sizes, "missing store inventory")
    for row in sizes:
        require(counts(row, "store sizes").keys() == files.keys() and min(row.values()) > 0 and
                row["MANIFEST"] == len(manifest) and row == sizes[0], "invalid or inconsistent store sizes")
    final = arm["build"]["samples"][-1][1]
    require(final["files"] == len(files) and sum(sizes[0].values()) == final["logical"]
            and final["temp"] == final["temp_allocated"] == 0, "store footprint mismatch")
    require(not any(arm["verify"]["samples"][-1][1].values()), "retained verification scratch")
    return dict(logical_bytes=final["logical"], allocated_bytes=final["allocated"], files=sizes[0])


# Values are constrained too. An otherwise valid receipt must never export
# arbitrary environment strings, stage names or performance labels.
SWITCHES = {
    "TL_BUILD_TRACE": {"stages", "0", "1"}, "TL_CODED_SPO": {"segments", "0", "off"},
    "TL_VALUE_IDS": {"source", "0", "1"}, "TL_RADIX_PREFIX": {"0", "1"},
    "TL_ADAPTIVE": {"gap", "dict", "all", "stratified", "0"}, "TL_SHARED_POS": {"transpose", "share", "0"},
    "TL_FAST_V5": {"0", "1"}, "TL_TERM_PACK": {"iri", "0"},
}


def decision(arm, role):
    data, env = arm["trace"], arm["build_env"]
    if env is not None:
        require(env.keys() <= set(BUILD_FLAGS), "unknown importer switch")
        for key, value in env.items():
            if key == "TL_POS_CALL_BYTES":
                require(uint(audit.integer(value)), "byte cost")
            else:
                require(value in SWITCHES[key], "unknown writer policy")
        require(("values" in arm["store"]) == (env.get("TL_VALUE_IDS") in ("1", "source")),
                "value policy does not match store")
        require((role == "candidate") == (env.get("TL_CODED_SPO") == "segments"), "segment request mismatch")
    if role == "baseline":
        require(data is None, "expected an untraced baseline")
        return None
    require(env is not None and env.get("TL_BUILD_TRACE") == "stages", "missing writer settings")
    require(data.keys() == {"version", "complete", "direct_map", "triples", "quads", "dictionary_terms",
                            "phase_ns", "order_ns", "merge_write_ns", "sort_ns", "staged_bytes",
                            "coded_spo", "by_sort", "spill"}, "trace fields")
    orders = {"spo", "pso", "pos", "osp"}
    require(data["order_ns"].keys() <= orders | {"pos_projection"}
            and data["merge_write_ns"].keys() <= orders
            and data["sort_ns"].keys() <= orders | {"terms", "mapping", "members"}
            and data["staged_bytes"].keys() <= {"triples", "dictionary", "remaining"}, "trace stage names")
    route, width = coded.ingest(data, role, arm["build"]["wall_ns"])
    return dict(route=route, row_bytes=width, spill=data["spill"], spo_ns=data["order_ns"]["spo"])


def replay_arm(arm, role, source):
    require(arm.keys() == STAGE_FIELDS and arm["source_sha256"] == source, "arm fields or source HDT")
    bins = arm["binaries"]
    require(bins.keys() == BINARIES and all(map(hashed, bins.values())), "binary checksum set")
    importer, worker = arm["importer_revision"], arm["worker_revision"]
    require(hashed(importer, 40) and importer == worker, "expected matching release revisions")
    builds = audit.replay(arm["build"], "build", importer, bins[IMPORTER])
    verifies = audit.replay(arm["verify"], "verify", worker, bins["triplelight"])
    require(arm["build"]["offset_ns"] + builds["wall_ns"] <= arm["verify"]["offset_ns"],
            "verification precedes build completion")
    builds["triples_s"] = ROWS * 1e9 / builds["wall_ns"]
    return dict(build=builds, verify=verifies, store=inventory(arm, role), ingestion=decision(arm, role))


def paired(control, candidate):
    for key in ("binaries", "importer_revision", "store", "manifest_hex"):
        require(control[key] == candidate[key], f"paired {key} changed")

    def settings(arm):
        return {k: v for k, v in arm["build_env"].items() if k != "TL_CODED_SPO"}

    require(settings(control) == settings(candidate), "other switches changed")
    a, b = control["trace"], candidate["trace"]
    for key in ("dictionary_terms", "staged_bytes"):
        require(a[key] == b[key], f"paired {key} mismatch")
    require({k: r for k, r in a["by_sort"].items() if k != "spo"} ==
            {k: r for k, r in b["by_sort"].items() if k != "spo"}, "other sort runs changed")
    avoided = {k: a["spill"][k] - b["spill"][k] for k in ("read_bytes", "write_bytes", "runs", "merges")}
    for key in ("read_bytes", "write_bytes"):
        require(avoided[key] == b["coded_spo"].get("avoided_" + key, 0), "inconsistent avoided IO")
    return dict(avoided_spill=avoided, saved_build_ns=control["build"]["wall_ns"] - candidate["build"]["wall_ns"])


def replay(pack):
    require(pack.keys() == {"format", "protocol", "arms", "sample100"} and pack["format"] == FORMAT
            and encoded(pack["protocol"]) == encoded(protocol()), "archive protocol")
    arms = pack["arms"]
    require(arms and arms.keys() <= set(ROLES), "arm names")
    summary = {role: replay_arm(arm, role, pack["protocol"]["hdt_sha256"]) for role, arm in arms.items()}
    audit.same_scope([arm[k] for arm in arms.values() for k in STAGES])
    if "control" in arms and "candidate" in arms:
        require(summary["control"]["store"]["files"] == summary["candidate"]["store"]["files"],
                "paired store file sizes")
        summary["vs_control"] = paired(arms["control"], arms["candidate"])
    if "baseline" in arms and len(arms) > 1:
        start = summary["baseline"]
        summary["vs_baseline"] = {
            role: dict(saved_store_bytes=start["store"]["logical_bytes"] - summary[role]["store"]["logical_bytes"],
                       saved_build_ns=start["build"]["wall_ns"] - summary[role]["build"]["wall_ns"])
            for role in arms if role != "baseline"
        }
    feed = pack["sample100"]
    if feed is not None:
        require("baseline" in arms and feed.keys() == {"record", "log_sha256", "sample_sha256"}
                and hashed(feed["log_sha256"]) and hashed(feed["sample_sha256"]), "sample binding")
        record = feed["record"]
        expected = FEED | {"sha256": record["sha256"], "sample_sha256": feed["sample_sha256"]}
        require(encoded(record) == encoded(expected) and hashed(record["sha256"]), "native sample feed")
    return summary


def encoded(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def check(raw, expected=None):
    if expected is not None:
        require(hashed(expected) and digest(raw) == expected, "archive SHA-256")
    # No embedded filename, comment, timestamp, second member or trailing bytes.
    require(raw[:8] == b"\x1f\x8b\x08" + bytes(5), "gzip metadata")
    stream = zlib.decompressobj(wbits=31)
    plain = stream.decompress(raw) + stream.flush()
    require(stream.eof and not stream.unused_data, "incomplete or concatenated archive")
    pack = decode(plain)
    require(encoded(pack) == plain, "noncanonical receipt")
    return replay(pack)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--check", action="store_true", help="replay a public archive without the private inputs")
    parser.add_argument("--sha256", help="expected SHA-256 for --check")
    for role in ROLES:
        parser.add_argument("--" + role, type=Path, metavar="EVIDENCE_DIR")
    parser.add_argument("--sample-log", type=Path, help="optional native-feed-v1 baseline sample receipt")
    args = parser.parse_args(argv)
    roots = {role: getattr(args, role) for role in ROLES if getattr(args, role)}
    if args.check:
        if roots or args.sample_log:
            parser.error("public replay accepts only the archive and its optional --sha256")
        raw = args.archive.read_bytes()
    else:
        if not roots or args.sha256:
            parser.error("export requires an evidence directory and a new output path")
        raw = gzip.compress(encoded(collect(roots, args.sample_log)), mtime=0)
    summary = check(raw, args.sha256)
    if not args.check:
        with args.archive.open("xb") as output:
            output.write(raw)
    print(json.dumps(dict(sha256=digest(raw), summary=summary), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError, zlib.error) as error:
        print(f"Invalid Linux stage evidence ({error})", file=sys.stderr)
        sys.exit(2)
