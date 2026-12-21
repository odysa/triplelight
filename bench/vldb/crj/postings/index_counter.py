"""Preserve the failed process-only counter pilot without any raw traces."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from .index_capture import DIRECTORY
from .sign_capture import DIRECTORY as PREFIX, REVISION
from .sign_cases import fixture, signatures

COUNT = 32


def requests():
    return (fixture()[1]["alternating"].query+b"\n")*COUNT


def reference():
    with (PREFIX / "runs.jsonl").open() as source:
        worker = json.loads(next(source))["worker_sha256"]
        for line in source:
            row = json.loads(line)
            if row["id"] == "alternating" and row["arm"] == "minority":
                return worker, row["ordered_raw"]
    raise ValueError("missing reference")


def project(root):
    expected = signatures()["alternating"]
    from run import canonical
    if (root / "input").read_bytes() != requests():
        raise ValueError("unexpected pilot input")
    tables = ElementTree.parse(root / "toc.xml").iter("table")
    metrics = [e.get("swift-table", "") for e in tables if e.get("schema") == "MetricAggregationForProcess"]
    if (len(metrics) != 1 or "targetingAllProcesses: false" not in metrics[0]
            or 'analysisModeName: \\"bottleneck\\"' not in metrics[0]):
        raise ValueError("unexpected recording scope")
    raw = (root / "output").read_bytes()
    headers = list(re.finditer(rb"ok \d+ (\d+) (\d+)\n", raw))
    worker, digest = reference()
    frames = []
    for i, header in enumerate(headers):
        body = raw[header.end():headers[i+1].start() if i+1 < len(headers) else len(raw)]
        leading = len(body)-len(body.lstrip(b"\n"))
        size = int(header[2])
        matches = (int(header[1]) == expected[0] and sha256(body[leading:]).hexdigest() == digest
                   and canonical(body, False) == expected)
        frames.append(dict(declared=size, actual=len(body), extra_lf=leading, recovered=matches))
    return dict(revision=REVISION, worker_sha256=worker, input_sha256=sha256(requests()).hexdigest(),
                output_sha256=sha256(raw).hexdigest(), host="shared-host", case="alternating",
                arm="minority4", scope="target process", analysis="bottleneck", cache_events=None,
                accepted=0, exit_code=int((root / "exit").read_text()), time_limit_seconds=20, frames=frames)


def verify(pilot):
    frames = pilot["frames"]
    recovered = sum(f["recovered"] is True for f in frames)
    mismatched = sum(f["actual"] != f["declared"] for f in frames)
    if (pilot["worker_sha256"] != reference()[0] or pilot["input_sha256"] != sha256(requests()).hexdigest()
            or pilot["revision"] != REVISION or pilot["accepted"] != 0 or pilot["exit_code"] != 54
            or pilot["analysis"] != "bottleneck" or pilot["cache_events"] is not None
            or (len(frames), recovered, mismatched) != (COUNT, 31, 27)):
        raise ValueError("pilot failure changed")
    return dict(requested=COUNT, recovered_after_resync=recovered, wrong_frame_size=mismatched, accepted=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="private pilot directory")
    args = parser.parse_args()
    if args.project:
        record = project(args.project)
        verify(record)
        print(json.dumps(record, sort_keys=True, indent=2))
    else:
        print(json.dumps(verify(json.loads((DIRECTORY / "counter-pilot.json").read_bytes())), sort_keys=True))
