# Grouped absence probes with multiple primary cursors

A mandatory star in an unanchored path component can rule out an
entire SELECT if it has no support. The [component experiment](runtime-component.md)
uses source-order scalar checks or first-miss seeks. This follow-up
asks when sharing gaps across several leading postings helps. The
experiment isolates the support test. It makes no change to the
component implementation, path traversal, result order or defaults.

## Physical question and model

```text
Frozen control

one primary cursor → candidate c → fixed postings in source order
                            ↑       first miss restarts at posting 1
                            └────── advance the primary

Separate model

primary cursor heads → minimum c → fixed groups or conditional exposure
       ↑                             │
       │           one winning gap [c,y) and winning posting r
       └──── advance every head below y, retain the others

Offline analysis only

primary incidence + fixed gaps → valid blocks → weighted partition DP
```

Let `P₁,…,Pₙ` be n ≥ 1 finite sorted sets of nonnegative integer keys
and `F₁,…,Fₖ` be k ≥ 1 fixed sorted sets. The minimum primary key in
all fixed sets is the first supported center. A positive answer only
says ordinary evaluation must continue. An empty support set is a
negative certificate. The ratio theorems concern empty support,
including empty primaries.

The interface starts every primary cursor at its first key, even
if empty. At the current minimum primary key c, querying a fixed
posting supplies either membership or its first key y ≥ c. A miss
with y > c certifies the half-open interval `[c,y)`. No successor
means y = ∞. An advance to a finite y greater than c costs one seek
for each head below y, including any seek that discovers exhaustion.
An infinite gap terminates immediately. Every fixed request, primary
startup and paid advance costs one. The model excludes off-center
evidence, free metadata, jumping past an unexamined center without
a certificate, early stopping by a known maximum ID, and arbitrary
reordering of keys. It does not charge comparisons, index pages,
heap updates, allocations or elapsed time. In particular a scalar
prefix count and a successor seek can have very different real prices.

The online algorithms only need the n heads, a group position or last
winner, a flag and a constant number of gap candidates in addition to
the input cursors. The analytic oracle and expectation checker can use
much more space. Their costs do not enter online request counts.

## Weighted comparator

Sort the distinct primary union keys as `x₀,…,x_{N−1}`. Partition the
ranks into L contiguous nonempty blocks. Each block needs one fixed
posting absent from its first through its last key, **including all
intervening integer keys**. Write d for the number of distinct primary
owners of any key in the block. The block costs one witness plus d
primary advances. If the final witness is absent from its first key
through infinity, waive the d advances on that block. Add n startup
seeks. Thus `OPT = L+T` for a minimizing partition, where T includes
startup and all unwaived owner counts. We always have T ≥ L.

A witness can be clipped short of its returned endpoint. The stricter
whole comparator requires the block to end just before the first
primary key at or beyond the returned endpoint. Clipping can provide
a stronger lower bound. For primaries `{1}` and `{2,3}` with fixed
postings `{3}` and `{1}` the first gap ends at 3. The whole move costs
both owner advances, after which an infinite witness ends the run.
Clipping before 2 saves the second owner's advance, yielding costs
6 and 5 respectively. Adding another fixed posting `{2}` makes the
shorter move available without clipping. Farthest first can therefore
lose to an informed choice even with whole endpoints.

Every negative online run that advances on one returned gap per step
gives such a partition. Its blocks are exactly the consumed ranks.
Each participating owner advances once on a finite step. Charging all
fixed probes instead of just the chosen witness can only raise cost.
The strict optimum thus lower-bounds the algorithms here, and the
clipped optimum is no larger. No lower bound is asserted for unrestricted
comparison algorithms or other indexes.

For the clipped optimum set `D[N]=0`. At rank i find the greatest
returned endpoint Y over all fixed postings and its first excluded
rank h in the primary union. An infinite Y gives `D[i]=1`. Otherwise
a finite Y > xᵢ gives

