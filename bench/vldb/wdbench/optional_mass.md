# Counting independent stars with optional witnesses

`TL_OPTIONAL_MASS=direct|exceptions|auto` is an experimental control for
global `COUNT(*)`. An absent or unrecognized value leaves evaluation
unchanged. SELECT, DISTINCT, keyed groups and expression aggregates
retain their usual semantics. Existing path COUNT rules run first.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Mandatory BGP] --> B[Intermediate mappings]
        B --> C[Left join per OPTIONAL]
        C --> D[Count surviving occurrences]
        A --> E[Existing mandatory COUNT]
    end
    subgraph After
        F[Check variable scopes and groups] --> G[Compile one star]
        G --> H[Direct sum over mandatory roots]
        G --> I[Base sum plus repeated-root corrections]
        H --> J[Multiply independent totals]
        I --> J
        F -->|decline| K[Existing evaluator]
        G -->|reservation refused| K
    end
```

The operator accepts a positive mandatory BGP followed by a left-deep
chain of zero or more OPTIONAL BGPs without expressions. It requires
one empty input mapping, fixed predicates, at most 16 atoms and no
pattern blank nodes, repeated variables within a triple or quoted
triple patterns. Every connected component has one root variable in
all its atoms, including at least one mandatory atom. Every other
variable occurs once across the whole query. Each OPTIONAL group must
belong to just one component. A connected mandatory star and a pure
product of independent single mandatory atoms already have counting
operators, so the new route skips those two cases.

The root can occupy either argument position in each triple. A
constant at the other position makes a unary restriction of degree
zero or one. A fresh variable gives a binary restriction whose
degree is the exact posting length at this key. Triple matching uses
dictionary identity, including lexical forms of literals. No comparison
or numeric conversion occurs. Repeated predicates and overlapping leaf
domains are legal. Two private variables can choose the same RDF term.

## Why a repeated root owns one correction

At root `k`, let `A(k)` be the product of the mandatory degrees.
Each combination of witnesses is a distinct compatible mapping since
the other variables are private. An OPTIONAL group `g` has
`D_g(k)` compatible extensions, the product of its atom degrees.
The [SPARQL LeftJoin definition](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra)
preserves the input occurrence once when this number is zero.
Otherwise every extension survives. Thus

```text
B(k) = product over g of max(1, D_g(k))
C    = sum over k of A(k) B(k)
     = sum over k of A(k) + sum over k in E of A(k) (B(k) - 1).
