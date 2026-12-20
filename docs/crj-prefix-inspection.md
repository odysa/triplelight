# Certifying competitive ratios without exhausting every root

For a batch of bound reachability demands we want the cost of the
cheapest set of retained search prefixes that certifies all demands.
The [complete-profile oracle](crj-theory.md) constructs a threshold for
each direction and, for the meeting model, a staircase for each pair.
Constructing the whole profile of a popular root can require visiting
a large fraction of a billion-triple graph after the measured executor
has already stopped. The verifier below can prove the same optimum with
partial profiles. It can also stop early and report a rigorous interval.

[Verifier](../bench/vldb/crj/prefixes/) · [Public results](../bench/results/crj-prefixes/report.json) ·
[Ordinary attempts](../bench/results/crj-prefixes/original.jsonl) ·
[Expanded traces](../bench/results/crj-prefixes/expanded.jsonl)

## Architecture

```mermaid
flowchart TD
    subgraph Before
      X[Tiny exported relation] --> P[Complete per-root profiles]
      P --> M[Exact staircase cut]
    end
    subgraph After
      D[Immutable predicate reader] --> V[Independent event replay]
      T[Private online transcript] --> V
      V --> R[Inspected prefixes]
      R --> L[Optimistic cut]
      R --> H[Observed cut]
      L --> B{Equal costs?}
      H --> B
      B -->|Yes| C[Exact optimum]
      B -->|No| S[Unseen steps bought by lower cut]
      S -->|Within budget| R
      S -->|Limit| I[Certified interval]
      J[Independent HDT typed bags] --> A[Whole query agreement]
      A --> O[Public ledger]
      C --> O
      I --> O
    end
```

All inspection runs outside the timed worker. A private Rust pipe
reads 128 sorted neighbor IDs at a time using the immutable PSO or
POS permutation. No execution cursor, parent link or decision table is
exported by the reader. A Python implementation of the two unconditional
steps replays the transcript, including every edge, list end, free verdict,
round number, pair order and decision. A fresh traversal then reconstructs
the purchased lengths and first arrivals. Physical pages can contain
lookahead. Only inspected events can enter a certificate. The reader is
independent of the query executor but shares its stored relation.
[Direct HDT checks](crj-workloads.md) verify the whole output separately.

## Partial-profile theorem

Fix adjacency order, orientation and the proof model. A coordinate is a
role and a root. Forward and reverse roles of the same term are distinct.
Write $W$ for the paid work of a successfully replayed paired trace.
Work counts traversed edges and completed lists. Record first arrivals
after at least one edge, including a genuine return to the root. Apply
the same active-domain identity and missing-predicate rules as in the
[base model](crj-theory.md) before constructing the cut.

For each coordinate $i$ start with its measured length $p_i$. If the
destination has arrived, the one-coordinate threshold is its first
arrival rank. If the list of pending vertices is empty and the destination
has never arrived, the threshold is the exhaustion length. In both cases
the threshold is exact. For each still unknown threshold use

$$
  a_i^- = p_i+1, \qquad a_i^+ = W+1 .
$$

For the meeting model also admit every observed pair of positive
first-arrival ranks at a common interior vertex in **both** cuts. Direct
endpoint witnesses are already covered by the axes. Two copies of the
unexpanded seed cannot prove a positive-length return. Remove dominated
points and solve the two exact staircase cuts, obtaining $L$ and $U$.

**Claim.** With unconditional paired replay, the resulting bounds satisfy

$$
  \lceil W/2\rceil \le L \le \mathrm{OPT} \le U \le W.
$$

* The measured vector costs $W$ and already covers every demand with
  observed evidence. Hence the upper cut never needs a coordinate of
  length $W+1$. Removing redundant tails from that cut leaves a feasible
  real purchase.
* Every true proof is observed, or requires at least one unseen event.
  An unseen event extends a coordinate past its inspected length. If its
  direct threshold is unresolved, the optimistic axis covers it at
  $p_i+1$. If the threshold is resolved, that axis already certifies the
  pair at a smaller length. This argument covers unknown interior meetings
  even if neither endpoint is ever expanded further by the online worker.
  Thus every feasible real allocation satisfies the optimistic constraints.
* Every paid round began in an unresolved cell. Its two next events
  were both purchased. The corresponding cell is still false in the
  optimistic diagram because the online prefixes are no longer than
  the inspected ones and every proof inside that box is known. Charge
  one of the two new events in the optimistic optimum to that round.
  The events are disjoint between rounds. This is the same injection
  as in the [corrected paired proof](crj-theory.md).