```text
D[i] = 1 + min over i < t ≤ h of (owners[i,t) + D[t]).
```

If Y = xᵢ the key is supported and this negative oracle is inapplicable.
Every allowed t has a witness by construction, and every valid first
block ends at an allowed t. This proves the recurrence by induction.
For the strict DP restrict t to actual first excluded ranks over the
fixed postings missing at xᵢ. Both optima add n to `D[0]`.

[The fast clipped implementation](../bench/vldb/component_flow/oracle.py)
maps each open fixed gap to its first and past-last primary ranks.
Store the maximal past-last rank at the first covered rank and
propagate a running maximum. A live maximum at i is precisely h,
with N+1 reserved for an infinite suffix. Scan i downward. A lazy
range-add minimum tree holds `D[t]+owners[i,t)` for t > i. For each
owner at i let r be its next rank, or N if none. Increment the tree
at `i < t ≤ r`, exactly the endpoints newly counting that owner.
Query the allowed interval, install `D[i]` and continue. An installed
rank cannot have a prior lazy increment over it because previous
updates started strictly to its right. For P total primary occurrences
and F total fixed occurrences this costs
`O(n+k+(P+F+N) log(N+2))` after linear hash-based rank collection
and sorting, using `O(P+N+n)` extra space. No center-by-spoke product
is materialized. The [finite checker](../bench/vldb/component_flow/validate.py)
also tries every cut pattern and witness directly on the small domains.

## Persistent groups and matched counts

Partition k postings into m fixed nonempty groups in cyclic order.
At c, inspect one whole group at a time, moving the group pointer
forward after every visit. On the first group with a miss, advance to
the farthest returned endpoint in that group. Start the next center
at the **next group**, retaining the pointer across advances. A full
turn of hits proves support. A matched scalar control uses the same
pointer and group discipline but advances only to c+1 on any miss.

**Per-list dominance.** Both methods return the same first supported
key. Each skipped rank is unsupported by the winning witness. Charge
each surviving finite primary seek to the prior key of its own cursor.
The matched scalar method must examine that key, so each primary
cursor pays at most its scalar count.

Number all group visits in an infinite periodic sequence. At a given
center c, from a prefix of r visits the next prefix ends at the first
group beyond r with any member missing at c. If all hit it ends at
r+m. Either function of r is nondecreasing. The aligned centers are
a subsequence of the scalar centers, and the extra scalar centers can
only increase the prefix length. Induction shows the aligned run ends
no farther along this same group sequence. Each fixed posting thus
also pays at most its matched scalar count. Charging all members of
the last visited group matters, even when one already misses.
The dominance extends to any fixed nonnegative price per list if the
same price applies to both methods on that list. It does not extend
to comparing different probe prices or a different pointer policy.

**Static first miss is unbounded.** For N ≥ 1 use one primary with
keys 2,4,…,2N, a first posting with keys 3,5,…,2N+1 and an empty
second posting. Restarting at the first miss for each center costs
`2N+1`, including the final failed primary seek. The empty posting
alone suffices after startup for optimum cost 2. This holds even with
whole endpoints.

## Sharp deterministic ratio

Define β = m+1 when n ≥ 2 and k > m, and β = m otherwise. The cyclic
algorithm costs at most `(k+β)/2` times the clipped optimum. The case
N = 0 costs n exactly. In the other cases, charge fixed probes to
the offline block containing the initiating center. A block's missing
posting forces departure by its first visit. At most one complete
turn starts or continues there, yielding at most k probes per block
and at most m local actions. When the final block uses an infinite
witness there are at most m−1 **finite** local actions, since visiting
that group would immediately terminate.

Charge each paid advance to the offline block containing that cursor's
old key. An advance originating earlier can consume a key in a later
block. Call this an incoming crossing. At most one action crosses into
any given block, since its endpoint is strictly above a key in that
block. Each owner thus has at most m local charges and one incoming
charge per finite block. For an infinite final block add n startup
charges there, replacing the waived owner counts. Each of the n
cursors has at most m−1 finite local advances, one possible crossing
and its startup. Without a waived block charge startup separately.
This gives a primary bill at most `(m+1)T`.