```

Here `E` is the union of the roots of degree greater than one in
any optional binary posting. Outside this union every optional
product is zero or one. A conjunction receives padding once after
its product. For example two witnesses in one atom and zero in
another give one extension when grouped, two when separated.

The first repeated optional atom in query order owns the correction
for a key. Later sources test earlier degrees and suppress repeats.
Ownership survives even when another zero in the owner's conjunction
prevents that group from matching. Its key can still require a
correction in a different group. The algorithm needs no deduplication
table. Keys absent from the mandatory side contribute zero.
Independent components have disjoint variables, so their totals
multiply. A nullable key introduced by one OPTIONAL can be bound by a
later one. The mandatory-root and private-leaf checks exclude this
case, as well as correlations across groups.

## Physical choices and bounds

* `direct` enumerates the distinct roots in the smallest mandatory
  posting by row count. It probes other mandatory degrees at each
  root and all optional degrees at each positive root.
* `exceptions` computes the mandatory sum alone, then enumerates each
  optional binary posting by distinct root. It tests membership and
  ownership only for occurrences with degree above one. A singleton
  mandatory posting gives the full base sum in one count, including
  any repeated roots.
* `auto` chooses exceptions for a single mandatory atom when the
  total number of rows across optional binary postings is no larger
  than the mandatory row count. Otherwise it takes the direct route.
  A component without optionals uses its mandatory sum. This heuristic
  can misprice highly skewed data and membership outside the anchor.

Write `m` for component width, `r` for the number of roots in the
chosen mandatory posting, `s` for the sum of distinct roots across
optional binary postings, and `e` for the number of repeated
root-posting pairs there. The direct route makes O(m + mr) prefix
counts and at most r + 1 root seeks. For a singleton mandatory anchor
the exception route makes O(m + s + me) counts and O(s + m) seeks.
A larger mandatory side adds O(mr) counts and at most r + 1 seeks.
A seek advances directly past a complete key. It can cross physical
frame boundaries. No complexity claim assumes a fixed cost per seek.

The query reserves space for the maximum component width in spoke
descriptors before allocation and reuses that vector between stars.
It builds no intermediate mapping bag. The bounded proof arrays and
scalar counters live on the stack. The ledger excludes backend cursors,
index caches, dictionary work, tracing and the final scalar result.
Plan traces record `descriptor_bytes`, visited `components`, components
using `exceptions`, root `seeks`, prefix `counts`, candidate occurrences
`repeated`, positive `corrections` and `outcome`. A refused reservation
returns to the usual evaluator before processing the graph. Storage
failure and interruption unwind the reservation and abort evaluation.

Intermediate nonnegative sums and products clamp at 2^64. A later
zero can annul an oversized product, including within an OPTIONAL
group or across components. Subtracting one from a clamped multiplier
retains at least 2^64 - 1. Its positive mandatory base has already
contributed at least one, so the final count remains out of range
unless a later zero component annihilates it. A surviving overflow
raises an aggregate count error.

Run `cargo test -p triplelight-exec --lib agg::count::mass` for
ordinary typed SELECT and COUNT comparisons, unsupported shapes,
budget edges, high IDs, cancellation and late errors. The independent
small-bag check constructs separate and grouped left joins at two
roots using all 729 assignments of six degrees in 0..=2, with
additional repeated keys outside the mandatory side.

## Diagnostic design fixed before native trials

The three panels use the same release ID worker with `runtime-probe`,
one Rayon thread, a 64 MiB cache, a 128 MiB query ledger and a
three-second query timeout. The supervisor adds two seconds of grace.
There are no elapsed-time comparisons. A case succeeds only when the
single serialized binding equals the expected typed XSD integer. Record
all failures with their original reason and never replace a case.

1. Run `factor_scope.py` against the pinned WDBench source and all three
   checked wave 75 reports. The predictor uses only the two fixed input
   grammars and counts components by variable connectivity. Cross-check
   its predictions against direct-mode traces on all 681 multi-BGP and
   498 OPTIONAL queries with COUNT projection. Use a disjoint synthetic
   graph so every mandatory side has no matches. This verifies rule
   selection only. Publish confusion counts, preexisting SELECT
   outcomes and cohort hashes. The eligible cohort contains 459 COUNT
   mirrors, including 210 previous resource failures of the original
   SELECT queries. This does not establish a new answer for any of them.
2. The synthetic graph in `factor_fixtures.py` contains 10,336 unique
   triples. Its SHA-256 is
   `cd6d86388b611423a7bf28a5cf03b292cef87d470472fe1cc3a10bd4c986f7f8`.
   Build four orders and run all 12 fixtures under off, direct,
   exceptions and auto. The constants in the generator provide separate
   construction counts. Publish per-case outcome, ledger and work
   counters. Include dense, disjoint and concentrated postings, where
   the exception route or the heuristic can make poor choices.
3. For a small read-only WDBench diagnostic, select the first five
   eligible cases in each of four disjoint strata with complete row
   counts in the earlier ID series. Use ascending SHA-256 of the case
   key via `prepare.Case.rank`. The strata in order are anchored unary,
   other anchored star, mandatory product and optional product.
   Only replace the SELECT projection with one global count. Twenty
   mirrors cover 29,567,395 original rows. Four original answers have
   typed digests, fourteen reached the output row cap and two contained
   blank nodes. A complete length from the earlier ordinary SELECT is
   a same-engine cross-check. It provides no independent SPARQL oracle.
   Compare the integer answers to those lengths in every mode, retaining
   all 80 attempts. Publish aggregate outcomes and digests only.

For each of the latter two panels start with the mode unset, then run
direct, exceptions and auto in that order. Each mode starts its own
worker. Enable ledger diagnostics throughout and plan tracing only for
the candidate modes. A trace is evidence of a completed operator.
Absence of a trace on interruption cannot identify a planning decision.
No optimization is applied to the benchmark text on the basis of a
query identifier. Cohort hashes concatenate the sorted raw SHA-256
digests of each query in the cohort and hash again. The selected
twenty COUNT mirrors have cohort digest
`07058437b789d83620e695d0ebef24155d6ea96e6053f8fbcaf2ee5a61fd5646`.

## Native eligibility and synthetic results

The [census](../../results/optional-mass/scope.json) uses complete
lengths from the wave 75 ID sidecar. The [native check](../../results/optional-mass/shapes.json)
used a disjoint one-triple store. Every query returned the typed
integer zero. The static and native decisions agreed on all 1,179
queries with 459 accepted and 720 routed to ordinary evaluation.
Prior SELECT outcomes of the accepted shapes are shown below.

| COUNT mirror shape | Cases | SELECT memory limit | SELECT timeout | Complete SELECT lengths | Sum of known lengths |
| --- | ---: | ---: | ---: | ---: | ---: |
| Connected anchored OPTIONAL | 232 | 17 | 1 | 214 | 691,876,595 |
| Disconnected mandatory with joins | 165 | 137 | 0 | 28 | 174,860,153 |
| Disconnected with OPTIONAL | 62 | 55 | 0 | 7 | 9,201,332 |
| Total | 459 | 209 | 1 | 249 | 875,938,080 |

The 249 known lengths include 90 full typed answers, 148 row-capped
answers and 11 answers with blank nodes. The cohort excludes 226 pure
singleton products, already covered by the existing binary counter.

All [48 constructed attempts](../../results/optional-mass/fixtures.json)
matched the stated counts. A separate Python join enumerated 3,212,911
mappings for the 12 fixtures, including each occurrence of repeated
leaf values. Each candidate result traverses Group, Extend and Project.
The ledger records the three scalar outputs per query. The direct,
exception and automatic modes each recorded 36 such rows in total,
with no flat rows, spills or refusals. Their largest reservation was
128 bytes. The ordinary evaluator recorded 2,179,843 materialized rows.

| Forced or chosen mode | Components using corrections | Root seeks | Prefix counts | Repeated candidates | Positive corrections |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct | 0 | 12,300 | 18,448 | 0 | 0 |
| Exceptions | 11 | 4,417 | 6,738 | 2,201 | 1,137 |
| Auto | 7 | 5,407 | 6,685 | 136 | 96 |

Three cases explain why the work and reservation columns must be read
separately.

* The disconnected optional product has 1,097,728 logical solutions.
  Its ordinary plan records 2,146,307 materialized rows across operators
  and a peak charge of 109,969,408 bytes. The three candidates record
  three scalar outputs each and a 64-byte peak.
* The mandatory product has 2,097,152 logical solutions. The old binary
  counter records just three rows and no retained charge, versus three
  rows and 64 bytes under the new plan. Its internal raw-ID buffers
  make availability checks without retaining every allocation as a
  reservation. Zero recorded bytes cannot establish zero allocation.
* All 4,096 witnesses of the spike belong to one key. The automatic
  rule pays 1,025 seeks and 1,026 counts. Forced exceptions pay two
  seeks and three counts. Conversely, on dense support or equally dense
  support entirely outside the anchor, both forced modes need 1,025
  seeks. Exceptions make 2,049 counts against 1,025 for direct.

Peak reservations exclude memory outside the query ledger. Work
counts are logical calls. The tests give no time or I/O ratios.

## Read-only WDBench COUNT screen

The [aggregate screen](../../results/optional-mass/mirrors.json) contains
80 assignments. All 60 candidate answers matched the complete lengths
of prior SELECTs. The worker used an existing snapshot of 1,253,567,798
triples. Its manifest matched the frozen derived graph. The control
matched 12 answers covering 5,844,837 rows. The three modes each
matched all 20 covering 29,567,395 rows. Each successful candidate
attempt reported a completed plan and the largest recorded reservation
was 512 bytes. There were no spills in the available ledgers.

| Stratum of five | Ordinary correct | Memory limit | Engine timeout | Supervisor timeout | Correct per candidate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unary anchors | 4 | 1 | 0 | 0 | 5 |
| Other anchored star | 3 | 2 | 0 | 0 | 5 |
| Mandatory product | 2 | 0 | 1 | 2 | 5 |
| Optional product | 3 | 2 | 0 | 0 | 5 |

Two supervisor timeouts left no complete memory report, so the
ordinary ledger covers 18 of 20 requests. All five memory-limit
statuses remain in the results. Only three reservation refusals
appear in the ledger. Availability checks can stop an allocation
before a reservation attempt. The earlier SELECT lengths were
taken from the same engine, under a different budget. This selected
panel cannot estimate success on the 210 unavailable lengths or
the original SELECT workload.

| Mode | Completed traces | Queries using corrections | Seeks | Counts | Sum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct | 20 | 0 | 16,053,312 | 36,048,030 | 52,101,342 |
| Exceptions | 20 | 13 | 79,415,568 | 89,147,290 | 168,562,858 |
| Auto | 20 | 2 | 11,055,053 | 22,647,003 | 33,702,056 |

A [post-hoc paired check](../../results/optional-mass/work.json)
sums seeks and counts with equal weight. Forced exceptions used fewer
calls than direct in three cases, tied in seven and used more in ten.
Automatic selection saved 18,399,295 calls across two cases, tied
in twelve and added nine calls across six cases. The per-query minimum
over the two forced totals summed to 33,695,296 calls. Work on this
small selected panel does not predict latency, physical reads or
performance under another deadline. The shared host and fixed mode
order may have affected the deadline outcomes.

## Reproduction

The executor revision is `6d9af114ea558f78c1e663cc5bab52e0309d45a5`.
The paired driver is `71937dbec043d70f3995595ea675a49b9bf5ea74`.
Use an isolated checkout of the executor revision for the worker.
The four-order loader is the CLI at
`6970eab1b94a4c56be38da709698a2d6f0930c3f`.
Each binary folder contains a text file named `revision` holding the
full commit ID and the output of `shasum -a 256 revision BINARY` in
`checksums`. The binary names are `wdbench-ids` and `triplelight`.

```sh
CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 cargo +1.100.0 build --release --locked \
  --manifest-path bench/vldb/wdbench/Cargo.toml --features runtime-probe --bin wdbench-ids
