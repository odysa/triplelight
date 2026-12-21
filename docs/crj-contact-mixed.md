# Retiring a reachability column with different proofs for different rows

A weighted product can retire a column before its traversal finishes
if every unprocessed cell has a positive proof. A single popular
intermediate vertex can provide most of these proofs. A few remaining
rows may be direct reverse hits. Requiring the same kind of proof
throughout the column can leave a quadratic scan on a linear graph.

This experiment follows [streaming and collection](crj-contact-memory.md).
It retains private deterministic positive-length traversals, ordered
disjoint factors, bag multiplicities and the ordinary matched opening.
No control changes a default. With `TL_CRJ=meeting`, choose an
explicit `TL_CRJ_FACTOR` from the table.

| Value | Future domain | Direct row hit | First-edge proof | Credit on early retirement |
|---|---|---|---|---|
| `contact-trim` | None | No | No | None |
| `contact-saturate` | All rows | Yes | No | Addressed by reverse arrival |
| `contact-points` | Active rows | Yes | No | Global |
| `contact-labels` | Active rows | No | Yes | Global |
| `contact-mixed` | Active rows | Yes | Yes | Global |

Trim is the common base. Points and Labels each enable one proof
type on the identical row ordering, cursor and payment mechanism.
Mixed enables both. The earlier Saturate arm isolates the effect of
moving from all rows and explicit reverse-arrival accounting to the
new domain and ledger. That comparison changes multiple ingredients
at once.

## Execution boundary

```mermaid
flowchart LR
  subgraph Before
    A[Opening] --> B[Direct reverse membership]
    B --> C[Outstanding source suffix]
    C --> D[Per-row credits]
  end
  subgraph Grouped
    E[Frozen opening] --> F[Ordered witness groups]
    G[Private search] --> H[Bound membership test]
    H --> I[First uncovered ordinal]
    F --> I
    I --> J{Any unresolved row}
    J -->|Yes| K[Keep resumable]
    J -->|No| L[Add once to future row mass]
    L --> M[Unlink and collect tape]
    L --> N[Credit at each new row]
  end
```

The frozen opening owns first-edge incidence. It arranges credits and
answers whether a particular first edge connects to a given column.
The search layer binds a positive-membership predicate to one cursor.
Only the suffix scheduler sees both interfaces. It cannot advance or
mutate the retained search through that predicate. The initial local
implementation exposed the first-hit vector and reached inside the
search to select a directory. An intermediate revision reversed that
dependency and created a cycle between searches and frozen openings.
Both structural checks failed. The final implementation above passed
the existing structural gate without changing the baseline.

## Proof and costs

Let $m$ ordered rows and $n$ columns have distinct keys on each
shore. All row and column weights are positive. The two shores can
overlap. The matched and extra opening records one first hit $f_i$
for each active row $s_i$. Unopened rows were already paid from the
reverse tapes. A paid empty row cannot reach any target by a
positive-length path. Both kinds of row are outside the remaining
domain. Let $A$ be the set of active row positions and let $R_t$
contain the **positive** discoveries of the column traversal at $t$.
A root is a positive discovery only when reached along an edge.

**Proposition.** After an explicit visit to $(s_i,t)$, a sufficient
condition to close a nonexhausted column is

$$
\forall\, k\in A,\ k>i\quad
   s_k\in R_t \quad\lor\quad f_k=t \quad\lor\quad f_k\in R_t .
$$

The first disjunct is a path from $s_k$ to $t$. The other two use
an actual first edge of $s_k$, optionally followed by a reversed
arrival. All three witnesses have already been paid. In particular,
an identity between source and target without an edge is insufficient.
A future membership decision for this column could never charge
either side once these witnesses exist. Freezing and removing the
column therefore preserves the entire paid-event order. Apply this
argument inductively at each deletion. The two single-proof controls
restrict the disjunction and inherit the same correctness guarantee.

For every distinct first label, order its rows from last to first.
Order the groups by their largest position, also decreasing. Retain
one ordinal in this concatenated sequence for each column. A new
test begins at the saved ordinal.