There are two tightenings.

* A single primary cannot have an incoming crossing because its old
  key is always the initiating center. The primary bill is at most mT.
* With singleton groups, an incoming crossing that leaves any local
  center returned a key within the block. Its winning posting cannot
  be the missing witness. The pointer has just passed this singleton,
  so at most m−1 further groups suffice. In the discounted final
  block the same exclusion holds even for an endpoint past the last
  key, since the witness is absent to infinity. At most m−2 local
  **finite** actions remain after crossing there. When m = 1 no finite
  crossing into an infinite suffix is possible. Without any local
  center a lone crossing fits the same accounting. Hence the singleton
  primary bill is at most mT even with several cursors.

Combining gives `kL+βT ≤ (k+β)(L+T)/2` because β ≤ k and T ≥ L.

**Tight cases.** For one primary use keys 1 through m. Each group
before the last has one member missing its own rank i and returning
i+1. The last has one empty member. All other members hit every
primary key. Each group fails in sequence and the online cost is m+k
against 2. With n copies the cost is nm+k against n+1, sharp for
singleton groups. A one-key adversary also forces any deterministic
single-primary policy without side information to pay k+1 against 2
by making its last queried posting empty and all earlier ones hit.
Thus full exposure is minimax for n = 1 among these deterministic
policies.

For n ≥ 2 and k > m, choose a nonsingleton group to be last in the
turn. For a fixed phase that puts it elsewhere, prepend at most m−1
single-group failures on smaller dummy primary keys. Make one member
of each visited group miss its own dummy key, and add an off-list sentinel
strictly between the dummy keys and real keys on all those postings.
Let every other member hit each such dummy key. This costs
only a fixed additive warmup. Use L blocks in the order

```text
aⱼ < hⱼ < bⱼ₁ < … < bⱼₘ < sⱼ < aⱼ₊₁
```

Omit a₀. Primary owner j mod 2 has aⱼ when present and all bⱼᵢ.
Other owners are empty. The h and s keys are off-list sentinels,
including a final h_L larger than the last s. Before the last group,
one member per group i misses only the bⱼᵢ among b keys and returns
bⱼ,ᵢ₊₁. The last group contains one posting of all h keys and one of
all s keys. All remaining members hit the b keys. On bⱼₘ, the two
misses return hⱼ₊₁ and sⱼ. The s posting witnesses the whole block
at cost one probe and one owner advance. The farther hⱼ₊₁ skips
aⱼ₊₁ of the next owner as well, except at the end. Keeping both final
sentinels makes all final moves finite. This works with m = 1 too.
Online cost is `n+(k+m+1)L−1` against at most `n+2L` before warmup.
The ratio approaches the bound as L grows. This sharpness is for
the stated deterministic grouping rule.

## Selective exposure after a shared advance

Full exposure (m = 1) has ratio `(k+2)/2` for n,k ≥ 2. To reduce
this price, use the previous winning posting r only conditionally.
The first step exposes all postings. Subsequently expose every
posting except r. If there is a miss among them and the prior finite
advance consumed at least two **distinct values** of old primary
heads, skip r with independent probability p. Otherwise expose r too.
Advance using the farthest exposed miss, choosing the smallest index
in ties. If all other postings hit, r is always tested before declaring
support. No answer depends on an unseen posting. The distinction
between two cursors and two distinct old keys matters below.

For an oblivious input and the [registered probabilities](runtime-flow-plan.md)
the expected cost is at most R times the clipped optimum.

| Parameters | p | R |
|---|---:|---:|
| n = 1 or k = 1 | 0 | (k+1)/2 |
| n ≥ 2, k = 2 | n/[2(n+1)] | 2−1/[2(n+1)] |
| n ≥ 2, k ≥ 3 | k/(2k+3) | (k+2−p)/2 |

