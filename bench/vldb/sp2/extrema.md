# Exact extrema for ordered anti-joins

The physical control `TL_OPTIONAL_EXTREMA=1` is experimental and disabled
by default. It operates below projection and aggregation. It never reads a
query name, benchmark predicate, graph identifier or cardinality estimate.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Left BGP] --> B[Right BGP per left occurrence]
        B --> C[Check optional condition]
        C --> D[Emit matches or original mapping]
        D --> E[Keep unbound marker]
    end
    subgraph After
        F[Prove equal per-key domains] --> G[Read left BGP once]
        G --> H[Validate integers and index occurrence positions]
        H --> I[Mark every tied extremum]
        I --> J[Stable retain on left bag]
        H -->|refusal or unsupported value| K[Ordinary optional on same left bag]
        K --> L[Keep unbound marker]
    end
```

The in-memory graph view supplies one typed dictionary and six sorted
orders to independent flat SELECT, grounded path and ordered anti-join
tests. The reduction takes lookup and interruption callbacks. It has no
dependency on the query context. Within the evaluator the
ordinary left join now exposes its continuation to its child operator.
A static decline takes the original evaluation route. A late decline
releases all temporary state before invoking that continuation.

## Proof obligation

Consider a filter `!BOUND(m)` directly around a left join of two
positive basic graph patterns. The marker occurs on the right only.
The condition is a strict comparison of a right-hand value to a
left-hand value, with one of two key specifications.

* Exactly one variable is common to the two patterns. It is the key.
* The two patterns have disjoint variables. A conjunction adds
  `sameTerm` on two key variables, or equality when the left key occurs
  as a subject. RDF subjects in this engine are IRIs or blank nodes. A
  successful value equality here implies term identity. Two nodes with
  the same label can be different keys. Object-only literal keys can
  have equal values and different identities, so the value equality
  shortcut declines them.

Both key and compared value must occur on each respective side and be
distinct variables. Each occurrence in the mandatory BGP binds them.
The operator requires one initially empty mapping, fixed predicates,
no query blank nodes and no quoted triple patterns. It declines other
join conditions, scopes and filter expressions. In particular, a
missing marker, a marker in the left scope, an extra shared variable
or an outer binding takes the ordinary route.

Write `R'` for a bijective renaming of right variables onto a subset of
left variables. The key maps to the left key and the compared value maps
to its left counterpart. The proof checks two syntactic facts.

1. Every atom of `R'` occurs on the left, preserving predicates,
   constants, order of arguments and repeated variables.
2. The remaining left atoms use only the key and variables absent from
   `R'`. Several extension atoms may share fresh variables with each
   other.

