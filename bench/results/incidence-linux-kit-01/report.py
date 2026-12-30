"""Count every scheduled producer and keep comparator attempts and post hoc proof separate."""

from collections import Counter
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import ARMS, ORDERS, PHASES, ensure, history, identity, read, sha


def schedule():
    for i, state in enumerate(("cold", "warm")):
        for j, arm in enumerate(ARMS if not i else reversed(ARMS)):
            yield "layout01", f"{i + 1}-{j + 1}", arm, state, ""
    for i, state in enumerate(("cold", "cold", "warm", "warm")):
        yield "align01", str(i), ARMS[1], state, ""
    seed = (1, 0, 4, 3, 5, 2)
    for k, order in enumerate(ORDERS):
        for j in seed[k:] + seed[:k]:
            yield "order01", f"{order}-{j + 1}", ARMS[j], "warm", order


def child(folder, role, trial, expected=None):
    path = folder / "run.json"
    if not path.exists():
        ensure(expected is None, "missing process receipt")
        return None
    event = read(path)
    digest = sha(path)
    ensure(expected is None or expected == digest, "process receipt changed")
    for stream in ("stdout", "stderr"):
        if stream in event:
            ensure(event[stream] == identity(folder / stream), "process output changed")
    counts = (
        "exit_code",
        "wall_ns",
        "max_rss_bytes",
        "temporary_peak_sampled_bytes",
        "temporary_samples",
        "user_s",
        "system_s",
        "minor_faults",
        "major_faults",
        "in_blocks",
        "out_blocks",
    )
    result = dict(
        role=role,
        trial=trial,
        state=event["state"],
        process=event["status"],
        timeout_s=event["seconds"],
        cache_attempts=len(event["cache"]) if "cache" in event else "",
        stderr_bytes=event.get("stderr", {}).get("bytes", ""),
        receipt=digest,
    )
    result.update({k: event.get(k, "") for k in counts})
    return result


def phase_reports(root):
    codes = {}
    reports = {}
    for phase in PHASES:
        rc = root / (phase + ".rc")
        codes[phase] = read(rc) if rc.exists() else None
        report = root / phase / "report.json"
        if report.exists():
            plan = root / phase / "plan.json"
            log = root / (phase + (".log" if phase == "layout01" else ".out"))
            lines = log.read_text().splitlines()
            ensure(
                "plan_sha=" + sha(plan) in lines and "report_sha=" + sha(report) in lines,
                phase + " hashes",
            )
            reports[phase] = read(report)
        else:
            ensure(codes[phase] != 0, phase + " missing report")
    return codes, reports


def verify_anchor(order, name, original, comparator, anchors):
    if order not in anchors:
        ensure(
            original.get("exact") == "sorted reference"
            and comparator
            and comparator["process"] == "ok"
            and comparator["stderr_bytes"] == 0,
            "missing raw reference",
        )
        anchors[order] = (name, original["output"])
    else:
        witness, content = anchors[order]
        ensure(
            original.get("exact") == "byte comparison to " + witness
            and content == original["output"]
            and not comparator,
            "wrong order witness",
        )


def posthoc(root, reports, codes, children):
    held = reports.get("held01", {}).get("rows", [])
    for order in ("SOP", "OPS"):
        checked = next((row for row in held if row["order"] == order), None)
        event = child(
            root / "held01" / order,
            "posthoc",
            order + "-1",
            checked["captured"] if checked else None,
        )
        if event:
            children.append(event)
            if checked:
                ensure(
                    event["process"] == "ok" and event["stderr_bytes"] == 0, "post hoc comparator"
                )
                ensure(
                    checked["proof"]
                    == (root / "held01" / order / "stdout").read_text().splitlines(),
                    "post hoc proof",
                )
    if held:
        ensure(
            [t["order"] for t in held] == ["SOP", "OPS"] and codes["held01"] == 0, "post hoc subset"
        )
        for item in held:
            original = read(root / "order01" / (item["order"] + "-1") / "verdict.json")
            ensure(
                original == item["original"] and original["status"] == "unverified",
                "held export changed",
            )
    return held


