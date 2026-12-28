# Eight-arm WDBench meeting experiment

All 2,560 timed attempts matched their V3 typed bag references. These ten selected queries were observed to use the path operator. The result covers this panel only. There were 256 sessions and 256 worker starts, with no restarts, mismatches or incomplete attempts.

Run `./check.sh` with Python 3.10 or later. It verifies the sealed files, registered assignments, recorded grades, worker outcomes, visible counter arithmetic and packet commitments using only the standard library. No graph or network access is needed. The SHA-256 of `data/SHA256SUMS` is `df1ccfae21b8baf3fcf94c36f70effd8d3b359a22d6a3befcb51c36442f0b5e5`.

## Reading the data

* [order.json](order.json) fixes the arm and case order, rotations, limits and contrasts. Arms 0 and 1 are main and candidate equal-event controls. Arms 2 and 3 use unit and calibrated bids. Arm 4 uses cumulative reserve and arm 5 uses saturated reserve at the full root bound. Arms 6 and 7 cap charged marginals at four and two. The primary ratio is arm 4 time divided by arm 5 time.
* [Timed sessions](data/sessions.jsonl) preserve all attempts, resources, worker outcomes, peer grades and relative durations. Each of eight blocks covers both IDs and HTTP for every arm. A cold session starts with zero resident store pages. The immediate repeat uses a fresh process without eviction. Later requests can benefit from earlier reads. Use `ids_ns` or `http_ns` within each interface and treatment separately. Session `elapsed_ns` includes invocation overhead. The `start` field is a worker ordinal.
* [Main comparisons](data/versus-main.jsonl) contain ten grades per session against the same block, interface and treatment. [Timing totals](data/timed-check.json) and [seals](data/seals.json) retain commitments, coverage and relative block spans.
* [Diagnostics](data/diagnostic.jsonl) cover paired and meeting proof rules separately from timing. The 320 slots comprise 80 historical controls, 80 affine controls, 124 complete finite comparisons and 36 prefix-only comparisons. Slot 4 has an additional fixed decline. Missing historical posting counters remain absent. Prefix-only evidence cannot establish an unseen suffix.

Use the intersection of verified matches in each stratum for paired block ratios. Every case qualifies here. The release omits absolute timestamps, machine identifiers, answers, query text and traces. The public checks establish consistency of recorded grades and cardinalities. Independent answer regrading and custody checks require the original private evidence.
