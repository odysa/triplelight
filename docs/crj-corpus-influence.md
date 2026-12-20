# Which WDBench exchanges explain the job difference?

A serial run tells us exactly which **recorded clocks** changed. It
cannot tell us how long the same query would have taken under the other
policy at that instant. This audit joins each query to its original
position, disposition, worker boundary, meter, completed body size and
I/O deltas. The measured accounting is exact up to the job timestamps.
The additional comparisons below state the assumptions needed to
interpret a change.

```mermaid
flowchart LR
  subgraph Before
    A[Coverage and typed clocks] --> B[Matched successes]
    C[Worker records] --> D[Restart counts]
  end
  subgraph After
    A --> E[Join on all frozen slots]
    C --> E
    F[Failure meters and payload sizes] --> E
    G[Read and memory counters] --> E
    E --> H[Reconcile whole job]
    E --> I[Omit slots or blocks]
    E --> J[Read and startup budgets]
    E --> K[Observer and opposite interface order]
  end
```

## Observed identity

All deltas use **candidate minus main**. A negative duration favors the
candidate. Ratios use main divided by candidate. The
[phase extractor](../bench/vldb/crj/corpus_phases.py) checks the
original archived samples against the [coverage receipts](crj-corpus.md)
and retains only failed-request meter values and result body lengths.
The [attribution script](../bench/vldb/crj/corpus_influence.py) binds
these to the same sample and coverage hashes as each I/O receipt.
Body length means a complete SPARQL result handed to the checker.
Error bodies, partly read over-limit responses, HTTP headers and bytes
queued in the kernel are outside this count.

For each slot, \(w\) is the wall interval in the client and \(m\) its
inner meter when present. HTTP times end after reading the body.
Embedded times stop at ID visitation, before exporting typed results.
A typed signature must agree before any success comparison. Use the
following disjoint terms.

| Term | Contribution |
| --- | --- |
| Typed | \(\Delta m\) on matched successes |
| Same failure | \(\Delta m\) for the same incomplete status with both meters |
| Meter gap | \(\Delta(w-m)\) for either metered comparison |
| Unpaired | Entire \(\Delta w\) when status changed or either meter is missing |

HTTP byte-cap aborts have no inner meter. A transition from timeout to
a row or byte cap goes entirely to unpaired time. It earns no typed
completion. Embedded gaps can include result export, transport and
supervision. They do not directly time any one component.

Let \(J\) be the job duration from its UTC markers and
\(R=J-\sum_i w_i\). The verifier requires the sum of the four terms
plus \(\Delta R\) to equal \(\Delta J\). The scripts also check that
the observed active set and its complement partition the entire run,
and separate `c2rpqs/143` inside the active set. The complement has
no observed eligible dispatch on the earlier embedded observer. The
timed jobs themselves did not record dispatches.

## Worker charges are only partially observed

The driver starts a worker before starting the request clock. It runs
JSON validation and typed hashing after that clock. Startup, cleanup,
checks and packaging all contribute to the residual. The receipt
timestamp precedes any worker start. With \(t_e,t_r\) the end and
receipt markers, each truncated to seconds, the post-receipt residual
lies in

\[
 U\in[\max(0,t_e-t_r-\sum_i w_i-1),\ t_e-t_r-\sum_i w_i+1]
\]

in seconds. A job difference has a two-second rounding envelope.
Let \(n\) count starts after the first. A **common** nonnegative
charge \(s\) per restart cannot exceed the smallest \(U^+/n\)
among runs with restarts. With no timing evidence about the other
work its lower bound is zero.

The slot ledger shows two allocation conventions. A restart may be
charged to the abort causing it or to the next request waiting for it.
Deleting a slot set \(S\) while keeping other clocks fixed yields

\[
  \Delta J_{-S}(s)=\Delta J-\sum_{i\in S}\Delta w_i
                       -s\sum_{i\in S}\Delta n_i .
\]

Evaluate both endpoints for \(s\) and allow two seconds for rounding.
The `free` columns instead allow an independent allocation of up to
each job's entire post-receipt budget whenever a deleted slot can carry
a restart. These are conservative outer bounds. Deleting an actual
request could change cache state, future workers and execution paths.

### What would the interface gap imply?

For one build let \(H,I\) denote HTTP and IDs. \(B\) sums body lengths
when both have the same disposition and complete size. \(B_H,B_I\)
are the remaining complete response bytes. Length agreement alone
does not establish bag equivalence. Suppose both jobs share common
unclocked work \(A\), including the first launch, and validation cost
\(V\) on the matched bodies. Allow extra validation \(x_j\) up to
\(\alpha V B_j/B\) on each interface's other bodies. Let

\[
 U_j=A+V+n_js+x_j,\qquad
 0\le V\le M=\min(U_H^+,U_I^+).
\]

When \(n_H>n_I\), subtraction yields the outer envelope

\[
 \frac{U_H^- - U_I^+ - \alpha M B_H/B}{n_H-n_I}
 \le s \le
 \frac{U_H^+ - U_I^- + \alpha M B_I/B}{n_H-n_I}.
\]

