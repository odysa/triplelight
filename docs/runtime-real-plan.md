# When can a WDBench SELECT use the blocking spill join?

This is an **activation and accounting study**. The full census uses
the original 2,658 requests. A separately registered experiment
preserves four original requests and constructs eight projected
siblings on the same 1,253,567,798-triple mapped base. The siblings
remain a derived workload in every table. The single shared-machine
process provides diagnostic clocks, with no isolation or cache reset.

```text
Earlier
    original SELECT → ordinary benchmark worker → typed bag or failure

Diagnostic
    original SELECT → parser → conservative scope proof
                   ↘ two unary restrictions → three independent receipts
                         → posting-length strata → original and two sibling orders
                         → private worker → new query ledger → complete API result
                              → first whole JSON binding → bounded typed body
                              → independent bag verifier in the supervisor
                         → one worker exit → process peak and fault counts
```

## Scope proof

At this worker revision the only callers of
[`join_within_budget`](../crates/triplelight-exec/src/join/spilled.rs)
are the [join and projection cases](../crates/triplelight-exec/src/lib.rs)
in `Ctx::eval_op`. A join passes its current solutions sideways
when `scope_safe(right)` is true. Basic graph patterns, paths and
values pass this check. Binary join, union, minus and left join
without an additional condition preserve it recursively. The
outermost projection starts with one entirely unbound row and
therefore returns directly. With no nested projection and no
other syntax, neither call site can activate. Specialized execution
can also return earlier.

The [shape classifier](../bench/vldb/wdbench/src/bin/spill/shape.rs)
runs the production parser against every hash-pinned SELECT.
It distinguishes possible nested projections, uncertain expressions
and operator conditions, modifiers, graph scopes and explicit
datasets. It counts parser errors and unsupported query forms
separately. Its safety proof concerns this specific blocking join.
A query may still use other spill operators, exhaust memory on an
intermediate, exceed a body limit or time out.

All **2,658 of 2,658** original queries pass this exclusion
proof. Zero are possible projected joins, zero have uncertain
expression, modifier, graph or dataset scope and zero are parse
errors or unsupported forms. This is a structural negative result
for a specific operator. The scheduling and spill candidates cannot
directly accelerate those original requests at this call site.
Any timing differences there require another explanation.

## Where earlier runs stopped

The [original graph](../bench/results/vldb-wave75/original.json) and
[mapped graph](../bench/results/vldb-wave75/derived.json) have
independent Jena-HDT answer archives. For the mapped graph both
[earlier embedded IDs](../bench/results/vldb-wave75/sweep7-ids.json)
and [earlier HTTP](../bench/results/vldb-wave75/sweep7-http.json)
completed 1,211 typed bags. They matched all 1,065 typed Jena
answers. Their 750 memory-limit outcomes are the same requests.
Grouping these 750 by the independent mapped Jena outcome gives

| Request family | Row cap | Byte cap | Jena timeout or client deadline |
|---|---:|---:|---:|
| Single BGP | 3 | 0 | 0 |
| Multiple BGPs | 204 | 160 | 4 |
| OPTIONAL | 67 | 163 | 2 |
| Paths | 19 | 0 | 35 |
| Two-way regular paths | 43 | 11 | 39 |
| **Total** | **336** | **334** | **80** |

A [Jena row-cap refusal](../bench/vldb/wdbench/jena/HdtReference.java)
requires a further row after the 100,000th. A byte-cap refusal
only demonstrates that Jena's serializer exceeded 32 MiB. Another
wire format may fit. Of the 80 without either independent cap,
50 hit the client deadline and 30 the Jena timeout. Paths and
two-way path expressions account for 74. We therefore prioritize
path intermediate memory and separate tests of answer materialization
and delivery. The 750 are neither a forecast of recoverable complete
answers nor an attribution of those failures to the blocking join.

## Selection with independent answer checks

The [frozen design](../bench/results/runtime-accounting/stream/real-plan.json)
records all denominators, 52 input hashes with reason
codes, the four chosen labels and 12 exact query fingerprints.
The [generator](../bench/vldb/spill/selection.py) validates every
file of the fixed five-family corpus and matches exactly two
triple patterns with one shared variable in subject position and
four fixed IRIs. Nine of 52 exceed the row cap in both Jena
archives. The [physical intersection verifier](../bench/results/vldb-packed-v5/reference.json)
independently reports a lower bound over the cap for those nine.
The remaining 43 have identical typed bags in all three references.

Classify those 43 in the following order. The two posting cardinalities
are private inputs. The aggregate hash commits to all 43 ordered pairs.
They were recovered from an earlier exact POS prefix capture. The
public reproducer can recompute them in a separate read-only session.