1. If the position has already been served and is a group head,
   finish the entire scan. All later groups have smaller maxima.
   If it is an interior position, skip the rest of just that group.
2. If the first-edge disjunction holds, skip the rest of this group.
3. If the direct hit holds, advance one position.
4. Otherwise retain the ordinal and return incomplete.

End of sequence certifies the whole future domain. The invariant
before each test is that all earlier ordinals were served or have a
permanent positive proof. Every failed check leaves the first genuinely
unresolved row in the chosen order. Discovery sets grow monotonically
and row deadlines only move forward, so the invariant persists even
when a column is not visited for many rows.

**Bookkeeping bound.** Let $E$ be the number of paid private events
and $V$ the number of explicit visits. Direct advances inject into
distinct reverse discoveries, at most $E$. Each successful group skip
either consumes a distinct reverse label hit, at most $E$, or uses
the column itself as the first label, at most once per column.
A discovery serving both a direct row and a first-edge label is
charged at most twice. Every interior expiry follows at least one
distinct earlier direct advance in that group. A terminal expiry
occurs at most once per column. Each visit contributes at most one
failed combined test. Thus the number of inspected ordinals is at
most $3E + 2n + V$. Each uses at most two positive membership checks
and constant extra work. The directory may charge more than constant
time per membership. The result neither bounds $V$ linearly on every
graph nor claims a speedup per visit.

**Space.** The planner bounds the combined endpoint count by $2^{24}$.
Each credit already occupies 16 bytes on the measured 64-bit platform,
with eight bytes of mass, four of pair count and four previously unused
for alignment. The last word now stores a 24-bit row position, a head
bit and seven payload bits. Across each aligned block of four words,
the payload stores the exclusive group end of the last member.
To jump from an interior position, look for the next head within
the block. If none exists, use that block's payload, or the total
length for the last block. This needs at most three head checks and
one four-word decode, even inside a very long run.

Before any credits have been issued, the mass words hold bucket heads
and links to earlier equal labels. Pair counts temporarily hold
collision chains and interior flags. Each insertion stops at the
first equal label. For a uniformly hashed label, the expected number
of intervening other rows colliding with it is at most one with $m$
buckets, even if other labels occur many times. The construction
therefore takes expected $O(m)$ work under the usual hash assumption.
The seed never determines the final order. A reverse pass emits the
groups, then resets both borrowed fields. No separate row permutation
or per-column bitmap is allocated. Each test plan reserves $4n$ bytes
for its ordinals. Failure to reserve them or freeze witnesses retains
the ordinary linked traversal.

**Bag accounting.** On an early closure, add the column weight
once to a global mass. Count its incidence with the remaining active
rows, excluding the pivot. At the start of each later active row,
add this global mass to its existing credits. The active group and
direct singleton scans cannot credit a removed column again. Ordinary
exhaustion still issues addressed credits only on actual reverse hits.
If the row later exhausts, replace its entire subtotal from its
forward tape, discarding both kinds of credit. This yields one
contribution per reachable key pair times its two factors. No global
addition is necessary when the remaining active count is zero.
All accepted arithmetic stays within the full weighted product bound.


## Separations

All formulas below use the fixed native ID order, one list-end event
per completed posting and positive reachability. Weights change the
reported count but do not change these private event prices.

### Linear graph with a quadratic residual

Take $n\ge4$ sources, one distinguished source $s_0$, $n-2$ ordinary
sources, a final source $z$ and $n$ targets. Ordinary sources point
to $X$. Each of $P,z,X,D$ points to every target. Source zero has
$3n+1$ distinct neighbors, with $D$ fourth and the rest isolated.
Target predecessors occur in order $P,z,X,D$. This uses $8n-1$ edges.

Matching opens every role once. Each target needs three more reverse
events to see $D$ during row zero. The row sees $D$ on the first
such pivot and remains in its first posting throughout. Every
subsequent cell is already true via $X$ or $z$. Total paid work is
$8n$.

* Trim visits $n^2-1$ cells. Only the first target of $z$ has a
  singleton credit.
