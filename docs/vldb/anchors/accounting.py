"""Check the paid discovery and replay work on every admitted generated query."""

from collections import Counter
from pathlib import Path

from . import calibrate, comparison, components, controls, fixture, trials
from audit_pack import require
from factor_compressed_receipts import read
from factor_diagnostic import encoded, write
from prepare import digest


def split(logical_rows, width, count, select):
    """The first pass counts bare prefixes. Replaying those prefixes scans them instead."""
    for w in (count, select):
        require(set(w) == set(comparison.METRICS), "unknown trace")
        require(all(type(n) is int and n >= 0 for n in w.values()), "invalid metric")
        require(w["links"] == w["keys"], "every closure key opens one prefix")
        require(w["bits"] == logical_rows.bit_length(), "incorrect mass")
        require(w["components"] + w["leaves"] == width, "unexpected projection")
    require(count["passes"] == 1 and not count["leaf_ids"] and not count["cells"], "scalar replay")
    if logical_rows == 0:
        require(count == select, "an empty answer must stop after discovery")
        return dict(empty=1, discovery_calls=count["counts"])
    require(select["passes"] == 2 and select["components"] == count["components"], "wrong replay shape")
    require(select["cells"] == logical_rows * width, "omitted output cells")
    require(select["leaf_ids"] <= logical_rows * select["leaves"], "excess leaf work")
    for field in ("keys", "links", "witnesses"):
        require(select[field] == 2 * count[field], "component discovery differs between consumers")
    probes = select["counts"] - count["counts"]
    bare = count["counts"] - probes
    require(probes >= 0 and 0 <= bare <= count["links"], "inconsistent prefix or spoke counts")
    return dict(nonempty=1, bare=bare, spokes=probes, witnesses=count["witnesses"],
                leaf_ids=select["leaf_ids"], cells=select["cells"], rows=logical_rows)


def calibration(answers, arq):
    requests = list(calibrate.questions())
    order = digest(b"".join(job.query + b"\n" for _, job, _ in requests))
    oracle = digest(encoded([signature if signature else job.size for _, job, signature in requests]))
    graph = digest(fixture.graph())
    require(arq["order"] == order and arq["oracle"] == oracle and arq["graph"] == graph, "different ARQ graph or work")
    require(arq["attempts"] == len(requests) and not arq["failures"], "failed ARQ control")
    require(len(answers) == 2 * len(requests), "missing jobs")
    indexed = {(a["label"], a["consumer"], a["mode"]): a for a in answers}
    require(len(indexed) == len(answers), "duplicate worker run")
    records, work = [], Counter()
    plan = read(trials.SCHEDULE.parent / "work-plan.json")
    require(plan == components.prediction(), "changed component prediction")
    exact = {item["label"]: item for item in plan["details"]}
    for label, job, signature in requests:
        consumer = "count" if job.scalar else "select"
        for mode in ("off", "product"):
            row = indexed[label, consumer, mode]
            admitted = job.family == "eligible" and mode == "product"
            route = "accepted" if admitted else "ordinary"
            evidence = "scalar" if job.scalar else signature["status"]
            require(row["status"] == "ok" and row["verified"] and row["evidence"] == evidence and row["route"] == route,
                    "unverified answer")
            require(bool(row["work"]) == admitted, "missing or unexpected trace")
        if job.scalar:
            scalar = indexed[label, "count", "product"]["work"]
            project = indexed[label, "select", "product"]["work"]
            require(exact.pop(label) == dict(label=label, rows=job.size, count=scalar, select=project),
                    "unexpected generated work")
            charges = split(job.size, len(job.names), scalar, project)
            records.append(dict(case=label, count=scalar, select=project, charges=charges))
            work.update(charges)
    require(not exact, "missing controls")
    return dict(arq=digest(encoded(arq)), forecast=digest(encoded(plan)), totals=work, records=records)


def report(receipt, answers, arq, revision):
    require(receipt["signed"] == digest(encoded(answers)), "mismatched replies")
    require(receipt["attempts"] == receipt["verified"] == len(answers) and not receipt["failures"], "attempts")
    source = receipt["source"]
    require(source["worker"]["revision"] == revision, "different build")
    require(source["graph"] == digest(fixture.graph()) and source["triples"] == 12, "different native graph")
    return dict(native=digest(encoded(receipt)), **calibration(answers, arq))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    records = []
    receipt = controls.replay(args.private, collect=records)
    output = trials.SCHEDULE.parent
    require(receipt == read(output / "controls-native.json"), "different generated controls")
    result = report(receipt, records, read(output / "controls-arq.json"), read(trials.SCHEDULE)["worker"])
    write(args.output, result)
