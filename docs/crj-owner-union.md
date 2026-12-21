# Jointly covering ordered paths with two retained owners

A [single partition](crj-strip-partitions.md) lets each old
search nominate one positive arrival. Choosing between two
such partitions can still leave half a product row uncovered
by either rule. The **union** can cover all but two cells.
Here we compute its exact complement size without scanning
all incident buckets on every arrival.

The [implementation](../bench/vldb/crj/rectangle_proof/disagreement_join.py)
retains the weighted fixed-predicate positive path, paired
BFS, two-ended sweep, count arithmetic and refusal rules from
the partition experiment. Each direction owns a separate
index. An owner is a positive-length arrival, even if its
term also occurs on an endpoint. Reaching an owner on both
sides proves a walk. We charge comparisons on the ordered
strip separately from paid graph events, CPU time and memory.

```mermaid
flowchart LR
  subgraph Before
    A[First owner] --> B[One price]
    C[Most supported owner] --> D[Another price]
    B --> E[Pick one partition]
    D --> E
  end
  subgraph After
    F[Both owner choices] --> G[Group ranks by unordered pair]
    G --> H[Orient a single edge per pair]
    I[Fresh arrival] --> J[Subtract all incident ranks]
    H --> K[Scan outgoing edges for overlaps]
    K --> J
    J --> L[One exact union price]
    L --> M[Gather uncovered ranks at most once]
  end
```

## Joint price without double credit

At activation freeze both choices, first and most supported,
as defined in the partition study. Give repeated choices one
singleton bucket, and missing owners a sentinel bucket.
Every distinct unordered disagreement $\{u,v\}$ gets a single
edge carrying all ranks nominated by that pair. Let $M$ count
such edges on both shores. There is at most one edge per
activated role. The oriented edge $u\to v$ resides in $u$'s
outgoing list and $v$'s incoming bucket. This orientation
prices maintenance only. It has no relationship to the
direction of any RDF edge.

Each label stores its full incident rank count, including
singletons. In a strip let $S$ grow by each initial and later
distinct arrival of the fresh role. Begin the complement
at the number of old opposite ranks. On arrival $v$,
subtract its full incident count less the rank mass of
edges to earlier members of $S$.

For a fixed orientation, scan just the outgoing edges
$v\to w$. If $w$ has arrived, subtract the overlap from
the new credit. Otherwise leave its weight on $w$'s
strip-local counter. Read that counter on arrival of $w$.
This accounts for every double hit exactly at the second
endpoint, including when the second appears later during a
paid traversal. All members of the initial prefix are fed
in discovery order. Testing the whole initial tape for
prior membership during this loop would count a pair twice.

The resulting price $H_t$ before call $t+1$ is the number of
ranks with neither owner exposed. It can only decrease. On
a switch gather unexposed heads, skipping every bundle whose
tail has arrived. There are at most $H_t$ nonempty uncovered
bundles, at most one exposed head bucket per fresh label, and
at most one other incoming bundle per outgoing edge already
scanned. Thus reporting costs $O(H_t+|S|+C_t)$ before sorting
in an iterable dictionary, where $C_t$ counts scans so far.
When $H_t=0$ return immediately. Later tests can skip either
new owner in the same way as a new interval witness.