def collect(root, record):
    codes, reports = phase_reports(root)
    positions = Counter()
    anchors = {}
    children = []
    results = []
    for phase, name, arm, state, order in schedule():
        path = root / phase / name
        verdict = path / "verdict.json"
        original = read(verdict) if verdict.exists() else {}
        candidate = original
        same = ""
        if phase == "align01" and (path / "comparison.json").exists():
            candidate = read(path / "comparison.json")
            same = int(candidate["same"])
            ensure(all(candidate[k] == v for k, v in original.items()), "paired receipt")
        if phase in reports:
            ensure(
                candidate == reports[phase]["rows"][positions[phase]],
                "verdict disagrees with report",
            )
        positions[phase] += 1
        event = child(
            path / "read" if order else path,
            phase,
            name,
            original.get("captured" if order else "receipt"),
        )
        if event:
            children.append(event)
            ensure(event["state"] == state, "wrong cache request")
        if order:
            comparator = child(path / "reference", "reference", name, original.get("external"))
            if comparator:
                children.append(comparator)
        status = original.get("status", "incomplete" if event or path.exists() else "not_run")
        if original:
            ensure(
                original["arm"] == arm and original.get("order", "") == order and event is not None,
                "wrong slot",
            )
        if status == "ok":
            ensure(event["process"] == "ok" and event["stderr_bytes"] == 0, "admitted failed child")
            if order:
                verify_anchor(order, name, original, comparator, anchors)
        if phase == "align01" and status == "ok" and same != 1:
            status = "unequal" if same == 0 else "incomplete"
        output = original.get("output" if order else "image")
        expected = (
            dict(bytes=record["source"]["bytes"], sha256=record["orders"][order])
            if order
            else record["images"][arm]
        )
        results.append(
            dict(
                phase=phase,
                trial=name,
                arm=arm,
                cache=state,
                order=order,
                primary=status,
                proof=original.get("exact", ""),
                paired_file_equal=same,
                bytes=output["bytes"] if output else "",
                sha256=output["sha256"] if output else "",
                historical_match=int(output == expected) if output else "",
            )
        )
    for phase, total in positions.items():
        if phase in reports:
            ensure(len(reports[phase]["rows"]) == total, "unexpected trial count")
    exports = [row for row in results if row["order"]]
    accepted = [row for row in exports if row["primary"] == "ok"]
    if "order01" in reports:
        ensure(reports["order01"]["verified"] == len(accepted), "primary count")
    held = posthoc(root, reports, codes, children)
    stats = {
        phase: dict(Counter(row["primary"] for row in results if row["phase"] == phase))
        for phase in positions
    }
    matched = sum(row["historical_match"] == 1 for row in results)
    pairs = reports.get("layout01", {}).get("equal", [])
    aborted = (root / "aborted.json").exists()
    primary_ok = (
        not aborted
        and pairs == [True] * len(ARMS)
        and all(codes[p] == 0 and stats[p].get("ok") == positions[p] for p in positions)
    )
    summary = dict(
        stage_exit=codes,
        aborted=aborted,
        build_pair_match=dict(zip(ARMS, pairs, strict=True)) if pairs else {},
        producer_gates=stats,
        processes=dict(Counter(t["process"] for t in children)),
        primary_matched=len(accepted),
        primary_bytes=sum(t["bytes"] for t in accepted),
        posthoc_matched=len(held),
        posthoc_bytes=sum(t["original"]["output"]["bytes"] for t in held),
        independent_attempts=sum(c["role"] in ("reference", "posthoc") for c in children),
        historical_outputs_matched=matched,
        expected_outputs=len(results),
        primary_passed=primary_ok,
    )
    return summary, results, children


def write_csv(path, rows):
    if not rows:
        return
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: report.py RUN_DIRECTORY")
    root = Path(sys.argv[1])
    summary, _, _ = collect(root, history())
    if (root / "summary.json").is_file():
        ensure(summary == read(root / "summary.json"), "summary changed")
    print(json.dumps(summary, sort_keys=True, indent=2))
