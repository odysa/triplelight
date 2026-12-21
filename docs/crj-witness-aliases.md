# Ordered disjointness when endpoint aliases share search state

A direct class hit is not yet a direct literal hit. A second
selected term can advance a search even when that term pays
no count. This note extends the
[all-arrival index](crj-all-witnesses.md) to both cases.
The model and receipts are separate from the worker. It
also tests a smaller change that requires just one or two
missing classes to finish a whole row without a rank index.

The control is the frozen `G-role` worker at
`19ea09492d0bc2d21b74e728a04e0c09177d0d57`, using `selected`
or `combined`. It retains positive literal meetings, begins
with the forward decision and retires a forward cursor after
its last selected source occurrence. Use the Meeting or
Paired schedule on a single-predicate graph. Both consume a
full pair of events when an undecided cell is served.
The proof requires the same exposed order, `Reuse::Separate`,
no deferred opening or eager settlement, no cursor evictions,
no fallback to a different search schedule and enough budget
for the chosen path. It makes no claim about preserving
admission, allocator use or elapsed time.

```mermaid
flowchart TD
  subgraph Before
    A[Selected slot] --> B[Direct and meeting tests]
    B --> C[Paired purchase when needed]
    C --> D[Optional closed-row fold]
  end
  subgraph After
    G[Same projected arrivals] --> H[Guarded literal thresholds]
    G --> I[All positive literal meetings]
    H --> J[Eligible rank minimum]
    I --> J
    J --> K[Paid pair]
    K --> L[Share new evidence with later sibling]
    L --> J
    K --> M[Pay closed classes and replace closed rows]
  end
  subgraph Independent alternative
    R[Combined loop] --> S[Check outstanding owners]
    S --> T[Serve only their future slots in order]
    T --> U[Replace the row]
  end
```

## Three distinct identities

A source role $A$ is a set of terms with identical full
outgoing rows. A target role $B$ has identical incoming
rows. The two partitions need not coincide. The empty
role can include multiple terms. In raw mode the roles
instead correspond to single original terms. For all
nonempty positive paths between two roles the answer is
constant across their members. Replace the first edge by the
edge from the desired source and the last edge by the edge to
the desired target. On a one-edge path apply both replacements
to that same edge in order.

The [input model](../bench/vldb/crj/rectangle_proof/guarded_graph.py)
retains encounter order among positive-weight terms, with
duplicates added to class masses. Give each class its first
positive term. For `*` first remove every original literal
diagonal from its class product and credit only the active
diagonal to the initial result. The remaining positive-path
price is

$$
  d(A,B)=a(A)b(B)-\operatorname{diag}(A,B).
$$

For `+` both diagonal quantities are zero. Without a star
collision the first two representatives pay. At a star
collision of equal first literals with positive residual,
promote the second distinct target if it exists. Otherwise
promote the second distinct source. The nonidentity
occurrence pays. Each first literal belongs to one class
per side, so a class has at most one such collision. Every
positive residual has exactly one payer. All nonidentity
selected pairs still participate in the chronology,
including the other, zero-due occurrences. Literal equality
in `+` requires a positive cycle or loop.

Each pair has three different addresses.

1. The selected literal positions determine the order, identity
   skip, guarded direct tests and payer.
2. The role keys own the two shared cursor clocks and the
   total positive-path weight.
3. A positive meeting uses a common reached **literal**.
   Discovery of a continuation class alone is insufficient.
   Keep the original queue and alias order. A bare root in a
   queue gives no common arrival.

For a direct proof the first list generation of the reached
role must precede the cursor's current generation, or match
it with the current last emitted ID at least the requested
literal. The last ID changes on every positive arrival,
including one whose owner is outside the demanded factor.
At every list end the generation advances. This is the
worker's `Horizon` test. Screening the terminal map by
demand preserves it as long as the generation and last-ID
updates are unconditional.

### Failures that motivate the restrictions

* Let the arcs be $1\to3,4$, $2\to3,4,5$ and $4\to6$.
  Ask for source 2 and targets 5 then 4. The first pivot
  pays $F=3,R=2$. Targets 3 and 4 share a class. Treating
  4 as reached at 3 would skip the next pair $F=4,R=1$.
  The extra continuation out of 4 keeps it visible in Marks.
  Without that continuation Marks may instead emit 5,
  which still advances the clock through 4.
