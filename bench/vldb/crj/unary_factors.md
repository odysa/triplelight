# Evaluating a path as a multiplicity on a bound column

A BGP already binds one endpoint. The other endpoint is a constant.
Every compatible path witness therefore adds a copy of the existing
mapping. This experiment asks whether a shared unary factor can compute
that number before the BGP constructs its answer.

```mermaid
flowchart LR
  subgraph Before
    A[BGP] --> B[Bound rows]
    B --> C[Evaluate compound path for each binding]
    C --> D[Enumerate witnesses and match the anchor]
    A --> E[Unary closure membership during production]
    E --> F[Proof state includes tested sources]
  end
  subgraph After
    H[Reverse closure over possible intermediate IDs] --> I[Evaluate a weight per bound ID]
    J[BGP candidate] --> I
    T[Short branches without closure] --> U[Sorted source IDs repeated per witness]
    U --> V[Seek surviving source postings]
    V --> L
    I --> K[Keep positive bindings in producer order]
    K --> L[Replay the weight at each complete binding]
    L --> M[Projection and slice]
  end
```

## Shape and policy

`TL_FACTOR_PATH=tail` enables a single `*`, `+` or `?` after one BGP
triple or a connected pair. `TL_FACTOR_PATH=bag` enables a top-level
alternative with a fixed endpoint after one or two BGP triples.
`point` enables the same alternative shapes with the sparse reverse
access disabled. `both` enables tail and bag. An
absent or unrecognized setting leaves the earlier route intact.
`TL_CRJ_SELECT=bound` independently controls the BGP producer.
The policy is read once per process.

Require an empty singleton input, no RDF triple-term patterns, one
syntactically fixed endpoint and another endpoint produced by the BGP.
Keep the earlier star and support access paths when they succeed. A
nested sequence may supply one prefix link per branch. A prefix can
distribute an alternative of links, including repetitions. A terminal
is a link or a closure over directed links. All closure branches must
use the same directed step relation in the same compiled order.
The compiler permits at most eight branches, eight distinct directed
links in a closure and 64 visits to branch or prefix syntax nodes.
A larger or unsupported expression returns to ordinary evaluation.

## Correctness