* Points and Saturate visit $n^2-n$. They can retire each target only
  after the ordinary rows are finished.
* Labels visits $n^2-n+1$. The first target can retire early because
  it is itself the first label of $z$. Every other target fails
  this test on $z$.
* Mixed visits $n$ cells. After each row-zero pivot it can cover all
  ordinary rows by $X$ and $z$ by a direct hit. The modelled peak
  number of live reverse discoveries is $n+3$, including the current
  column before retirement.

**Exact private meeting optimum.** Buy depth four on source zero
and every reverse tape, plus the first event of each ordinary source.
This costs $5n+2$. For a matching lower bound, assign four tokens per
target from disjoint events.

1. Use the reverse arrival at $z$ or the direct target arrival on
   $z$'s forward tape.
2. Use the reverse arrival at $X$ or the direct target arrival of
   one ordinary source.
3. Use the reverse arrival at $P$. If omitted, the reverse prefix
   is empty and all ordinary sources must reach the target themselves.
   There are at least two such sources, so a different ordinary
   arrival is available.
4. Use the reverse arrival at $D$ or source zero's direct arrival
   at this target.

Each ordinary source must also pay its first event or force a
distinct reverse hit of that source after $D$. Finally source zero
pays its first four events or forces every reverse tape to reach
source zero after $D$, providing at least four more distinct events.
The lower bound follows. Transposing graph and roles preserves the
private optimum, even when online visit counts change.

### Dense graph with complementary proofs

Let $n=2a+1\ge5$. Source zero points to every member of a complete
directed $n$-vertex clique, with loops. Its last vertex $D$ points
to every target. Of the remaining sources, $a$ alternating sources
point directly to all targets. The other $a$ point to $X$, which
also points to all targets. Add $a-1$ padding predecessors to each
target. Every reverse tape reaches the direct sources first, then
$X$, the padding and finally $D$ at depth $n$.

The first row reaches $D$ at depth $n$ and remains inside the clique
for the rest of its sweep. Every reverse tape reaches that same depth.
Paid work is $2n^2$. Trim, Points and Saturate make
$n^2-n-a+1$ visits. The common reverse first source and the remaining
direct sources' initial singleton hits account for the skipped cells.
Labels can retire the first target in row zero. After that it must
keep every other target through the last direct source, the
penultimate row. The common reverse first source is already credited
throughout. Thus it makes $n+(n-3)(n-1)=n^2-3n+3$ visits. Mixed
retires each column in row zero, with $n$ visits and $2n-1$ live reverse
discoveries at peak. The private event volume stays quadratic.

Buying $n$ events on every reverse role and on source zero plus
one on every $X$-source attains $n^2+n+a$. A shorter reverse tape
would force source zero to reach its target directly. The first
target arrival there follows all $n$ initial clique arrivals, a
list end, the first $n-1$ clique postings with their ends and all
$n$ internal successors of $D$. That single prefix exceeds the
claimed optimum. Hence every reverse depth is at least $n$.
A missing initial $X$-source event forces a distinct later reverse
arrival. A source-zero prefix shorter than $n$ forces every reverse
tape to go beyond $D$ to an earlier clique member or to source zero.
These charges are disjoint from the $X$-source arrivals. The exact
optimum follows.


## Independent checks

The synthetic model materializes a small graph, sorts adjacency
lists and advances ordinary private BFS queues. On every attempt to
retire a column, it compares the saved ordinal with a fresh scan of
all future active rows. The test suite also enumerates four-position
first-label patterns, including empty rows, aliases and hits of the
target itself, under four revelation orders. Price checks use the
[private prefix min-cut](../bench/vldb/crj/oracle/cut.py) on small
members of both families. Tiny cases additionally use enumeration
when the cut verifier's lattice bound permits it.

All 270 native synthetic attempts across three directory controls are
retained. The independent replay matches 217 complete traces and
53 interrupted prefixes including their exact paid and combined
decision digests. For a refusal it uses the observed number of events
as the stop boundary. This checks the prefix, without predicting
which allocator request would fail. The earlier four-plan pilot's
216 normalized records, including its pressure refusals, are identical
to the corresponding records after adding Points and narrowing
the implementation interfaces.

