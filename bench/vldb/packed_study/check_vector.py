"""Independent positional submission and byte-identity checks on the vector campaign."""
import argparse
from collections import Counter
import gzip
from itertools import pairwise
import json
from pathlib import Path

from check_pool import line, observed_layout, predict, reference
from output_trial import VECTORS, cases
from pool_model import PAGE, PAGES, SLOTS, Store, pooled
from pos_stream import CONTROLS
from stream_certificate import require
from vector_trial import MODES, REVISION, VERSION

WIDTH = 64
SCRATCH = WIDTH * 16


class Scatter(Store):
    """Track actual page labels independently of the writer's linked free list."""
    def __init__(self, mode, n=PAGES):
        super().__init__(n)
        require(mode in VECTORS, "unknown vector mode")
        self.mode = mode
        self.segments = self.requests = self.pages = self.longest = 0

    def release(self, chain):
        require(chain, "empty vector span")
        count = len(chain) if self.mode == "pages" else 1 + sum(
            b != a + 1 for a, b in pairwise(chain))
        self.pages += len(chain)
        self.segments += count
        self.longest = max(self.longest, count)
        self.requests += (count + WIDTH - 1) // WIDTH
        self.still += 1
        self.recycle(chain)

    def recycle(self, chain):
        self.free.extend(reversed(chain) if self.mode == "preserve" else chain)

    def expected(self, pool, events):
        require(self.pages == self.granted and self.still == 2*(pool["runs"] - pool["direct"])
                and self.requests <= self.still + (self.pages-self.still)//WIDTH,
                "impossible vector shape")
        actual, = [s for s in events if s.startswith("pos_vector ")]
        fields = dict(token.split("=") for token in actual.split()[1:])
        partial, interrupted, fallback = (int(fields[k]) for k in
                                          ("partial", "interrupted", "fallback"))
        require(min(interrupted, partial, fallback) >= 0 and partial < 1+self.inserted
                and fallback <= self.segments, "impossible retry counts")
        return dict(mode=self.mode, limit=WIDTH, scratch=SCRATCH, spans=self.still,
                    pages=self.pages, segments=self.segments,
                    submissions=self.requests+partial+interrupted,
                    interrupted=interrupted, partial=partial, fallback=fallback, bytes=self.inserted)


def simulate(row, spec, layouts, *, writer=None, diagnostics=()):
    mode = row["mode"]
    _, files, common, _, trace, model, emitted = spec
    if not files or mode not in VECTORS and writer is None:
        return predict(row, spec, layouts)
    writer = writer or Scatter(mode)
    pool, copies = pooled(trace, store=writer)
    require(pool == model[0], "changed pool schedule")
    memory = observed_layout(row["events"], layouts)
    require(memory["metadata"] >= memory["controller"] + 8*PAGES + SCRATCH,
            "uncharged vector views")
    vector = writer.expected(pool, row["events"])
    events = [*common["auto"][:7],
              line("pool", dict(scenario="configured", page=PAGE, pages=PAGES, intervals=SLOTS,
                                **memory, **pool)),
              line("choice", dict(scenario="configured", slots="pool", runs=pool["runs"])),
              line("vector", vector), *diagnostics, line("copies", copies), line("emitted", emitted),
              line("writes", dict(payload_directory=2*pool["runs"], header_footer=2))]
    require(events == row["events"], f"wrong vector events for {row['graph']} {row['case']} {mode}")
    writes = 2 + 2*pool["direct"] + vector["submissions"] + vector["fallback"]
    return dict(policy=mode, runs=pool["runs"], writes=writes, emitted=sum(emitted.values()),
                copies=copies, vector=vector, peak_rss=row["peak_rss_bytes"])


def check(path):
    data = iter(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
    setup = next(data)
    require(setup["kind"] == "setup" and setup["version"] == VERSION
            and setup["revision"] == REVISION and set(setup["snapshots"]) == set(CONTROLS),
            "wrong vector capture")
    specs = {graph + "/" + spec[0]: spec for graph in CONTROLS
             for spec in reference(graph, setup["snapshots"][graph])}
    totals = {mode: Counter() for mode in MODES}
    result, layouts = {}, set()
    vetoes = outputs = 0
    for tags in cases(MODES):
        row = next(data)
        require(row["kind"] == "output" and all(row[k] == v for k, v in tags.items())
                and row["returncode"] == 0 and "failure" not in row and row["wall_ns"] > 0
                and row["peak_rss_bytes"] > 0, "failed vector worker")
        key = row["graph"] + "/" + row["case"]
        spec = specs[key]
        require(row["files"] == spec[1], "changed file bytes or unexpected output")
        observed = simulate(row, spec, layouts)
        mode = row["mode"]
        result.setdefault(key, {})[mode] = observed
        if observed is None:
            vetoes += 1
            continue
        outputs += 1
        total = totals[mode]
        for k in ("runs", "writes", "emitted"):
            total[k] += observed[k]
        for k in ("inserted", "moved", "total"):
            total[k] += observed["copies"][k]
        if mode in VECTORS:
            for k in ("spans", "pages", "segments", "submissions", "interrupted",
                      "partial", "fallback", "bytes"):
                total[k] += observed["vector"][k]
        total["peak_rss"] = max(total["peak_rss"], observed["peak_rss"])
        control = result[key]["auto"]["writes"]
        total["wins"] += int(observed["writes"] < control)
        total["losses"] += int(observed["writes"] > control)
    require(next(data) == dict(kind="complete", stable=True, failed=0)
            and next(data, None) is None, "incomplete vector trial")
    require(len(layouts) == 1, "changing pool metadata")
    return dict(summary=dict(outputs=outputs, vetoes=vetoes, metadata=dict(layouts.pop()),
                             totals=totals), cases=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    report = check(args.path)
    if args.details:
        with args.details.open("x") as output:
            json.dump(report, output, indent=2)
    print(json.dumps(report["summary"], indent=2))
