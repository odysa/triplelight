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