```

Run the driver from the artifact checkout. Set `QUERIES` to the
verified private checkout containing its Queries directory, `WD` to
the unmodified derived snapshot, `LOADER` and `WORKER` to the binary
folders and `OUT` to an empty private directory. The driver samples
temporary storage every 10 ms and stops a worker above 64 MiB of
allocated scratch. Short spikes can escape this sampling. It verifies
the bootstrap count at each start and the pinned WD manifest before and
after the screen. It verifies the full synthetic store before use and
compares its file hashes again afterwards.

```sh
B=bench/vldb/wdbench
python3 -B "$B/factor_scope.py" "$QUERIES" bench/results/vldb-wave75 > "$OUT/scope.json"
for panel in shapes fixtures
do
  nice -n 10 python3 -B "$B/factor_diagnostic.py" "$panel" "$OUT/$panel" "$OUT/$panel.json" \
    --pinned "$QUERIES" --run "$WORKER" "$LOADER"
done
nice -n 10 python3 -B "$B/factor_diagnostic.py" mirrors "$OUT/mirrors" "$OUT/mirrors.json" \
  --pinned "$QUERIES" --run "$WORKER" "$WD"
python3 -B "$B/check_factor_panel.py" "$OUT" --private "$OUT/mirrors" --derive-work
python3 -B "$B/check_factor_panel.py" bench/results/optional-mass --pinned "$QUERIES"
(cd "$B" && python3 -B -m unittest test_factor_scope test_factor_panel)
```

Omit `--run` and choose a new output filename to repeat the reduction
from the private per-request digests, outcomes and validated accounting
counters. The public check validates the synthetic assignments and
work counts, the census partition, and the consistency of the aggregate
status, transition and resource totals. Rechecking individual WDBench
answers requires the private inputs. The summary cannot do that alone.
