# When a join can use a degree table

The first pattern fixes a central edge. Each outgoing neighbor of the
first endpoint can be paired with every incoming neighbor of the second.
A triple may fill more than one position.

~~~sparql
SELECT (COUNT(*) AS ?n) WHERE {
  ?s <urn:p> ?o .
  ?s <urn:p> ?left .
  ?right <urn:p> ?o .
}
~~~

Suppose the source has outdegree d and the target has indegree e for the
same predicate. That central edge contributes d e solutions. Every other
edge with those two degrees has the same contribution. We replace
these edges with a single record (d, e, h), where h counts the edges in
the group. With *a* outgoing and *b* incoming leaves the count is the sum of
h dᵃ eᵇ. This assumes independent, fresh variables. An equality constraint
between leaves can invalidate the calculation.

## What remains after grouping

The 1,253,567,798 edges occupy **3,276,390 degree pairs** across 8,604
separately indexed predicates. On average each stored pair stands for 383
edges. Row and column here refer to different roles, so a loop contributes
once. No grouping crosses predicate boundaries.

| Representation | Bytes | Bytes per input edge |
|---|---:|---:|
| Original numeric SEG, including both directions | 8,004,449,712 | 6.38533 |
| Construction exchange, fixed-width positive cells | 52,559,916 | 0.04193 |
| Sparse encoding | 6,320,794 | 0.00504 |
| Per-predicate choice with paid margins | 6,082,083 | 0.00485 |
| Text answers to the fixed workload with frame numbers and column names | 383,383 | 0.00031 |

The last four lines describe alternatives for different purposes. **Keep
the adjacency** for requests that name endpoints or export bindings.
Adding the smaller encoded table to SEG costs 0.076% of its numeric size.
The figures exclude the dictionary. A cache of already known answers is
smaller still. An exact degree table is useful when later requests can
change the score assigned to each degree pair.

