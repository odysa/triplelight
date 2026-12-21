"""Regenerate the ten supplementary products and verify twenty immutable images."""

from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import role_guard_cases as cases, role_guard_native as audit, role_guard_prices as prices
from .role_costs import require
from .role_prices import digest
from .role_support_family import write


PINS = prices.PACKET.with_name("guard-builds.json.gz")
IMAGES = prices.PACKET.with_name("guard-images")
COMPRESSED = "5eacb7983655736f4e6c1ccffd57ece127aa6abe785d8b0739750c983516e0a0"
EXPANDED = "caacc08d55bd95cae3c1d90a13d75681031454e15c593d89f5361df74e2a92a0"


def products(root):
    """Each distinct input has one packet shared by both partitions."""
    require(digest(prices.PACKET.read_bytes()) == audit.SEALED, "different registration")
    registration = audit.read(prices.PACKET)
    require(cases.save(root) == registration["fixtures"], "changed order fixtures")
    for label, arm, path, query in prices.role_seed.fixtures():
        if arm == "role":
            folder = root / label.split("-", 1)[1]
            folder.mkdir()
            (folder / "rows.bin").write_bytes(path.read_bytes())
            (folder / "packet.json").write_bytes(audit.canonical(query, pretty=True))
    for name, item in audit.read(prices.role_seed_alias.PIN)["cases"].items():
        folder = root / name
        folder.mkdir()
        rows = list(map(tuple, item["triples"]))
        write(rows, folder / "rows.bin")
        factors = item["request"]
        query = cases.packet(rows, factors["left"], factors["right"])
        (folder / "packet.json").write_bytes(audit.canonical(query))
    for folder in sorted(root.iterdir()):
        q = audit.read(folder / "packet.json")
        audit.active_identities(q)
        for arm in ("role", "joint"):
            yield arm + "-" + folder.name, folder, q


def check_build(record, arm, folder, q):
    rows = (folder / "rows.bin").read_bytes()
    require(digest(rows) == record["rows_sha256"] and len(rows) == 24*q["rows"]
            and digest((folder / "packet.json").read_bytes()) == record["packet_sha256"],
            "different rows or weights")
    output, resources = record["result"], record["resources"]
    require(not record["stderr"] and resources["exit_code"] == 0 and resources["status"] == "ok",
            "unsuccessful build")
    require(output["format"] == "unified-build-v1" and output["engine"] == arm + "-fibers"
            and output["input_rows"] == q["rows"], "different build parameters")
    size = output["size"]
    require(record["image"]["bytes"] == size["total"]
            == sum(size[k] for k in ("framing", "navigation", "payload", "replicas")),
            "component total")


def verify(root, pins=PINS, images=IMAGES):
    raw = pins.read_bytes()
    require(digest(raw) == COMPRESSED, "build receipt digest")
    text = gzip.decompress(raw)
    require(digest(text) == EXPANDED, "build content digest")
    ledger = json.loads(text)
    require(ledger["source"] == audit.FIRST.source and ledger["binary"] == audit.FIRST.sha256,
            "different release")
    inventory = {}
    for label, folder, q in products(root):
        record = ledger["builds"][label]
        arm = label.split("-", 1)[0]
        check_build(record, arm, folder, q)
        data = gzip.decompress((images / (label + ".gz")).read_bytes())
        require(record["image"] == audit.identity(data), "stored image mismatch")
        inventory[label] = record["image"]
        (folder / (arm + ".image")).write_bytes(data)
        # Slot 18 is the selected-star Meeting arm on a Marks projection.
        flags = audit.plan("selected/star/" + label, None, None, audit.FIRST)["flags"]
        request = dict({k: q[k] for k in ("left", "right", "predicate")},
                       **flags, policy="Meeting", projection="Marks")
        (folder / "meeting.json").write_bytes(audit.canonical(request))
    require(inventory.keys() == ledger["builds"].keys()
            == {p.stem for p in images.glob("*.gz")} and len(inventory) == 20
            and digest(audit.canonical(inventory)) == audit.SUPPLEMENTS, "image inventory")
    return dict(images=len(inventory), bytes=sum(v["bytes"] for v in inventory.values()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--pins", type=Path, default=PINS)
    parser.add_argument("--images", type=Path, default=IMAGES)
    parser.add_argument("--materialize", type=Path, help="new directory for the ten fixtures")
    opts = parser.parse_args()
    with TemporaryDirectory() as work:
        output = verify(opts.materialize or Path(work) / "fixtures", opts.pins, opts.images)
        print(json.dumps(output, sort_keys=True))