The rules follow [SPARQL 1.1 §18.4](https://www.w3.org/TR/sparql11-query/).
Orient the path from a bound BGP key $x$ to its anchor $t$. Inversion
swaps the order of sequence operands and reverses their directions.
Let $R$ be the union of the directed links inside a closure.

* A direct edge has weight one exactly when its triple is present.
* An alternative contributes the sum of its branch weights. Two
  identical alternatives can contribute two copies.
* A sequence with a first link contributes the sum of the suffix
  weights over that link's neighbors. Each intermediate binding
  contributes separately. A repeated prefix arm also repeats its
  witnesses.
* A closure contributes a Boolean. Multiple walks to the anchor
  witness one match. A zero-or-one step admits equality or a direct
  edge. A star admits equality or a nonempty walk. A plus requires
  a nonempty walk, including a cycle when $x=t$.

Define $I$ as the IDs with at least one incoming $R$ edge. Build
$H$ by seeding $t$, then adding predecessors in $I$ of every newly
inserted ID. Ordered seeks intersect each predecessor list with $I$.
Every inserted ID has a walk to the target. Conversely, take any
$y$ in $I$ with such a walk. Every vertex after $y$ on that walk also
has an incoming edge, so induction backwards along the walk inserts
$y$. Thus $H$ contains exactly the anchor and the members of $I$
reaching the anchor.

For any source $x$, positive reachability is equivalent to the
intersection of its outgoing neighbors with $H$ being nonempty.
Every first step lands in $I$. Conversely, any hit supplies a first
step and a suffix walk. A stored $x$ different from $t$ already has
a positive proof. The seeded $t$ must still take a real step for
plus. This test also handles empty links, cycles, self-loops and
overlapping inverse alternatives.

A complete BGP row with weight $w$ appears $w$ consecutive times.
The positive-support test can occur earlier because later joins
cannot change the bound key. Multiplicity is applied only to complete
rows. Applying it to prefixes would interleave extensions differently.
The BGP itself retains all private or projected-away witnesses.
A memo hit requires equality of the entire term ID. A collision only
forces recomputation.

## Sparse reverse access for short alternatives

If all terminals are directed edges, reverse each branch starting at
the anchor. Retain a source ID once for each witness. For the branch
$x$ to $y$ to $t$, each $y$ in the inverse list of $t$ visits every
$x$ in its own inverse list exactly once. Conversely, every emitted
$x$ identifies a valid pair of edges in that branch. Sorting this
multiset and counting equal runs therefore gives the same weights as
summing branches one source at a time. A direct branch requires one
inverse list. No object labels, predicates or dataset IDs are special.

The sparse producer requires a BGP edge with this source as subject,
a fixed predicate and an independent object variable. At most one
other BGP triple can bind a separate variable against two constants.
There must be no statistics or wide-table selection. For this shape
the ordinary first pattern is chosen from the two unfiltered counts,
compared as floating estimates with ties in syntactic order. There is
only one remaining choice. Seek the selected subjects in ascending ID
order and read each subject's objects in ascending order. This is the
original predicate-subject-object posting order with zero-weight
subjects removed. A disconnected unary list is nested on its original
side, even if the filtered edge becomes smaller. Repeat the weight at
each complete row. Tests check both tie orders, an empty side and a
side larger or smaller than the full predicate.

## Resource limits

The reverse traversal permits at most 131,072 retained keys, at most
one key per 192 available budget bytes and at most 1,048,576 index
seek calls for support discovery. A single logical probe can seek all
the directed links. Queue growth charges 64 bytes per slot for the
queue and hash table, with both capacities held during replacement.
After discovery, drop the hash table, sort the queue and retain only
its ID capacity. A bounded direct-mapped cache holds at most 2,048
source weights. There are at most eight summands of at most one
posting each, so an unsigned 128-bit value covers all weights for
64-bit IDs. Emitting the actual answer still costs one row per copy.

The traversal bounds apply only to discovering $H$. A first-hop
probe may still read many neighbors. Computing all of $H$ can be
wasteful for a few sources, especially when they are disconnected
from a large reverse component. Query reservations exclude shared
storage caches and reader-internal allocations. They cannot establish
a process memory or latency improvement.

For a broad predicate of size $N$, the sparse producer allows
$K = \min(\lfloor N/32\rfloor,131072,\lfloor B/192\rfloor)$,
where $B$ is the remaining byte allowance. It requires $K$ at least
four and limits both visited final-link neighbors and retained source
occurrences to $K$ each. It admits at most 262,144 selected edge rows
and 262,144 expanded output rows. A refusal drops the temporary ID,
hit and companion buffers before attempting the ordinary point
evaluator. All staged vectors are charged before growth.

A declined support build or answer reservation discards all staged
vectors before the existing dispatch resumes. If the BGP itself hits
the query limit with a proof table live, catch only its resource stop,
release the table and return to ordinary evaluation. Cancellation,
deadline and storage failures always propagate. No partial rows
escape the operator. A fallback may duplicate work.

## Diagnostic cases

The [historical ID panel](../../results/vldb-wave75/sweep7-ids.json)
records a timeout for `c2rpqs/526` and a memory limit for `c2rpqs/464`.
Their alternative expressions motivate weighted sequence evaluation.
The [guarded panel](guarded_pair.md) supplies a separate memory
diagnostic on `c2rpqs/272` and `paths/213`. Each is a training case.
The first has a closure on the subject of an incoming join edge. The
second has two private sequence variables before a positive closure.
No historical timeout or budget limit establishes an answer size.

## Preregistered local check

Use the same runtime-probe embedded-ID binary for every attempt, a
fresh worker and local disk snapshot per attempt, two Rayon threads,
1,024 MiB cache, 60 seconds per query and a 75-second supervisor.
Hold `TL_CRJ_SELECT=bound` fixed. Compare unset and `both` in order,
then reverse their order in the second replicate of each cell.
Add `point` between them for 464. Use 100,000 rows and 32 MiB
unless marked wide, which permits 2,000,000 rows and 256 MiB.
These are diagnostic limits. A capped answer stays capped even
when a separate wide run succeeds.

| Case | Query budget in MiB | Role |
| --- | --- | --- |
| c2rpqs/464 | 1024 | Sparse inverse access and point ablation |
| c2rpqs/526 | 1024 | Mixed positive closure and sequence |
| c2rpqs/526 wide | 1024 | Complete bag with a single blank cell |
| c2rpqs/272 | 1024, 16, 4 | Reverse proof reuse |
| paths/213 | 1024, 1 | Two-edge private sequence |
| paths/510 | 1024 | Single-edge private sequence |

All 38 attempts are planned before opening the store. Keep every
timeout, oversized result and resource refusal. Check complete typed
bags against the independent HDT traversal for 464 and 526, and Jena
for the remaining three cases. For 526 the independent solution has
exactly one blank cell. Require that property and rename its label to
`b0` before the unordered typed comparison. Compare raw ordered body
hashes separately for successful replicates. The order check concerns
this physical implementation. A SELECT without ORDER BY has no
portable order guarantee.

The scope is one shared host and five known training queries. Record
logical reservations, cleanup, output status and operator counters.
Elapsed time and process memory comparisons are outside this check.

### Reproduction

The driver checks the graph manifest, query bytes, HDT reference
checksum and projection, and three archived ordered control hashes.
Use the source revision recorded in the receipt. The reference
file is `bench/results/wdbench-hdt-tail/answers.json` from the independent
verifier. Output includes a metadata line and one aggregate record
per attempt. `verify` rejects missing attempts and unverified statuses.

```sh
cargo test --locked -p triplelight-exec --lib -- path::sequence::unary weighted_path_switches
python3 -B -m unittest bench.vldb.crj.test_unary_factors
cargo build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
  --bin wdbench-ids --features runtime-probe --target-dir "$PWD/target"
python3 -B -m bench.vldb.crj.unary_factors capture \
  "$UPSTREAM" "$STORE" "$PWD/target/release/wdbench-ids" \
  "$HDT_ANSWERS" "$PRIVATE" --revision "$(git rev-parse HEAD)"
python3 -B -m bench.vldb.crj.unary_factors verify \
  "$PRIVATE/runs.jsonl" --hdt-answers "$HDT_ANSWERS"
```

The private directory must be new. Only the validated aggregate
JSONL can be used for reporting. Logs, stderr and temporary bodies
remain private. Worker phase times are excluded from the receipt.
