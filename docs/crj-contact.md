# First contacts and sparse exceptions in weighted reachability

This experimental scalar operator consumes two independent endpoint
factors for one known predicate under positive closure. A source
multiplicity $a_s$ and target multiplicity $b_t$ contribute $a_s b_t$
exactly when a nonempty walk exists. Multiple walks to the same target
provide just one witness. Every product has distinct IDs within each
factor. The same ID can occur on both sides, where `+` still requires
a cycle. Nullable paths, correlated factors and distinct aggregates
retain their original evaluation.

## Architecture

```mermaid
flowchart LR
  subgraph Before
    A[Weighted endpoint factors] --> B[Individual cells or exterior label retirement]
    B --> C[Forward and reverse private BFS]
    C --> D[Bag count]
  end
  subgraph After
    E[Same weighted factors] --> F[One paired step per matching edge]
    F --> G[Probe unmatched roots with one-sided reservations]
    G --> H{First-arrival coverage}
    H -->|complete| I[Credit disjoint masses]
    H -->|incomplete| J{Optional group index fits}
    J -->|yes| K[Visit only first-contact exceptions]
    J -->|no| L[Stream all cells]
    K --> M[Resume the same private cursors]
    L --> M
    M --> I
  end
```

Use `TL_CRJ=meeting` and `TL_CRJ_SWEEP=row`, `column` or `auto`.
After the physical sweep decision the larger factor supplies logical
rows. A tie keeps the first oriented factor as rows. Reversal changes
both the endpoint roles and physical access. Receipts retain the
post-sweep direction and the separate `contact_transposed` bit. The
scheduler operates on borrowed keys, multiplicities and rank maps.

| `TL_CRJ_FACTOR` | Opening | On a certificate miss |
| --- | --- | --- |
| `cells` | Ordinary meeting | Resolve individual cells |
| `contact` | Fixed sample of first reverse labels | Retain all prefixes and scan cells |
| `contact-live` | First currently undecided column | Retain all prefixes and scan cells |
| `contact-groups` | Same live opening | Skip disjoint first-contact groups |

The contact plans require the forced meeting configuration and decline
a forced strip size. No plan changes the default. A completed
`contact=meeting` receipt means a retained continuation. The original
ordinary evaluator is used only after an outer refusal, with
`fallback=true` and no published partial count. Search allocations,
the endpoint reservation, tracing and any exception index compete
for one query budget. Denial of the optional index alone sets
`contact_index_declined` and keeps the streaming continuation.

## Certificates

Let $m \ge n$ be distinct row and column counts. Each matching edge
opens two fresh roots for one logical event each. This covers all
columns without materializing any demand graph. Write $f_s$ and $r_t$
for immutable first neighbors. Empty first lists certify an entire
negative row or column. Keep nonempty columns in a frequency table by
$r_t$. First contacts prove a live cell if

$$
r_t=s \quad\lor\quad r_t=f_s \quad\lor\quad t=f_s.
$$

These are respectively a direct reverse arrival, a common middle
vertex and a direct forward arrival. A self-loop with $s=f_s$ uses
one frequency bucket. The single column $t=f_s$ contributes separately
only when its reverse label is present and outside those buckets.
Comparing the disjoint count with the live column count tests the whole
row in expected constant time. A fully covered live row contributes
its mass times the sum of live column masses.

The sampled opening considers the first column in each of the first
two distinct reverse groups. At most one group is disqualified by the
row ID under `+`. If neither group qualifies, every nonempty column
already reached this row directly. If an initially eligible anchor
became decided after other probes, that decision alone does not cover
the row. The sampled certificate declines.

The live opening scans the ordered list of unexhausted reverse roles.
For an untouched row it skips existing direct hits and unlinks exhausted
roles. Each hit is a distinct earlier reverse discovery for this row
and column, and each unlink occurs once. If no eligible column remains,
the entire row is decided by reverse searches. Its positive mass is
obtained by one pass over distinct reverse arrivals filtered to
unopened rows, including arrivals on exhausted cursors. Empty forward
rows opened by a failed probe contribute zero.

### Reservations and retained continuation