The table is a grouped view. Joint degree matrices and scoring edges
from their two degrees predate this experiment
([Azizi et al.](https://doi.org/10.1093/comnet/cnx014),
[Cruz et al.](https://doi.org/10.3390/math12132043)).
We study how to build, encode and check the view against an RDF index and
how its cost changes with the consumer.

## When does the extra space pay for itself?

The sparse encoder writes positive entries only. The other encoder also
tries removing a row and column and paying for the two margins. Each
omitted value follows by subtracting the retained counts in its row or
column from the corresponding total. The pivot itself follows last. The
encoder selects sparse for 7,084 predicates, a sparse interior for 1,023
and a dense interior for 497. Including the margins and tags saves 238,711
bytes, or 3.78% of the simple sparse file.

On one Apple M1 Max the forward worker built the table from SEG and computed
the full workload in 48.090 s, with 209,403,904 bytes of peak RSS. The
independent reverse worker took 77.968 s, and the separate writer took
0.333 s to make both encodings from the exchange. These process times
exclude the supervisor's two full input checks. They include writing the
workers' own outputs. No recompilation, parsing RDF or dictionary build
is included.

Q11 is the three-edge count above. The batch measures Q11, Q21, Q12 and
Q22, the sum of (d−1)(e−1), counts with d=e, d<e and both degrees at least
16, and the maximum d e. Direct batch computes the nine values together in
one incidence traversal. All modes produce a result vector per sweep.

| Workload | Reader | First block, ms | Reversed block, ms | Max RSS, MiB | Mean worker wall, s |
|---|---|---:|---:|---:|---:|
| Q11 | Direct | 32,808.02 | 34,280.67 | 187.28 | 100.492 |
| Q11 | Sparse | 19.49 | 19.51 | 31.39 | 0.296 |
| Q11 | Adaptive | 19.34 | 19.63 | 32.81 | 0.354 |
| Batch | Direct | 51,379.54 | 50,235.06 | 187.59 | 151.364 |
| Batch | Sparse | 44.80 | 44.31 | 31.55 | 0.372 |
| Batch | Adaptive | 71.99 | 68.52 | 29.55 | 0.504 |

Each block uses one fresh process per reader and workload. Its internal
sweep column averages two measurements after one warm-up, with validation
outside the timer. The wall column averages the complete processes in
the two blocks, including warm-up and validation. The order reverses
between blocks. The direct worker creates fresh cursors and degree lookups
each sweep. The table workers keep the encoded image resident and revisit
its body, with reusable scratch. They also keep answers for verification.
Those answers serve to test the freshly computed values after each timed
traversal. Worker RSS includes verification state.

The smaller file loses to sparse on the batch in both orders. In Q11 the
two orders disagree about which encoding is faster. At the measured mean
kernel times, charging the entire forward build and dual encoder to Q11
alone gives (48.090 + 0.333) / (33.544 − 0.0195) ≈ 1.44 full sweeps. This
cost model assumes a pre-existing graph. It suggests two full Q11 scans
could repay construction. It ignores the fact that the first build already
produces answers. It also ignores answer caching, varying request sizes,
updates and opening the service. It provides no request-level speedup.

All nine acquisition workers and twelve timing workers completed. Six
reader–workload combinations yielded **12 warm-ups and 24 measured
sweeps**. No per-frame answer discrepancy occurred. We did not manipulate
the OS cache, measure physical disk reads or test independent machines.
Timing used the same boot in a reserved native work window on a developer
Mac. Brief source inspection and editing continued. The evidence supports
a large difference in work for repeated traversals. It cannot estimate
p99 or concurrent request throughput.
## Which requests can use it?

Two applications with the same index can need different information.
For instance, a fixed outgoing predicate p and an incoming predicate
q distinct from p can give two vertices of the same p-degree different
numbers of choices. A table indexed only by p-degrees forgets which
vertices contribute those choices. A [fixed-list criterion](../incidence-joint-switches-01/README.md)
tests whether reading a given set of complete rows and columns suffices
when those external weights are known. It also gives counterexamples
when they do not. This is a result about information, with no runtime
guarantee for choosing the lists.

The [WDBench scope check](../incidence-joint-controls-01/README.md)
found no whole two-sided pattern in 2,658 inputs under a narrow grammar.
It excluded 1,728 inputs as unsupported. The original queries ask for
bindings. These kernel measurements cannot establish a speedup for
them. A separate synthetic suite checked scalar SPARQL semantics
through both stock APIs, using the [control sources](../incidence-joint-controls-source-01/README.md).
The compressed readers above were invoked separately.


## Reproduce the totals

This [collector and source packet](../incidence-joint-source-01/README.md)
defines all nine operations and the measured work. From this result directory
in a checked-out tree run the following. The verifier reconstructs both
encodings and each answer from the degree table and checks the timing
arithmetic. The occupied cells contain no RDF terms. They do reveal
degree correlations by predicate ordinal.

~~~bash
set -euo pipefail
PIN=1ecac8f8ed87a9e1ee476a3b781a7d3c26a25b104588c7efb9da48a93f269b7a
PP=cc00c6453bda1891d027110352d141a6d3f8aa7329b39c5b3cd89bbe95819911
AP=007eadc987bc3924fdde12c9576f27ecf2f20edcd586bb279f5206daa5942ec1
TP=85e7ccef296d29b55f8383e05a2aa2471484c1d7e2158fae4ec6a99c5314a41f
PIN="$PIN" PYTHON=python3.12 bash ../incidence-joint-source-01/verify.sh \
  --evidence "$(pwd -P)/data" --evidence-pin "$PP" \
  --acquire-pin "$AP" --time-pin "$TP"
python3.12 -IBS -Werror results.py
~~~

Before timing, a forward scan and a reverse scan generated byte-identical
cell tables and per-frame scores. The reverse scan uses the inverse slots.
Both rely on the same immutable graph and some shared layout logic.
A third worker computed the entire vector directly. The prior
[degree and Q11 controls](../incidence-margin-01/README.md) anchor all
1,992,292,179,814,548 solutions across predicates. The checks establish
numeric agreement. They cannot authenticate historical machine execution
or recover graph identity from the released cells alone.

[Acquisition processes](data/acquire-process.tsv) ·
[Full sweeps](data/time-calls.tsv) ·
[Process wall and peak memory](data/time-process.tsv) ·
[Reversed comparisons](data/time-paired.tsv) ·
[Wire and answer digests](data/acquire-summary.json)
