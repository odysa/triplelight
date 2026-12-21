"""Actual allocation line partitions, a logical LRU model, and paired diagnostics."""
import argparse
from collections import defaultdict, OrderedDict
import json
from pathlib import Path
import platform
from statistics import median

from .index_capture import DIRECTORY, POLICIES, REVISION
from .sign_cases import CASES
from .sign_index import CONTROLS, estimate
from .sign_report import is_count

N = 4096
LINE = 128
SIZES_KIB = (64, 128, 512)
SHAPES = ("alternating", "clustered", "spread")
WIDTHS = (4, 64)
STAT = ("inspected", "marked_rows", "marked_labels", "indexed_labels", "selected_labels", "index_words")


def project(log):
    rows, passed = [], False
    for line in log.read_text().splitlines():
        if "LINE_MAP " in line:
            rows.append(dict(placement=json.loads(line.split("LINE_MAP ", 1)[1]), samples=[]))
        elif "LINE_SAMPLE " in line:
            rows[-1]["samples"].append(json.loads(line.split("LINE_SAMPLE ", 1)[1]))
        elif "test result:" in line:
            if passed or "test result: ok. 1 passed; 0 failed;" not in line:
                raise ValueError("expected one successful filtered manual test")
            passed = True
    if not passed:
        raise ValueError("missing completed test")
    return dict(revision=REVISION, host="shared-host", system=platform.system(),
                machine=platform.machine(), trials=rows)


def labels(shape):
    if shape == "spread":
        positions = [[i for i in range(N) if i % 4 != 3]]
        positions.extend([i] for i in range(3, N, 4))
        return CASES["yes-first"], positions
    return CASES[shape], [[i] for i in range(N)]


def schedule():
    arms = list(POLICIES)
    for block in range(2*len(arms)):
        cut = block//2
        order = arms[cut:]+arms[:cut]
        for arm in order[::-1] if block % 2 else order:
            for stream in (bool(block % 2), not block % 2):
                yield block, arm, stream


def valid_classes(layout, answers):
    if not all(type(row) is list and len(row) == 4 for row in layout):
        raise ValueError("missing row header, source or target")
    seen = set()
    for group in (*layout, answers):
        for rank in group:
            if not is_count(rank) or rank > len(seen):
                raise ValueError("noncanonical line class")
            seen.add(rank)
    return len(seen)


def trace(weights, positions, layout, answers, arm):
    """Reconstruct operand order. Model both boundary lines of each Vec header."""
    plan, work = estimate(weights, arm)
    k, h, words = plan.labels, work["indexed_labels"], work["index_words"]
    chunks = work["mask_words"]
    tail = len(layout)-chunks
    selected = [(w > 0) != plan.complement for w in weights]
    refs = []
    logical = 0

    def read(row, source=False, rewrite=False):
        nonlocal logical
        start, end, first, second = layout[row]
        refs.append(start)
        if end != start:
            refs.append(end)
        refs.append(first if source else second)
        if rewrite:
            refs.append(second)
        logical += 1+rewrite

    def chain(label):
        read(label)
        for i in reversed(positions[label]):
            read(tail+i//32, rewrite=True)
            read(i, source=True)

    for i in range(k):
        refs.append(answers[i])
        logical += 1
        if CONTROLS.get(arm, arm) == "exact" or weights[i] > 0:
            read(i)
        if arm.startswith("list") and i < h:
            read(i, rewrite=True)
        elif arm.startswith("bitmap") and i % 32 == 31:
            read(i//32, rewrite=True)

    for i in range(tail, len(layout)):
        read(i, rewrite=True)
    if arm.startswith("list"):
        for i in reversed(range(h)):
            if selected[i]:
                chain(i)
    elif arm.startswith("bitmap"):
        for start in range(0, h, 32):
            if start//32 < words:
                read(start//32)
            for i in range(start, min(start+32, h)):
                if selected[i]:
                    chain(i)

    for i in range(h, len(weights)):
        refs.append(answers[i])
        logical += 1
        if selected[i]:
            chain(i)
    if logical != work["total"]:
        raise ValueError("trace and analytical logical-access counts disagree")
    return refs


def lru(refs, lines):
    resident = OrderedDict()
    results = []
    for _ in range(2):
        misses = 0
        for line in refs:
            if line in resident:
                resident.move_to_end(line)
            else:
                misses += 1
                resident[line] = None
                if len(resident) > lines:
                    resident.popitem(last=False)
        results.append(misses)
    return results


def analyze(data):
    if (set(data) != {"host", "revision", "system", "machine", "trials"} or data["revision"] != REVISION
            or data["host"] != "shared-host" or not all(type(data[k]) is str and data[k]
                                                       for k in ("system", "machine"))):
        raise ValueError("unrecognized locality source")
    report = dict(host=data["host"], revision=REVISION, line_bytes=LINE, attempts=0, trials={})
    expected = ((s, w) for s in SHAPES for w in WIDTHS)
    for trial, (shape, width) in zip(data["trials"], expected, strict=True):
        name, columns, size, layout, answers = trial["placement"]
        weights, positions = labels(shape)
        if (set(trial) != {"placement", "samples"} or name != shape or columns != width
                or size != LINE or len(layout) != N or len(answers) != len(weights)):
            raise ValueError("placement mismatch")
        count = valid_classes(layout, answers)
        if width == 64 and any(row[2] == row[3] for row in layout):
            raise ValueError("wide row endpoints cannot share one line")
        result = dict(classes=count, arms={})
        report["trials"][f"{shape}-{width}"] = result
        times = defaultdict(list)
        predictions = {}
        for arm in POLICIES:
            _, model = estimate(weights, arm)
            predictions[arm] = [model[k] for k in STAT]
        for sample, order in zip(trial["samples"], schedule(), strict=True):
            block, arm, stream, measured, ns = sample
            if (not is_count(block) or type(stream) is not bool or (block, arm, stream) != order
                    or not all(map(is_count, measured)) or measured != predictions[arm] or not is_count(ns)):
                raise ValueError("sample order, measured counters or clock mismatch")
            times[arm, stream].append(ns)
            report["attempts"] += 1
        for arm in POLICIES:
            refs = trace(weights, positions, layout, answers, arm)
            misses = {str(size): lru(refs, size*1024//LINE) for size in SIZES_KIB}
            result["arms"][arm] = dict(modeled_references=len(refs), distinct_lines=len(set(refs)),
                                       lru_first_second_by_kib=misses,
                                       prewalk_ns=median(times[arm, False]), stream_ns=median(times[arm, True]))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="private successful Cargo test output")
    parser.add_argument("--input", type=Path, default=DIRECTORY / "locality.json")
    args = parser.parse_args()
    if args.project:
        print(json.dumps(project(args.project), sort_keys=True, separators=(",", ":")))
    else:
        print(json.dumps(analyze(json.loads(args.input.read_bytes())), sort_keys=True, indent=2))
