# Consecutive rank certificates for strip joins

A common arrival can certify a whole interval of partners
even after all selected label slots are occupied. Under the
[strip order](crj-strip-race.md) we can freeze those intervals
just long enough to skip every covered range, without sorting
an entire incidence list on each use. This note derives the
resulting cost in terms of *run counts* and gives an exact
counterexample when the same number of true cells is striped
across ranks.

The [reference](../bench/vldb/crj/rectangle_proof/run_join.py)
uses positive-length reachability on one known predicate,
ordered weighted factors, a checked COUNT result, direct and
common-arrival proofs and paired traversal through list ends.
Each oriented endpoint is its own role even on a diagonal.
The product is implicit. The input graph is already indexed.
All measurements here count logical operations on a Python
reference. No storage format, deployment or default changes.

```mermaid
flowchart LR
  subgraph Before
    A[Retained arrival] --> B[Activate individual ranks]
    B --> C[Release a list prefix]
    C --> D[Stamp individual candidates]
  end
  subgraph After
    E[Retained arrival] --> F[Price and splice adjacent ranks]
    F --> G[Freeze opposite runs during a strip]
    G --> H[Consume runs or probe a smaller set]
    H --> I[Jump past certified ranges]
    I --> J[Apply deferred splices]
  end
```

Run compression and direct execution over compressed
representations have extensive [precedent](crj-related-work.md#compressed-storage-and-execution)
including [BitMat](https://cse.iitk.ac.in/users/atrem/papers/www10_medha.pdf)
and [Roaring](https://arxiv.org/abs/1603.06549v4). Here the
runs describe *evolving reachability witnesses* indexed by
demand rank. Both the freezing argument and the admission
price depend on the two-ended traversal order.

## Frozen support

At ordinary front $i$ one strip pairs a fresh role of rank
$i$ with opposite roles of lower rank in ascending order.
The second strip reverses the orientations. Roles can
already have paid prefixes before becoming fresh. The
[existing scheduler](crj-two-ends.md) handles corners,
including interrupted speculation, separately.

Maintain two insertion-only collections of rank sets, one
per direction. In each collection $v$ has the ranks of
all roles below the front that have reached $v$ positively.
This includes closed roles. On a first arrival at an old
role, record the insertion but **defer it until the strip
ends**. At the next front insert all arrivals of each newly
old role too.

The deferred insertion belongs to the very partner being
served. It cannot affect an unvisited partner. For that
currently visited cell the normal paired loop already tests
each new arrival immediately. Every future contact in this
strip uses the fresh role against an opposite support
unchanged since strip entry. This is enough to freeze an
entire support, even for a label first reached by the fresh
role midway through the strip. The next strip must see the
deferred insertions.

Each support is held as maximal nonempty intervals in a
linked list. On insertion of rank $j$, check endpoints
$j-1$ and $j+1$. Extend, splice, or append a singleton.
The left neighbor survives a merge. No order on the list
of runs is required. The reference allocates endpoint
maps only after a second simultaneous run appears. Each
insertion costs constant expected dictionary work. Every
role-label incidence activates once.

### Reachability and range jumps

As in the strip join, packed masks first filter cells with
a common selected label. The two direct checks come before
an explicit intersection. On the first remaining test queue
the unselected fresh labels in arrival order. Later arrivals
and slot losses can expose additional labels. Queue each
label at most once per strip. One descriptor references
its frozen runs without expanding them. A consumed interval
$[l,h]$ covers the candidate $j$ exactly when $l\le j\le h$.

For monotonically increasing candidates maintain a maximum
endpoint $b$ and a minimum heap on distinct left endpoints. When a
consumed interval starts at or before $j$, update $b$
immediately. Otherwise queue its left endpoint and retain
the largest right endpoint seen for that start. Before using
$j$ pop all newly due intervals into the maximum. Then
$j\le b$ proves every rank from $j$ to $b$ positive.
Jump to $b+1$ and ask the packed successor again. Every
jump crosses at least one previously uncrossed consumed
right endpoint. No interval can be charged twice. The
initial subtotal already credits entering partners, so
a jump needs no enumeration of their weights. Negative
subtraction, exhaustion replacement and role release
retain their original semantics.

The eager control consumes full releases. The racing control
uses the [two clocks](crj-strip-race.md#conditional-optimum-for-the-inner-comparison)
with one run as the shared FIFO unit and one local membership
as the other unit. Its threshold $b_j$ is the first released
run containing the rank or the entire released length if
absent. The same offline formula and factor two apply to
the realized list of comparison requests. In particular
the inner price is at most twice the full FIFO price.
The conditional comparator fixes that list. It does not
choose which cells are skipped or charge heap operations.

With suffix retirement disabled, allowing range jumps
preserves the charged race sequence of a scan with the
same slot pricing. A newly skipped comparison is already
certified by a consumed interval. It could have spent
nothing on either clock. Any releases at that test can
wait until the next unmarked comparison, since no paid
event occurs at the skipped cell. In particular, no tape
changes or transfers intervene before the next test that
could spend. The optional mixed suffix control can change
the time of a free retirement. We check its answers and
ordered events separately.

## Pricing a label by runs

Let $N=m+n$ count roles, $r=\min(m,n)$ count diagonal
pairs and $I$ count distinct role-label incidences among
$E$ paid events. For each strip $a$, let $F_a$ be the
fresh role's arrivals at strip completion and $B_a(v)$
the frozen opposite rank set. Let $\rho$ count maximal
consecutive runs, zero for the empty set. Define

$$
 y_v=\sum_{a:v\in F_a} \rho(B_a(v)),\qquad
 Q_K=\sum_v y_v-\text{sum of the largest }K\text{ scores}.
$$

Charge the frozen run count at strip entry for each vertex
already exposed by the fresh role, and then once on each
first arrival there. There is no lookahead. The score is
monotone even though merging neighbors reduces the current
number of runs. The run of a newly old role does not affect
the score retroactively. One can price the same incidences
without compression by substituting $|B_a(v)|$. Every term
in this latter sum corresponds to a unique labeled pair
with maximum rank equal to the front. Both incidences were
present while it was still live. Using the border accounting
of [future witnesses](crj-future-witnesses.md), this implies

$$
 Q_K\le P'_K+I.
$$

Indeed discard the best $K$ labels by the previous useful
interior score $z'_v$. Each remaining contribution is at
most its useful interior score plus its border. Optimizing
the discarded labels for runs can only reduce the remainder.

Use $K\le6$ selected slots. On positive score growth, admit
an unselected vertex if there is space, or if it beats the
current minimum by more than the sum of its two incidence
list lengths. Ties for eviction favor the first slot. For
$K=0$ all labels remain unselected. An owner loss can make
an earlier fresh label eligible for a release. Restore
exact role masks after the strip-entry batch and after
each paired round before asking for the next candidate.

Let $C$ sum each vertex's score at its last declined admission
or eviction, zero if neither occurred. Write $L$ for
the number of runs in all actual releases, consumed or
not. Then

$$
 Q_K\le C\le(K+1)Q_K+I,\qquad
 L\le C,\qquad S\le6I+2C,
$$

where $S$ counts incidence entries scanned for slot changes.

*Proof.* All final nonowners have their whole score in
$C$, giving the lower bound. The minimum owner score never
decreases after filling the slots. At any decline, the
score minus the vertex's list lengths is no larger than
the final $(K+1)$-st score. At an eviction that statement
holds even without the subtraction. Sum over the largest
$K$ labels and bound every other term by its final score.
This proves the upper bound. Each released run belongs to
the fresh label's single charge for that strip. At its
release the label is unselected, so all charges through
then contribute to $C$. This proves $L\le C$.

As in the [transfer bound](crj-changing-witnesses.md#deterministic-bound),
the first and last admissions of a vertex together cost
at most twice its final list lengths. Any intermediate
readmission followed by eviction must have gained more
score since its preceding eviction than the lengths at
readmission. That disjoint growth is included in $C$.
Thus admission scans cost at most $2I+C$. Evictions add
at most this amount plus growth while holding a slot,
at most $I$. The second endpoint of a paired update can
add one more incidence to an earlier change in that
round, costing at most $I$ more. Strip-entry score updates
do not add incidences while changes wait for installation.
This proves the stated bound on $S$.

With unit prices, each non-direct unskipped initial test
that is already positive through a common label must
consume a new interval before it can return. Previously
consumed matches would have jumped, and an unreleased
matching vertex cannot be missing. The FIFO wins exact
clock ties. Therefore explicit calls $V$, including
pauses, obey

$$
 V\le r+E/2+I+L.
$$

For general tariffs substitute consumed runs plus raw
probes for $L$ in this last estimate. With fixed $K$ and
fixed positive tariffs the full work, including mask
updates, heap work and any mixed suffix tests, is bounded
in expectation by

$$
 O\big((N+E+(K+1)Q_K)\log(2+N)\big).
$$

This assumes unit adjacency events, word arithmetic and
constant expected dictionary costs. A left endpoint can
be pending only once in a strip because after its removal
the current rank is at or beyond it. The heap has at most
$N$ keys even when many labels supply intervals with the
same start. The online structures occupy
$O(N+E)$ words. Full oracle tables and explicit replay
are separate verification costs.

## An order-sensitive separation

The [family](../bench/vldb/crj/rectangle_proof/run_shapes.py)
uses $k$ hubs, $3\le k\le7$, $K=k-1$ slots and $n\ge3k$
sources and targets with unit weights. Take a zero
speculative allowance. For every source $S_i$ add
$S_i\to X_i$ and all $X_i\to H_g$. For every target $T_j$
add $H_{g(j)}\to Y_j\to T_j$. Order the hubs by increasing
$g$. The two assignments are

$$
 g_{\rm grouped}(j)=k-1-\lfloor jk/n\rfloor,\qquad
 g_{\rm striped}(j)=k-1-(j\bmod k).
$$

Add $(k+1)n$ incoming-only dummy vertices pointing to
$H_{k-1}$ before all $X_i$, and $2n$ outgoing-only
dummy vertices pointed to by $H_0$ before all $Y_j$.
All named vertices are distinct. The input uses only
$O(kn)$ arcs and has $n^2$ positive cells.

```mermaid
flowchart LR
  S[Source i] --> X[Private X i]
  X --> H[All hubs in order]
  H --> Y[Private Y j at its assigned hub]
  Y --> T[Target j]
  I[Incoming padding] --> A[Last hub]
  B[First hub] --> O[Outgoing padding]
```

**Traversal price.** At $(0,0)$ both cursors reach depth
$k+2$, since $T_0$ uses the last hub. Every later fresh
row first meets at column zero after $k+1$ extra rounds,
reaching all hubs. Each fresh column first meets at row
zero after two extra rounds, reaching exactly its own
hub. The old role at zero may be much deeper but still
sees only disjoint dummy vertices past its hub prefix.
Indeed the final forward depth at zero is $k+2n$, and
the reverse depth is $(k+1)n+1$, both within the padding.
Every other comparison is already positive. Thus both
orders pay

$$
 E=2n+2(k+1)n+4(n-1)=2(k+4)n-4.
$$

Mixed suffixes cannot certify unvisited pairs here. The
fresh tapes see neither the opposite endpoint nor the
private first label of any opposite role.

**Offline event optimum.** Buying each forward depth
$k+2$ and each reverse depth three costs $(k+5)n$
and suffices. If a reverse role is short of depth three,
every forward role must discover its private $Y_j$ or
its target beyond $k+2$. That gives $n\ge3$ distinct
additional events per short reverse role. Otherwise all
reverse depths are at least three. A forward deficit
$d>0$ from $k+2$ misses $\min(k,d)$ hubs. For every
target on a missed hub the reverse cursor must discover
$X_i$ or the source itself after depth three. These are
distinct charges for distinct short rows. Each hub has
at least three targets, so $3\min(k,d)\ge d$. No
shorter feasible prefixes exist.

**Slot choices.** By each ordinary corner all rows so
far have visited every hub. The old reverse role at
$j$ has visited only its own hub among those vertices.
Other labels cannot have positive scores. Every fresh
column of rank at least one contributes one to its own
hub, whose old forward support is one interval. A
fresh row contributes to each hub the run count of its
earlier assigned columns.

The hubs enter slots in order $k-1,\ldots,1$. The
first is priced on row one. Each later group gets its
first score by the column that introduces it. The last
group, hub zero, never evicts an earlier hub. To see
this, at any complete front each earlier group has at
least as many columns as hub zero. Its prefix run count
is also at least as large, since each nonempty grouped
support is one run and striped supports are singletons.
The earliest group loses only the score of column zero,
which has no strip. Thus before the next row, hub zero
can lead a prior score by at most one. While processing
the new row in increasing hub order it can gain at most
the number of its old columns before the other scores
update. The list-length allowance covers that gain and
one more forward occurrence. A column increment is at
most one and is also within the allowance. Consequently
hub zero stays unselected. At completion each earlier
score is at least that of hub zero, including the first
group because it had earlier row contributions.

**Explicit calls.** Write $a=\lfloor n/k\rfloor$.
There are $B=3n-2$ basic calls, one per corner and
two advancing strips for each rank above zero. Each
column on hub zero leaves $n-2$ further cells eligible
before interval skips, excluding its diagonal and
its advancing cell at row zero. With these same masks
but no interval jumps the exact count is

$$
 V_{\rm scan}=B+a(n-2).
$$

A fresh column on hub zero releases one forward interval,
consumed at row one and covering the rest. For grouped
columns, rows after the first such column similarly need
a single extra contact, giving $a-1$ more. For striped
columns each relevant occurrence is a singleton at
$j=\ell k-1$ for $1\le\ell\le a$. It needs one call
in each later row. The linked lists of these separated
singletons are appended in rank order. With unit prices,
every required interval wins before any local membership.
Thus

$$
 \begin{aligned}
 V_{\rm grouped}&=B+2a-1,\\
 V_{\rm striped}&=B+a+an-ka(a+1)/2.
 \end{aligned}
$$

Each order has $Q_K=C=L=V-B$, and no raw membership
probes inside the race. For fixed $k$ the same event
price accompanies linear calls in grouped order and
quadratic calls in striped order. This is a limitation
of consecutive ranks and the specified slot policy.
It is not a lower bound for arbitrary compressed joins.

## What was measured

The [padded controls](../bench/results/crj-rectangle-proof/run-padded.jsonl)
execute both target orders, the no-jump scan and the optional
mixed suffix at $n=127,384,1200$. Each cell in the table is
a measured counter. The exact optimum uses the proof above.

| $n$ | $k$ | Event OPT | Paid | Scan | Grouped jumps on | Striped jumps on |
|---:|---:|---:|---:|---:|---:|---:|
| 127 | 3 | 1,016 | 1,774 | 5,629 | 462 | 3,046 |
| 127 | 7 | 1,524 | 2,790 | 2,629 | 414 | 1,486 |
| 384 | 3 | 3,072 | 5,372 | 50,046 | 1,405 | 25,662 |
| 384 | 7 | 4,608 | 8,444 | 21,778 | 1,257 | 11,545 |
| 1,200 | 3 | 9,600 | 16,796 | 482,798 | 4,397 | 243,398 |
| 1,200 | 7 | 14,400 | 26,396 | 208,456 | 3,939 | 106,027 |

At $n=32{,}768$ the [wide controls](../bench/results/crj-rectangle-proof/run-wide.jsonl)
execute **only the grouped interval policy**. For each
case the [driver](../bench/vldb/crj/rectangle_proof/run_panel.py)
checks every ordered event against an independent arithmetic
generator. Both return $1{,}073{,}741{,}824$ true cells.
The scan column at this scale is an analytic prediction.

| $k$ | Event OPT | Paid | Measured calls | Measured consumed runs | Scan calls by formula |
|---:|---:|---:|---:|---:|---:|
| 3 | 262,144 | 458,748 | 120,145 | 21,843 | 357,968,554 |
| 7 | 393,216 | 720,892 | 107,663 | 9,361 | 153,475,948 |

### Regressions at fixed traversal

The [panel](../bench/results/crj-rectangle-proof/run-panel.jsonl)
reuses all 51 original weighted inputs and their 85,436
ordered events at quarter guard and two slots. Every
plan preserves the count and digest. The preceding individual
stamp method took 22,027 calls, or 16,067 with mixed
suffixes. Each row counts improvements and regressions
against the corresponding earlier suffix setting.

| Interval plan | Calls | Improved | Regressed | Runs offered | Raw inner probes | Slot scans | Tree reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| Prior price, jumps | 16,163 | 9 | 0 | 3,727 | 1,488 | 2,076 | 148,605 |
| Run price, no jumps | 92,785 | 5 | 10 | 4,477 | 1,526 | 1,980 | 297,674 |
| Run price, jumps | 16,907 | 7 | 9 | 4,477 | 1,526 | 1,980 | 150,911 |
| Run price, eager jumps | 16,887 | 8 | 9 | 4,477 | 0 | 1,980 | 150,875 |
| Run price, jumps and mixed | 16,763 | 4 | 9 | 4,477 | 1,526 | 1,980 | 149,990 |

The plain run-price policy has the stronger bound on
fragmented support after removing the largest scores.
It **loses** to retaining the earlier slot price here.
On Evict at width 192 the old individual method needed
949 calls. Run pricing without jumps required 36,687,
and enabling them still required 1,256. The full
late-block control at width 256 goes from 1,665 to
1,153. The older seven-hub shape at width 127 goes from
11,950 to 1,538. Aggregate counters cannot be read as
latency, allocator consumption or throughput.

### Independent verification

The [audit](../bench/vldb/crj/rectangle_proof/run_audit.py)
reconstructs each frozen support from tape ranks, checks
maximality and both link directions, and prices released
intervals independently by raw intersection, prefix minimum
and depth DP. The [tests](../bench/vldb/crj/rectangle_proof/run_checks.py)
compare complete event sequences, closure answers and
matching-cut optima. The [receipt](../bench/results/crj-rectangle-proof/run-checks.json)
records 35,280 interval insertion states, 24,576 executions
on all three-term graphs with two weighted products,
9,216 seeded random executions, 40 padded optimum checks,
320 padded replays and 580 event limits with 576 explicit
refusals. Turning on jumps without suffixes preserves all
priced operations and removes 2,521 calls across these
small and random graph controls.

```bash
set -euo pipefail
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
nice -n19 python3 -B -m "$proof.run_checks" | cmp - "$out/run-checks.json"
nice -n19 python3 -B -m "$proof.run_panel" | cmp - "$out/run-panel.jsonl"
nice -n19 python3 -B -m "$proof.run_panel" --padded | cmp - "$out/run-padded.jsonl"
nice -n19 python3 -B -m "$proof.run_panel" --wide | cmp - "$out/run-wide.jsonl"
```

The [partition follow-up](crj-strip-partitions.md) takes the
striped counterexample through a billion-cell replay and tests
the cost of assigning one permanent witness per role.