* With $1\to3$ and $2\to3$, source 2 shares the source
  class led by 1. The free star identity is at target 2.
  Parking target 1 is wrong even if the two targets share
  the same empty incoming role.
* With $1\to2$, $2\to1,3$, $3\to1,3$ and both bags
  ordered 1, 2, 3, a nonpayer advances the selected
  traversal. Removing the row or column because its
  weight was paid earlier changes the trajectory.
* With $1\to1,3$ and $2\to1,2,3$, the same ordered bags
  have a promoted target alias. On source 2, first target 1,
  the two events both carry literal 1. The retained reverse
  prefix immediately decides the later sibling by meeting,
  even though the direct frontier has not yet reached 3.
  Staging all reverse updates until the next row would
  leave an extra explicit probe.

## Keeping the same paid sequence

The [guarded join](../bench/vldb/crj/rectangle_proof/guarded_join.py)
indexes selected target slots, so a role can have two heap
positions with identical old positive sets. Each source
occurrence exposes its own newly grown positive literal
set and any paid prefix from an earlier sibling. Existing
prefix replays and duplicated old ranks each cost at most
twice the relevant incidence count. A promoted source may
resume an exhausted cursor. In that case project the closed
row immediately.

### Eligibility in sorted lists

On the first arrival at a demanded terminal owner, consider
its one or two selected representatives. Release any whose
literal is at most the current last ID. Keep the rest in a
[minimum queue](../bench/vldb/crj/rectangle_proof/guarded_eligibility.py).
Drain thresholds through each successive last ID, including
rejected arrivals, and all remaining thresholds at list end.
Each representative of that owner can enter the queue only
once on that tape. The Raw and Group streams emit every
selected alias of a reached owner in its initial list.
There a lookup by actual literal is sufficient, with a
generation check to avoid repeat notices.

For each demanded owner with leader $\ell$ let $u$ be the
largest selected ID. Let $\kappa$ be maximum overlap of the
half-open intervals $[\ell,u)$ on the relevant shore.
The queue contains at most $2\kappa$ entries per tape.
Every pending entry belongs to an owner that has already
appeared in the current sorted list, but the chosen literal
lies strictly beyond the last emitted ID. Thus its interval
contains the current ID. When the list ends the queue is
empty. Contiguous classes imply $\kappa\le1$. If only leaders
are selected it is zero. This argument concerns list order,
not a globally monotone BFS or sorted encounter order.

A forward release parks its target slot. Save it for the
source's next selected occurrence, if any. A reverse release
parks both siblings of its target role when the selected
source is current. For later sources post it to their
row-opening lists. Earlier notifications can be discarded.
These direct certificates need not be literal meetings.

The `notice` variant removes **all reverse threshold
queues**. On the first reverse arrival at a demanded source
role place one notice at each later occurrence of that
source role. At that row opening use the exact guarded test
once. A failure there can become a success only when that
target role advances. After a paid visit check the later
target sibling directly if one is still placed. Thus the
reverse queue contributes no missing notifications, even
when a list pauses before crossing a selected literal.

### Immediate and delayed sibling evidence

A newly reached reverse literal affects at most one later
slot this row, namely the remaining selected sibling of
that target role. The [temporary ledger](../bench/vldb/crj/rectangle_proof/guarded_mass.py)
offers two choices.

* `eager` tests the new literal against the current forward
  prefix. On a miss post the later sibling under that
  literal and detach it on any subsequent new matching
  forward arrival. A stale entry does nothing. Each posted
  entry is consumed once or discarded on row exit.
* `slice` keeps only the newly grown part of each reverse
  tape until row end. Before returning a later sibling from
  the heap minimum, check this part against the current
  forward prefix. It can be scanned only once for this
  sibling. A new match costs one extra heap extraction.
  It buys no new events. No temporary reverse map from
  labels to sibling slots is needed.

After the strip commit all new labels once per surviving
slot. A previously empty sibling still in the sentinel heap
must be detached before its first positive owner is assigned.
Thus a rank exposed to the paired scheduler has no direct
proof, no meeting including new sibling evidence, no free
identity and no exhausted tape. The scheduler makes at most
$E/2$ calls, including all paid nonpayers. The eager version
also has at most $E/2$ successful rank extractions. The slice
can add at most one extraction per earlier paid call. The
`lazy` ablation also delays both direct tests until after
extraction. Every extra direct extraction maps to a first
demanded terminal on one role and hence at most four
selected pairs per arrival. These extractions are reported
as `explicit` alongside scheduler `calls`.