Intersect with the nonnegative common-charge interval above. Empty
intervals contradict the assumptions at that factor. The analysis
varies \(\alpha\) from zero through sixteen. Extra HTTP row-capped
bodies enter \(B_H\) because the parser must load JSON before deciding
the row limit. IDs can enforce that limit before export. Matching
validation cost and shared background work are hypotheses. The
method does not directly measure process startup or parsing time.

## Read sensitivity

Let \(T\) be a request wall or a matched typed meter in ns and \(b\)
the cgroup bytes read during that exchange. At a hypothetical read
service floor of \(r>0\) bytes per second, permit independent removable
stall \(0\le L\le\min(T,\lfloor 10^9 b/r\rfloor)=u\). At \(r=0\)
allow the whole clock on any positive-read slot. Zero reported bytes
always imply zero removable stall **in this model**. Then the possible
aggregate change after removing such stalls is exactly

\[
 [\Delta T-\textstyle\sum_i u_{i,\mathrm{candidate}},
  \Delta T+\textstyle\sum_i u_{i,\mathrm{main}}].
\]

The endpoints follow by maximizing stalls on just one side. The
interval shrinks monotonically as \(r\) increases. Integer binary
search finds the smallest floor preserving the strict observed sign.
An upper search endpoint is one plus the integer part of
\(10^9\sum b_i/|\Delta T|\) on the slower side. Zero for this threshold
means even unrestricted positive-read stalls cannot erase the sign.
A null threshold means the observed difference is zero.

The read counters span the whole request, including export when
present. Applying the full byte count to an inner meter deliberately
allows pessimistic exposure. Unrecorded prefetch, latency unrelated
to bytes, concurrent I/O and cache effects can break the assumptions.
A zero-read slot cannot be called warm from this evidence. The
`quiet` subset also excludes recorded major faults and memory.max
events on either side. All such subgroups condition on measurements
that the policy could change.

## Influential queries and contiguous blocks

For signed contributions \(d_i\) and nonzero sum \(D\), deletion
erases the strict sign when the deleted contributions multiplied by
\(\operatorname{sign}(D)\) sum to at least \(|D|\). The largest \(k\)
such values maximize the sum for any \(k\), giving the fewest
unrestricted deletions. To find the shortest contiguous block, scan
prefix sums of the oriented values. A later prefix that is no larger
dominates an earlier one for every future end. Keep undominated
prefixes in increasing order. Once the first prefix reaches the
target with a given end, record the block and remove that prefix,
since a later end can only make its block longer. Each prefix enters
and leaves the queue at most once.

Excluded slots contribute zero and retain their original positions.
In particular, typed blocks use all 2,658 positions. The counts are
finite-sample sensitivity diagnostics. They are neither resampled
confidence intervals nor reasons to omit queries.

## Two additional comparisons

The full embedded observer ran between main and meeting, with an
earlier build and diagnostic logging. On typed results shared across
all three jobs, allow a hypothetical untreated meter independently
between the earlier main and observer values for each slot. Summing
the minima gives \(L\), summing the maxima gives \(H\). If the measured
candidate sum is \(C\), possible differences lie in \([C-H,C-L]\).
Allowing each reference interval to widen multiplicatively by
\(\gamma\ge1\) gives \([C-\gamma H,C-L/\gamma]\). The first factor
that can erase a strict gain is \(L/C\). For a strict loss it is
\(C/H\). These assumptions can fail under observer overhead, cache
drift or build changes.

For typed slots common to both interfaces define main-to-candidate
ratios \(x\) for IDs and \(y\) for HTTP. The diagnostics

\[
 G=\sqrt{xy},\qquad O=\sqrt{x/y}
\]

recover a common effect and reciprocal position effect **only if**
\(x=GO,\ y=G/O\) with no other shocks. These jobs reverse interface
order across builds, while always running main before meeting.
Different export costs or a common time trend can invalidate that
interpretation. We therefore also measure background movement
\(\max(G,1/G)\) among queries with no static path site and among
`c2rpqs` queries without a static site marked `both`. These use the
frozen classifier and the jointly typed subset. Each empirical
nearest-rank quantile gives a sensitivity factor \(\Gamma\). Only if
the unobserved multiplicative bias lies in
\([1/\Gamma,\Gamma]\) does \(G>\Gamma\) imply a robust improvement.
The control distribution supplies diagnostics, with no population
coverage guarantee. The verifier compares exact squared ratios and
prints roots rounded down to millionths.

## Replay

The report and the slot ledgers need only checked redacted receipts.
The two full sweeps must be available for `--complete`. An optional
`--pack` operation on the original private archives first rechecks
source digests, coverage, cgroup accounting and the per-slot schema.

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --complete
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --rows http > meeting-http-slots.tsv
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --rows ids > meeting-ids-slots.tsv
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
```

The [sensitivity implementation](../bench/vldb/crj/corpus_sensitivity.py)
is checked against direct enumeration of short signed sequences,
integer read adjustments, reciprocal effects and synthetic validation
budgets. The tests also recompute the measured identity for every
published slot.
