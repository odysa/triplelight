# Decimal interval totals with query-local precision checks

An opt-in embedded study over the [three complete Wikidata predicate
projections](../integer-residual-ranks-01/decimal/README.md). We asked
whether preserving the groups formed by integer comparisons could avoid
revisiting every object for SUM and AVG. A count alone loses the sum.
A single fixed-point total can exceed the evaluator's precision even when
almost every filtered sum fits.

## Design

~~~text
before   complete POS -> selected inline runs + lexical residuals -> fold
after    complete POS -> partition by decimal scale and sign
                      -> cumulative (sum, count) at integer cut keys
query    interval -> two prefix lookups per partition -> checked fold
                      | exact sum            -> original AVG division if needed
                      | unavoidable overflow -> unbound aggregate
                      | uncertain            -> original evaluator
~~~

Use an immutable IntegerSnapshot, opt in to with_decimal_totals(bytes)
and enable numeric_range_pushdown. Neither residual rank arrays nor
additional dictionary identities are needed. The snapshot method is
independent of with_residual_ranks. The path only handles a filtered,
ungrouped, non-DISTINCT decimal SUM or AVG over a single predicate under
the existing integer-bound guards. No changes to persisted storage.
No effect on unfiltered sums, mixed arithmetic or lexical retrieval.

**Grouping.** Over deduplicated triples, visit each lexical object run
once. Decode signed decimal IDs in place. Other decimal literals must
meet the exact parser's conservative coefficient and scale requirements.
Blank nodes cannot satisfy any supported numeric comparison. Other terms
or unrecognized spellings decline the entire predicate. Normalize
trailing fractional zeros. Group by sign, scale and the same cut key as
the [rank index](../integer-residual-ranks-01/decimal/README.md).
A key represents an integer or a gap between adjacent integers. No
supported cut separates two values at the same key. Store cumulative
signed coefficients and row counts in key order in each partition.
Lexical aliases and subjects contribute their full multiplicities.

**What subtraction preserves.** Within each partition all terms have
one sign and a common denominator. Subtracting prefixes gives an exact
signed sum, absolute mass and multiplicity for that interval. The absolute
value of the difference cannot exceed the larger prefix magnitude.
Checked i128 overflow at construction declines the predicate. At most
58 partitions are searched. With K cells total and L nonempty partitions,
query work is O(L log(1 + K/L)) by concavity, plus bounded-precision
arithmetic. This is a specialized use of prefix sums, with no claim to
inventing prefix aggregation.

**Two certificates.** Let S be the largest selected scale. At scale S
write M for the sum of absolute coefficients and T for the signed total.

1. If M < 2^96 every intermediate subtotal in any addition order has
   magnitude at most M. It fits the engine's exact decimal arithmetic
   (S ≤ 28). The ordinary division routine computes AVG from the verified
   sum and count. An empty input uses the existing empty-fold semantics.
2. Otherwise, remove factors of ten from T while S is positive. If the
   remaining magnitude is at least 2^96, no exact result fits the engine's
   decimal type. Every successful addition must be exact, so no order can
   finish successfully. AVG needs that same sum before division. Return
   the existing unbound result for this error. This proves a property of
   TripleLight's finite evaluator, not a limit on mathematical decimals
   or a universal SPARQL rule.

If only the first check fails, cancellation or removable zeros could
matter. Discard the partial state and use the existing path. Also decline
on i128 accumulator overflow or an unsupported cut. The tests exercise
both signs, precision limits, exact cancellation, removable zeros,
empty intervals, duplicate inputs, lexical aliases and byte refusal.

## Repeated embedded queries

The source scan covers the pinned 1,253,567,798-triple HDT. Timings
use 678,125 projected triples of P2046, P2547 and P1096 chosen earlier
for their decimal exceptions. Nine generated filters per predicate × two
aggregates give 54 queries. These are not the original WDBench corpus.
The first implementation used only the sufficient success condition.
Its four slow refusals cost 514.85 ms per warm panel, with higher peak
RSS than its control (621 vs 547 MB). The second implementation also
detects unavoidable errors. The first round (initial), the second before encapsulating the precision
check inside the accumulator (middle), and two replays after that change
(concurrent and final) are archived. Concurrent overlapped library tests
and is excluded from the headline comparison. The final replay ran
without concurrent local builds or tests.

| Warm query subset | Queries | Split median µs | Final median µs | Split p99 µs | Final p99 µs |
|---|---:|---:|---:|---:|---:|
| Nonempty and representable | 30 | 743.812 | 7.083 | 8,568.500 | 13.500 |
| Empty | 20 | 414.646 | 6.584 | 5,464.708 | 16.083 |
| Overflow, unbound | 4 | 121,561.771 | 6.083 | 162,451.416 | 6.458 |
| All | 54 | 608.417 | 6.750 | 142,708.792 | 15.042 |

The total index cost was 1,430,272 bytes (2.11 B/projected triple)
within the 2,000,000 byte budget. Charge retained columns, partitions
and cells, excluding fixed snapshot handle, allocator and temporary
construction maps. Predicates are admitted in POS order. The builder
does not guarantee a bound on process RSS. Build median increased from
317.953 to 334.932 ms. Peak process RSS medians fell from 547 to 196 MB
in this panel, largely because the four general fallbacks disappeared.
The nonempty representable subset fell from 64.684 to 0.239 ms per
panel. The combined 576.249 to 0.409 ms is dominated by error handling.
Do not extrapolate either ratio to general SPARQL, HTTP or disk ingestion.

Each version used four paired processes per reader on a local M1 Max
with ABBA starting order and one Rayon worker. One initial query per
shape precedes four warm passes for that shape. Times include parsing
and exclude serialization. A separate trace after timing a shape in
the totals arm records its route. Split uses ordinary numeric interval
folds in the same binary. General disables numeric pushdown and runs
once as a correctness control. Process RSS includes all work, including
traces. OS cache state was uncontrolled. In [the report](report.txt),
first is the median initial query time, warm percentiles use nearest
rank except the median, packet cost sums times divided by repetitions,
and q/s is serial engine throughput from the same observations.

Across four rounds the checker validates 8,856 measured executions
against exact arithmetic and the respective general TSV answers.
The independent oracle retains the mathematical totals even for the
four unbound cases. It checks the 96-bit sum limit before comparing AVG.
The reported quotient rounding check is specific to the observed queries.
The driver initially failed to build due to a missing option binding.
No timings were taken until that was corrected.

## Replay

Use Bash, Python 3.11+ and macOS BSD time. From this directory, verify
the archive offline. To regenerate, set samples to the absolute path of
samples.tsv from the linked predicate projection (including blank nodes).

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
here=$PWD
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
python3 -B check.py "$samples" | diff -u report.txt -
unzip -q versions.zip -d "$work"
export CARGO_TARGET_DIR=$work/target
for phase in initial middle final; do
  git -C "$root" worktree add --detach "$work/$phase" HEAD
  (
    cd "$work/$phase"
    if test "$phase" != final; then git apply "$work/$phase.patch"; fi
    cargo +1.100.0 build --release --locked -p triplelight-storage --example decimal_cuts
    mkdir "$work/run-$phase"
    cd "$work/run-$phase"
    ln -s "$samples" samples.tsv
    bash "$here/run.sh" "$CARGO_TARGET_DIR/release/examples/decimal_cuts"
    python3 -B "$here/check.py" samples.tsv "$phase"
  )
done
~~~