### No hidden Cartesian weight pass

The ledger maintains the mass of live target classes, each
counted once even when it has two slots. At the first source
representative start with the source mass times that total.
Subtract all original diagonal contributions involving live
target classes. Transfer the one source-promoted residual,
if any, away from the first source and onto the promoted
source. A promoted source has no other payable mass. Across
all selected source occurrences each sparse class diagonal
can be visited twice.

When a reverse role exhausts, all its selected target slots
leave together. If its class was false and payable on this
source, remove that residual once, even if closure was found
at a nonpayer. This corrects the current provisional value.
For future payments iterate its reached demanded source
owners. Pay the class residual exactly when its payer's
source position lies later. No later test would have
advanced on this target. If the forward role exhausts,
replace the entire current subtotal by the distinct reached
target owners with a payer in this source position. Include
targets closed in this row and exclude those closed earlier.
Consequently prepayments and replacements are disjoint.
Any omitted slot that had no payer can still matter to the
schedule and is omitted only with an actual proof.

With $N$ selected positions, $E$ paid events, $B$ input
items, and $C$ logical tail visits of the duplicated old
slots, expected index and traversal work is

$$
 O\big(B+(N+E+C)\log(2+N)+E\log(2+\kappa)\big).
$$

The first term includes sparse diagonal preparation.
The two-level rank index uses the
[earlier heap charge](crj-all-witnesses.md). At most $E$
first demanded arrivals trigger two threshold updates
apiece. Reverse notifications can touch two target slots.
A direct or meeting deferred to an extraction is charged as
above. Reverse growth, first-demand filtering, temporary
sibling membership, forward promotion replays, identity
lookups, class closures and projections each take
$O(N+E)$ expected operations. A closed reverse scans its
demanded map once, and a closed forward can do so twice.
An implementation scanning capacity must include empty
slots. The modeled comparison uses ordinary growth without
reserved excess and no tombstones in those maps.

The auxiliary bound is $O(B+N+E)$ words plus graph storage.
All dictionary costs assume constant expected access. This
does not bound the real peak by that of the selected worker.
Heap reads, writes, interior erases, map probes, stale
temporary postings, slice comparisons, eligibility crossings,
provisional credits and projection scans have separate
counters. The independent assertion of a returned rank's
unproved status is test code outside this charge.

## A smaller change when almost every target has direct evidence

An independent [row replacement](../bench/vldb/crj/rectangle_proof/guarded_holes.py)
uses the existing narrow direct map of the combined schedule.
There are no rank or threshold heaps in this variant.
Let $q$ count demanded target classes, including any empty
class. On each forward tape retain $H$, the largest selected
literal of any owner first reached in the current generation.
Clear it at every list end. An ignored arrival still changes
the last literal. If $H$ is absent or no larger than that
last ID, every reached owner certifies **all** its selected
literals. Every previous generation already does. This tests
the whole reached set in constant word operations once the
scalar has been maintained.

Use $b=0,1,2$ as a bound on outstanding classes. Let $u$
be $q$ less the current narrow first-map size. Test after a
forward advance or at a resumed promoted source and only
after giving the original fold its opportunity. If $u\le b$,
the clock condition passes and more than $2u+1$ slots remain,
all but at most $2u$ remaining slots are directly covered.
Recover the missing owners using the first selected **ordinal**
of each class as its unique number.

* At $b=0$ keep nothing extra.
* At $b=1$ use the exclusive OR of the first ordinals on the
  factor and on first owner admissions to this tape. Their
  difference under exclusive OR identifies the sole missing
  number when $u=1$.
* At $b=2$ use the first two integer moments. The residual
  sum $S$ gives a sole missing number. With two, let $Q$
  be the residual sum of squares. Their difference in
  absolute value is $\sqrt{2Q-S^2}$. Recover the two numbers
  from the sum and difference. Under $2^{32}$ selected
  positions both moments and the discriminant fit unsigned
  128-bit arithmetic. The bounded-width square root has a
  separate operation counter.

A known-size bit set of fully certified demanded owners
would work as well. Its complement may also include
partially certified owners. The same proof needs only that
every class *outside* the recovered set is fully certified.

### The payment correction

