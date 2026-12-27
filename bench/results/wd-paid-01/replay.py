"""Rebuild the paired WDBench activation arithmetic and compare the checked-in tables."""
import argparse
from collections import Counter
import csv
import io
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observations as o
from diagram import diagram
from observations import CASES, CHAIN, LOOP, ROOT, check

SCHEDULE = ((0, 0), (0, 1), (1, 0), (4, 1), (2, 0), (3, 1), (3, 0), (2, 1), (4, 0), (1, 1))
PLAN = [k.replace("-", "_") for k in o.PLANS]
MARKERS = PLAN + ["physical"] + CHAIN + LOOP + ["batch", "batch_rows"]
REFUSALS = {1: [6, 8], 2: [], 3: [6, 8, 10], 4: [10]}


def load():
    return o.project(o.read())


def check_markers(markers, attempts):
    """Exact expectations for this release, including the control with only a width marker."""
    for t, q in zip(markers, attempts, strict=True):
        check(all(t[k] == q[k] for k in ("session", "arm", "http", "slot")), "trace assignment")
        slot = q["slot"]
        paid = slot in (6, 8) and q["arm"] in (2, 4)
        bound = slot == 10 and q["arm"] in (1, 2)
        expected = dict.fromkeys(MARKERS, 0)
        if slot == 1:
            expected.update(disjoint_star=1, physical=1)
        if slot == 3:
            expected.update(closed_components=1)
        if slot == 4:
            expected.update(disjoint_loop_guards=1, physical=2, loop_counts=1, loop_rows=2807145,
                            loop_loaded=2807145, loop_examined=2807145, loop_bytes=98328)
        if slot == 7:
            expected.update(anchored_chain=1)
        if slot == 9:
            expected.update(path_factor=1)
        if paid:
            expected.update(anchored_chain=1, physical=3)
            values = [21, 410, 92, 134, 27, 35, 23, 21] if slot == 6 else [276, 3022, 575, 1170, 24, 300, 23, 276]
            expected.update(dict(zip(CHAIN, values, strict=True)))
            check(t["out"] == q["matched_rows"], "metered output")
        if slot == 8 and not paid:
            expected.update(batch=1, batch_rows=1)
        if bound:
            expected.update(greedy=2, batch=2, batch_rows=3033342)
        check(all(t[k] == v for k, v in expected.items()), "unexpected marker or counter")


def verification(packet):
    starts, calls, traces = (packet[k] for k in ("sessions", "attempts", "markers"))
    check((len(starts), len(calls), len(traces)) == (10, 148, 88), "attempt roster")
    by_arm = {}
    cursor = 0
    for session, (arm, http) in enumerate(SCHEDULE, 1):
        n = 11 if arm else 30
        w = 8 if not arm and http else 1
        label = dict(session=session, arm=arm, http=http)
        check(starts[session - 1] == dict(label, attempts=n, workers=w, cold_files=6, oom=0), "session")
        actual = calls[cursor:cursor+n]
        cursor += n
        segment = 1
        for slot, row in enumerate(actual, 1):
            check(all(row[k] == v for k, v in label.items()) and row["slot"] == slot and row["worker"] == segment,
                  "request order")
            s = row["outcome"]
            check(s in range(2 if arm else 4) and row["source"] in range(6), "unexpected outcome or reference")
            if s == 0:
                check(row["matched_rows"] >= 0 and row["source"] > 0, "grade")
            else:
                check(row["matched_rows"] == -1, "noncompletion")
            segment += int(s == 3)
        check(segment == w, "restart census")
        by_arm[arm, http] = actual

    for arm in range(5):
        a, b = by_arm[arm, 0], by_arm[arm, 1]
        for x, y in zip(a, b, strict=True):
            check((x["matched_rows"], x["source"]) == (y["matched_rows"], y["source"]), "cross-mode answer")
        if arm:
            check([r["source"] for r in a] == [2, 2, 2, 4, 2, 3, 2, 3, 5, 3, 2], "reference roster")
            check([r["slot"] for r in a if r["outcome"]] == REFUSALS[arm], "refusals")
        else:
            check(Counter(r["outcome"] for r in a) == {0: 13, 1: 8, 2: 9}, "IDs gate")
            check(Counter(r["outcome"] for r in b) == {0: 13, 1: 8, 2: 2, 3: 7}, "HTTP gate")
            for rows in (a, b):
                check([r["slot"] for r in rows if r["source"] and r["outcome"]] == [18], "shared gate")
                check(Counter(r["source"] for r in rows) == {0: 16, 1: 13, 2: 1}
                      and rows[17]["source"] == 2, "gate references")
                check(sum(not r["outcome"] and r["slot"] != 18 for r in rows) == 13, "gate admission")
            check([r["slot"] for r in a if r["outcome"] == 1] == [r["slot"] for r in b if r["outcome"] == 1],
                  "gate memory")
    for arm in range(1, 5):
        for x, y in zip(by_arm[arm, 0], by_arm[2, 0], strict=True):
            check(x["outcome"] or x["matched_rows"] == y["matched_rows"], "whole-row count")
    check([sum(x["matched_rows"] for x in by_arm[a, 0] if x["outcome"] == 0) for a in range(5)] ==
          [65701, 18807, 19104, 17673, 17970], "answer rows")
    check_markers(traces, calls[60:])
    return by_arm


