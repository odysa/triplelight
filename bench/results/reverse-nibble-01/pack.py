"""Archive the two complete builds and per-operation logs, excluding raw graphs."""

import gzip
from pathlib import Path
import json


def lines(f):
    return [json.loads(s) for s in Path(f).read_text().splitlines()]


def event(label):
    log = Path(label + ".err").read_text().splitlines()
    [rss] = [
        int(line.split()[0]) for line in log if "maximum resident set size" in line
    ]
    [wall] = [float(line.split()[0]) for line in log if " real " in line]
    return dict(rows=lines(label + ".jsonl"), rss=rss, wall=wall, log=log)


data = {
    "denied": Path("denied.err").read_text().splitlines(),
    "oracle": dict(lines("independent.jsonl")),
}
for s in ["1m", "100m"]:
    data[s] = {"queries": json.loads(Path(s + ".json").read_text())}
    for m in ["D-lists", "D-nibble"]:
        name = s + "-" + m
        data[s][m] = dict(
            sha256=Path(name + ".sha256").read_text().strip(),
            build=event(name + "-build"),
            proof=event(name + "-proof"),
            time=[event(name + "-time" + str(i)) for i in range(4)],
        )
Path("events.json.gz").write_bytes(
    gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
)
