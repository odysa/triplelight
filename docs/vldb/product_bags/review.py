"""Replay complete sealed native records and allow independently verified bag upgrades only."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from ..anchors import comparison, trials
from . import capture, design, reference, validate
from .partition import require
from audit_pack import STORE, sha
from factor_compressed_receipts import read
from factor_diagnostic import encoded, write
from prepare import digest
from run import TRIPLES, unique_object


def cohort(pairs):
    """Paired transitions include all abstentions, skips and errors."""
    statuses, grades = Counter(), Counter()
    arms = defaultdict(list)
    for pair in pairs:
        require(set(pair) == set(design.MODES), "unpaired setting")
        for mode in design.MODES:
            arms[mode].append(pair[mode])
        statuses[" to ".join(pair[m]["status"] for m in design.MODES)] += 1
        grades[" to ".join(pair[m]["check"] for m in design.MODES)] += 1
    return dict(
        pairs=len(pairs),
        statuses=statuses,
        grades=grades,
        arms={m: comparison.aggregate(rows) for m, rows in arms.items()},
    )


def replay(folder, tasks, schedule, evidence):
    require((folder / "schedule.json").read_bytes() == encoded(schedule), "different schedule")
    receipt = read(folder / "complete.json")
    worker = receipt["worker"]
    require(
        set(worker) == {"revision", "sha256"}
        and worker["revision"] == schedule["worker"]
        and sha(worker["sha256"]),
        "unknown executable",
    )
    groups, seals, states, rows = defaultdict(dict), [], Counter(), []
    covered = set()
    halt = None
    for i, (mode, query) in enumerate(tasks):
        here = folder / f"{i:03}"
        with gzip.open(here / "raw.json.gz", "rb") as stream:
            item = json.load(stream, object_pairs_hook=unique_object)
        key = digest(query.query)
        if key in evidence:
            require(not query.scalar and query.expected is None, "incorrect typed reference")
            covered.add(key)
        seal = trials.stamp(here, item)
        seals.append(seal)
        row = validate.score(here, item, query, mode, evidence.get(key))
        status = row["status"]
        states[status] += 1
        if status in ("window", "space"):
            require(seal[1:] == [None, None], "worker records on skip")
            halt = halt or status
        require(not halt or status == halt, "resumed after stop")
        pair = groups[design.group(query)].setdefault(key, {})
        require(mode not in pair, "repeated setting")
        pair[mode] = row
        rows.append(row)
    require(len(rows) == schedule["attempts"] and covered == set(evidence), "incomplete panel")
    require(
        receipt
        == dict(
            worker=worker,
            schedule=digest(encoded(schedule)),
            states=states,
            source=dict(triples=TRIPLES, manifest=STORE),
            responses=digest(encoded(seals)),
        ),
        "unsealed response",
    )
    return dict(
        capture=receipt,
        observations=digest(encoded(rows)),
        comparisons={k: cohort(v.values()) for k, v in groups.items()},
    )


def summarize(checkout, folder, extra):
    schedule = read(capture.SCHEDULE)
    require(schedule == capture.register(checkout, schedule["worker"]), "changed worker plan")
    tasks = list(design.assignments(checkout))
    native = replay(folder, tasks, schedule, {})
    if not extra:
        return native
    record = reference.summarize(checkout, extra)
    answers = reference.accepted(checkout, record)
    jobs, _, _ = reference.choose(checkout)
    keyed = {digest(jobs[k].query): answer for k, answer in answers.items()}
    resolved = replay(folder, tasks, schedule, keyed)
    require(resolved["capture"] == native["capture"], "typed review changed worker results")
    return dict(
        native=digest(encoded(native)),
        independent=digest(encoded(record)),
        accepted=len(keyed),
        **resolved,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--reference", type=Path)
    opts = parser.parse_args()
    write(opts.output, summarize(opts.checkout, opts.private, opts.reference))