def evidence(trace):
    if not trace:
        return "untraced"
    if trace["physical"]:
        event = trace["physical"][0]
        return event["mode"] + "/" + event["outcome"]
    if "anchored-chain" in trace["plans"]:
        return "width-only"
    return "no physical event"


def assignments(data, cells):
    """Pair each assignment across APIs. Gate and diagnostic ordinals refer to different panels."""
    refs = o.reference_map(data["refs"])
    for arm, name in enumerate(o.ARMS):
        for i, (a, b) in enumerate(zip(cells[arm, 0], cells[arm, 1], strict=True)):
            left, right = [data["sessions"][x["session"] - 1]["samples"][i] for x in (a, b)]
            check(left.get("trace") == right.get("trace"), "cross-mode trace drift")
            key = left["case"]
            t = left.get("trace")
            batch = t["batches"][0] if t and t["batches"] else {}
            yield dict(arm=name, slot=i + 1, case=key, source=refs[key]["source"], expected=refs[key]["rows"],
                       ids_session=a["session"], ids_worker=a["worker"], ids_outcome=left["status"],
                       http_session=b["session"], http_worker=b["worker"], http_outcome=right["status"],
                       http_code=right.get("http_status"),
                       matched_rows=left.get("typed_rows"), ids_count=left.get("id_rows"),
                       http_count=right.get("typed_rows", right.get("observed_rows")),
                       meeting_decline=batch.get("reason"), meeting_rows=batch.get("rows"), evidence=evidence(t))


def starts(data):
    """The final peak is cumulative over a worker segment, including its file cache."""
    for i, session in enumerate(data["sessions"], 1):
        for w in session["workers"]:
            slots = [j for j, row in enumerate(session["samples"], 1) if row["start"] == w["start"]]
            final = w["final"]
            yield dict(session=i, arm=session["arm"], interface=session["mode"], segment=w["start"],
                       first_slot=slots[0], last_slot=slots[-1], reason=w["reason"], exit=w["exit"],
                       peak_bytes=final["peak_bytes"], max_events=final["max_events"],
                       oom=final["oom"], oom_kills=final["oom_kill"])


def contrasts(cells):
    for m, mode in enumerate(o.MODES):
        successes = {a: {r["slot"] for r in cells[a, m] if r["outcome"] == 0} for a in range(1, 5)}
        for slot in range(1, 12):
            a, b, c, d = [int(slot in successes[arm]) for arm in range(1, 5)]
            check(b - a == d - c, "nonzero completion interaction")
        for x, y in ((2, 1), (4, 3), (1, 3), (2, 4)):
            new, old = successes[x], successes[y]
            gained, lost = new - old, old - new
            options = o.settings(o.ARMS[x])
            control = o.settings(o.ARMS[y])
            switch, = set(options) - set(control)
            check(options == control | {switch: options[switch]}, "contrast differs on other switches")
            recovered = sum(cells[x, m][k - 1]["matched_rows"] for k in gained)
            yield dict(interface=mode, added=switch, control=o.ARMS[y], target=o.ARMS[x],
                       both_matched=len(new & old), both_failed=len(CASES) - len(new | old),
                       gains=len(gained), losses=len(lost),
                       gained_cases=",".join(CASES[i - 1] for i in sorted(gained)),
                       lost_cases=",".join(CASES[i - 1] for i in sorted(lost)), gained_rows=recovered)


def table(rows, sep=","):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, list(rows[0]), delimiter=sep, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def outputs(data):
    packet = o.project(data)
    by_arm = verification(packet)
    paired = list(assignments(data, by_arm))
    result = {name + ".csv": table(rows) for name, rows in packet.items()}
    result["assignments.tsv"] = table(paired, "\t")
    result["workers.tsv"] = table(list(starts(data)), "\t")
    result["contrasts.tsv"] = table(list(contrasts(by_arm)), "\t")
    result["activation.svg"] = diagram(paired, data["sessions"])
    return result, packet


def report(packet):
    print("session arm mode assigned matches memory row_limit byte_limit matched_rows")
    for s in packet["sessions"]:
        rows = [r for r in packet["attempts"] if r["session"] == s["session"]]
        data = Counter(r["outcome"] for r in rows)
        print(s["session"], o.ARMS[s["arm"]], o.MODES[s["http"]], len(rows), *(data[k] for k in range(4)),
              sum(r["matched_rows"] for r in rows if r["outcome"] == 0))
    traces = packet["markers"]
    print("Completed metered chains", sum(t["physical"] == 3 for t in traces))
    print("Width-only plans", sum(t["anchored_chain"] and not t["physical"] for t in traces))
    print("Ineligible meeting batches", sum(t["batch"] != 0 for t in traces))
    print("Checked 60 gate and 88 diagnostic assignments across two interfaces.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate the derived tables and diagram")
    args = parser.parse_args()
    result, packet = outputs(o.read())
    for name, text in result.items():
        path = ROOT / name
        if args.write:
            path.write_bytes(text.encode("utf-8"))
        check(path.read_bytes() == text.encode("utf-8"), "derived output differs: " + name)
    report(packet)
