"""Check observed policy labels and link uninstrumented calls to separate instrumented requests."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
from contact_demo import require


# Explicit selection lets the historical comparison remain stable
# as independent successor policies publish additional captures.
CAMPAIGNS = {
    "": "ledger",
    "activation": "ledger",
    "mask": "ledger units",
    "memory": "classes degree-128 degree-64 units weighted",
    "mixed": "classes degree-128 degree-64 units weighted",
    "park": "classes degree-128 degree-64 repeat-64 units weighted",
    "port": "controls",
    "pressure": "ledger",
    "rank": "ledger",
    "rent": "degrees grid ledger retry times",
    "retire": "ledger wrong-mode",
    "thread": "classes degree-128 degree-64 units weighted",
    "wide": "classes degree-128 degree-64 units weighted",
    "window": "degrees grid ledger paired times validation",
    "yago": "ledger times",
}


def recordings(root):
    for directory, names in CAMPAIGNS.items():
        for name in names.split():
            yield root / directory / f"{name}.json.gz"


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def tagged(value):
    if isinstance(value, dict):
        if "contact_policy" in value:
            policy = value["contact_policy"]
            if policy == "wide":
                require("thread_bits" in value, "missing wide witness")
            yield value
        for item in value.values():
            yield from tagged(item)
    elif isinstance(value, list):
        for item in value:
            yield from tagged(item)


def policies(value):
    return (entry["contact_policy"] for entry in tagged(value))


def requested(plan):
    return "sample" if plan == "contact" else plan.removeprefix("contact-")


def links(root):
    """Match exact interface worker, direction, policy and question for timing-only requests."""
    observed = set()
    clocks = []
    result = {}
    references = {}
    for path in recordings(root):
        key = str(path.relative_to(root))
        data = read(path)
        meta = data.get("meta", {})
        for worker in [meta] if "binaries" in meta else meta.get("workers", {}).values():
            pin = worker["source"]
            pair = worker["tree"], worker["binaries"]
            require(references.setdefault(pin, pair) == pair, "worker mismatch")
        policy = Counter(policies(data))
        counts = Counter()
        outcomes = Counter()
        if key.endswith(("units.json.gz", "controls.json.gz")):
            counts["named_unit"] += sum(policy.values())
        for arm, group in data.get("plans", {}).items():
            receipts = Counter(policies(group))
            require(set(receipts) == {requested(arm)}, "weighted dispatch")
            counts["weighted"] += sum(receipts.values())
        for row in data.get("rows", []):
            arm = row.get("arm", row.get("plan", ""))
            mode = row.get("mode", "")
            emitted = row.get("dispatch_path", row.get("dispatch"))
            status = row.get("status", "unit")
            if status == "unit":
                if not any(policies(row)):
                    require(
                        key == "mask/units.json.gz"
                        and emitted
                        and emitted["contact"] == "refused"
                        and emitted["events"] == 0
                        and emitted["reason"] == "capacity",
                        "unexpected missing policy on unit row",
                    )
                    counts["unit_without_policy"] += 1
                continue
            pin = meta if "source" in meta else meta["workers"][row["version"]]
            identity = (pin["source"], pin["binaries"][mode], mode, row["sweep"], arm, row["name"])
            if emitted is None:
                require(key.endswith(("times.json.gz", "paired.json.gz")), "missing dispatch field")
                clocks.append(identity)
                counts["timing_only"] += 1
                continue
            observed_plans = Counter(policies(emitted))
            has_factors = bool(row.get("factor_path", row.get("factors")))
            if arm != "contact" and not arm.startswith("contact-"):
                require(not observed_plans, "comparison unexpectedly used a contact")
                counts["comparison"] += 1
            elif observed_plans:
                require(observed_plans == Counter([requested(arm)]), "mismatched dispatch")
                counts["confirmed"] += 1
                receipt = next(tagged(emitted))
                outcomes[
                    f"{status}/{receipt.get('contact', 'unlabelled')}/fallback={bool(receipt.get('fallback'))}"
                ] += 1
            elif status != "ok":
                counts["unconfirmed_" + status] += 1
            elif key == "retire/wrong-mode.json.gz" and arm == "contact-retire":
                counts["wrong_mode"] += 1
            elif not has_factors:
                counts["outside_factors"] += 1
            else:
                raise ValueError("missing contact on a completed factor request")
            if status == "ok" and has_factors and emitted:
                observed.add(identity)
        result[key] = dict(
            digest=hashlib.sha256(path.read_bytes()).hexdigest(),
            policy=dict(policy),
            counts=dict(counts),
            outcomes=dict(outcomes),
        )
    require(set(clocks) <= observed, "timing request has no instrumented companion")
    return result, references


def verify_files(paths, references):
    """Optional check against retained native release binaries."""
    found = set()
    for path in paths:
        sha = (path / "revision").read_text().strip()
        tree = (path / "tree").read_text().strip()
        binaries = {
            mode: hashlib.sha256((path / name).read_bytes()).hexdigest()
            for mode, name in (("http", "triplelight"), ("ids", "wdbench-ids"))
        }
        require(sha not in found and references.get(sha) == (tree, binaries), "native pin mismatch")
        found.add(sha)
    require(found == references.keys(), "missing release")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--binaries", type=Path, nargs="+")
    args = parser.parse_args()
    reports, references = links(args.root)
    if args.binaries:
        verify_files(args.binaries, references)
    total = sum((Counter(x["counts"]) for x in reports.values()), Counter())
    print(
        json.dumps(
            dict(totals=total, recordings=reports, workers=references), sort_keys=True, indent=2
        )
    )


if __name__ == "__main__":
    main()