A successful single row probe at a previously undecided pair $(s,t)$
reserves the first future discovery of $s$ on reverse tape $t$. A
feasible solution omitting the row must buy precisely that direct hit
or a longer reverse prefix. No other row can reserve the same key.
When the anchor reaches this key, the scheduler consumes the credit
without buying a paired row event.

A failed extra must still buy one unreserved anchor event. An allocation
omitting the row must reach its ID directly for a positive answer or
reach exhaustion for a negative answer. Neither token is prepaid for
a different row. Thus this allocation must contain the next unreserved
anchor event. Intervening prepaid hits are consumed exactly once. The
last list marker can never have a credit.

Each ordinary unresolved paired step requires at least one next token
from any feasible offline allocation. Together with the two previous
cases, these are disjoint groups of at most two tokens and account for
all purchases and outstanding reservations. This proves a factor of
two against retained deterministic private prefix cost for direct,
exhaustion and arbitrary meeting witnesses. The argument is independent
of demand order and factor weights. It does not bound wall time, shared
physical reads, preprocessing, evictions or a restarted ordinary query.

### Partial coverage

On a miss, the optional index links live columns by their original
$r_t$ in order of first appearance, with stable order within a group.
For each opened nonempty row, credit the $s$ and $f_s$ groups by their
total masses. Credit the remaining singleton $t=f_s$ separately, if
present. Only the other columns enter the retained solver. The usual
meeting test can then exploit later progress on either tape.

Let $U$ count these immutable first-contact exceptions. This can exceed
the number of undecided pairs after extra probes. Every group visited
by the selector either contains at least one exception or is one of at
most three excluded groups. Therefore enumeration costs expected
$O(m+n+P+U)$, with $P$ prelude events and expected constant-time
hash operations. The bound excludes the retained solver's intersection
and advancement costs on exceptions. Auxiliary storage is $O(m+n)$
in addition to retained traversal state. On a worst-case product
$U=mn$. No algorithmic speedup follows in that regime.

A contact miss preserves the original negative and positive certificates
and the future obligations. The reserved role always advances before
its partner in residual rounds. The logical counter identity
`events + contact_reserved + contact_redeemed = 2 × rounds` applies
to completed plans, including mixed results. An event is one neighbor
or a single list end. A group credit is never a traversal event.

## Exact offline checks for the generators

All optima below assume deterministic breadth-first tapes, a separate
tape for each root and orientation, and all common discoveries as legal
meetings. A tape emits every neighbor in order, then one end per list.
Preprocessing and groups are free in this event model. The proof
compares against the cheapest prefixes that certify every demanded
cell, even when only a scalar is returned. An algorithm allowed to
infer a total without justifying the individual signs can have a
different objective.

For a complete positive rectangle sharing an exterior hub $H$, all
first arrivals coincide. Opening all $m+n$ roles once suffices. To
lower-bound cost, mark the first event for every opened role. For
each omitted role, its endpoint has to appear directly on an opposite
tape to certify even one incident cell. This is a later event because
the first arrival is exterior. Mark such an event for each omitted
role. Distinct omitted IDs yield distinct marks, so $m+n$ is exact.

The following square variations use $n$ sources and $n$ targets.

* **Empty source.** Ordinary sources still require $2n-1$ marks with
  the targets. One more list end certifies all negatives. Omitting
  that end requires exhausting all reverse tapes, which costs more.
* **Gap.** One source $s^*$ leads to a separate sink $x$. Its full
  tape costs three events. All other roles need $2n-1$ ordinary marks.
  Without that tape every reverse tape must exhaust at $2n+1$ events
  each. Thus the optimum is $2n+2$.
* **Detour.** Add $x \to H$ to the gap. Event three on $s^*$ reaches
  $H$ and meets every first reverse arrival. If the tape stops earlier,
  each reverse tape must reach $x$ or $s^*$ at cost at least three.
  Since $3n \ge 2n+2$ for $n \ge 2$, the same optimum holds.
* **Direct outlier.** Source $s^*$ links directly to every target.
  Every reverse tape sees $H$ first. Each outlier pair needs its own
  direct event, disjoint from the $2n-1$ marks for ordinary sources
  and all targets. Buy the ordinary first contacts and the $n$ direct
  forward arrivals at $s^*$ for exactly $3n-1$.
