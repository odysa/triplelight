# Numeric aggregation over independent Wikidata stars

On 24 targeted queries, combining signed decimal storage, center-ordered
factorization and selective seeks raised local serial throughput from
**49.70 to 564.86 queries/s**. Changing the storage representation alone
reduced throughput to 38.68. This experiment requires an opt-in memory
snapshot and numeric range pushdown. No persistent format change.

## Workload and scope

The [six 100k-row Wikidata decimal projections](../wd-values-01/README.md)
retain subject identity across predicates. The first three arms have
40,900 subjects in common and 126,154 joined rows. Each of eight shapes
uses COUNT(*), SUM(?x) and AVG(?x). Shapes include two selective points,
a contradictory filter and an unfiltered star. The mix intentionally
overrepresents selective queries. The hash-checked private WDBench
patterns have zero eligible terminal aggregates out of 2,658. Verify with
`python3 -B bench/results/wd-numstar-01/scope.py "$src"` on the
[prepared source](../../vldb/wdbench/README.md). This is a scope audit.
No original-suite latency, billion-triple execution, cold-cache, HTTP or
competitor inference follows from this experiment.

## Observations

Apple M1 Max, macOS 27.0, rustc 1.100.0, locked release. Two process
groups in opposite orders with the forced merge processes between them.
Each process built one snapshot and ran one traced accounting warmup per
query followed by four timed embedded executions. Serial rate divides
192 queries by their total time. RSS is the whole process high water
mark. Measurements include a live workstation's background activity.

| Mode | Queries/s | Peak RSS MiB A / B | Build ms A / B |
|---|---:|---:|---:|
| Arena, ordinary evaluator | 49.70 | 540.5 / 540.9 | 228.7 / 220.8 |
| Signed layout alone | 38.68 | 516.5 / 520.8 | 195.8 / 188.1 |
| Dictionary decimals, factorized | 114.53 | 210.9 / 210.9 | 221.8 / 222.8 |
| Signed, forced merge | 368.62 | 183.5 / 181.6 | 193.1 / 187.9 |
| Signed, adaptive | 564.86 | 181.6 / 191.1 | 188.0 / 189.3 |

All 24 pooled medians improved versus arena. The median per-query
arena/adaptive ratio was 10.42. Unfiltered COUNT took 2.582 ms versus
2.563 ms with dictionary decimals. Operator reservations for the new
path peaked at 352 bytes for four arms. Some ordinary paths report zero
because their buffers are not instrumented. Do not compare those counters
as a substitute for RSS.

| Query | Joined rows | Arena µs | Forced merge µs | Adaptive µs |
|---|---:|---:|---:|---:|
| Full COUNT | 126154 | 6339 | 2568 | 2582 |
| Wide SUM | 126154 | 37119 | 3678 | 3682 |
| Point COUNT on x | 144 | 13261 | 2620 | 64 |
| Point SUM filtered on y | 41 | 29512 | 2626 | 23 |
| Multiple filters AVG | 13030 | 23137 | 2831 | 2912 |
| Four arms COUNT | 19298 | 14262 | 1290 | 1348 |
| Contradiction AVG | 0 | 11712 | 2638 | 9 |

Selective seeks account for nine cases and most of the gain over forced
merge. In 14 of the other 15 cases the adaptive median was slower. Six
additional alternating process pairs confirmed small overheads. The
median adaptive/merge ratio over the 15 dense cases exceeded one in
each pair (1.0012–1.0693). All nine selective cases were faster in all
six pairs. Treat the eight-stream and 1/32 cutoffs as hypotheses.

See the [algorithm and failure analysis](method.md), [reproduction](replay.md),
[exact queries](queries.tsv) and [raw measurements](raw.zip).

## Follow-up experiment

A separate prototype specialized the inner loop once per query to
remove the per-subject check for an optional candidate stream. Six
additional groups covered every order of adaptive, specialized and
forced merge. For each group take the median of per-query latency ratios
within each route, then the median across groups. Specialization versus
adaptive gave 0.9934 on dense merges and 1.0506 on selective seeks.
Specialization won on overall throughput in three groups and lost in
three. The change remains an archived patch only. Run archive.py for
all groups and pairwise regressions. All 43 processes (4,128 timed
answers) agree with the checked term and independent numeric answers.
