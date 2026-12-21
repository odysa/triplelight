"""Compare deterministic contact receipts before and after the sorted-frontier port."""

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path

PINS = {
    "measured": "d139e50295e7171e05a5462268c35a119cd2ab31",
    "port": "6bb47efc5b28eb6ba40a6dda97b8ef000b791590",
}
EXTRA = {
    "frontier",
    "frontier_hashed",
    "frontier_capacity",
    "frontier_slots",
    "frontier_sorted",
    "bracket_hits",
    "bracket_misses",
}
COUNTS = {
    "contact_recover": 16,
    "contact_rent": 160,
    "contact_rent_pressure": 4,
    "contact_transfer": 224,
    "contact_transfer_pressure": 17,
    "contact_window": 24,
    "contact_window_pressure": 16,
}
EXPECTED = "69541f442907bff2c4b00df087388a19fd6b51769de55d6c5d8ff886f845392b"
PORT_DIGEST = "6fdaf46ee1f6283c5bc369c2fccc3e732044851f0b2866125970b1b0ec185715"
ARCHIVE = Path(__file__).resolve().parents[2] / "results/crj-contact/port/controls.json.gz"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse(path):
    entries = []
    for line in path.read_text().splitlines():
        if not line.startswith("contact_"):
            continue
        prefix, sep, record = line.partition("{")
        entries.append([prefix, json.loads(sep + record)])
    return entries


def groups(rows):
    # Test jobs can finish in different orders. Repeated observations
    # within one workload, threshold, role order and policy stay ordered.
    result = defaultdict(list)
    for key, row in rows:
        label = (key, row.get("contact_policy", "-"))
        result[label].append({k: v for k, v in row.items() if not k.endswith("_ns")})
    return result


def compare(panel):
    require(panel["sources"] == PINS, "wrong source revisions")
    old, new = (groups(panel[name]) for name in PINS)
    require(new.keys() == old.keys(), "missing or additional scenarios")
    counts, stops = Counter(), Counter()
    fingerprint = hashlib.sha256()
    for key in sorted(old):
        require(len(old[key]) == len(new[key]), "attempt count changed")
        category = key[0].split()[0]
        for before, after in zip(old[key], new[key], strict=True):
            counts[category] += 1
            require(after.keys() == before.keys() | EXTRA, "unexpected field set")
            require(after["frontier"] == "hash", "different physical policy")
            require(
                after["frontier_sorted"] == after["bracket_hits"] == after["bracket_misses"] == 0,
                "sorted or bracket control active",
            )
            retained = {k: v for k, v in after.items() if k not in EXTRA}
            raw = json.dumps((key, before), sort_keys=True)
            require(raw == json.dumps((key, retained), sort_keys=True), f"work changed on {key}")
            if before["fallback"]:
                require(
                    before["reason"] == "capacity" and category.endswith("_pressure"),
                    "unexpected refusal",
                )
                stops[category] += 1
            fingerprint.update((raw + "\n").encode())
    require(counts == COUNTS, "incomplete panel")
    require(fingerprint.hexdigest() == EXPECTED, "original measurements changed")
    port = hashlib.sha256(json.dumps(sorted(new.items()), sort_keys=True).encode()).hexdigest()
    require(port == PORT_DIGEST, "frontier counters changed")
    return dict(
        port_sha256=port,
        sources=PINS,
        attempts=sum(counts.values()),
        by_control=counts,
        refusals=stops,
        additions=sorted(EXTRA),
        shared_sha256=fingerprint.hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs", type=Path, nargs=2, metavar=("MEASURED", "PORT"))
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.logs:
        panel = dict(sources=PINS, **{k: parse(p) for k, p in zip(PINS, args.logs, strict=True)})
    else:
        require(not args.save, "saving a fresh capture requires two logs")
        panel = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
    result = compare(panel)
    if args.save:
        with args.save.open("xb") as out:
            out.write(
                gzip.compress(
                    json.dumps(panel, sort_keys=True, separators=(",", ":")).encode(), mtime=0
                )
            )
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
