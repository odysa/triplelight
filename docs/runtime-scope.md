# Suspended inputs in unary projection chains

Evaluating a projected subtree first cut simultaneous input capacity
in 106 of 122 matched successes. **It recovered no failed requests.**
Both schedules exceeded a 96 KiB reservation quota in *already
materialized input vectors* while successfully spilling the bottom
join. The reservation peak alone cannot certify a process footprint.
This is a synthetic structural result. The [WDBench scope audit](runtime-real-plan.md)
excludes this blocking join on every original request.

## What changed

```text
Ordinary                                       Opt-in, whole SELECT
 run_select                                     run_select
   └─ general eval                               ├─ validate entire chain
      └─ project left, retain rows               ├─ unsupported → general eval
         └─ project right subtree                └─ projection::evaluate
            └─ join(left, right)                    ├─ optional POS counts at bottom
                                                    ├─ execute leaves through eval
                                                    ├─ inner results before outer leaves
                                                    └─ same join(left, right)
```

The executor enters the experiment only via the hidden
`MemoryBudget::with_projection_order` builder.
[The validator and schedule](../crates/triplelight-exec/src/join/projection.rs)
require a complete unary chain of identity projections exposing
the same subject variable. Leaves use fixed predicates and objects.
The freely evaluated right projection starts from one unbound row.
Both sides still execute, even when one is empty. This preserves
the mandatory intersection and the original left and right join
operands. A change in the first observed fault remains possible
when multiple sides would fail. The [admission tests](../tests/spill/projection/eligibility.rs)
exercise surrounding algebra, hidden dependencies and scope. Separate
[fault tests](../tests/spill/projection/faults.rs) exercise errors and
interruption.

The four orders are unchanged (`off`), instrumented outer first,
inner first with the left bottom leaf first, and inner first with
the smaller bottom leaf first (`count`). The last choice uses at
most two exact POS counts, skipping absent dictionary terms. All
remain off by default. Accounting samples the total payload of
suspended row vectors when the first operand finishes and both
operands plus suspended ancestors immediately before every join.
The measurement sums actual outer-vector capacity times row-header
size and the ID capacity of each live row times ID size. Empty slots
in the outer vector have no ID buffers. The local pair field omits
the ancestors. For `off`, zeros in these fields mean **unobserved**.

The [peak-space analysis](runtime-scope-bound.md) covers fixed hidden
local costs and contracting logical rows. A bottom count gives a
sharp deterministic ratio of at most 3/2, whereas uncounted
inner-first can approach 2. For randomized static orders the exact
equal-size value approaches 4/3 and the general bound lies between
56/41 and 7/5 against an oblivious choice of local costs. These
depend on the model. Neither the randomized game nor its optimal
mixtures run inside the engine.

## Results

The [registered protocol](runtime-scope-plan.md) at
`0971b58303085c8664b03ec970efbedc2cdd1a65` fixes all 512 tickets.
Both the [first session](../bench/results/runtime-accounting/stream/scope.tsv)
and [repeat](../bench/results/runtime-accounting/stream/scope-repeat.tsv)
use worker `00af99c275f3d3af78e0d28543b9d8d4b0dff1c9`. A shell
attempt failed before launching a worker because it assigned a
read-only variable. For the first completed run the shell misspelled
the cleanliness check. The source revision and clean status were
checked manually during that run. The complete repeat used a
corrected preflight. Both sessions and all faults are retained.

Each session included 256 ID and 256 owned calls, all through
the embedded API. Each order produced 122 exact successes, four
expected memory limits and two expected storage errors. The Rust
[fixture](../tests/spill/projection.rs) decodes the IDs, checks
the projected variable and bound IRI type, and compares the sorted
subjects to exact interval intersections. The emitted sequence
matched the unchanged arm on all completed tickets. Independently,
the [Python checker](../bench/vldb/spill/scope_report.py) reconstructs
the sets and predicts logical residency, operator rows, applicable
spill bounds and faults. No residual charge, file, cleanup failure
or saturated diagnostic was recorded.

The table gives **per-session matched successes**, pairing the same
shape, kernel, budget and delivery. Lower and higher compare the
second order to the first.

