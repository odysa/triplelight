# Closed tail bounds for selective compressed reads

## Claim and position

Common range pruning has substantial prior art. For example,
[DuckDB's join filter pushdown](https://duckdb.org/2024/11/14/optimizers)
uses the minimum and maximum keys from a hash build to bound a probe.
[Demaine, López-Ortiz and Munro, SODA 2000](https://erikdemaine.org/papers/SODA2000/)
study adaptive proofs for operations on sorted sets. The experiment
here asks a narrower question. Can two already checked values from each
RDF restriction simultaneously bound candidate bits, the number of
physical frames and **whether the two reader lifetimes have to overlap**?
No claim of priority or comparison-optimality is made.

```mermaid
flowchart LR
  subgraph Earlier
    K[Exact prefix ranks] --> L[Charge full prefix buffers and mask slots]
    L --> M[Read source frames]
    M --> N[Probe targets in sorted order]
  end
  subgraph Optional
    A[Exact prefix ranks] --> B{All endpoints resident or fenced}
    B -->|Missing| K
    B -->|Available| C[Intersect closed intervals]
    C -->|Empty| Z[Checked zero result]
    C -->|Nonempty| D[Restrict physical owner frames]
    D --> E[Bound occupied words]
    E --> F{One batch fits}
    F -->|Yes| G[Release source before targets]
    F -->|No| H[Keep rolling admission]
    G --> I[Same sorted target order]
    H --> I
  end
```

## Proof

Each considered input is a nonempty two-key prefix over a unique sorted
triple permutation. Its tail is a strictly increasing sequence of 64-bit
IDs. The first and last ranks are known from exact prefix discovery.
When a rank is the end of its frame, its ID is present in the checked
upper-fence directory. Otherwise the code copies one value from a
previously validated epoch-matched decoded block. It tries the local
memo and then a nonblocking shared peek. It never reads another frame
for this proof. No lock, borrow or block reference survives the lookup.
A miss restores the original route. Inconsistent endpoints abort.

Let the common lower limit $l$ be the maximum of the first IDs and the
common upper limit $h$ the minimum of the last IDs. Every possible
answer lies in $[l,h]$. When $l>h$ the result is empty, independently
of the candidate order. In this case no filtered reader or scratch
credit is required. The storage budget for ordinary range discovery
and the caller's state remain separate. Overlapping intervals need
not contain any answer.

For a prefix $p$, write $f_p(x)$ for the first rank block whose final
tuple is at least $(p,x)$. This function is monotone. Since $l$ and
$h$ are in every closed extent, both ranks exist. For a matching ID
$x$, its unique physical block is $f_p(x)$, hence

$$
f_p(l) \leq f_p(x) \leq f_p(h).
$$

Intersecting this frame range with the original prefix ranks preserves
all possible answers. The boundary frames can contain other prefixes.
The usual CRC, order, fence and prefix checks still govern accessed
frames. An accepted exclusion or a skipped frame supplies no integrity
check for data outside the query. A snapshot audit is a separate task.

The surviving source masks keep only bits in $[l,h]$. If this enclosing
source span has $n'$ rows, the number of distinct nonempty candidate
words is bounded by

$$
U=\min\big(n',1+\lfloor h/64\rfloor-\lfloor l/64\rfloor\big).
$$

Every retained word contains at least one source ID. Its word index lies
in the indicated inclusive interval. Computing the shifts first handles
both zero and the maximum unsigned ID without an exclusive upper ID.
The actual candidate stream is sorted and adjacent fragments of the
same word merge. Every push enforces the prepaid capacity. When $U$
is at most 1,024, [single-batch scheduling](packed-one-batch-protocol.md)
can drain the entire source before any target execution, even if the
source itself exceeds 1,024 rows. Its ordinary 64-bit credit bound is
$\max(A,B)+56U+4096$ bytes for source allowance $A$ and largest target
allowance $B$. Larger cases retain rolling execution and its charge.

For one batch with the same admitted inputs, fixed target order,
full edge reuse and no eviction, selecting a subset of bits cannot add
a requested target frame. Within one word the first and last survivors
bound a subinterval of the old extrema. Monotonicity of $f_p$ preserves
containment, including when the original upper end had no owner.
Each subsequent target sees a subset of the former candidates. Induction
therefore gives inclusion for every target. Any retained original endpoint
frame stays an endpoint after narrowing. This is a statement about frame
sets under equal conditions. Splitting a run, changing batch boundaries,
noncontiguous donor reads, changed admission or warm scalar reuse can
change call counts or total cost.

## Implementation and controls

The optional `TL_PACKED_OVERLAP` choices are cumulative. They apply to
selective filters after the existing cardinality gates. Dense target
construction, ordinary full postings, unary prefixes and progressive
coverage retain the previous behavior. In particular, a reduced range
never publishes incomplete coverage under a full prefix key.

| Value | Additional intervention |
|---|---|
| `off` or absent | Use the original route |
| `empty` | Certify an empty intersection before selective admission |
| `mask` | Remove impossible bits in source words |
| `source` | Also trim the source buffer and its physical frame scan |
| `all` | Also trim the targets before pricing their buffers |
| `words` | Apply the word bound when `TL_PACKED_SCRATCH=single` |

The source and target buffer caps shrink only on paths whose existing
reader guarantees allow this. The study uses ordinary V5 POS, adaptive
posting layouts, stream retention, window and fence filtering, resident
edges, clipped target limits, the owner guard and single-batch admission.
The worker also supplies a scalar cursor. Every arm first pays an exact
count on each input. All arms use the same increasing cardinality and
tie order. The cursor seeks the source and performs an exact point count
on each remaining prefix until the first miss. Any compressed refusal
runs this same cursor and retains its prior failed work in the counters.

## Frozen study

The graph has 371,162 triples and 131,072 consecutively numbered subject
IRIs. Twelve designed cases include the floor, adjacent and just-touching
bounds, broad overlap without a hit, multiple targets, dense prefixes and
sparse sources. The twelve reserved transfers comprise six pairs and
six triples. For each arity, take the six smallest SHA-256 digests of
`overlap.v1/` and the ordered names joined by `/` from untested eligible
combinations. Targets sort by cardinality then name. This tests other
conjunctions on the same generated graph. It supplies no new dataset.

Use 11 and 64 MiB cache settings and the seven controls above including
the cursor. Each of 336 fresh debug processes executes a first call and
one immediate repeat. Record ordered ID digests, exact counts, scalar
probes, admissions, requested and granted workspace, checked and reused
frame counters, POS calls, bytes, misses and evictions. Keep every
assignment, failure and prediction error. No process timing or production
performance inference is in scope. The OS page cache is uncontrolled.

The primary endpoints are physical POS bytes and prepaid credit at
fixed order. Assuming no eviction, no partial read and available
discovery endpoints, the independent model predicts these totals across
one pass. A plus-repeat comparison adds the last column. The model
assumptions may fail, particularly for broad scalar seeks at 11 MiB.

| Panel | MiB | Control | Packed / 12 | Prepaid B | First B | Calls | Repeat B |
|---|---:|---|---:|---:|---:|---:|---:|
| Designed | 11 | Cursor | 0 | 0 | 224,428 | 708 | 0 |
| Designed | 11 | Off | 3 | 276,189 | 225,729 | 713 | 0 |
| Designed | 11 | Words | 10 | 319,838 | 199,767 | 315 | 93,885 |
| Designed | 64 | Cursor | 0 | 0 | 224,428 | 708 | 0 |
| Designed | 64 | Off | 11 | 1,653,035 | 225,341 | 60 | 203,109 |
| Designed | 64 | Words | 11 | 491,025 | 200,397 | 57 | 178,165 |
| Transfer | 11 | Cursor | 0 | 0 | 562,741 | 1,857 | 0 |
| Transfer | 11 | Off | 2 | 185,774 | 563,969 | 1,861 | 0 |
| Transfer | 11 | Words | 5 | 83,620 | 561,855 | 1,759 | 29,895 |
| Transfer | 64 | Cursor | 0 | 0 | 562,741 | 1,857 | 0 |
| Transfer | 64 | Off | 12 | 1,883,010 | 565,384 | 85 | 532,369 |
| Transfer | 64 | Words | 12 | 1,141,851 | 517,228 | 79 | 484,213 |

```sh
p=bench/vldb/packed_study
python3 -B "$p/overlap_graph.py" | shasum -a 256
python3 -B -m unittest discover -s "$p" -p test_overlap_price.py
```

The registration SHA-256 is
`053cfcb8c07a7e677d75d8ae3a5ae97b004a48b4d1caffdabbf7a3a7b9488289`.
It pins the graph, schedule, all ordered result hashes, worker flags and
the complete per-assignment forecast digest
`ab68e28dc813b76e1a9d1a28e7b15a52a181772ce3d2f6b7dbfd6db943848acf`.
