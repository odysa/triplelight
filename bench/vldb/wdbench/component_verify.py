"""Publish, replay or verify the component panel. Real inputs stay private."""

import argparse
import json
from pathlib import Path

from component_plan import (
    ARMS,
    MODES,
    RESULTS,
    STORE,
    encoded,
    inputs,
    print_json,
    registration,
    require,
    stamp,
)
from component_report import (
    DECISIONS,
    NO_FRAME,
    PEAKS,
    STATES,
    TOTALS,
    hexadecimal,
    number,
    read,
    summary,
)


def check_public(data):
    """Validate the anonymized aggregate table without any private input."""
    plan = read(RESULTS / "plan.json")
    require(plan == registration(), "different registration")
    require(
        data["format"] == "component-results-v1" and data["attempts"] == plan["real_attempts"],
        "changed denominator",
    )
    meta = data["metadata"]
    require(
        meta["plan"] == stamp(plan) and meta["store_before"] == meta["store_after"] == STORE,
        "store or plan",
    )
    require(
        hexadecimal(meta["worker"], 40)
        and hexadecimal(meta["runner"], 40)
        and hexadecimal(meta["binary"], 64),
        "missing revisions",
    )
    require(
        len(data["commitments"]) == len(set(data["commitments"])) == data["attempts"]
        and all(hexadecimal(h, 64) for h in data["commitments"]),
        "unbound private rows",
    )
    p = data["processes"]
    require(
        0 <= p["clean"] <= p["count"]
        and 0 <= p["ready"] <= p["count"]
        and sum(p["exits"].values()) == p["count"],
        "process denominator",
    )
    prefixes = {g + "/" + mode: n for g, n in plan["groups"].items() for mode in MODES}
    require(data["comparisons"].keys() == prefixes.keys(), "paired strata")
    require(data["cells"].keys() == {f"{k}/{a}" for k in prefixes for a in ARMS}, "incomplete cells")
    for prefix, n in prefixes.items():
        c = data["comparisons"][prefix]
        require(sum(c["work"].values()) == n, "unmatched work")
        for arm in ARMS:
            group = data["cells"][prefix + "/" + arm]
            count = group["frames"]
            require(
                group["tickets"] == n
                and sum(group["statuses"].values()) == n
                and group["statuses"].keys() <= STATES | NO_FRAME,
                "unmatched statuses",
            )
            require(
                sum(v for k, v in group["statuses"].items() if k in STATES) == count, "missing counters"
            )
            require(
                sum(group["decisions"].values()) == sum(group["validation"].values()) == count
                and group["decisions"].keys() <= DECISIONS,
                "guard denominator",
            )
            require(
                group["typed"] == group["validation"].get("ok", 0) <= group["statuses"].get("ok", 0),
                "untyped successes",
            )
            require(
                group["maxima"] == dict.fromkeys(PEAKS) and set(group["totals"]) == set(TOTALS),
                "unmasked peaks",
            )
            for value in group["totals"].values():
                require(
                    value is None or (number(value) and value > 0 and value & (value - 1) == 0),
                    "unpooled total",
                )
            if arm == "off":
                require(group["decisions"].get("none", 0) == count, "activation while disabled")
            else:
                pairs = sum(v for k, v in c["status_pairs"].items() if k.startswith(arm + "/"))
                require(pairs == n, "missing status pair")
                require(
                    c["empty_after_memory"].get(arm, 0) <= group["decisions"].get("empty", 0),
                    "more gains than proofs",
                )
    require(not data["errors"], "reported mismatches")


def publish_synthetic(raw, output):
    # Synthetic graphs are generated here. Only the private launch
    # openings are redundant in the complete per-attempt publication.
    for row in raw["samples"]:
        row.pop("opening")
    summary(raw)
    with output.open("xb") as f:
        f.write(encoded(raw) + b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["publish-synthetic", "derive", "replay", "verify"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--roster", nargs=2, metavar=("SOURCE", "KEYS"), type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = read(args.file)
    if args.action == "publish-synthetic":
        require(
            args.output and not args.roster and "store_before" not in data["metadata"],
            "expected synthetic run",
        )
        publish_synthetic(data, args.output)
    elif args.action == "verify":
        check_public(data)
        print("public counts and commitments verified")
    else:
        source = inputs(*args.roster) if args.roster else None
        require(bool(source) == ("store_before" in data["metadata"]), "missing or extra real roster")
        result = summary(data, source)
        if args.action == "derive":
            print_json(result)
        else:
            require(args.output and result == json.loads(args.output.read_bytes()), "replay differs")
            if source:
                check_public(result)
            require(not result["errors"], "reported mismatches")
            print("all attempts replayed")


if __name__ == "__main__":
    main()