| Metric | Orders | Lower | Equal | Higher |
|---|---|---:|---:|---:|
| All input capacity | outer → inner | 106 | 16 | 0 |
| Suspended capacity | outer → inner | 106 | 16 | 0 |
| All input capacity | inner → count | 0 | 122 | 0 |
| Suspended capacity | inner → count | 16 | 106 | 0 |
| Cumulative scratch bytes | either comparison | 0 | 122 | 0 |
| Cumulative materialized rows | either comparison | 0 | 122 | 0 |
| Peak reserved bytes, first run | outer → inner | 15 | 89 | 18 |
| Peak reserved bytes, repeat | outer → inner | 18 | 88 | 16 |
| Peak reserved bytes, first run | inner → count | 15 | 89 | 18 |
| Peak reserved bytes, repeat | inner → count | 14 | 90 | 18 |

[Comparing all 512 repeated tickets](../bench/results/runtime-accounting/stream/scope-comparison.json),
the only changed fields were cumulative admissions on 130 and peak
reserved bytes on 135. Partition placement can change allocation
sizes. We cannot credit these changes to the schedule. Each order
wrote 12,551,468 scratch bytes and materialized 3,830,280 successful
operator rows. Across the six failed calls per order, outer-first
materialized 126,976 rows against 28,672 for either inner order.
Failing early avoids retaining the outer leaves in these cases.

### Where the savings and model stop

* With 16 leaves and disjoint bottom halves, outer first peaks at
  983,040 input bytes and inner first at 65,536 bytes. This realizes
  the 15-fold input ratio. With 16 equal leaves it is 1,048,576
  versus 131,072–163,832 bytes depending on spare capacity.
* Across 122 successes the counted order made 26 measurements where
  the maximum suspended capacity exceeded half the maximum local
  pair capacity. The largest ratio was 11,519/16,639. The logical
  3/2 proof depends on contraction and uniform payload units.
  Vector capacities violate that premise. The ratio here compares
  two input statistics and gives no lower bound on an observed
  competitive ratio against an optimal physical schedule.
* In 74 outer-first successes and 16 with each inner order, measured
  simultaneous input bytes exceeded the query's **peak reserved**
  bytes. In the 96 KiB automatic-spill control both interfaces
  succeeded. Outer first held 524,288 input bytes, either inner
  order 131,072. The bottom spill wrote 65,536 bytes. Neither order
  fits the input vectors into that quota. Ancestor reordering alone
  cannot resolve an oversized local pair.
* Samples exclude allocator metadata and rounding beyond vector
  capacity, stacks, local output under construction, dictionary,
  result conversion and other process state. Summing independently
  observed maxima can double count. There are no process RSS, HTTP,
  time-to-first-row, latency or throughput measurements here.

A practical next test would avoid materializing the two local inputs
altogether. For these very narrow unary patterns an ordered posting
intersection can be sufficient. The original corpus needs a separate
operator with demonstrated activation.

## Reproduction

The [first summary](../bench/results/runtime-accounting/stream/scope-summary.json)
and [repeat summary](../bench/results/runtime-accounting/stream/scope-repeat-summary.json)
are rederived on every comparison. From the repository root use

```sh
set -eo pipefail
python3 -B -m unittest bench.vldb.spill.test_scope
python3 -B -m bench.vldb.spill.scope_compare |
    cmp - bench/results/runtime-accounting/stream/scope-comparison.json
```

For fresh diagnostics use a clean checkout of the worker revision on
a 64-bit host. Use a new scratch directory on each run. The measured
build was unoptimized with one build job and one test thread. The
report rejects missing rows and unregistered outcomes. Preserve
the log and the TSV even if that verification fails.

```sh
set -eo pipefail
work="$(mktemp -d)"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
code=0
cargo +1.100.0 test --locked --test spill registered_projection_panel \
    -- --ignored --nocapture --test-threads 1 >"$work/run.log" 2>&1 || code="$?"
python3 -B -m bench.vldb.spill.scope_report --capture "$work/run.log" >"$work/receipt.tsv"
python3 -B -m bench.vldb.spill.scope_report --receipt "$work/receipt.tsv" >"$work/summary.json"
test "$code" = 0
```
