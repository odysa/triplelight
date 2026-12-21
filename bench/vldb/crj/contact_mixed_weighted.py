"""Verify shortened weighted traces against a checked public scalar and tape oracle."""

import argparse
import json
from pathlib import Path

from contact_demo import require
import contact_memory_weighted as base
from contact_memory import PROOFS
from contact_memory_report import load
import contact_mixed as study
from contact_rent_yago import archive, read


def traces(directory):
    """Keep the 28 active controls. Check the surrounding fallback stream separately."""
    active = []
    control = []
    for axis in ("row", "column"):

        def records(kind):
            return list(
                map(json.loads, (directory / f"meeting-{axis}.{kind}").read_bytes().splitlines())
            )

        selected = [
            d
            for d in records("dispatch")
            if not d["fallback"] and d["eligible"] and not d["trace_omitted"]
        ]
        for d, t in zip(selected, records("trace"), strict=True):
            if d.get("contact"):
                active.append(t)
            else:
                control.append(t)
    return active, control


def normalize(tape, ids):
    """Retain all equality relations in the synthetic fixture without publishing its local IDs."""

    def index(x):
        return ids[x] if x is not None else x

    return dict(
        tape,
        pairs=[[index(s), index(t)] for s, t in tape["pairs"]],
        decisions=[
            [k, index(s), index(t), why, truth] for k, s, t, why, truth in tape["decisions"]
        ],
        events=[
            [k, index(s), index(t), dir_, index(root), step, index(y), end]
            for k, s, t, dir_, root, step, y, end in tape["events"]
        ],
    )


def collection(directories):
    captures = {}
    controls = None
    for name, path in zip(study.ARMS, directories, strict=True):
        tapes, control = traces(path)
        if controls is None:
            controls = control
        require(control == controls, "fallback trace changed")
        captures[name] = dict(base.collect(path), tapes=tapes)
    for i, t in enumerate(captures["contact-trim"]["tapes"]):
        vertices = {x for p in t["pairs"] for x in p}
        for _, s, target, _, root, _, y, _ in t["events"]:
            vertices.update([s, target, root, y])
        ids = {v: k for k, v in enumerate(sorted(vertices - {None}), 1)}
        for data in captures.values():
            data["tapes"][i] = normalize(data["tapes"][i], ids)
    return dict(source=study.SOURCE, tree=study.TREE, plans=captures)


def witness(tape, dropped, reversed_roles):
    """A dropped positive is an unpaid first-hit meeting at an earlier column cut."""
    pairs = tape["pairs"]
    decisions = tape["decisions"]
    axis = int(reversed_roles)
    s, t = pairs[dropped][axis], pairs[dropped][1 - axis]
    phase = "r" if reversed_roles else "f"
    earlier = [k for k in range(dropped) if pairs[k][1 - axis] == t]
    require(earlier and dropped > 0, "no preceding column credit")
    k = earlier[-1]
    at = decisions[k][0]
    require(decisions[dropped][0] == decisions[dropped - 1][0], "paid omitted demand")
    require(decisions[dropped][3:] == ["meet", True], "omitted a negative or different proof")
    label = next(
        y
        for r, _, _, lane, root, step, y, _ in tape["events"]
        if r <= at and lane == phase and root == s and step == 1
    )
    require(
        label is not None
        and any(
            r <= at and lane != phase and root == t and v == label
            for r, _, _, lane, root, _, v, _ in tape["events"]
        ),
        "no live first-label certificate",
    )


def compare(baseline, candidate, sweep):
    """Reconstruct exactly the original tape with the omitted decisions restored."""
    require(len(baseline["pairs"]) == len(baseline["decisions"]), "partial reference")
    for pair, decision in zip(baseline["pairs"], baseline["decisions"], strict=True):
        require(pair == decision[1:3], "wrong reference decision")
    lost = [j for j, p in enumerate(baseline["pairs"]) if p not in candidate["pairs"]]
    for j in lost:
        witness(baseline, j, sweep)
    expected = dict(baseline)
    for k in ("pairs", "decisions"):
        expected[k] = [r for i, r in enumerate(baseline[k]) if i not in lost]
    require(expected == candidate, "moved a retained decision or changed a paid event")
    # A prepaid row that later exhausts is replaced. If the partner
    # exhausted first, the credit remains in the incremental total.
    phase = "r" if sweep else "f"
    closed = {
        root for _, _, _, lane, root, _, _, done in candidate["events"] if done and lane == phase
    }
    replaced = sum(baseline["pairs"][j][int(sweep)] in closed for j in lost)
    return len(lost), replaced


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "wrong weighted source")
    require(set(data["plans"]) == set(study.ARMS), "missing weighted plan")
    prior = load(study.PRIOR, "weighted.json.gz")
    base.verify(prior)
    trim = data["plans"]["contact-trim"]
    require(len(trim["tapes"]) == 28, "wrong weighted trace count")
    totals = {}
    for mode, report in data["plans"].items():
        require(set(report["hashes"]) == set(base.FILES), "missing input digest")
        if mode in ("contact-trim", "contact-saturate"):
            require(
                {k: report[k] for k in ("hashes", "answers")} == prior["plans"][mode],
                "old worker changed",
            )
        allowed = (".stats", ".trace") if mode in ("contact-labels", "contact-mixed") else ()
        for key, digest in report["hashes"].items():
            if not key.endswith(allowed):
                require(digest == prior["audit"]["sha256"][key], "changed graph, factors or input")
        events = omitted = early = prepaid = 0
        for bt, t, bs, s in zip(
            trim["tapes"], report["tapes"], trim["answers"], report["answers"], strict=True
        ):
            d, b = s["dispatch"], bs["dispatch"]
            require(d["contact_policy"] == mode.removeprefix("contact-"), "wrong control")
            require((s["sweep"], s["count"]) == (bs["sweep"], bs["count"]), "wrong answer or sweep")
            # Test walkers emit individual events without a frame-advance counter.
            require("frame_advances" not in d, "unexpected framed trace")
            require(
                all(d[k] == b[k] for k in PROOFS if k != "frame_advances"),
                "changed funded schedule",
            )
            require(
                d["events"] == len(t["events"]) and d["pairs"] == len(t["pairs"]),
                "trace length mismatch",
            )
            lost, replaced = compare(bt, t, d["contact_transposed"])
            require(d["contact_bulk"] == b["contact_bulk"] + lost, "missing omitted bulk")
            require(
                d["contact_replaced_pairs"] == b["contact_replaced_pairs"] + replaced,
                "lost row replacement",
            )
            closed = d.get("saturation_columns", 0)
            require(
                d["contact_closed_columns"] == b["contact_closed_columns"] + closed,
                "wrong closure count",
            )
            future = d.get("saturation_prepaid", closed)
            require(
                d["contact_future_pairs"] == b["contact_future_pairs"] + future,
                "lost future credit",
            )
            study.witness(d, min(d["sources"], d["targets"]))
            events += d["events"]
            omitted += lost
            early += closed
            prepaid += future
        totals[mode] = dict(
            cases=len(report["tapes"]), events=events, omitted=omitted, early=early, future=prepaid
        )
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", nargs=len(study.ARMS), type=Path)
    args = parser.parse_args()
    if args.capture:
        archive(collection(args.capture), args.archive)
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