The first row follows from the deterministic theorem. Assume n,k ≥ 2.
Fix an optimal clipped partition before drawing coins. Charge online
costs as before. For an ordinary block let d count participating owners.
For a discounted final block put d = n and charge startup n there.
This gives each block an offline allocation of `1+d`. Without a
discounted block, startup is paid separately at ratio 1.

Classify a block on entry, before the first local coin. The following
are upper bounds on its conditional expected charge.

| Class | Entry event | Charge bound |
|---|---|---:|
| Z | Entirely skipped before any local action, ordinary block | d |
| X | Incoming crossing, with local work or discounted final block | k−p+d+min(d,n−1) |
| S | No crossing, first action must expose all | k+d |
| N | No crossing, a preceding multi-key advance permits conditional exposure | k+p(k−1)+(1+p)d |

For X, the triggering minimum belongs to another block. Its owner
cannot also have had an old key here, so at most `min(d,n−1)`
crossing charges enter. With local work remaining, the winning
endpoint lies within this block, excluding the previous winner r as
its missing witness. The fixed probes other than r therefore include
a miss beyond the block. A fresh skip coin applies because a key here
and the earlier minimum were both moved. Thus expected exposure is
k−p and the first local action exits. For an infinite final witness
the same exclusion applies even if the finite endpoint lies beyond
the last key. A fully skipped discounted block has no local action
and still fits X.

For S the guaranteed full turn exits immediately. For N either there
is no eligible miss, in which case full exposure suffices, or a fresh
coin allows a first action costing k−1 probes. A short advance staying
in the block has a winning posting **present** there. Consequently
the next action must include the absent witness and exit. Expected
fixed cost is at most `k−p+pk` and at most `1+p` finite moves per
owner are charged. On a discounted final block the local move forced
by its witness is infinite, freeing the d charges for startup in X,
S and N. The classification never conditions on a future coin.

For k = 2 the X ratio increases through d = n−1 and then decreases.
At that breakpoint the charge divided by `1+d` is `2−p/n`. The N
ratio is largest at d = 1 where it equals `(3+2p)/2`. Equating these
two bounds gives the second row of the theorem. The remaining classes
cost less.

For k ≥ 3, N can be expensive at d = 1. The preceding multi-key
advance supplies a compensating block. If it started in the immediately
preceding block, it advanced at least two owners there. Otherwise the
immediately preceding block was entirely skipped. Indeed, without an
incoming crossing the previous advance did not move any key here,
nor can a larger key move while this block still has a minimum to
process. Thus each N has a distinct immediately preceding block that
is Z or has d ≥ 2.

Set `σ = (k+1)p−1 = (k−2−p)/2 ≥ 0`. Add σ to **every** Z or d ≥ 2
block and subtract σ from **every** N. The total can only increase
on any realized path, by the distinct predecessor argument. The
adjustments depend only on entry class and d, so the conditional
expected bounds still apply. With `R=(k+2−p)/2`,

```text
X(1) ≤ 2R                         X(2)+σ ≤ 3R
N(1)−σ = 2R                       N(2)+σ−σ ≤ 3R
S(1) ≤ 2R                         S(2)+σ ≤ 3R
Z(1)+σ ≤ 2R
```

All larger d satisfy the same price `R(1+d)` because every charge
slope is at most 2 and R ≥ 2. Taking expectations and summing proves
the stated inequality. This is a strict improvement of the
**worst-case upper bound** over full exposure for multiple primaries
and multiple fixed postings. It is neither a pointwise dominance
result nor a randomized minimax claim.

[The exact evaluation](../bench/vldb/component_flow/model.py) stores
a state consisting of a common lower bound, the previous winning
index and the multi-key flag. Primary heads are the lower bounds in
their respective postings. Every finite transition increases the
common lower bound, so reverse evaluation of this DAG gives an exact
rational expectation without Monte Carlo. Generating the successor
vector for all postings is a convenience of the checker. The skipped
outcome depends only on the other postings and charges only their
probes. The [separate coin tree](../bench/vldb/component_flow/validate.py)
uses explicit offsets, linear scans and independent branching.