* **Overlapping hub.** $H$ itself belongs to both factors. The only
  missing path is $H \to^+ H$. Certifying that absence requires fully
  exhausting one of the hub tapes at cost $2n-1$. A perfect matching
  of the peripheral factors requires two events per disjoint pair,
  since either first event alone reaches only $H$. All peripheral
  first events together with one full hub tape achieve $4n-3$.
  If meetings are disallowed, each of the $(n-1)^2$ peripheral pairs
  needs a distinct direct event. Before those direct events at least
  $n-1$ peripheral roles must each consume two prefix events. One
  full hub role plus every peripheral forward role through its last
  target attains the resulting $n^2+2n-2$ bound.

The 7 × 1 mixed instance has six isolated sources and a single positive
via $H$. Reverse exhaustion costs five. Otherwise all six isolates must
be opened. The 102 × 1 trap has one unreachable row leading to a chain.
That negative requires either 103 edges and 104 ends on the row or 102
edges and 103 ends on the reverse column. The latter resolves everything
for 205. Grouped contacts buy 410, redeeming all 100 reservations.
Both shapes attain the factor of two.

The proof uses the classical covering argument in
[the theory note](crj-theory.md). The specific question here is how
to exploit first arrivals and scalar factor masses while preserving
a competitive continuation on arbitrary exceptions. Matching and
meeting on their own are established ideas. See
[related work](crj-related-work.md) for the broader claim boundary.

## Native disk diagnostics

