# When should an embedded snapshot index lexical exceptions?

**Two stages.** This page records the original integer-only experiment.
The [decimal extension](decimal/README.md) generalizes the same opt-in
method to integer cuts over exact decimal exceptions and blank nodes.
That page measures complete predicate projections from Wikidata.

The existing [range-count path](../integer-range-01/README.md) evaluates
each residual object run once per query. We tested whether the snapshot
can do this work once at build time. The resulting index is opt-in through
`IntegerSnapshot::with_residual_ranks(bytes)`. Execution also requires
numeric range pushdown and the existing terminal count guards. No persistent
format, default option, HTTP path or ordinary dictionary identity changes.

**Scope.** This is an embedded synthetic stress test. The
[full WDBench census](../wd-values-01/README.md) found **no xsd:integer
objects**. These numbers provide no WDBench speedup estimate. In particular
the integer-only version could not use that graph's decimal residuals.

## Exactness and cost

~~~text
before   POS tag bands -> seek inline bands + evaluate each exceptional run
after    POS tag bands -> seek inline bands + two residual ranks when complete
                                           -> same run evaluator otherwise
~~~

Build over the immutable, deduplicated POS tail. Skip the two bands
INLINE_INT and SIGNED_DECIMAL by tag boundary. For the remaining E rows,
require every distinct object to be an xsd:integer whose entire lexical
form parses as an i64. This is a conservative subset of the engine's
integer parser. An unrecognized term, other datatype, overflow or
insufficient budget declines the whole predicate. No partially indexed
predicate can answer a query. Existing canonical and decimal bands are
processed independently. Pure predicates allocate nothing in the index.

Let U be the number of remaining object IDs. Choose the smaller payload
of sorted values per row and sorted (value, cumulative frequency) per
object. On the measured 64-bit build charge 32 + min(8E, 16U) bytes per
admitted predicate. Distinct spellings with equal values may share a
numeric rank but keep distinct dictionary IDs. For each comparison cut c,
the rank is the number of rows with (value, false) < c. In the cumulative
case the last prefix before c counts exactly those rows, including
multiplicities. All equal values lie on the same side of c. Subtract
the low rank from the high rank, saturating at zero for contradictory
bounds. Add this to the disjoint inline counts. Identity-sensitive terms,
DISTINCT, SUM, AVG and extrema do not use these ranks.

POS order determines admission. The byte cap covers retained directory
and payload, excluding the snapshot's fixed slice handle, temporary
construction buffers, allocator rounding and dictionary. Construction
takes two passes over exceptional rows and a sort of the chosen entries.
After finding the predicate, the extra count work is two binary searches
with no exceptional term lookups. The original evaluator remains available
when there is no index. This does not bound whole-query or process memory.

## Embedded results

100,000 distinct subjects per snapshot, one predicate. Every stride-th
value starting at zero has a leading plus. We vary the number of values,
their insertion order and the fraction of rows spelled exceptionally.
Both arms use the same inline codec and evaluator. Each cell below uses
the compact implementation with and without the optional index.

| Permuted domain | Exceptional rows | Index B | Build ms off → on | Warm µs off → on |
|---:|---:|---:|---:|---:|
| 100,000 | 10 | 112 | 30.870 → 31.064 | 13.781 → 13.094 |
| 100,000 | 1,000 | 8,032 | 30.997 → 31.135 | 43.354 → 12.437 |
| 100,000 | 100,000 | 800,032 | 31.159 → 33.965 | 2,736.531 → 12.968 |
| 1,000 | 1,000 | 192 | 33.851 → 33.641 | 13.761 → 13.761 |
| 1,000 | 100,000 | 16,032 | 40.065 → 40.219 | 113.552 → 13.146 |

The initial plain index charged 24 + 8E bytes. With 1,000 values and
1,000 exceptions it regressed from 13.250 to 13.854 µs. In the fully
exceptional repeated case its 800,024 bytes fell to 16,032 with cumulative
counts. In the fully exceptional distinct case compact mode still costs
800,032 bytes, adds 2.806 ms of build time and increases median peak
RSS from 45,506,560 to 46,260,224 bytes. A rare or one-shot query may
never justify indexing. Keep opt-in. Small differences in either direction
are not conclusive with four processes per arm.

See [all observations](report.txt), including ordered, pure and 50% cases.
The columns are mode, build ms, first query µs, warm µs, maximum query
reservation B and process peak RSS B. Each process checks nine TSV answers
against the known half-domain count (50,000). Multiplication by 65,537
permutes each domain, so every value occurs equally often. The workload
correlates exception location with the domain cycle. Warm is the median of
eight subsequent queries, then the median across four processes. Order of
the first arm follows ABBA. Timings include parsing and exclude output
serialization. The rank build timer includes writing the size diagnostic.
First query is not an OS cold-cache experiment. No spill files, disk
ingestion or HTTP were benchmarked.

## Reproduce

Use Bash on macOS arm64 with BSD time, Python 3.11+ and Rust 1.100.0.
Run from this directory on this revision. The six archives contain 240
process logs with 2,160 query observations. The reverse patches recover
the plain version and the original ordered-only driver. The first test run
caught legacy trace ordering and an incorrectly assumed signed spelling
for 5.2. The tests now preserve the trace prefix and exercise both +5.2
and fallback on 5.2. An initial overlapping build used stale library code
and failed before timing. The measured builds were completed before replay.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
here=$PWD
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
unzip -q versions.zip -d "$work"
export CARGO_TARGET_DIR=$work/target
for layout in plain compact; do
  git -C "$root" worktree add --detach "$work/$layout" HEAD
  cd "$work/$layout"
  git apply "$work/integers.patch"
  if test "$layout" = plain; then git apply "$work/plain.patch"; fi
  for domain in 100000 1000 ordered; do
    args=()
    if test "$domain" = ordered; then
      if test "$layout" = plain; then git apply "$work/ordered.patch"; fi
    else
      args=("$domain")
    fi
    cargo +1.100.0 build --locked --release -p triplelight-storage --example integer_range
    mkdir "$work/$layout$domain"
    (
      cd "$work/$layout$domain"
      bash "$here/run.sh" "$CARGO_TARGET_DIR/release/examples/integer_range" "${args[@]}"
      zip -q "../$layout$domain.zip" *.csv *.log
    )
  done
done
cd "$work"
python3 -B "$here/check.py"
~~~