As before, the guard switches at $H_t\le t+1$. Its
[one-switch bound](crj-strip-partitions.md#what-the-switching-bound-prices)
applies to the joint price. This price is pointwise at most
the cheaper separate offer on the ordinary scan. Neither
the relative call counts after switching nor the actual
elapsed costs follow from that pointwise inequality.

## Orienting the bundles

The fixed control assigns each new edge to the currently
smaller outgoing list, ties toward the first nominee as tail.
This is greedy [restricted assignment](https://www.cs.tau.ac.il/~azar/Online-Class7.pdf#page=1).
A second fixed control caps that outdegree at one. If neither
end can accept a new edge, the rank keeps only the support
owner. We count every omission. This cap can preserve a
larger complement than the exact union.

For the uncapped fixed control let $S_i$ be the vertices
of final outdegree at least $i$, and let $\alpha$ be the
maximum number of induced edges per vertex over nonempty
subsets of either shore's label graph. At the moment a
vertex receives its $(i+1)$-st or later edge, both endpoints
already have outdegree at least $i$. Hence
$\sum_{j>i}|S_j|\le\alpha |S_i|$ on either graph.
Writing $T_i=\sum_{j\ge i}|S_j|$ gives
$T_i\ge(1+1/\alpha)T_{i+1}$. For $M>0$ the maximum
outdegree is at most $1+\log_{1+1/\alpha}M$.

The moving controls start each new disagreement with its
first nominee as tail and support nominee as head. The
`move` control flips every outgoing edge inward when
its tail arrives. The formerly hidden tail of any doubly
exposed pair is therefore visible at its second exposure.
This gives the required overlap directly. An edge can be
scanned twice in one strip.

The `defer` control instead processes **only those edges
whose initial tail appears in the strip**, exactly once
each. Use a FIFO list per tail. When $v$ arrives, process
a prefix excluding edges just redirected to $v$ earlier in
the strip. If the initial head is already exposed, credit
the overlap now and keep the orientation. Otherwise redirect
the edge toward $v$, append it to the old head's outgoing
queue, and increment that queue's deferred count and mass.
An arrival of the old head discounts the deferred mass
without processing those appended edges. The queue resumes
normally next strip.

Consequently the head after a nonempty intersection is its
**first** exposed endpoint. Edges with any hit point to an
exposed head. The gather needs at most $H_t$ incoming
entries after skipping heads. This saves both a second
scan and some bucket inspections. The older immediate
inward reversal appears in [Athanasiadis and Diaconis,
Example 1.2 and section 4](https://arxiv.org/pdf/0912.1686#page=17).
We use the batched order, online overlap correction and
certificate accounting in this join.

## The exact orientation comparator

For each allocated edge $e$, each subsequent strip presents
a subset $S$ of its two labels. The controller pays one if
the initial tail is exposed. It may then change the head
freely. A proactive change on a hit costs one. Empty
exposures can be ignored. This is a price on compressed
bundle scans independent of the number of ranks inside a
bundle. It does not pay for the rest of a join. The exact
[oracle](../bench/vldb/crj/rectangle_proof/disagreement_cost.py)
initializes cost zero on the prescribed head, infinity on
the other. With $\bar p$ the opposite endpoint, update

$$
 D'(j)=\min_{p=0,1}\left(D(p)+[p\ne j\ \text{or}\ \bar p\in S]\right).
$$

Each edge has two states and four transitions per strip.
This exhaustive oracle is used on small products. It can
revisit many dormant edges. Let $O$ sum the final minima
across edges. The fast online calculation below obtains
the same scalar without those visits.

**Deterministic bound.** The deferred controller spends at
most $2O$. Use one unit of potential on a disagreement of
online and comparator heads. If only the online tail is
exposed and the comparator is free, the online controller
aligns, releasing one unit. If the comparator pays, the
online charge and potential increase sum to at most two.
The other cases cannot increase the amortized charge.
After $M$ possible initial discrepancies we also obtain

$$
 C_{\rm defer}\le M+2\sum_{e=\{u,v\}}\min(f_{u,e},f_{v,e})
                    \le M+2\alpha I,
$$

where $f_{v,e}$ counts fresh strips exposing $v$ after
allocation of $e$ and $I$ is the total number of distinct
role-arrival incidences. For the first inequality compare
to a fixed orientation per edge billing its less frequent
endpoint. For the second, upper bound by full frequencies
$f_v$ and sum induced edge counts on the sets
$\{v:f_v\ge i\}$ for $i\ge1$. Each role is fresh at most
once. Compare the related degree-minimum argument in
[Chiba and Nishizeki](https://www.cs.cornell.edu/courses/cs6241/2019sp/readings/Chiba-1985-arboricity.pdf#page=3).
Our frequencies describe future exposures and need no
prior estimate in the algorithm.

Incidence tables, edge lists, rank groups, strip credits and
the sort buffer use $O(N+I)$ words for $N$ roles. Append,
scan, redirect and membership updates cost expected constant
work per operation. Including the gather, the new work
beyond interval processing is $O(N+I+C+L\log(2+N))$ for
$L$ ranks sorted and $C$ charged outgoing scans. The
reference uses ordered dictionaries where deletion can
otherwise leave long runs of dead entries to iterate.

### A global random bit with no post-strip pass

Two-item list update already has the familiar randomized
constant of $3/2$, as discussed by
[Ambühl, Gärtner and von Stengel](https://arxiv.org/pdf/1002.2440#page=7).
We spell out the subset version because both endpoints can
appear during a single strip, and a policy cannot inspect
an unexposed tail for free.

The oracle starts with a unique minimizing head. In a
unique state, exposure of only that head preserves it at
no extra cost. Exposing the other label, alone or together
with the head, increases the minimum by one and makes the
two states tie. In a tied state a singleton selects its
own label as unique minimizer at no extra cost. A double
hit pays one and retains the tie.

Apply one fair bit to the **whole input** and run just
one of the two policies below. Both process only initial
outgoing edges using the deferred count and overlap credit.

* **Toggle** flips every charged edge.
* **Mirror** flips a charged edge only when the preceding
  optimum was tied.

The two policies have the same heads in a unique state
and opposite heads in a tie. A charged unique state makes
them diverge. A singleton resolving a tie makes them agree
on the exposed endpoint. A double hit in a tie flips both.
Thus for any fixed input, summing the two charges yields
$2O$ plus one for each resolved tie, at most $3O$. This
is an exact expectation by enumerating both bit values.
The input, including tape order, must be independent of
the bit. Internally the policies preserve identical
answers, traversal, offer prices and switching decisions.

**Recovering the prior state.** Mirror need not be told
which oracle states tie. Stamp the last exposed strip
of each label. Store the previous *charged* strip of each
edge with a conditional flag. While handling a charge,
read the stamps as of strip entry, saving the old stamp
on each first exposure.

* With no previous charge, the state is unique. Since the
  last charge, only the current head can have appeared
  in intervening strips. If it did, the state is unique.
* A previous charge in a unique state always produced a
  tie. A previous charge in a tied state also produced a
  tie if both labels arrived. If the head had already
  arrived when charged, this is known immediately.
* In the remaining case the edge flipped and an arrival
  of the old head was still possible. Record a conditional
  tie. That old head is now the tail. At the next charge
  its prior stamp equals the stored strip exactly when
  the late arrival happened. Any intervening appearance
  would have been another charge.

An unconditional new tie adds one to the oracle minimum.
For a conditional tie leave a pending unit at the old head,
payable upon its exposure later in that strip. Unclaimed
units expire. This computes $O$ online in $O(I+C)$ expected
work, with a stamp per encountered label and a record per
charged edge. The pending sums and stamps require no second
pass over the edge set. The `low` and `high` controls instead
choose a fixed endpoint by ID whenever the resulting optimum
ties. They reprocess each charged edge after the strip.
Their summed scan price ties Toggle plus Mirror. The extra
pass and label marking are explicit counters.

### Combining the prices

Let $T$ sum the joint one-switch optima. The deterministic
guard and deferred orientation cost at most $2T+2O$ in
the sum of those two units. For the randomized switching
rule, draw one uniform quantile and use it on all strips,
with its half determining Toggle or Mirror. If the first
price in strip $a$ is $M_a$, the expected sum is at most

$$
 \sum_a \rho_{M_a}T_a+\tfrac32 O
 \le \tfrac{e}{e-1}(T+O).
$$

Linearity suffices. The entire exposure sequence depends
on the paid arrivals, and a switch cannot change them.
The no-switch offer prefix likewise cannot depend on the
chosen orientation. These comparisons disable optional
suffix retirement and assume enough event budget to finish.
They exclude corners, tree searches, sorting comparisons,
metering, expectation arithmetic and other bookkeeping.
For tiny inputs the tests evaluate the expectation with
rational arithmetic. No randomized performance trial is
implied.

## Exact lower examples inside BFS

The [two-target fixture](../bench/vldb/crj/rectangle_proof/disagreement_shapes.py)
realizes arbitrary exposure words on one charged reverse
edge. Use $n$ rows and two columns. Each source points
to a private $X_i$, each $Y_j$ points to target $T_j$,
and $H<D$ are two shared labels. $H$ points to $Y_1$.
$D$ points to one earlier dummy, $Y_0$ and $Y_1$ in that
order. Give $D$ another $12n$ predecessor dummies before
all $X_i$. Set $X_0$ to reach $D$ only and $X_1$ to
reach $H,D$ in order. For later rows choose their subset
of $H,D$ arbitrarily. A private unreachable spare vertex
takes the complementary edges for each $X_i$.

Take no extra budget or held masks. Row zero and column
zero first meet at depth three through $D$. Row one
against column zero reaches $D$ at depth four. Column
one against row zero sees $H$ then $D$ at depth four
before any earlier proof. At activation its first owner
is $H$ and its support owner $D$. Only this reverse
disagreement receives further exposures. The first two
rows have used 20 paid events.

Each later row reaches $D$ in three or four events when
available. Without $D$ it exhausts on column zero at
depth nine for $H$ only and three for neither. The
reverse padding lasts throughout. Column one is then
known through a common parent, or by exhaustion. With
$L$ the sum of these later depths, the schedule costs
$20+2L$ and the exact event optimum is $14+L$.

To prove the latter, buy depths $3,4$ on the first two
rows and on the two columns, plus those later depths.
Within this budget column zero cannot pass its dummy
prefix. The absence of $D$ therefore requires forward
exhaustion, and every available $D$ must at least be
reached. If column zero misses depth three, row one must
reach $Y_0$ or its target, requiring at least three extra
events after depth four. If column one misses depth four,
row zero must reach $Y_1$ or its target, costing at least
four extra events after depth three. The charges are
distinct.

**Sharp orientation prices.** Consider only the first
two later rows, both singleton subsets. Choose $H$ first.
Any online policy pays one from the prescribed initial
head $D$. A deterministic adversary can realize the
opposite of its next head. An oblivious fair choice of
the second label forces expected charge at least $3/2$.
Either way the dynamic optimum is one. The spare edges
make every vertex degree and total size equal between
the two graphs. Through the first later row all exposed
tapes also agree. This is a lower bound in the binary
scan game with that initialization and no off-tape
access. It does not constrain algorithms using different
indexes or a different cost model.

The [binary controls](../bench/results/crj-rectangle-proof/disagreement-binary.jsonl)
repeat these cases. On 128 alternating singleton rows,
the optimum is 64, deferred reversal costs 128 and the
fair policy averages 96. On 128 double hits, immediate
reversal pays 256 while deferred reversal pays 128.
On 128 copies of $H$ alone, the fixed greedy orientation
costs 128 and the deferred controller pays once.

## Crossed parents separate union from minimum

For $n\ge24$, put $m=\lceil2n/3\rceil$ and
$p=n-m+1$. Keep the two private arms $S_i\to X_i$
and $Y_j\to T_j$. Order the shared vertices
$D_1<H_1<H_2<H_3<H_4<D_2$ below all dummies and
all private vertices. The children of $X_0$ are
$D_1,D_2$. Row one and rows $i\ge m$ reach all four
$H$ vertices. All remaining $X_i$ reach $H_1,H_2,D_2$.
By residue $j\bmod4$ give $Y_j$ the following parents.

| Residue | First parent | Second parent |
|---|---|---|
| 0 | $H_4$ | $D_2$ |
| 1 | $D_1$ | $H_2$ |
| 2 | $H_3$ | $D_2$ |
| 3 | $D_1$ | $H_1$ |

Add $5n$ incoming dummies before all private vertices
at $H_4$ and $3n$ outgoing dummies before all $Y_j$ at
both $D_1,H_1$. All $n^2$ cells are true. Use unit
weights, no extra budget and no mask slots.

**Paid traversal.** The first corner takes three extra
paired rounds to $D_2$. Every later forward strip first
meets column zero via its last child. That costs five
rounds for an all-hub row and four otherwise. Each later
reverse strip takes three rounds in total. Even columns
meet row zero via $D_2$. Odd columns meet it via $D_1$
in two rounds and then take one more against row one,
including its own diagonal for column one. The dummy
prefixes last throughout. Including $2n$ opening events,

$$
 E=2n+2(3+5p+4(m-2)+3(n-1))=16n-8+2p.
$$

**Exact prefix optimum.** Buy forward depth four on
row zero, six on an all-hub row and five elsewhere,
plus reverse depth four everywhere. This costs
$9n-1+p$. Any deficient forward role misses $H_4$ or
$D_2$, its only reachable parent of residue-zero columns.
At least six such columns must reach that row or its
private successor beyond depth four, paying the deficit.
Any deficient reverse role misses its second parent.
On even columns this is the only accessible parent for
all $n-p$ rows lacking four hubs. On odd columns it is
the only one for every row except zero. These rows must
reach that column or its private predecessor beyond full
depth. Again those distinct charges cover the deficit.
The two directions pay independently.

**Calls.** At activation column zero chooses $D_2$
twice and column one chooses $D_1$ twice. At $j\ge2$,
even columns nominate $H_3$ or $H_4$ first and the more
popular $D_2$ second. The $m-1$ eventual rows supporting
$D_2$ outnumber even the final $p$ all-hub rows, and at
each earlier such activation $D_2$ already leads.
Odd columns from three onward nominate $D_1$ first and
a more popular $H_1$ or $H_2$ second.

On any late all-hub row of rank $i$, after meeting
column zero, the two separate prices are each
$i/2+O(1)$. No more paid arrivals occur in this row.
Even the cheaper offer cannot trigger the guard until
$\Omega(i)$ calls. An interval scan without a switch
also needs that many calls. Every common hub in the
remaining columns occurs in isolated singletons, and
the opposite tape at each rank above zero has only three
positive arrivals. With unit clocks at most three runs
are consumed per such explicit comparison. Thus the
separate policies require $\Omega(n^2)$ calls.

The union leaves only ranks zero and one on an all-hub
row, one already settled. Every intermediate row leaves
at most rank one. The guard can gather these after the
first call. On a reverse strip either parent has at
most two consecutive runs in the old forward ranks.
After the first one or two advancing calls there is
therefore only constant additional work in the interval
queue. More explicitly, a successful FIFO step consumes
one of those runs, and a success by a local probe also
consumes at least one FIFO step at equal unit prices.
The guard can add only a constant number of calls then.
Thus total calls and consumed runs are linear, even
though the lazy run offers can be quadratic. There are
only six shared labels, constantly many distinct arcs,
and linear arrivals. Including the ordinary mask tree
and sort charges gives $O(n\log n)$ expected work.

## Evidence

The [crossed ledger](../bench/results/crj-rectangle-proof/disagreement-crossed.jsonl)
replays every paid event against an arithmetic generator.
“Separate” uses the cheaper partition per strip. “Fair”
is the exact mean of the two orientation counts. The
last three columns count bundle scans, independently
of the event optimum.

| $n$ | Event OPT | Paid | Separate calls | Union calls | Arc OPT | Deferred | Fair |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 24 | 224 | 394 | 184 | 128 | 16 | 27 | 22.5 |
| 127 | 1,185 | 2,110 | 2,523 | 712 | 82 | 162 | 123 |
| 384 | 3,584 | 6,394 | 19,094 | 2,168 | 256 | 507 | 382.5 |
| 1,200 | 11,200 | 19,994 | 173,022 | 6,792 | 800 | 1,595 | 1,198.5 |
| 32,768 | 305,834 | 546,126 | unrun | 185,677 | 21,845 | 43,685 | 32,766 |

The final [wide replay](../bench/results/crj-rectangle-proof/disagreement-wide.jsonl)
runs the union only. It verifies $1{,}073{,}741{,}824$
true cells. It offers 536,941,901 runs by descriptors,
consumes 163,817, performs 109,198 local inner probes,
and sorts at most three ranks at a time. It still
uses 240,298 owner tests, 240,291 discount tests and
1,677,896 ordinary mask-tree reads. Its eight distinct
arcs represent 62,801 disagreeing roles.

**Negative result.** Across the
[51 weighted products](../bench/results/crj-rectangle-proof/disagreement-panel.jsonl)
the union changes **zero** call counts over the cheaper
partition. All 85,436 ordered events agree. Calls remain
16,013 on the prior mask price and 16,323 on run pricing.
On either price, 4,695 disagreements give 3,537 arcs and
$O=390$ scans. Fixed greedy uses 432, immediate reversal
660, deferred reversal 393 and Toggle and Mirror 391
and 392. Mirror also writes 31,941 fresh label stamps.
The extra maintenance is real. There is no latency,
heap-byte or end-to-end speedup claim.

The [checks](../bench/vldb/crj/rectangle_proof/disagreement_checks.py)
compare weighted closure, independent full-prefix cuts,
ordered events, skipped cells, owner prices, exact switching
expectations and the independent two-state DP. The
[receipt](../bench/results/crj-rectangle-proof/disagreement-checks.json)
covers 19,531 abstract histories through length six,
49,152 price checks on all simple four-label graphs,
2,048 exact cuts from the three-term products, 256 random
products, 341 binary graphs, six crossed graphs, and 413
event caps with 406 explicit refusals. The coupled
lower examples agree on 134 degree entries and first
differ at zero-based event 42 after the common cut at 38.
The first combined check run stopped because a price
helper shadowed the event generator. Giving the two
imports distinct names restored the independent check.

```bash
set -euo pipefail
out=bench/results/crj-rectangle-proof
proof=bench.vldb.crj.rectangle_proof
nice -n19 python3 -B -m "$proof.disagreement_checks" | cmp - "$out/disagreement-checks.json"
nice -n19 python3 -B -m "$proof.disagreement_panel" | cmp - "$out/disagreement-panel.jsonl"
nice -n19 python3 -B -m "$proof.disagreement_panel" --binary | cmp - "$out/disagreement-binary.jsonl"
nice -n19 python3 -B -m "$proof.disagreement_panel" --crossed | cmp - "$out/disagreement-crossed.jsonl"
nice -n19 python3 -B -m "$proof.disagreement_panel" --wide | cmp - "$out/disagreement-wide.jsonl"
```