| First matching stratum | Eligible | Representatives | Rule |
|---|---:|---:|---|
| Larger posting exceeds 500,000 | 14 | 0 | Exclude for the local resource limit |
| At least one posting empty | 5 | 0 | Exclude trivially empty inputs |
| Empty answer | 3 | 1 | Largest skew |
| Larger posting at most 8,192 | 5 | 1 | Largest smaller posting |
| Remaining nonempty | 16 | 2 | Least and greatest skew |

Skew is the larger cardinality divided by the smaller, compared
as an exact fraction. Break all ties by increasing original SELECT
SHA-256. These controls deliberately span different shapes. No
random-sample or prevalence estimate follows from their results.

For each chosen SELECT keep the unmodified original. Also project
each triple pattern separately with `SELECT *` and join those two
subqueries in both orders. Each pattern binds exactly the same one
variable. Projection hides no mapping, removes no duplicate and
creates no correlation. For any subject the answer multiplicity
is the product of the two input multiplicities in all three forms.
There is no ordering or limit. The original typed bag is therefore
an independent oracle for both siblings. Name the orders by the
size of the **right** posting. When the sizes tie the right-large
form uses source order.

## Measurement protocol

The [separate worker](../bench/vldb/wdbench/src/bin/wdbench-spill.rs)
at `ffa351b9088ead6f4fec81ef30e25383bcac90f6` requires the `spill-probe` feature. It opens one
read-only disk snapshot, a 1,024 MiB cache budget and one Rayon
thread. No experiment variables are inherited. Each request gets
a new spilling budget, accounting ledger and 15 s query timeout.
The [supervisor](../bench/vldb/spill/driver.py) bounds the exchange
at 30 s, requires 15 GiB free on the scratch volume and verifies
the base manifest before and after the worker. The separate
registration step performs no cache warm-up in the measured worker.

The 544 requests are ordered by a fixed hash of all six labels.
The limits are 1, 4, 8, 16, 32 and 64 MiB, each tried with raw IDs
and fully owned results. Ordinary controls use the configured byte
budget to decide whether to spill. The forced controls additionally
set the row threshold to zero. Even then both relations must get
past their own memory limits and reach an eligible nonempty join
with a bound shared key and more than 64 input pairs.

| Input | Spill mode | Policies | Requests |
|---|---|---|---:|
| 4 unchanged SELECTs | Automatic | Legacy and observed | 96 |
| 8 projected siblings | Automatic | All four | 384 |
| Same 8 siblings | Forced threshold, 64 MiB only | All four | 64 |

Legacy uses the ordinary spill implementation. Stream enables
smaller-side streaming with reader and merge scratch reuse. Packed
adds inline encoding, retained-build gating and staged growth.
Observed keeps the packed setup and replaces staged growth with
the [observed checkpoint](runtime-observed.md) at weight zero,
65,535 extra header bytes and unit byte value. These are grouped
end-to-end candidates. The [separate ablations](runtime-policies.md)
isolate individual changes. The worker reports actual activation,
including any run that fails before reaching a selected operator.

The one-variable executor estimates 32 bytes per materialized row.
Let `L` and `R` be the exact left and right posting lengths and `M`
the quota in bytes. For this isolated projected shape, a materialized
input larger than the entire quota must refuse before spill.
The table gate estimates two copies of `32+32` bytes per right row.
The [registered forecast](../bench/vldb/spill/selection.py) therefore
uses these four classes.

| Forecast, in order | Attempts |
|---|---:|
| Original scope excluded, regardless of completion | 96 |
| `M < 32 max(L,R)`, refusal without a scratch write | 96 |
| Forced or `M < 128 R`, at least one write | 112 |
| Other projected requests complete without a write | 240 |

This predicts eligibility under full available quota and no earlier
failure except the materialized row bound. A positive scratch byte
count confirms an actual write. A refusal before writing does not
locate its cause. The checker compares the ordered class digest as
well as the counts and preserves disagreements. Individual posting
lengths remain private.

The query clock starts immediately before `query_with`. For a
successful nonempty result its return is the first materialized
row available to the caller, as the entire answer arrives at once.
The binding clock stops in a local writer when the chunk containing
the first complete JSON binding has arrived. Raw IDs can emit
chunks, while the public owned serializer first forms one string.
The encoding clock is cumulative through the entire accepted body.
Empty and failed results have no first row. Supervisor time includes
pipe transport and excludes subsequent typed-bag comparison. These
measurements cannot establish HTTP first-byte or network latency.

