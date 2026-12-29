"""Offline rejection tests. Mutations bypass file seals to exercise semantic checks."""

from collections import Counter
from fractions import Fraction as Q
from itertools import islice

import provenance
import receipts as r
import scores
from receipts import require


def changed(row, index, value):
    copy = row.copy()
    copy[index] = value
    return copy


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return 1
    raise ValueError("accepted a damaged observation")


def perturb(data):
    answers, workers, raw = data
    refs = r.references(answers, None)
    count = 0
    count += reject(r.references, answers.replace(b"5210", b"5211", 1), None)
    for packet in (
        workers[:-1],
        workers + workers.splitlines(keepends=True)[1],
        workers.split(b"\n", 2)[0] + b"\n",
    ):
        count += reject(r.validate, answers, packet, raw)
    for damaged in (
        raw[:-1],
        raw + raw.splitlines(keepends=True)[1],
        raw[: raw.rindex(b"\n", 0, -1) + 1],
    ):
        count += reject(r.validate, answers, workers, damaged)
    calls = r.parse(raw, r.CALL_FIELDS)
    for run, (job, worker) in enumerate(
        zip(r.schedule(), r.parse(workers, r.WORKER_FIELDS), strict=True)
    ):
        batch = list(islice(calls, 320))
        if run not in (0, 2, 4, 6, 7, 8, 10, 12):
            continue

        def session(header, assigned, previous=0):
            r.check_session(run, job, header, iter(assigned), refs, r.Evidence(), {}, {}, previous)

        session(worker, batch)
        for j in range(len(worker)):
            count += reject(session, changed(worker, j, "-9"), batch)
        for j in range(len(batch[0])):
            count += reject(session, worker, [changed(batch[0], j, "-9"), *batch[1:]])
        for j in (1, 159, 160, 319):
            count += reject(session, worker, changed(batch, j, batch[j - 1]))
        count += reject(session, worker, batch[:-1])
        fields = {
            4: "timeout",
            5: "repeat",
            6: str(int(batch[0][6]) + 1),
            7: str((int(batch[0][7]) + 1) % 40),
            8: str(int(batch[0][8]) + 1),
            9: str((int(batch[0][9]) + 1) % 40),
        }
        if job[0] == "timed":
            count += reject(session, worker, batch, int(worker[17]) + 1)
            count += reject(session, worker, [batch[0], changed(batch[1], 14, "0"), *batch[2:]])
            fields.update({12: "150000000001", 13: "01", 14: "-1", 15: "1 1 1"})
        else:
            fields[12] = "1"
            fields[15] = batch[0][15].replace(" ", "  ", 1)
            if job[2] in "ML":
                method = "mask" if job[2] == "M" else "list"
                alt = "list" if method == "mask" else "mask"
                fields[17] = batch[0][17].replace(method, alt)
            # Change one counter without corrupting the row schema.
            for k in (15, 16, 17):
                if batch[0][k] == "-":
                    continue
                items = batch[0][k].split()
                for j, item in enumerate(items):
                    if item.isdigit():
                        vals = changed(items, j, str(int(item) + 1))
                        altered = changed(batch[0], k, " ".join(vals))
                        count += reject(session, worker, [altered, *batch[1:]])
        for column, value in fields.items():
            count += reject(session, worker, [changed(batch[0], column, value), *batch[1:]])
    return count


def numerical():
    for size in (6, 8):
        edge = Q(21, 20) ** size
        epsilon = Q(1, 10**35)
        good = {p: edge - epsilon for p in r.PROJECTS}
        good.update(total=Q(9, 10) ** size - epsilon, p99=edge, rss=edge)
        require(scores.verdict(good, size) == "-", "inclusive upper guards")
        require(
            scores.verdict(good | {"total": Q(9, 10) ** size}, size) == "all",
            "strict time threshold",
        )
        for p in r.PROJECTS:
            require(scores.verdict(good | {p: edge}, size) == p, "strict project threshold")
        for p in ("p99", "rss"):
            require(
                scores.verdict(good | {p: edge + epsilon}, size) == p, "tail or memory over limit"
            )
        for x in (edge, 1 / edge):
            require(scores.inside(x, size), "closed reciprocal band")
        require(
            not scores.inside(1 / edge - epsilon, size) and not scores.inside(edge + epsilon, size),
            "outside band",
        )
    require(scores.ranks(range(1, 161)) == {"p50": 80, "p95": 152, "p99": 159}, "nearest rank")
    x = [Q(1, 2), Q(2)] * 4
    require(scores.median(x) == Q(5, 4) and scores.paired_power(x) == 1, "paired log median")
    require(scores.paired_power([Q(3, 2)] * 8) == Q(81, 16), "exact 50 percent threshold")
    n = 10**11
    near = [Q(n - 1, n), Q(n + 1, n)] * 4
    require(scores.median(near) == 1 and scores.paired_power(near) < 1, "rounded tie")
    require(scores.tally("", [Q(1), Q(9, 10), Q(5, 4)]) == dict(wins=1, ties=1, losses=1), "counts")


def layout():
    scores.position_info()
    rosters = [r.request_order("timed", b) for b in r.BLOCKS]
    require(
        len(set(map(tuple, rosters))) == 4
        and all(row == rosters[i ^ 1] for i, row in enumerate(rosters)),
        "reversal matching",
    )
    for key in r.KEYS:
        places = [row.index(key) for row in rosters]
        require(
            Counter(i % 4 for i in places)
            == Counter(i // 40 for i in places)
            == dict.fromkeys(range(4), 2),
            "request order balance",
        )


def test(data, report):
    n = perturb(data)
    numerical()
    layout()
    diff = b"--- a/example\n+++ b/example\n@@ -1,2 +1,2 @@\n\n-old\n+new\n"
    sections = provenance.hunks(diff)["example"]
    require(provenance.patch(b"\nold\n", sections, False) == b"\nnew\n", "patch application")
    require(provenance.patch(b"\nnew\n", sections, True) == b"\nold\n", "patch reversal")
    n += reject(provenance.patch, b"\ncorrupt\n", sections, False)
    n += reject(provenance.hunks, diff.replace(b"+1,2", b"+1,3"))
    primary = [row for row in report.screens if row["primary"]]
    require(len(primary) == 4 and {r["pair"] for r in primary} == {"LM"}, "primary contrast")
    require(
        [r["failed"] for r in primary] == ["all", "all", "all,p99", "all"], "observed decisions"
    )
    require(
        all(x["in_band"] for x in report.sensitivity if x["pair"] == "LM"), "observed total band"
    )
    require(
        len(report.spikes) == sum(row["calls_over_1_5"] for row in report.adverse),
        "preserved spikes",
    )
    return n