## Prior work and scope

Adaptive intersection and input-sensitive set certificates are
established techniques. Demaine, López-Ortiz and Munro give
[comparison-based adaptive algorithms](https://cs.uwaterloo.ca/~alopez-o/pubs/ASIUaD_2000.html).
Barbay and Kenyon study
[intersection and threshold certificates](https://barbay.cl/Publications/2002-SODA-AdaptiveIntersectionAndTThresholdProblems-BarbayKenyon.pdf)
and the [later experimental comparison](https://cs.uwaterloo.ca/~alopez-o/files/AEIoSIAfTS_2009.pdf#page=5)
describes both cyclic and randomized choices of eliminators.
Mirzazadeh studies [ordered union-intersection expressions](https://uwspace.uwaterloo.ca/items/77f80dc1-d2ac-41f0-bb25-d03c6538750c)
under comparison proofs. [Minesweeper](https://arxiv.org/abs/1302.0914)
and [box-cover analysis](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICDT.2021.3)
use gap evidence for joins. Even the expression formed by intersecting
a union with fixed postings is a special case of prior set queries.

The restricted question here is how the **distinct owners moved by a
single lower-bound request** interact with grouped exposure and a
previous winner. Cyclic order, skipping, randomization and interval
certificates themselves carry no priority claim. The proofs concern
the explicit asymmetric cursor interface. They neither generalize
comparison bounds to constant-cost external memory seeks nor provide
a competitive result for the full CRJ scheduler.

## Registered observations

At [registration](runtime-flow-plan.md) commit
`fe5f128a776a6d576742a3b5a8c008c93747a3b2` the first run and a
byte-for-byte replay completed. The [full request traces](../bench/results/runtime-accounting/flow/raw.jsonl.gz)
and [summary](../bench/results/runtime-accounting/flow/summary.json)
retain every input, including controls, ties and regressions.

| Comparison | Lower cost | Equal | Higher cost |
|---|---:|---:|---:|
| Cyclic aligned vs matched cyclic scalar | 119,074 | 58,422 | 0 |
| Cyclic aligned vs source-order first miss | 25,249 | 94,188 | 58,059 |
| Calibrated expected vs full exposure | 1,604 | 33,596 | 3 |
| Calibrated expected vs `p=1/(k+1)` | 1,511 | 33,689 | 3 |
| Calibrated expected vs always skipping when eligible | 3 | 33,596 | 1,604 |
| Calibrated expected vs source-order first miss | 5,079 | 5,169 | 24,955 |

The first two rows use 177,496 matched groupings of 48,312 instances.
One reset trace is reused for every registered grouping of a given
instance. The remaining rows use 35,203 empty-support instances,
once each. The other 13,109 are support controls. Every support
check agreed, all per-list inequalities held, and the fast oracle
agreed with the independent checks. Whole and clipped costs differed
on 374 inputs. Static first miss reached 2,049/2 of optimum at
length 1,024.

The three calibrated regressions against full exposure were two
sparse instances and one mixed instance. Their respective family
maxima were `22299/21299` and `25019/24674`. One should distinguish
a stronger bound from favorable typical behavior. Full exposure or
its calibrated variant often loses to first miss, and skipping
whenever permitted won many more head-to-head comparisons than the
calibrated policy. Composition, repeated tiny cases and constructed
adversaries dominate the counts. No prevalence, timing, throughput or
deployment decision can be inferred from this synthetic mixture.

To verify from the repository root, first follow the
[input-generation instructions](runtime-flow-plan.md), then run

```sh
a=bench/results/runtime-accounting/flow
python3 -B -m bench.vldb.component_flow.experiment replay "$a/plan.json" "$a/raw.jsonl.gz" | cmp - "$a/summary.json"
```
