"""Verify the private WD2 POS receipt in place without extracting or copying its frame stream."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tarfile

import buffer_audit
import frame_transfer
import pos_stream
from stream_certificate import require


ARCHIVE = "c5c2a00d2140e16db638c325e64fab1a66c499ce9baa50f20779c9edd188c2e9"
INVENTORY = "7bc9794160130aced1beacf8b218459830082ca5b6f41bafadace723cb791255"
PROTOCOL = "5555a25627d0ac37a133aec8041d21ace3dd713bc645d9348b574b7323144c04"
AUDIT = "6f43ac3df8a319faa64fbec7c67692c8b2071b38"
ENGINE = "82e29cff7d1722b1e2be66ed6a3e98be75c7c71269e7382776f57cdf3122268b"
RECEIPT = "ad099cbd5bf63442a58e98321e0db679cac1fa96620eb3737b4da7f8e1c2396e"
RAW = "91cba3773042f2f14fdc8702a54ee7a28104040296ed592b35240e87d746ad0d"
GZIP = "6e0ff775d2b3f2fd2d1c0c5a932ac42da65f0cf956be155b573ccb123dedf883"
DRIVERS = {
    "buffer_audit.py": "4085dc9279a2f86cc01585a32c1913a80947648a4248fc817b9088d34136a634",
    "pos_stream.py": "c8aa6497ffccdf626acd1ca6737bbad8e8a18e5080710478c49603756ba89edc",
    "stream_certificate.py": "9014347a4eaba8afb938632da169c87b4882fe5ae345d0affe9e336dc5f2e99e",
}


def checked_file(path, digest, limit=1 << 20):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
            "invalid input file")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == digest, "different evidence")
    return raw


def receipt(path):
    obj = json.loads(checked_file(path, RECEIPT))
    buffer_audit.check(obj)
    journal = obj["journal"]
    require(obj["graph"] == pos_stream.WD and obj["binary_sha256"] == ENGINE
            and obj["host"]["system"] == "Linux" and obj["host"]["machine"] == "x86_64"
            and journal["gzip"] == dict(bytes=16597816, sha256=GZIP)
            and journal["raw"] == dict(bytes=39174000, sha256=RAW), "different capture")
    return obj


def envelope(folder):
    """Check the archive commitment against its bounded inventory and the extracted inputs."""
    record = receipt(folder/"journal/receipt.json")
    data = checked_file(folder/"journal.inventory", INVENTORY)
    names = json.loads(data)
    require(len(names) == 15 and all(v["included"] for v in names.values()),
            "incomplete delivery")
    names["journal.inventory"] = dict(bytes=len(data), sha256=INVENTORY)
    archive = folder/"journal.tgz"
    require(buffer_audit.fingerprint(archive)["sha256"] == ARCHIVE, "wrong returned archive")
    with tarfile.open(archive, mode="r|gz") as stream:
        for member in stream:
            require(member.name in names and member.isfile(), "unregistered archive member")
            expected = names.pop(member.name)
            n, digest = expected["bytes"], expected["sha256"]
            require(n == member.size <= 41 << 20, "wrong member size")
            with stream.extractfile(member) as f:
                require(sha256(f.read(n)).hexdigest() == digest, "different member")
            require(len(checked_file(folder/member.name, digest, n)) == n, "unmatched extraction")
    require(not names, "incomplete archive")
    protocol = json.loads(checked_file(folder/"protocol.json", PROTOCOL))
    key = "supplement/package/allocation/"
    require(protocol["audit"] == AUDIT and protocol["sources"][key + "revision"] == record["revision"]
            and protocol["files"][key + "pos_audit"]["sha256"] == ENGINE, "unregistered source")
    hashes = {entry: value for value, entry in (
        row.split(maxsplit=1) for row in (folder/"transfer.sha256").read_text().splitlines())}
    for label in ("drivers.sha256", "protocol.json"):
        checked_file(folder/label, hashes[label])
    code = {entry: value for value, entry in (
        row.split(maxsplit=1) for row in (folder/"drivers.sha256").read_text().splitlines())}
    for script, expected in DRIVERS.items():
        require(code["supplement/bench/vldb/packed_study/" + script] == expected,
                "different audit code commitment")
    boot = (folder/"boot").read_bytes().strip()
    require(sha256(boot).hexdigest() == record["host"]["boot_sha256"]
            and protocol["boot"].encode("ascii") == boot
            and (folder/"journal.status").read_text().strip() == "0"
            and json.loads((folder/"journal.log").read_bytes()) == record["journal"],
            "boot or stage mismatch")
    return record


def independent(folder, first=None):
    raw = folder/"frames.gz"
    record = receipt(folder/"receipt.json")
    if first is not None:
        previous = json.loads(first.read_bytes())
        pos_stream.verify(previous)
        common, _ = buffer_audit.check(record)
        require(previous["snapshot"] == record["snapshot"] and previous["graph"] == record["graph"]
                and previous["run"]["raw"] == common, "earlier source comparison failed")
    result = frame_transfer.reconstruct(raw, pos_stream.WD_ROWS)
    frame_transfer.authenticate(result, folder/"receipt.json")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt_directory", type=Path)
    parser.add_argument("--first", type=Path, help="optional earlier six-arm receipt")
    parser.add_argument("--record", type=Path, help="reconstruct and store the aggregate report")
    args = parser.parse_args()
    envelope(args.receipt_directory)
    print("archive and inventory verified")
    if args.record or args.first:
        result = independent(args.receipt_directory/"journal", args.first)
        if args.record:
            with args.record.open("x") as output:
                json.dump(result, output, indent=2)
        print("verified", len(result["records"]), "records")