**Refinement.** If $L<U$, take one optimal lower-cut allocation $x$.
Some $x_i>p_i$, since otherwise all its witnesses would be observed
and feasible for the upper cut. Extend only those coordinates to the
first of exhaustion, the upper bound, the inspection budget, or
$\max(1,2p_i)$. Keep all existing profiles. Newly known evidence can
only weaken the upper constraints. The new lower constraints are at
least as strong as the old ones, by the same unseen-event argument.
A strict gap with no possible progress is an error.

**Cost and termination.** For each selected coordinate the extra work is
at most $\max(1,p_i)\le x_i$. Thus an entire successful refinement
costs at most its preceding $L$ and hence at most the true optimum in
logical event inspections. After $k$ such refinements the additional
work is at most $k\,\mathrm{OPT}$. Excluding an explicit budget stop,
a coordinate that hits the incumbent ceiling can never be selected
again, since later upper bounds cannot rise. Otherwise its positive
length doubles or the coordinate finishes. With $d$ role-roots and
$W>0$, at most $d(1+\lceil\log_2 W\rceil)$ productive passes are needed
before the final comparison. Each length stays at most $W$.
These are worst-case bounds. They neither bound the cost of repeated
cuts or intersections by $W$ nor assert optimal inspection effort.
With $W=0$ the optimum is zero and the ratio is undefined.

A limit on extra events, passes or meeting comparisons leaves the last
certified interval intact. For $L<U$ the implementation gives no exact
ratio. Only a fully replayed paired or meeting trace is eligible. A
truncated trace, unknown policy, missing page, incorrectly typed ID or
mismatched decision fails closed. There is no extension here to discarded
prefixes, evicted cursors, independent pair restarts, global indexes or
cross-root proof transfer.

## Flow validation

The default oracle uses the existing integral solver with an explicit
stack. A separate optional Rust blocking-flow executable accepts only a
numbered network and integer capacities. It returns one unsigned integer
per original arc. The Python verifier checks all capacities, conservation,
source and sink balances, absence of a residual augmenting path and
equality of the cut and flow values. It decodes the allocation, checks
that the bought lengths form prefixes and verifies every staircase.
A wrong or incomplete proposal is an error. The same recovered reachable
source side makes successive refinement choices deterministic.

Tests compare complete and refined costs on all 512 directed graphs on
three vertices, in both orientations, both closure types and both
certificate models. The 4,096 comparisons include free and positive
diagonal cases. Further checks cover interval-only budget exits,
malformed and changed pages, fabricated flow proposals, a residual
augmenting path using a reverse arc, 25 independent small flow networks,
modified traces and changed result ledgers.

## WDBench evidence

The frozen cohort contains the ten observed bound-pair queries on
1,253,567,798 triples. It is a selected diagnostic set. It does not stand
in for the full 2,658-query run. In particular the cap for this separate
check is one million rows and 512 MiB, so that a 709,993-row result can be
compared. Both policies matched the independent HDT bags on every attempt.
The cohort produced 732,075 rows per policy. The worker saw 27,227,058
candidate rows, with 416,443 distinct demands summed over the ten batches.
Ordered demand hashes agree across policies.

The original recorder omitted both traces for query 143. The two
successful answer checks remain in the ledger. A separate instrumented
build increased only private trace limits, from 4,096 pairs and 65,536
events to 524,288 pairs and 1,048,576 events. Both reruns matched the
original events, edges, rounds, candidate counts, role counts and typed
bags. The increased trace capacity raised the recorded peak charge
from 767,916,856 to 861,502,264 bytes on that batch. It has no place
in a latency comparison.

| Model | Paid work | Sum of exact optima | Ratio of sums | Extra inspections | Reader requests |
|---|---:|---:|---:|---:|---:|
| Paired | 668,034 | 410,929 | 1.626 | 253,899 | 128,992 |
| Meeting | 666,578 | 409,593 | 1.627 | 248,274 | 128,944 |

| c2rpqs query | Paired paid / optimum | Meeting paid / optimum | Paired ratio | Meeting ratio |
|---:|---:|---:|---:|---:|
| 123 | 1,692 / 1,009 | 1,684 / 1,009 | 1.677 | 1.669 |
| 124 | 1,092 / 602 | 1,092 / 602 | 1.814 | 1.814 |
| 125 | 3,468 / 2,210 | 3,400 / 2,133 | 1.569 | 1.594 |
| 126 | 978 / 522 | 904 / 488 | 1.874 | 1.852 |
| 127 | 1,756 / 1,007 | 1,748 / 1,007 | 1.744 | 1.736 |
| 129 | 3,460 / 2,206 | 3,396 / 2,129 | 1.568 | 1.595 |
| 132 | 3,468 / 2,210 | 3,400 / 2,133 | 1.569 | 1.594 |
| 133 | 3,508 / 2,234 | 3,438 / 2,155 | 1.570 | 1.595 |
| 143 | 648,254 / 398,750 | 647,158 / 397,758 | 1.626 | 1.627 |
| 234 | 358 / 179 | 358 / 179 | 2.000 | 2.000 |

