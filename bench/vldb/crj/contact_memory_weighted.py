"""Link five native weighted captures to one independently checked reference."""

import argparse
from pathlib import Path
import json

from contact_demo import checksum, require
import contact_memory as study
from contact_rent_yago import archive, read

REFERENCE = "b2f3e2401ad5318c78a604e0b42acd0964bf21df"
FILES = (
    *(f"{name}.all.json" for name in ("example", "three-two", "two-three", "hub", "overlap")),
    *(
        f"meeting-{axis}.{kind}"
        for axis in ("row", "column")
        for kind in ("trace", "stats", "factors")
    ),
)


def collect(directory):
    hashes = {name: checksum((directory / name).read_bytes()) for name in FILES}
    answers = []
    for axis in ("row", "column"):

        def records(kind):
            data = (directory / f"meeting-{axis}.{kind}").read_bytes()
            return [json.loads(line) for line in data.splitlines()]

        eligible = [
            d
            for d in records("dispatch")
            if not d["fallback"] and d["eligible"] and not d["trace_omitted"]
        ]
        contacts = [
            (d, t) for d, t in zip(eligible, records("trace"), strict=True) if d.get("contact")
        ]
        for (d, t), stats in zip(contacts, records("stats"), strict=True):
            require(d["pairs"] == stats["scanned"] == len(t["pairs"]), "bad explicit count")
            require(d["contact_bulk"] == stats["bulk"], "different bulk answers")
            require(d["inverse"] == t["inverse"], "different inverse")
            answers.append(
                dict(
                    sweep=axis,
                    count=stats["count"],
                    dispatch={k: v for k, v in d.items() if not k.endswith("_ns")},
                )
            )
    return dict(hashes=hashes, answers=answers)


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "different worker")
    require(data["oracle"] == REFERENCE, "different oracle")
    audit = data["audit"]
    require(set(audit["sha256"]) == set(FILES), "missing evidence")
    require(set(data["plans"]) == set(study.ARMS), "missing plan")
    require(len(audit["results"]) == 28, "wrong reference size")
    totals = {}
    for plan, entries in data["plans"].items():
        require(
            entries["hashes"] == audit["sha256"],
            "different graph, factors, full trace or scalar file",
        )
        saturated = 0
        events = 0
        optimum = 0
        for sample, ref in zip(entries["answers"], audit["results"], strict=True):
            d, expected = sample["dispatch"], ref["test"]
            require(d["contact_policy"] == plan.removeprefix("contact-"), "different policy")
            require(
                sample["sweep"] == ref["sweep"] and sample["count"] == expected["count"],
                "changed result",
            )
            require(
                expected["packing"]
                <= expected["optimum"]
                <= d["events"]
                <= 2 * expected["optimum"],
                "wrong certificate cost",
            )
            for key, value in expected.items():
                if key in ("packing", "optimum", "count", "contact_policy"):
                    continue
                if (
                    plan in ("contact-stream", "contact-trim", "contact-saturate")
                    and key == "window_bytes"
                ):
                    value = 8 * max(d["sources"], d["targets"])
                if plan == "contact-saturate" and key in (
                    "contact_closed_columns",
                    "contact_future_pairs",
                ):
                    # Every observed early retirement in these fixtures
                    # has exactly one unconsumed positive role.
                    value += d["saturation_columns"]
                require(d[key] == value, f"{plan} disagrees on {key}")
            saturated += d.get("saturation_columns", 0)
            events += d["events"]
            optimum += expected["optimum"]
        totals[plan] = dict(
            cases=len(entries["answers"]), saturated=saturated, events=events, optimum=optimum
        )
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--capture",
        nargs=6,
        type=Path,
        metavar=("AUDIT", "COMPACT", "RECLAIM", "STREAM", "TRIM", "SATURATE"),
    )
    args = parser.parse_args()
    if args.capture:
        audit, *roots = args.capture
        plans = {plan: collect(root) for plan, root in zip(study.ARMS, roots, strict=True)}
        result = dict(
            source=study.SOURCE,
            tree=study.TREE,
            oracle=REFERENCE,
            audit=json.loads(audit.read_bytes()),
            plans=plans,
        )
        archive(result, args.archive)
    print(json.dumps(verify(read(args.archive)), sort_keys=True))


if __name__ == "__main__":
    main()
