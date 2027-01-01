# Embedded canonical integer range counts

The executable and reverse patch below refer to [the measured revision](https://github.com/odysa/triplelight/commit/afa35c2e1cd53053ea506fb54a7fc27f515e1758).
Later changes to the executor can invalidate the patch context. Run the
build and replay commands from a checkout of that revision. The archived
measurements can still be checked from the current tree.

```sh
git fetch origin afa35c2e1cd53053ea506fb54a7fc27f515e1758
git worktree add --detach /tmp/integer-range-01-source afa35c2e1cd53053ea506fb54a7fc27f515e1758
cd /tmp/integer-range-01-source
```

This opt-in experiment isolates dictionary omission from execution over POS
(predicate, object, subject). It changes neither the disk format nor default
query options. Use an immutable `IntegerSnapshot` and enable
`Options::numeric_range_pushdown`. The regular range and count options must
also remain enabled.

## Exactness

Let R be the complete sorted POS tail for p in the default graph. Split it
at the first tag at least INLINE_INT and the first tag greater than INLINE_INT.
The middle slice C contains only the core codec's canonical xsd:integer
spellings in [-2^59, 2^59). Their IDs increase in integer order. The other two
slices E retain full term identity. An empty E proves purity for this snapshot
without a separate predicate bitmap. Membership checks use OSP so a syntactically
encodable query term absent from the graph does not acquire a stored ID.
Nested RDF 1.2 triple terms are rejected at construction to avoid aliases.

The only accepted algebra is a terminal ungrouped COUNT(*) over a single
`?s <p> ?o` with distinct variables and an object-only FILTER. Each conjunct
compares the object to an encodable integer constant with =, <, <=, > or >=.
Reversing operands reverses the bound. Binary searches intersect the
corresponding intervals inside C. Their final length counts precisely the
passing canonical triples, including distinct subjects of the same object.
The full expression is deterministic and constant on each equal-object run
in E. Compile the conjunction to closed i64 bounds. A strict endpoint can
move by one safely because the accepted constants fit in 60 signed bits.
For a residual term parsed as an integer by the ordinary evaluator, comparison
to these constants is exact i64 comparison. Apply the compiled bounds once
per such run. For every other term, evaluate the original FILTER once per run.
Add each passing run's length. This retains numeric promotion and expression errors.
The disjoint slices exhaust R, and the snapshot deduplicates triples before
indexing. No Cartesian product or per-match buffer is required.

For k comparisons, D distinct residual objects and N rows, the canonical
search takes O(k + log(N+1)) ID comparisons. Each residual run uses at
most O(log(N+1)) ID comparisons plus a term parse and at most one ordinary evaluation of the filter.
High residual density or costly lexical parsing can dominate. The output
ID and one reusable residual binding are charged to the operator budget.
These charges exclude parser, dictionary, expression temporaries, scratch
terms and process memory. The general evaluator handles unsupported algebra,
views and mixed comparisons in the query bounds. Empty C is allowed.

## Reproduction

Run from the repository root on macOS. Each process builds an in-memory
graph of 100,000 distinct subjects with one unique integer per subject.
Every stride-th spelling gets a leading plus, starting at zero. Zero stride
disables exceptions. Each of nine queries moves a half-open interval of
length 50,000 by one. Check its serialized typed answer against the arithmetic
cardinality. The first query is separate from eight warm measurements.
The query timer covers parsing through decoded answers, excluding TSV checking.
Build time includes synthetic RDF construction and all six sorted indexes.
Peak RSS covers the whole process. No disk store, HTTP, cold page-cache
experiment, real-data comparison or cross-engine claim is implied.

```sh
cargo test --locked -p triplelight-storage --lib memory::integers
cargo build --locked --release -p triplelight-storage --example integer_range
bash bench/results/integer-range-01/run.sh /tmp/integer-new
python3 bench/results/integer-range-01/report.py /tmp/integer-new
```

The eight CSV fields are layout, triples, stride, round, build ns, query ns,
peak operator reservation bytes and verified answer. The report prints stride,
layout, build ms, median warm µs, first-query reservation bytes and peak RSS
MiB. Arena uses the normal store and evaluator. Inline changes only storage.
Split additionally enables the interval route.

## Four alternating trials on Apple M1 Max

Local arm64 release build with rustc 1.100.0. Each cell below is the median
of four per-process warm medians in **microseconds**. The two binaries
alternated first position across trials within each (stride, layout).
Stride and layout order were fixed. The arena and inline columns use v2.
The archived v1 controls allow comparison with each binary separately.
The reference is the ordinary path in the same executable. This is a
mechanism test with a fixed selectivity and unique integer values.

| Leading plus | Arena | Inline only | Split v1 | Split v2 | Arena / v2 build ms | Arena / v2 peak RSS MiB |
|---|---:|---:|---:|---:|---:|---:|
| 0% | 12164.26 | 16935.05 | 11.72 | 12.75 | 24.94 / 20.94 | 61.04 / 42.84 |
| 0.01% | 12138.33 | 16900.31 | 18.45 | 14.20 | 24.52 / 22.64 | 60.98 / 41.73 |
| 1% | 12155.34 | 17080.58 | 445.20 | 38.02 | 24.63 / 22.94 | 60.34 / 42.59 |
| 50% | 12966.19 | 14536.76 | 18838.00 | 973.01 | 27.17 / 28.78 | 60.69 / 48.84 |
| 100% | 12303.75 | 12660.57 | 16413.70 | 1921.06 | 27.91 / 29.19 | 60.70 / 52.92 |

All 1,080 paired observations passed the arithmetic check. The first implementation
ran the ordinary filter for each distinct residual and declined an empty C.
It lost to the reference at 50% and 100%. The second uses a single borrowed
integer parse per residual object, including when C is empty. Its pure case
was 1.03 µs slower than v1. Storage alone regressed on all five query cases,
and the split build regressed at 50% and 100%. Ordinary resolution of an
inline integer checks OSP membership and constructs a literal. Its individual
cost has not been isolated. Zero reported operator reservations on ordinary
paths indicate incomplete accounting. Use process RSS for the memory comparison.

The initial exploratory sweep is preserved separately. Its first trace test
failed because legacy capture omitted physical details. A strategy trace fixed
observability. A later test found the minimum inline negative bound used a
general scan due to unary minus. The answer was correct. The new test requires
the interval route and checks both i64 extremes. Differential tests use the
ordinary engine, so inherited lexical validation behavior cannot establish
independent RDF conformance. Non-integer-heavy residuals and broad workloads
remain unmeasured. Keep the experiment off by default.

### Replay archived observations and rebuild both versions

The archive contains the initial sweep, all paired CSV and time records, and
a reverse patch for the first executor. Apply the patch only to a detached
throwaway checkout of this revision. The patch affects the benchmarked
executor, leaving later tests in place. Build the example only in that checkout.

```sh
set -eu
d=bench/results/integer-range-01
tmp=$(mktemp -d)
unzip -q "$d/raw.zip" -d "$tmp"
python3 "$d/report.py" "$tmp/sweep1"
python3 "$d/report.py" "$tmp/pairs"
git worktree add --detach "$tmp/first" HEAD
git -C "$tmp/first" apply "$tmp/first.patch"
(cd "$tmp/first" && cargo build --release --locked -p triplelight-storage --example integer_range)
cargo build --release --locked -p triplelight-storage --example integer_range
bash "$d/paired.sh" "$tmp/new" "$tmp/first/target/release/examples/integer_range" target/release/examples/integer_range
python3 "$d/report.py" "$tmp/new"
```