The [full tables](../bench/results/crj-contact/report.md) are derived
from [all 760 attempts](../bench/results/crj-contact/ledger.json.gz).
They cover 16 deterministic graphs and 19 physical stores. Every
attempt returned the independently expected typed integer and one
accepted rectangle. The workload uses the same weighted query on
both surfaces.

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:k> <urn:A> . ?s <urn:owner> ?u .
  ?t <urn:k> <urn:B> . ?t <urn:tag> ?v .
  ?s <urn:edge>+ ?t .
}
```

The ten smaller cases include meeting over individual cells, the
minimum-root cover, ordinary exterior-hub retirement, matching-first
retirement and all three contact plans. On the two larger common-hub
cases we compare the two retirement controls against the three contact
plans. On the other four large cases we test only grouped contacts.
No timing comparison with an omitted plan is implied. The hub and
matching control logs use an exterior-pivot strategy after activation.
Their factor `bulk` field counts witness mass. Contact `bulk` counts
distinct cells. For contacts the explicit and bulk counts always
sum to the number of distinct source-target combinations.

Every configuration starts a fresh worker in each of embedded Rust
and HTTP mode, then issues the same query twice, for both physical
sweeps. Every worker first checks the store cardinality. The first
and repeated requests capture process state after startup. The OS
page cache is uncontrolled. These shared-host diagnostics preserve
all recorded clocks but support no latency or throughput claim. The
query limit is 15 seconds with a three-second supervisor allowance,
128 MiB for the query and 32 MiB for the store cache. Peak charges
include the operator's reservation and search work. They exclude
other process memory.

### Interpretation and negative results

* The 32,768 × 4 hub requires 32,772 events under contacts, versus
  65,536 for matching-first. The balanced 32,768 × 32,768 hub ties
  matching-first at 65,536, while contacts inspect zero explicit
  cells. Its weighted result is 6,442,156,035.
* The 127 × 127 overlap demonstrates a separation between certifying
  pairs and visiting them. Both contact openings with streaming
  continuation visit all 16,129 cells. Grouped contacts visit only
  the failed hub diagonal. Each policy still buys 758 events. The
  group index raises the peak charge from 95,232 to 107,936 bytes.
* An isolated source, a disconnected branch and a detour give
  different sign patterns. The latter two each leave 32,768 explicit
  cells in the large square and take 65,540 events against 65,538
  optimal. On the small direct outlier the contact plans consume
  506 events versus 504 for matching-first. A dense exception set
  can spend extra memory and time without reducing traversal work.
* The 32,768 × 32,768 overlapping hub contains 1,073,741,824 distinct
  cells and just 294,910 input triples. One explicit negative leaves
  a weighted count of 6,442,450,938. All four layouts and all three
  cursor plans consume 196,604 events, including 131,068 edges.
  Carrying a frame reduces seeks from 196,604 to 131,326. Adding
  projection under V6 with shared POS gives 126 local gap and 126
  shared projections with no declined projections. This changes
  physical decoding while retaining the same seek count as carry.
  The V6 shared base occupies 918,387 bytes versus 2,250,844 for
  V5 on this constructed graph. The result depends on the unusually
  regular endpoint and edge runs.

These are billion-cell products on synthetic bases of at most
294,910 triples. For billion-triple workload behavior see the separate
[corpus experiments](crj-corpus.md). The first version of the
post-capture checker incorrectly expected the hub controls to retain
their initial `paired` label. The verifier now checks the actual
`hub` strategy after the first pivot. The full original attempt stream
was rechecked unchanged.

## Reproduction

Run the offline checks from the repository root. The tests independently
evaluate the small graph bags using nonempty transitive closures.
The ledger verifier checks the complete attempt order, regenerated
graph hashes, typed scalar, accepted physical direction, purchase
identities, bounds and cross-surface agreement. The published report
also pins the exact compressed receipt and worker tree.

```sh
p=bench/results/crj-contact
python3 -B -m unittest discover -s bench/vldb/crj -p test_contact_demo.py
python3 -B bench/vldb/crj/contact_demo.py verify "$p/ledger.json.gz"
python3 -B bench/vldb/crj/contact_report.py "$p/ledger.json.gz" | cmp - "$p/report.md"
```

For a new capture, use a fresh worktree of the recorded source.
The ledger includes toolchain and executable hashes. Compiling on
a different host need not reproduce those binaries byte for byte.

```sh
W=$(mktemp -d)
B="$W/bin"
mkdir "$B"
git worktree add --detach "$W/source" 1d9bef9b39bba6e0b33e040b4c4f2b7d94e40cd7
(
  set -eu
  cd "$W/source"
  export CARGO_TARGET_DIR="$W/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
  export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
  git rev-parse HEAD > "$B/revision"
  git rev-parse 'HEAD^{tree}' > "$B/tree"
  rustc +1.100.0 -Vv > "$B/toolchain"
  cargo +1.100.0 build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features spool --bin crj-graph --bin wdbench-ids
  cargo +1.100.0 build --locked --release --features server --bin triplelight
  cp "$W/target/release/wdbench-ids" "$W/target/release/triplelight" "$B"
)
python3 -B bench/vldb/crj/contact_demo.py capture "$B" "$W/raw"
python3 -B bench/vldb/crj/contact_demo.py pack "$W/raw" "$W/run.json.gz"
python3 -B bench/vldb/crj/contact_demo.py verify "$W/run.json.gz"
```

For a small smoke check use `capture "$B" "$W/smoke" --cases tall mixed trap`.
Packing and the full verifier expect the entire matrix. The fresh-run
verifier lists all worker statuses. Preserve the raw directory and any
failed runs along with the final results.

## Follow-up ablation under memory pressure

The first grouped index reserves a record for every column, a new
label map and one link per column. Yet the opening histogram already
observes every first label in order. Revision
`8bfd6a8ee368277f509eab559982a68c02105845` stores a 32-bit
first-appearance ordinal alongside each 32-bit frequency. The parent
bounds both factors together by $2^{24}$ keys. A second map is
unnecessary. Only the forced grouped plan builds this residual index.

```mermaid
flowchart LR
  subgraph Before
    A[Histogram] --> B[Second label map and per-column links]
    B --> C[Both allocations retained through continuation]
  end
  subgraph After
    D[Histogram with stable ordinals] --> E[Observe nonempty runs]
    E --> F{Optional construction fits}
    F -->|yes| G[Per-label records with ranges or links]
    G --> H[Drop histogram and transfer its reserved payload]
    F -->|no| I[Stream all cells]
    H --> J[Retained cursors]
    I --> J
  end