Query 234 is tight at 358 events versus 179. The large 143 batch alone
contains 413,014 distinct pairs, 8,707 positive. Meeting saved 1,096
events while its own optimum fell by 992. The ratio of sums can therefore
increase while absolute work decreases. In particular the two ratios use
different denominators. The meeting verifier also paid 53,026,703
potential intersection checks over the cohort, counted by the length of
the shorter first-arrival table per comparison. These are offline scans,
separate from the worker's paid events.

| Cut pass for 143 | Paired interval | Meeting interval |
|---:|---:|---:|
| 1 | 325,555–486,180 | 325,011–488,754 |
| 4 | 358,927–476,534 | 356,969–413,221 |
| 7 | 395,946–405,916 | 393,863–404,687 |
| 10 | 398,386–399,696 | 397,335–398,704 |
| 13 | 398,662–398,750 | 397,639–397,758 |
| 15 | 398,750 | 397,758 |

The final expanded inspection took 484.87 seconds in one shared-host
run, with a maximum reported process RSS of 1,854,570,496 bytes.
This is an indication of reproduction cost. It excludes capture and
does not sum concurrent process memory. Neither ratio implies a latency
bound. The results support comparing earlier candidate production and
costs outside traversal before adding more meeting state.

## Related work and limits of the contribution

Optimizing a relaxed problem and evaluating part of its candidate solution
is a familiar strategy. See [LazySP](https://publications.ri.cmu.edu/storage/publications/pub_files/2016/3/paper-lazysp.pdf)
and [query policies for lazy search](https://ijcai.org/proceedings/2019/855).
The [explorable uncertainty literature](https://arxiv.org/abs/2107.00572)
also distinguishes discovering enough information from computing an optimum
after the data are revealed. The specific observation here concerns
rank-constrained prefixes. A single unseen axis step relaxes a whole
family of unobserved **two-coordinate** meetings. The matching finite
upper construction, the charging argument per refinement and the
comparison against the fully enumerated oracle are the claims being
tested. The [covering and flow reductions](crj-related-work.md) have
established precedents.

## Reproduction

Follow the [private input instructions](crj-workloads.md) and use the
bare derived-55-v1 store with the manifest digest in the receipts. Build
the standalone worker in two clean checkouts at
[the original revision](https://github.com/odysa/triplelight/commit/ec899a322e06527b0c5eb5e3514325ed9dff76f0)
and [the private recording revision](https://github.com/odysa/triplelight/commit/bd217ad62b85dc92fa610fbdcbf88bc68384e6a2).
Use Cargo 1.100.0 with locked dependencies and release mode. Keep
the two resulting binaries separate. Set `SOURCE`, `STORE`, `ORIGINAL`, `EXPANDED` and `PRIVATE`
to the pinned checkout of WDBench, disk snapshot, two worker paths
and a private scratch directory. Only the redacted JSONL receipts
belong in the public tree.

```sh
set -eu
umask 077
p=bench/vldb/crj/prefixes
w=bench/vldb/wdbench
cargo build --locked --release --manifest-path "$w/Cargo.toml" --example crj_prefix
reader="$w/target/release/examples/crj_prefix"
rustc --edition=2024 -O "$p/flow.rs" -o "$PRIVATE/flow"
for group in original expanded
do
    bin="$ORIGINAL"
    if test "$group" = expanded
    then
        bin="$EXPANDED"
    fi
    python3 -B -m bench.vldb.crj.prefixes capture "$group" "$SOURCE" "$STORE" "$bin" "$PRIVATE/$group"
    python3 -B -m bench.vldb.crj.prefixes solve "$group" "$SOURCE" "$STORE" "$reader" "$PRIVATE/$group" --flow "$PRIVATE/flow" > "$PRIVATE/$group.jsonl"
done
python3 -B -m bench.vldb.crj.prefixes.report "$PRIVATE"
python3 -B -m unittest discover -s "$p" -t .
python3 -B -m bench.vldb.crj.prefixes.report bench/results/crj-prefixes > "$PRIVATE/checked.json"
cmp "$PRIVATE/checked.json" bench/results/crj-prefixes/report.json
```

The solver also runs without the flow executable. CI regenerates the
public arithmetic and checks the small instances. The public records
contain digests and counters, so independent regeneration of the
large optima requires the private store and traces. A public arithmetic
check alone cannot attest that an unpublished trace came from the graph.