For every key present on the left, restriction to the matched atoms
gives a right witness. Conversely, fix any successful left extension
at that key. Every right witness at the same key can replace the
matched part without changing the extension. Thus both sides have
the same **set of compared values per live key**. Their multiplicities
may differ arbitrarily. Additional right keys are either incompatible
or fail the explicit key comparison. A false key comparison conjoined
with a comparison error is false under the
[SPARQL logical operator rules](https://www.w3.org/TR/sparql11-query/#evaluation).

Every successful match binds the marker, hence fails the outer
filter. When no match exists the original left occurrence passes
unchanged, by the
[SPARQL 1.1 LeftJoin and Filter definitions](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra).
The code admits only values the existing numeric decoder classifies
as signed 64-bit integers. Strict comparison is then a total order on
numeric values. A smaller right value exists exactly when the current
left value exceeds its key's minimum. The greater-than case uses a
maximum. Every tied left occurrence survives, including numerically
equal but lexically distinct literals and different hidden witnesses.
The rule carries no assumption about dictionary order. Floating-point
promotion can change pairwise comparisons, so mixed numeric values,
NaN, other datatypes and decoding failures outside this integer domain
decline the rule. Storage errors and interruption still abort the query.

## Bounds and checks

Proof search tries at most 512 atom placements, with at most six right
atoms and twelve left atoms. Failure to find a proof takes the original
route. On acceptance let `n` be the number of left mappings. Sort
occurrence points by key and value using the requested direction. Mark
all positions of the first value per key, then retain marked positions
in original order. This costs O(n log n) comparisons and O(n) memory.
Projection, DISTINCT, ordering, slicing and grouping use the existing
downstream operators. A COUNT mirror still builds its mandatory bag.

On a 64-bit host the additional reservation covers 24n bytes of
occurrence points and 8 ceil(n/64) bytes of winner bits. The budget
simultaneously charges the retained vector capacity and each row's ID
capacity, including spare space. The stack used by proof search and
in-place sorting, individual dictionary decodes and diagnostic logs
are outside this ledger. Trace fields `required`, `inspected`, `groups`
and `outcome` describe the attempt. `required` includes the retained bag.
On a late decline the inspected prefix and its cost remain visible.
The input remains untouched through all fallible validation steps.

Run `cargo test -p triplelight-exec --lib join::optional::extrema` for
both directions against a direct pairwise oracle on every four-row
sequence with two keys and three values, ordered output and COUNT
comparisons against ordinary evaluation, unsafe shapes, mixed types,
an exact reservation boundary, interruption and a late storage error.

## Diagnostic registration

Use the SP²Bench graphs and request framing from [the existing panel](README.md).
Compare the same raw-ID binary with the control absent and set to 1.
The graph builder is fixed at
`6970eab1b94a4c56be38da709698a2d6f0930c3f`, four external index orders
and no storage experiments. Verify files before and after each scale.
A third run with the control enabled records plan and budget data.
The instrumented run is separate from both primary arms. Preserve
each failure and make no timing comparison on this shared host.

| Scale | Arm order | Queries per fresh worker |
|---|---|---|
| 10k | off, on, traced | Original Q6, COUNT mirror |
| 100k | on, off, traced | Original Q6, COUNT mirror |
| 1M | off, on, traced | Original Q6, COUNT mirror |

Each worker has a single Rayon thread, a 64 MiB cache, a 128 MiB query
budget, a three-second engine deadline, a five-second client deadline,
500,000 rows, a 64 MiB serialized body cap and a sampled 64 MiB scratch
guard. SELECT uses the pinned original request digest
`311653d4d447266e8d6e90208cd943c03e79e0128a76195d64daca4117a8785b`.
Replacing only the projection by a global COUNT(*) gives digest
`2afb78a7cdf2ad9b29fe6ad194263a00f1188af6b91f413e8ba68d924c66047d`.
Check the complete unordered typed SELECT bag against the archived
graph-derived answer and the single typed integer against its cardinality.
Only SELECT is an original benchmark query. Independent Turtle scans
also count the left and right bags, possible pairs, same-key pairs,
pairs satisfying the condition, tied winning groups and final rows.
These are logical cardinalities. Engine counters need not equal the
potential pair count when an evaluation aborts or uses another plan.

The following commands use a prepared SP²Bench graph directory, the pinned
loader folder with revision and checksums, and a fresh worker directory.
The loader and worker are built from different revisions. Both arms
read the same verified files at each scale.

```sh
mkdir "$worker"
git rev-parse HEAD > "$worker/revision"
cargo +1.100.0 build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
  --features runtime-probe --bin wdbench-ids --target-dir "$worker/target"
cp "$worker/target/release/wdbench-ids" "$worker/"
(cd "$worker" && shasum -a 256 revision wdbench-ids > checksums)
uv run --isolated --with pyoxigraph==0.5.13 python -B bench/vldb/sp2/extrema.py report.json --run "$graphs" "$loader" "$worker" "$private"
python3 -B bench/vldb/sp2/extrema.py report.json
```

The private directory retains all supervised attempts. The public report
contains normalized outcomes, graph and binary digests, typed answer
signatures, and the two diagnostic ledgers per graph. It excludes source
requests, row contents, file paths and elapsed times.

## Registered outcomes

The [normalized ledger](../../results/system-sp2-v1/extrema.json) has
SHA-256 `b4556ef444a6d458925122bf53b529be6b7e69a7b5e9172e3c6304cf6779c909`.
Its worker came from `498e84caf63c6783508c04ed45ba201d93cc34e6`
with the executor change at `6e5c0dc19410388e09117ad447ee73895f6bd46e`.
Rebuilding the projection from the private attempt logs reproduced
the ledger byte for byte. Verify the public record offline with
`python3 -B bench/vldb/sp2/extrema.py bench/results/system-sp2-v1/extrema.json`.

All 18 assigned requests are included. Fourteen matched the typed
reference and four reached the engine timeout. In the table, each
pair lists the original SELECT first and the derived COUNT second.
Successful responses for a given request and graph also had identical
serialized body digests across arms.

| Distinct triples | Control absent | Control enabled | Enabled with trace | SELECT rows | SELECT bytes |
|---:|---|---|---|---:|---:|
| 10,303 | both match | both match | both match | 229 | 57,560 |
| 100,019 | both time out | both match | both match | 4,004 | 1,010,183 |
| 1,000,206 | both time out | both match | both match | 62,948 | 16,403,193 |

### How much repeated work is possible?

The two sides happen to have equal cardinality at every tested scale.
The proof also permits different cardinalities. A key can have several
labels, or no label at all. The graph scan counts the Cartesian pairs
before the condition, pairs passing key equality, and pairs passing
both equality and strict order. These are logical sizes. A timed-out
operator did not necessarily visit all pairs.

| Scale | Left | Right | Cartesian pairs | Same key | Both tests | Live keys | Keys with tied winners |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10k | 280 | 280 | 78,400 | 3,902 | 1,501 | 180 | 41 |
| 100k | 4,282 | 4,282 | 18,335,524 | 59,916 | 25,358 | 2,783 | 1,039 |
| 1M | 66,745 | 66,745 | 4,454,895,025 | 312,247 | 82,152 | 40,766 | 14,541 |

Both traced requests at every scale reproduced the independent left,
live-key and survivor counts. At 1M, emitting a single winner per key
would lose 22,182 of the 62,948 output occurrences. The operator keeps
each qualifying occurrence in place.

| Scale | SELECT peak bytes | COUNT peak bytes | SELECT materialized rows | COUNT materialized rows |
|---|---:|---:|---:|---:|
| 10k | 33,640 | 38,120 | 738 | 512 |
| 100k | 514,376 | 582,888 | 12,290 | 8,289 |
| 1M | 8,017,744 | 9,085,664 | 192,641 | 129,696 |

The peak is the maximum live execution reservation. Materialized rows
sum the operator-boundary counters and can count the same occurrence
more than once. The COUNT projections carry two additional slots per
mandatory row, hence their larger peak despite a single result row.
All six traces returned reservations to zero with no refusals or spill.
No attempt reported nonzero sampled scratch usage. Sampling at 10 ms
can miss shorter spikes.

This local run measures one known hard query at three sizes. It has
one worker start per arm and graph, shared-host contention, and no
controlled cold-cache state. It supports a completion claim at these
limits. It supplies no speedup ratio, throughput or suite-wide
comparison. The earlier full-panel timeouts remain recorded.
