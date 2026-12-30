"""Validate compact measurements against the prior two-order and six-file controls."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger import MIB, report, require

HERE = Path(__file__).resolve().parent
HISTORICAL = "279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d"
IMAGE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
PACKAGE = "d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88"
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
HELD = "e4e2e4a1e7a4fde1409f548128368f9f34d90df0f391fe2606cb5ec6532ae23e"
SIZES = "96160043d1bdf61cf08f7ab8708b3db484b30e689baf698ed55989ad86b4184a"
ANCHORS = "00eb9c403712df38e7b061c012cd86541b866ac1333eb3001cf7b35208b5418e"
EXTENTS = "1df94e1561cf25fd0429bf0d205f787f922fffa53c0fe68ba37dd3db607f2377"
SCANS = "4e644ce2cf4f34ba87ed9e923ae0c52d714b48d4f56c88068463b061d46068dd"
ARTIFACTS = {
    "pack.tsv",
    "pack.err",
    "storage.json",
    "encoded.json",
    "audit.err",
    "orders.json",
    "streams.tsv",
    "registration.json",
}
COLUMNS = {
    "plan.tsv": "i p n g source axes hot mode b R hist_max anchors residual frame_max",
    "pack.tsv": "i p n mode b R hist_bits hist_bytes walk samples main tail actual charged",
    "streams.tsv": "i p n PSO POS",
    "digests.tsv": "i packet_sha256 PSO POS",
    "frames.tsv": (
        "i p n g original axes fwd inv header root rank events tail hot active depth "
        "edge_levels matrix_ram wire decision output bound charged legacy"
    ),
}
HEX = re.compile(r"[a-f0-9]{64}")
UINT = re.compile(r"0|[1-9][0-9]{0,19}")


def small(path, maximum=2 * MIB):
    require(not path.is_symlink() and path.is_file(), "ordinary file: " + path.name)
    require(path.stat().st_size <= maximum, "oversized: " + path.name)
    with path.open("rb") as handle:
        raw = handle.read(maximum + 1)
    require(len(raw) <= maximum, "oversized: " + path.name)
    return raw


def pinned(path, expected):
    raw = small(path)
    require(sha256(raw).hexdigest() == expected, "digest: " + path.name)
    return raw


def encoded(item):
    return (json.dumps(item, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")


def document(raw):
    record = json.loads(raw)
    require(isinstance(record, dict) and encoded(record) == raw, "noncanonical JSON")
    return record


def table(name, raw):
    require(raw.endswith(b"\n") and b"\r" not in raw, "line endings: " + name)
    lines = iter(raw.decode("ascii").split("\n")[:-1])
    names = COLUMNS[name].split()
    require(next(lines) == "\t".join(names), "table heading: " + name)
    for line in lines:
        record = {}
        for k, v in zip(names, line.split("\t"), strict=True):
            if k in {"POS", "PSO", "packet_sha256"}:
                require(HEX.fullmatch(v) or (k == "packet_sha256" and v == "-"), "hash syntax")
            elif k not in {"mode", "decision"}:
                require(UINT.fullmatch(v), "integer syntax: " + name)
                v = int(v)
            record[k] = v
        yield record


def v5_sizes(anchors, extents, scans, expected):
    """Reconcile the six-file sum without assigning six-order service to this run."""
    receipt = extents["summary"]
    registration = extents["registration"]
    source = registration["source"]
    files = anchors["files"]
    require(registration["anchors"] == ANCHORS and anchors["source"] == source, "source")
    require(receipt["rows"] == anchors["rows"] == expected["rows"], "snapshot size")
    require(
        source["graph.seg"] == dict(size=expected["bytes"], sha256=expected["image"]), "SEG pin"
    )
    require(source["dictionary.unified"] == files["dictionary.unified"], "dictionary pin")
    require(receipt["dictionary_bytes"] == source["dictionary.unified"]["size"], "dictionary size")
    require(receipt["seg_bytes"] == expected["bytes"], "SEG length")
    require(receipt["physical_orders_in_this_run"] == 6, "physical coverage")
    require(receipt["simultaneous_snapshot"] is False, "snapshot type")
    orders = receipt["orders"]
    original = {"spo", "pso", "pos", "osp"}
    require(set(orders) == original | {"sop", "ops"} == set(anchors["raw"]), "orders")
    require(len(scans) == 6, "stream count")
    require({r["order"].lower(): r["sha256"] for r in scans} == anchors["raw"], "stream identity")
    for r in scans:
        require(int(r["rows"]) == expected["rows"], "stream rows")
        require(int(r["checked_bytes"]) == expected["rows"] * 24, "stream bytes")
    for role in ["PSO", "POS"]:
        require(anchors["raw"][role.lower()] == expected[role], "predicate order")
    for key in original:
        for attr in ("size", "sha256"):
            require(orders[key][attr] == files[key][attr], "archived V5 file")
    sizes = {k: v["size"] for k, v in orders.items()}
    four = sum(sizes[k] for k in original)
    six = sum(sizes.values())
    require(four == receipt["four_index_bytes"], "four files")
    require(six == receipt["six_index_extent_sum"], "six files")
    require(six - four == receipt["extra_sop_ops"] == sizes["sop"] + sizes["ops"], "extra orders")
    return {
        "POS": sizes["pos"],
        "PSO": sizes["pso"],
        "PSO+POS": sizes["pos"] + sizes["pso"],
        "V5-four": four,
        "V5-six-sum": six,
    }


def references(history, core):
    root = history / "incidence-reversible-01" / "evidence"
    held = document(pinned(root / "audit/verified.json", HELD))
    store = document(pinned(root / "encoded.json", held["input_seal"]))
    require(store["image.held"] == held["archive"] and store["storage.json"] == SIZES, "HELD pins")
    prior = document(pinned(root / "storage.json", SIZES))
    expected = document(pinned(root / "registration.json", store["registration.json"]))["expected"]
    orders = document(pinned(root / "audit/orders.json", held["hashes"]["orders.json"]))
    for k in ("POS", "PSO"):
        require(orders[k] == held["orders"][k] == expected[k], "HELD stream")
    require(orders["rows"] == expected["rows"], "triple count")
    require(orders["bytes_per_order"] == 24 * orders["rows"], "ordered bytes")
    require(orders["predicates"] == expected["predicates"], "predicate count")
    require(expected["bytes"] == prior["bytes_stock"], "original bytes")
    ext = history / "incidence-extents-01"
    anchors = document(pinned(ext / "anchors.json", ANCHORS))["whole"]
    extents = document(pinned(ext / "all.json", EXTENTS))
    scans = pinned(history / "incidence-six-01/data/streams.csv", SCANS)
    controls = (anchors, extents, list(csv.DictReader(scans.decode().splitlines())), expected)
    sizes = v5_sizes(*controls)
    sizes.update(SEG=prior["bytes_stock"], HELD=prior["bytes_adaptive"])
    manifest = pinned(core / "SHA256SUMS", PACKAGE)
    require((PLAN + "  plan.tsv").encode() in manifest.splitlines(), "plan membership")
    return dict(
        expected=expected,
        orders=orders,
        sizes=sizes,
        plan=pinned(core / "plan.tsv", PLAN),
        frames=pinned(root / "frames.tsv", store["frames.tsv"]),
        digests=pinned(
            root / "digests.tsv", "7a1c0ea8c10887633bd98088615a0b2bbd58df987bb9e01ab23838635a6c1166"
        ),
        reference_hashes=held["hashes"],
        controls=controls,
    )


def aligned(plan, pack, frames, streams, digests):
    sources = (
        table("plan.tsv", plan),
        table("pack.tsv", pack),
        table("frames.tsv", frames),
        table("streams.tsv", streams),
        table("digests.tsv", digests),
    )
    for p, r, f, emitted, witness in zip(*sources, strict=True):
        require(witness["i"] == p["i"], "witness position")
        require((witness["packet_sha256"] != "-") == (f["decision"] == "adopt"), "packet")
        require(all(p[k] == emitted[k] for k in ("i", "p", "n")), "stream framing")
        for k in ("POS", "PSO"):
            require(emitted[k] == witness[k], "stream " + k)
        yield p, r, f


def check_run(receipt, raw, ref):
    """Conserve measured file lengths and independently recover all derived tables."""
    require(set(raw) == set(receipt["hashes"]) == ARTIFACTS, "inventory")
    require(
        set(receipt)
        == {
            "bytes",
            "artifacts_before_receipt_bytes",
            "hashes",
            "rss",
            "orders",
            "image_sha256",
        },
        "receipt fields",
    )
    require(
        type(receipt["bytes"]) is int and type(receipt["artifacts_before_receipt_bytes"]) is int,
        "receipt lengths",
    )
    require(raw["audit.err"] == raw["pack.err"] == b"", "unexpected diagnostic")
    for name, data in raw.items():
        require(sha256(data).hexdigest() == receipt["hashes"][name], "artifact " + name)
    for k in ("streams.tsv", "orders.json"):
        require(receipt["hashes"][k] == ref["reference_hashes"][k], "ordered record " + k)
    registration = document(raw["registration.json"])
    require(registration["package"] == PACKAGE and registration["plan"] == PLAN, "plan")
    require(
        set(registration)
        == {
            "binary_tests",
            "exe",
            "expected",
            "package",
            "plan",
            "toolchain",
        },
        "registration fields",
    )
    require(encoded(registration["expected"]) == encoded(ref["expected"]), "registered inputs")
    for k in ("binary_tests", "exe", "toolchain"):
        require(HEX.fullmatch(registration[k]), "tool commitment")
    require(raw["orders.json"] == encoded(ref["orders"]) == encoded(receipt["orders"]), "orders")
    image = receipt["image_sha256"]
    require(image == IMAGE, "image commitment")
    require(
        document(raw["encoded.json"])
        == dict(
            image=image,
            pack=receipt["hashes"]["pack.tsv"],
            storage=receipt["hashes"]["storage.json"],
        ),
        "encoded commitments",
    )
    total = receipt["bytes"] + sum(len(v) for v in raw.values())
    require(total == receipt["artifacts_before_receipt_bytes"], "receipt lengths")
    rss = receipt["rss"]
    require(set(rss) == {"parent", "max_child", "combined_upper", "child_as_limit"}, "RSS fields")
    require(
        rss["child_as_limit"] is None
        or (type(rss["child_as_limit"]) is int and rss["child_as_limit"] == 3072 * MIB),
        "address limit",
    )
    require(
        all(type(rss[k]) is int and rss[k] > 0 for k in ("parent", "max_child", "combined_upper")),
        "RSS field",
    )
    require(rss["parent"] + rss["max_child"] == rss["combined_upper"] <= 3584 * MIB, "RSS")

    sizes = dict(ref["sizes"], coarse=receipt["bytes"])
    stats, tables = report(
        aligned(ref["plan"], raw["pack.tsv"], ref["frames"], raw["streams.tsv"], ref["digests"]),
        sizes,
    )
    require(encoded(stats) == raw["storage.json"], "recorded byte breakdown")
    require(stats["triples"] == ref["orders"]["rows"], "stream rows")
    require(stats["frames"] == ref["orders"]["predicates"], "stream frames")
    return tables


def records(folder, seal):
    receipt = document(pinned(folder / "verified.json", seal))
    return receipt, {name: small(folder / name) for name in ARTIFACTS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=HERE.parent, help="bench/results directory")
    parser.add_argument("--core", type=Path, help="source kit core directory")
    parser.add_argument("--run", type=Path, help="additional compact receipt directory")
    parser.add_argument("--seal", help="independently retained SHA-256 of additional verified.json")
    parser.add_argument("--print", dest="show", choices=["layouts", "modes", "ablation", "strides"])
    parser.add_argument("--test", action="store_true", help="run negative and boundary checks")
    args = parser.parse_args()
    if (args.run is None) != (args.seal is None):
        parser.error("--run and --seal must be paired")
    kit = args.core or args.history / "incidence-coarse-source-01" / "core"
    ref = references(args.history, kit)
    receipt, raw = records(HERE / "evidence", HISTORICAL)
    tables = check_run(receipt, raw, ref)
    for name, payload in tables.items():
        require(small(HERE / (name + ".tsv")) == payload, "derived output " + name)
    if args.run:
        require(HEX.fullmatch(args.seal), "additional receipt seal")
        fresh, copies = records(args.run, args.seal)
        for name in ARTIFACTS - {"registration.json"}:
            require(copies[name] == raw[name], "changed deterministic record " + name)
        require(check_run(fresh, copies, ref) == tables, "repeat acquisition")
    if args.test:
        from tests import exercise

        exercise(receipt, raw, ref)
    if args.show:
        sys.stdout.buffer.write(tables[args.show])
    else:
        print("Checked 8,604 frames, 17,208 frame-order commitments, two whole-order hashes")
        print("Reproduced 4,814,939,928 numeric bytes and four evidence tables")


if __name__ == "__main__":
    main()