At $n=127$ in the ordinary hash layout, the sparse graph took
1,016 payments against an optimum of 637. Mixed reduced Trim's
16,128 visits to 127 and the monitored charge from 59,964 to
55,352 bytes. On the dense case it used 32,258 payments against
16,319, reduced visits from 15,940 to 127 and reduced charge from
497,212 to 45,624 bytes. These observations describe row sweeps.
The [full table](../bench/results/crj-contact/mixed/report.md) also
includes the transposes, where the orientation can erase the benefit.

An initially observed peak need not equal the minimum feasible limit.
The limited directory completed the sparse case at 52,535 bytes,
one byte below its previously observed 52,536-byte peak. Its new
peak was 50,488 bytes. That directory can attempt smaller geometric
growth after a refused allocation. Both admitted and refused
outcomes are preserved.

The weighted SPARQL experiment links to the
[earlier independent Compact replay](crj-contact-memory.md#verification-protocol).
Both previous arms reproduce the same answers, graph digests, raw
trace digests and normalized work records as the earlier release.
Every new arm uses the same factors and the same 316 payments across
28 controls, compared with 204 optimum events. We retain equality
relationships in the synthetic traces by renumbering the local
terms separately inside each invocation. For each omitted explicit
decision the verifier confirms an earlier pivot on that column, a
matching first-edge witness already present at that pivot and no
intervening payment at the omitted cell. It then requires byte-for-byte
equality of the normalized event list and exact agreement on every
retained decision.

Both Labels and Mixed omit 16 of the original 72 explicit visits.
Twelve removed visits are followed by exact forward-row replacement.
The other four retain the earlier credit when the opposite column
exhausts. The first audit incorrectly assumed a frame counter on
the test walkers, which emit individual events instead. Its next
version assumed every omitted decision led to row replacement.
Both checks were corrected on the original captures. The final
ledger uses the actual direction of the exhausting cursor.

## Compact graph and adverse cases

Each experiment compares all five plans on the same worker revision.
[The full report](../bench/results/crj-contact/mixed/report.md)
retains every plan on both HTTP and embedded Rust, both sweep
orientations and both degree-panel limits. We report event and visit
totals for the first embedded invocation of each active label.
Each total counts that label once.

* The class panel completed 3,640 of 3,680 invocations. All 40
  failures were memory refusals on `zone-01-star`, an unsupported
  nullable case using the normal fallback. Of the 92 labels, 81
  used these plans in both sweeps. Every plan used 453,686 events
  per sweep. Mixed saved visits on 36 labels in the row sweep
  and 37 in the column sweep. The charged peak rose on 51 of
  81 labels per sweep, with worst Trim-to-Mixed ratios 0.9932
  and 0.9891.
* All 320 invocations completed at each degree-panel limit. Every
  plan used 19,466,634 events per sweep. The entire 194-visit
  saving in either orientation came from `subClassOf-out-in`.
  In the row sweep visits fell from 294,535 to 294,341 while
  peak charge rose from 24,912,752 to 25,075,672 bytes.

| Panel | Sweep | Trim | Saturate | Points | Labels | Mixed |
|---|---|---:|---:|---:|---:|---:|
| Classes | Row | 38,383 | 38,380 | 38,380 | 31,078 | 31,074 |
| Classes | Column | 38,403 | 38,400 | 38,399 | 31,097 | 31,093 |
| Degree | Row | 608,524 | 608,485 | 608,485 | 608,330 | 608,330 |
| Degree | Column | 604,818 | 604,779 | 604,779 | 604,624 | 604,624 |

Labels alone explains all but four of the saved class visits per
sweep and all degree-panel savings. On the transposed synthetic
sparse and dense controls at $n=127$ every plan used 16,128 and
15,940 visits respectively. Mixed increased the ordinary-layout
peak from 49,876 to 50,384 bytes on sparse and from 45,172 to
45,680 on dense. The large gains in the aligned synthetic tests
depend on how witnesses align with the sweep.

The class and degree data describe a compact graph of 299,694 triples.
Workers ran sequentially on a shared development host in fixed order.
Filesystem cache state was uncontrolled. Individual degree workers
incurred between zero and 255 major faults. With 16 requests in
a worker, its p95 and p99 both select the maximum. In the 128 MiB
row sweep Mixed's embedded p99 was 2,102 ms versus 2,395 for Trim.
The HTTP result reversed, 2,344 versus 2,329 ms. The 64 MiB HTTP
median also worsened from 39.5 to 44.8 ms. These timings serve
as diagnostics. The experiment supports no speed, cold-cache
or billion-scale conclusion.
## Reproduction

The archive-only checks use a local Python 3.11+ installation.
They read the prior public evidence in the same checkout.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/mixed
python3 -B -m unittest discover -s "$c" -p 'test_contact_mixed.py'
python3 -B "$c/contact_mixed_report.py" "$p" | cmp - "$p/report.md"
```

The measured source is
[697161c99190a53fdffb76368cc56731a2d75eb4](https://github.com/odysa/triplelight/tree/697161c99190a53fdffb76368cc56731a2d75eb4)
on `codex/vldb-contact-mixed-measured`. Use a fresh directory `WORK`
and separate checkouts for that source (`SRC`), the present study
(`TOOLS` points at its `bench/vldb/crj` directory) and
[the earlier independent oracle](https://github.com/odysa/triplelight/tree/b2f3e2401ad5318c78a604e0b42acd0964bf21df)
(`ORACLE`). Use absolute paths, one worker at a time.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
(
    cd "$SRC"
    for layout in control ordered limited; do
        if [ "$layout" = control ]; then
            unset TL_CRJ_FRONTIER
            export TL_CRJ_FRAME=control
        else
            export TL_CRJ_FRONTIER="$layout" TL_CRJ_FRAME=carry
        fi
        TL_CRJ_FRAME_ORDER=1 cargo +1.100.0 test --locked -p triplelight-exec --lib -- \
            path::crj::rectangle::tests::contact::mixed:: --test-threads 1 --nocapture \
            > "$WORK/$layout.log" 2>&1
    done
    unset TL_CRJ_FRAME TL_CRJ_FRONTIER
    cargo +1.100.0 test --locked --features server,async --test query paths::weighted::
)
python3 -B "$TOOLS/contact_mixed_units.py" "$WORK/units.json.gz" --capture \
    "$WORK/control.log" "$WORK/ordered.log" "$WORK/limited.log"
```

Set `QUERY` to the final Cargo test executable, `PROFILE` to its
debug profile directory and `LIBRARY` to its matching triplelight
rlib. The capture exports synthetic data only.

```sh
export SRC WORK QUERY PROFILE LIBRARY
(
    cd "$ORACLE"
    python3 -B - <<'PY'
import os
from pathlib import Path
from bench.vldb.crj.rectangle_proof.capture_weighted import capture
src, work, query, profile, library = (
    Path(os.environ[k]) for k in ("SRC","WORK","QUERY","PROFILE","LIBRARY")
)
for mode in ("trim","saturate","points","labels","mixed"):
    capture(src, work/mode, query, profile, library, "contact-"+mode)
PY
)
python3 -B "$TOOLS/contact_mixed_weighted.py" "$WORK/weighted.json.gz" --capture \
    "$WORK/trim" "$WORK/saturate" "$WORK/points" "$WORK/labels" "$WORK/mixed"
```

For the real-graph panel follow the
[prior acquisition and worker instructions](crj-contact-memory.md#reproduction),
using the new `SRC`, the identical frozen inputs and a separate copy
of the compact store. Keep downloaded data and unnormalized
measurements private. The source is
[YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5) by the YAGO
team at Télécom Paris, licensed under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
See [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

```sh
mkdir "$WORK/real"
for stage in classes 64 128; do
    python3 -B "$TOOLS/contact_mixed.py" "$WORK/real" \
        --stage "$stage" --release "$WORK/release" --inputs "$WORK/inputs"
done
python3 -B "$TOOLS/contact_mixed.py" "$WORK/real"
```