Compute the full payable mass $P_x$ of the selected source
occurrence $x$. Use its class's total weight times the
whole target mass less every original diagonal involving
its class. If the source has a promoted occurrence, subtract
its single payable collision from the first occurrence and
give precisely that collision to the second. Reuse the
global active identity payment. The scalar procedure
scans these sparse diagonal entries only on a completed row.

Serve the outstanding classes' remaining nonidentity slots
in **original slot order**, including any with zero payable
mass. Their old slots before the cut must not be revisited.
If the forward cursor exhausts while doing so, stop. Replace
the entire row by $P_x$ minus the failed payable amounts
of these classes, including prior ones. This requires no
paid-vector materialization.

* With zero exceptions, no payable failure can have occurred.
* With one, save just the last false nonzero due on this
  source occurrence. Every earlier failure of a different
  class would contradict its current positive evidence. The
  outstanding class has at most one payer, so this scalar
  gives the full correction, even if it occurred before the
  cut. A zero-due negative must not overwrite it.
* With two, accumulate the negative dues on the occurrence.
  When the forward cursor is exhausted use its final
  demanded-owner table instead, testing only the outstanding
  classes and subtracting their due when absent and payable
  here. This final lookup also works with zero or one.

Every omitted nonidentity would have succeeded without
advancing any tape. The served ordinals therefore see the
same clocks as in the ordinary order. An intervening
exhaustion cannot hide new work. At the first differing
suffix the ordinary fold could only stop further probes
after forward exhaustion, when the replacement also stops.
Thus the explicit calls are a **subset** of the original
combined calls, with an identical sequence of paid events.
This theorem says nothing about total instructions. In the
two-exception arm even a row that never qualifies still
updates its negative subtotal.

The extra summary is one literal-or-empty field and, as
needed, one word for exclusive OR or two 128-bit moments
per forward role. At most four pending positions need
ordering. The factor summary, per-owner admissions, active
clock tests, moment updates, identities, zero-dues and
negative corrections are all charged. All arithmetic using
whole-row products is guarded by the largest source mass
times the sum of target masses fitting unsigned 128 bits.
Otherwise the replacement variant executes the unchanged
control. The full rank index declines this case. The
comparison includes an unreachable overflowing product,
an overflowing result and a representable result for which
the provisional bound is too large.

## Independent comparisons

The [receipts](../bench/results/crj-rectangle-proof/guarded-checks.json)
include every directed graph with loops on three terms,
two opposing bag orders with a duplicate and a zero
weight, six projections (Raw, Group, Coalesced, Cells,
Marks, Stream), Meeting and Paired, and both path forms.
There are also 5,000 seeded cases on up to twelve graph
terms, with arbitrary input order, duplicates and inactive
IDs. We compare a separate direct loop against every
candidate at the ordered event level and check the
weighted result using literal relational closure.

| Control or candidate | Calls across 24,576 exhaustive cases | Calls across 5,000 sampled cases |
|---|---:|---:|
| Selected | 160,420 | 138,404 |
| Combined | 155,088 | 117,773 |
| Full threshold and eager sibling index | 88,215 | 46,224 |
| Slice, notice, lazy, memo, each | 88,215 | 46,224 |
| Row completion, zero missing | 154,056 | 117,699 |
| Row completion, one missing | 154,056 | 117,111 |
| Row completion, two missing | 154,056 | 116,626 |
| Paid events in every arm | 254,702 | 168,656 |

On the sampled set the eager index incurs 2,576,970 rank
heap and position accesses. There are 19,083 identity
probes and **49 paid zero-due pivots**. The temporary map
uses 440 membership tests and 337 appends, with 286 entries
discarded stale. The slice uses 113 membership tests and
86 extra successful rank extractions, taking 46,310 ranks
in total. The lazy variant additionally extracts 26,325
already-direct ranks. The reverse notice arm makes 21,627
notice tests, while threshold comparisons drop from 55,811
to 28,250. In all indexed arms there are 6,438 reverse
closures, 1,617 reverse projection entries, 490 future
prepayments, 6,804 row replacements and 1,741 forward
projection entries. The one-missing completion saves 662
calls but uses 64,329 exclusive-OR updates including
initialization. No blanket CPU saving follows.

### Sorted pressure and contrasting failures