The ledger records query reservation peaks, cumulative admissions,
materialized rows at operator boundaries and logical scratch file
bytes. It excludes the shared cache, allocator overhead and the
answer verifier. A single `wait4` on the worker PID reports its
lifetime peak resident set in platform-native units and minor and
major faults, including startup and every request. Store mapping
and shared pages can contribute. It is impossible to assign that
peak to an individual query from this capture. Full process time
includes the intervals when the worker waited for its supervisor.

## Release and audit boundaries

A raw materialized-row count or even a run length can reveal the
input cardinalities. The [publication tool](../bench/vldb/spill/publication.py)
therefore pools all four shapes and all attempted quotas within
each interface, policy and regime. Projected cells include both
orders. There are 20 cells. Successful and unsuccessful calls
contribute to resource totals. We report half-open intervals on
sums, bucketed at 64 KiB or 1,024 rows or events. `[0,1)` denotes
exactly zero. A positive total from fewer than three different
source shapes is withheld. Event activation counts disclose how many
calls had a positive counter, with no event size. Peak columns sum
the peaks of separate requests. They cannot be read as a simultaneous
memory load. Compare those means only within the same cell definition.

Clocks report nearest-rank p50, p95 and p99 after truncation to
microseconds. The wall clock includes all attempts. The query and
encoding clocks require a successful complete answer. The two
first-row clocks also require a nonempty answer. Each column has
its own denominator, and fewer than three contributing shapes
suppresses all quantiles. The full session has one process peak,
one startup, one shutdown and one pair of fault totals.

For each actual scratch write, both materialized unary inputs
have already reached the blocking join. A used row needs a
24-byte vector header and one 8-byte ID on this target. The two
vectors therefore imply a payload floor of `32(L+R)` bytes at
entry, before allowing for extra capacity or working buffers.
Count requests whose ledger peak falls below that floor and
requests whose floor alone exceeds their quota. This check
uses private posting lengths and releases counts only. It
does not add a charge to the engine or estimate heap RSS.

Every ticket in the deterministic schedule has an outcome and a
SHA-256 commitment to the complete canonical private record,
including an independently sampled 32-byte opening. The private
record includes the measured clocks, ledger counters and typed
bag digest, never the answer text. The release also commits to
the ordered list of outcomes and hashes. Public verification
checks the design, coverage, privacy boundaries, outcome counts,
clock denominators and paired comparisons. Verifying raw numeric
measurements against the commitments requires the original private
openings. A new run produces different openings and timings. A
researcher with the same dataset can recompute the design and derive
the same form of release for a new measurement.

## A synthetic input that separates the two memory measurements

The [worker test](../bench/vldb/wdbench/src/bin/spill/tests.rs)
uses two disjoint lists of 2,048 distinct subjects. Each extra
projection on the left repeats the first list, and the innermost
right projection reads the second. This is a right-deep chain of
`d` unary projected leaves. Earlier left vectors are still needed
when the innermost join starts. The two bottom vectors are also
live, giving a floor of `d × 2,048 × 32` used bytes. The bottom
join has no matches, so every later right result is empty. At
the operator boundaries this query materializes `(2d−1) × 2,048`
rows in total.

The following pre-registration observations use a 64-bit debug
test, streaming spill, raw ID delivery, automatic admission and an
empty successful bag. All numbers are bytes. The input floor counts
used headers and IDs only. The reservation counter excludes those
suspended vectors. Cumulative bytes sum completed operator boundaries.

| Leaves | Quota | Input floor | Reservation peak | Cumulative | Written |
|---:|---:|---:|---:|---:|---:|
| 2 | 98,304 | 131,072 | 48,264 | 196,608 | 65,536 |
| 4 | 98,304 | 262,144 | 40,907 | 458,752 | 65,536 |
| 8 | 98,304 | 524,288 | 40,592 | 983,040 | 65,536 |
| 16 | 98,304 | 1,048,576 | 40,655 | 2,031,616 | 65,536 |

With a 64,512-byte quota **all four** calls ended in a memory
limit with 65,536 cumulative materialized bytes, no reservation
and no write. They failed before the bottom join and never
reached the stated input floor. Scratch was empty and no active
reservation remained after every trial. Fresh hash partition seeds
can change individual reservation peaks. These tests demonstrate
the gap in accounting without predicting a real corpus frequency
or a process RSS.

```sh
cargo +1.100.0 test --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features spill-probe --bin wdbench-spill \
    a_join_ledger_does_not_bound -- --nocapture --test-threads 1
```

A preliminary syntax-only selection check incorrectly assumed
the nine independently oversized answers were absent from the
physical reference. They have explicit lower bounds. The corrected
generator validates all nine entries before selecting any case.
No store was opened for that check.
