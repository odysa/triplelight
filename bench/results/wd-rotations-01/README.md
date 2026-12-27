# Seven rotations on the ten WDBench path queries

All six explicit direction policies finished 280 of 280 attempts each across the two
interfaces and the two cache conditions. The baseline matched 252 of 280. All 28
deadlines fell on `c2rpqs/143`, whose 709,993 answers fit the larger caps in this
experiment. Across all 1,960 attempts there were 1,932 reference matches, 28 timeouts
and no observed wrong answers, memory failures, output refusals or other errors.

![Verified requests per second across seven policies for embedded Rust and HTTP](throughput.svg)

[Reading the chart](throughput.md) · [All four panels, tails and memory](report.md) ·
[Full ten-query sensitivity](sensitivity.tsv) · [Measurement protocol](protocol.md)

## How much does meeting search add?

The baseline omits `--crj`. All other treatments request a policy on the
**same build**. The heuristic chooses a direction using endpoint degrees. Independent
search restarts for each distinct pair. Paired search retains progress across pairs.
Meeting search can also finish when two frontiers provide a witness.
The untraced runner measures the effect of requesting a policy. It cannot establish
which operator actually served any individual request.

The table shows the control's time divided by meeting search's time. Values above
one favor meeting search. The primary cohort consists of all nine queries that every
policy answered correctly in every block. Each cell reports the geometric mean of
seven ratios, each formed from the two sums of nine query times within a block.
The last two columns include `/143` in a separate **post hoc** check on all ten,
only for policies with complete answers.

| Interface and file cache | Baseline / meeting, 9 | Heuristic / meeting, 9 | Meeting wins vs heuristic, 9 | Heuristic / meeting, 10 | Independent / meeting, 10 |
|---|---:|---:|---:|---:|---:|
| Embedded Rust, cold | 7.204 | 1.002 | 3/7 | 0.988 | 1.420 |
| Embedded Rust, repeat | 7.636 | 1.035 | 6/7 | 1.017 | 1.476 |
| HTTP, cold | 6.850 | 0.968 | 1/7 | 0.973 | 1.336 |
| HTTP, repeat | 7.511 | 1.008 | 3/7 | 1.005 | 1.376 |

The large gain over baseline does little to distinguish the six explicit policies.
The heuristic beat meeting search in six of seven cold HTTP blocks on the nine
common queries. On the full ten, forward search took less time in geometric mean
than meeting search in all four panels. The difference between paired and meeting
search was under 1.5% in either direction in each full panel. Independent search
lost every full-panel block to meeting search. Each treatment can affect query
execution outside graph traversal. These comparisons do not isolate a single
scheduler instruction or justify a default policy.

Completion also changes what a latency percentile means. Embedded cold baseline
p99 was 10.571 s on 63 matches. Meeting p99 was 2.412 s on 70. The larger
completion set includes the largest response in each block. Peak worker memory
charged to the cgroup rose from 4,226 to 7,061 MiB. That figure includes file
pages and describes different amounts of completed work.

## Scope and controls

We selected ten queries that previously exercised bound-pair search. The
[full 2,658-query run](../wd-directions-01/README.md) used a different revision
and smaller response limits. Results here cannot be extrapolated to the corpus.
We used the same 1,253,567,798-triple HDT-derived store, x86-64 Linux boot,
eight visible CPUs and four Rayon threads. All 196 sessions ran serially using
`ca204fa03acc0bff5975853b8c6246611ddd4445`. A 60 s deadline plus 2 s grace,
1 GiB query limit, 6 GiB cache and 12 GiB worker cgroup applied throughout.
The larger response limits were one million rows and 512 MiB.

All 98 cold starts observed zero resident pages of the six store files before
startup. The following 98 repeats used fresh processes and no intervening
eviction. Their pre-start observations ranged from 257,774 to 349,233 resident
pages. Neither condition guarantees a given page state at query time. Each
policy occupied each slot once per interface. A fixed query order and
uncontrolled carryover remain limitations. These are descriptive results.

## Reproduce the tables

Run `bash bench/results/wd-rotations-01/check.sh` at the repository root with
Python 3.11 or later. The script verifies all published tables against the measured
[sessions](sessions.jsonl) without starting an engine. The [protocol](protocol.md)
also describes a standalone replay. Use the following SHA-256 digests for the session
projection and the regenerated machine-readable report.

| File | SHA-256 |
|---|---|
| `sessions.jsonl` | `72521f062b75dd1d30b5cf855d426483af6c74d584cab86296949abcde5a7418` |
| `report.json` | `0c04759da5b20f256e8135825f5da84714034eae307101df6b0dfef9ca01e9bd` |

The projection contains the V3 grades and anonymous agreement indicators that
the private audit derived from typed answers. It omits individual answer hashes,
query text and machine identities. Readers can verify the arithmetic and check
every measured slot. Rechecking the V3 grades needs the underlying responses
and references.

The [sensitivity table](sensitivity.tsv) shows seven paired sums as ratios in
block order, aggregate times in ns, and the range after dropping one block.
`common` always denotes the same nine queries. `added` is the single large
response, and `all` includes both. For baseline only the common comparison
exists. Timeout duration never stands in for a completed query's latency.