```

Let $g$ be distinct first labels on $n$ columns and $r$ the number
of maximal nonempty runs with one common label. Empty columns break
a run. The reservation in bytes changes from $512+96n$ to

$$
512+24g+\min(4n,12r).
$$

Each range stores its inclusive endpoints and a link. Every group
retains its first-appearance position, total mass and column order.
The scan to choose an encoding is linear in $n$. Both alternatives
enumerate precisely the original exceptions. Thus fixed cursors buy
the same logical events when both index versions are admitted.

During construction both structures coexist. Only after the histogram
drops does the budget transfer the smaller of the new charge and
the reserved payload of its first IDs and map entries. An early
prototype skipped this transfer and failed at event 131 of 132 for
a 64 × 64 gap at a 47,616-byte cap. The index fit but displaced
the next arrival allocation. The corrected version completes at
the same cap. At 8 × 8 and 8,192 bytes it still declines the index
and streams all cells. The [preflight record](../bench/results/crj-contact/pressure/preflight.json)
preserves the unsuccessful prototype and four early baseline timeouts
separately from the paired experiment. No cap guarantees admission
of all later traversal growth.

### Two-version diagnostic

The [pressure tables](../bench/results/crj-contact/pressure/report.md)
summarize [all 640 attempts](../bench/results/crj-contact/pressure/ledger.json.gz).
Each generated base uses the first release writer with V6 and shared
POS. Both builds read that same base. For each reader, sweep, surface
and cap we alternate build order by the parity of the four panel
indices. First and repeated queries share a worker. The limit is two
seconds with a three-second supervisor allowance. The high cap is
128 MiB. The lower cap is 24 MiB for the 32,768-ID cases and 1 MiB
otherwise. The overlap gets a second, projected reader arm.

In the 272 completed pairs all edge and event counts agree. The
ranges build also completed 48 attempts whose earlier counterparts
timed out at 24 MiB. None of the timeouts emitted a final dispatch,
so their exact reason for exceeding the deadline remains unresolved.
The lower caps were chosen to exercise allocation boundaries, with
pilot results visible before the paired run. These counts describe
one local stress diagnostic, with no claim of independent replication
or an estimate of timeout frequency in another workload.

At 1 MiB both versions completed all 1,200 × 1,200 cases. The earlier
index was explicitly declined in 16 attempts, leaving 1,440,000
individual checks each. The new gaps required 1,200 explicit checks
and the interleaved cases 8,400. At 128 MiB the 32,768 × 32,768
overlap reached a peak operator charge of 23,857,664 bytes compared
with 27,003,904 before. This is a reduction in charged memory. RSS
and allocator fragmentation are outside the measurement.

The interleaved generator replaces seven ordinary $H \to t_j$ edges
with $x_j \to t_j$ for $j=in/8$ and $1 \le i \le 7$. Each $x_j$
is a distinct isolated predecessor. For $k=7$ this leaves $kn$
first-contact exceptions, all negative. The common-hub part needs
$2n-k$ ordinary marks. Exhausting the $k$ private reverse tapes takes
$3k$ more events. If any is omitted, every forward tape must exhaust.
Each needs at least three events, so for these sizes the optimum is
$2n+2k$. The grouped solver buys $2n+4k$, or 65,564 at $n=32,768$,
against 65,550 optimal.

### Reproduce the pressure comparison

For the exact local builds repeat the preceding worker build in
separate directories at `1d9bef9b39bba6e0b33e040b4c4f2b7d94e40cd7`
and `8bfd6a8ee368277f509eab559982a68c02105845`. Set `LINKS`
and `RANGES` to their binary directories including the three
provenance files. A fresh run uses the ordinary verifier.

```sh
D=$(mktemp -d)
python3 -B bench/vldb/crj/contact_pressure.py capture "$LINKS" "$RANGES" "$D/raw"
python3 -B bench/vldb/crj/contact_pressure.py pack "$D/raw" "$D/run.json.gz"
python3 -B bench/vldb/crj/contact_pressure.py verify "$D/run.json.gz"
```

Offline checks include an independent bag calculation for the two
1,200-ID cases and exact comparisons of 136 repeated first-release
observations against the preceding 760-attempt panel.

```sh
p=bench/results/crj-contact/pressure
python3 -B -m unittest discover -s bench/vldb/crj -p 'test_contact*.py'
python3 -B bench/vldb/crj/contact_pressure_report.py "$p/ledger.json.gz" | cmp - "$p/report.md"
```