The [generator](../bench/vldb/crj/rectangle_proof/guarded_cases.py)
uses leaders $1,\ldots,n$, a next ID $z=n+1$, then $n$
ordered aliases with the opposite leader permutation. Each
leader and its alias have exactly the same two predecessors,
one common source and one private predecessor. Both
predecessors also point to $z$. Place every private
predecessor before the source. The selected target order
starts at $z$, then takes aliases in increasing order. In
Marks the terminal aliases are omitted. The first pivot
reaches all $n$ leaders before $z$ without an earlier
direct or meeting proof. All $n$ thresholds can therefore
be pending simultaneously despite increasing selected IDs.
The next list end makes them eligible. In the live version
$z$ has a continuation, so the original forward search is
still open at this point.

The bridge is $s_i\to x_i\to h\to y_j\to t_j$.
Deleting all $h\to y_j$ edges gives the disconnected
control. These comparisons use Marks, Meeting and `+`,
with $n=384$. All candidates have the same paid events.

| Input | Paid events | Combined calls | Indexed calls | Two-missing completion calls |
|---|---:|---:|---:|---:|
| Live interleaving | 772 | 385 | 2 | 2 |
| Reverse live interleaving | 772 | 385 | 2 | 385 |
| Prior negative then live | 772 | 386 | 3 | 3 |
| One later disconnected target | 776 | 386 | 3 | 3 |
| Two later disconnected targets | 776 | 387 | 3 | 3 |
| Bridge | 4,602 | 147,456 | 2,289 | 147,456 |
| Disconnected | 1,536 | 110,784 | 384 | 110,784 |

The eager queue reaches 384 pending entries under either
live orientation. The reverse notification variant reaches
zero on the reverse live case, still 384 on the original.
On the bridge the original combined model uses 299,514
guard probes and 294,535 meeting probes. The index uses
166,496 heap and position accesses before its other costs.
The row replacement fails to certify the bridge and
disconnected families. The two-missing arm even maintains
110,784 negative updates on the latter.

## What was measured

No guarded worker code was changed. The
[native control check](../bench/results/crj-rectangle-proof/guarded-native.json)
covers 1,048 independent calls on 41 generated one-predicate
images. All reported answer, identity, event, round, start,
end, meeting, reuse, representative selection, closure-fold,
slot, direct-clock and demand-screening fields checked by the
[runner](../bench/vldb/crj/rectangle_proof/guarded_native.py)
agree with the matching model. Timing fields are deliberately
excluded. The native interface reports aggregates. Exact
event **sequence** agreement is among the model schedules.
Hash-table capacity in the model uses the observed worker
growth curve (3, 7, 14, 28, …), which can change with the
toolchain. These comparisons are independent of the main
G15 panel and do not require its private data.

The first indexed attempt used the source class leader in
a star identity test. The seeded sample found a selected
source 9 led by 7, leaving a free identity as an unpaid
rank. The corrected code uses the literal, with the smaller
`identity` control above. The initial native capture
expected fold fields on `selected`. That arm omits them.
The harness now requires them on `combined`, and repeated
the complete panel. The one-predicate native image format
stores sorted little-endian triples of unsigned 64-bit IDs.
The predicate is one greater than the maximum vertex.

To reproduce, run from the repository root using Python 3.14.
Build the G15 worker separately at the stated revision using
its `docs/vldb/role-suffix.md` recipe. Supply `worker` and a
new directory `scratch`. The recorded worker SHA-256 is for
the actual frozen binary. A fresh build can differ. Compare
`payload` for the normalized controls, inputs and requests.

```sh
set -euo pipefail
p=bench.vldb.crj.rectangle_proof
r=bench/results/crj-rectangle-proof
python3 -B -m "$p.guarded_checks" | cmp - "$r/guarded-checks.json"
python3 -B -m "$p.guarded_checks" --profiles | cmp - "$r/guarded-series.jsonl"
python3 -B -m "$p.guarded_native" "$worker" "$scratch" > native.json
```

The [complete series](../bench/results/crj-rectangle-proof/guarded-series.jsonl)
starts with per-plan field names and stores the counters
in those orders, including zeros. Use `--profiles --raw`
for equivalent keyed objects. The SHA-256 per case covers
compact JSON of each paid tuple in sequence, using selected
source ordinal, target ordinal, direction, literal or null
and exhaustion flag. Graph preparation, ordinary queue
storage, physical compressed row access, validation-only
recomputation and machine timing are outside the index
counters. The receipts do not establish any end-to-end
performance change.
