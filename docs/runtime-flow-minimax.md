# Tight prices for clipping and constant conditional exposure

This follow-up retains the [V20 model](runtime-flow.md), including
the unit cost of starting every primary cursor, a free infinite
advance, and an obliviously fixed input. All competitive claims below
concern **empty support**. There are n ≥ 1 primary lists and k ≥ 1
fixed postings.

We prove two statements. First, forbidding clipped gaps costs a
factor up to `2−2/(n+2)` in the offline optimum, with a sharper
factor 1 for a single primary or a single spoke. Second, within the
V20 family of constant independent skip probabilities, the minimax
expected ratio to the **clipped** optimum is exactly

| Parameters | Minimax p | Worst-case expected ratio R |
|---|---:|---:|
| n = 1 or k = 1 | 0 | (k+1)/2 |
| n = 2, k ≥ 2 | 1/2 | (2k+3)/4 |
| n ≥ 3, k = 2 | 1/3 | 2−2/[3(n+2)] |
| n ≥ 3, k ≥ 3 | k/(2k+3) | (k+2−p)/2 |

The family fixes p using n,k only. A center normally exposes all
fixed postings. If the previous finite advance consumed two or more
distinct primary head values and some fixed posting other than the
previous winning posting misses now, omit the previous winner with
fresh probability p. Advance on the farthest exposed miss, breaking
ties by smallest posting index. The first center is always fully
exposed. The table does not optimize over other choices of probe order,
adaptive probabilities, winners or algorithms.

```text
Previous evidence                  Follow-up evidence
backward clipped range DP  ──────┐
whole endpoint enumeration ──────┼→ forward DP over predecessor windows
direct all-cuts checker    ──────┘          ↕
older constant coin upper bound  → sharper charges + matching witnesses
        unchanged source streams → independent follow-up stream
```

## Two forward optima

Let the sorted distinct primary union have N keys xᵢ indexed from
zero. A whole block starting at rank i and ending just before rank t
uses one fixed posting whose first key y ≥ xᵢ is absent at xᵢ and
has lower-bound rank t. For each fixed key y let z be its predecessor
in its own posting, using a sentinel smaller than all input keys
when necessary. Set `b=upper_bound(x,z)`, `t=lower_bound(x,y)`.
The set of feasible starts ending at t via this y is exactly
`[b,t)`. These intervals all share the same exclusive upper bound
t, so only the minimum b matters. Call it `B[t]`, or N for an empty
window. Also keep the minimum first rank strictly past the last key
of any posting as `B[N+1]`. An empty posting contributes rank zero
there. This extra slot permits a discounted infinite finish.

Clipping simply replaces `B[t]` by the suffix minimum over t and
all later slots. A valid witness extending farther is valid for
the prefix. Conversely every clipping comes from such a witness.

Let `C[0]=0`. Scan t upward through N computing finite prefix costs

```text
C[t] = 1 + min over B[t] ≤ i < t of (C[i] + owners[i,t)).
```

Empty minima are infinite. Take the minimum of `C[N]` and
`1+C[i]` for all `B[N+1] ≤ i < N`, then add startup n. This considers
every possible discounted last block. The clipped variant may include
a paid final move where a free infinite certificate was possible,
which cannot improve the minimum. A supported center is equivalent
to no finite complete certificate.

[The forward implementation](../bench/vldb/component_flow/whole.py)
maintains the minimum in a lazy range tree. When adding xᵢ, each
owner there increments all start ranks strictly after its previous
occurrence and through i. These are exactly the starts that count that
owner for the first time in the expanding prefix window. No prior
update reaches a newly inserted start. This costs
`O(n+k+(P+F+N) log(N+2))` for P primary and F fixed occurrences,
with the same hash-based rank collection convention as V20. Extra
space is `O(P+N+n)`. This removes the need to expand all possible
whole endpoints at every starting key.

## How much clipping can buy

Fix a clipped optimum of cost L+T. L counts blocks and T counts
startup n plus distinct-owner counts on ordinary blocks. A final
discounted block contributes no owner count. Follow its witnesses
at whole endpoints. At the first remaining center of any block,
its assigned posting is still absent through that block. The whole
move exits it and can cross later blocks. Thus at most L witness
probes are paid.

Charge each paid primary move to the block containing its old key.
At most one incoming action can consume keys in a block, because
a crossing raises the common frontier above a key in that block.
There is also at most one local action. An ordinary owner can
therefore cost at most one extra move in its block. Such an excess
move needs a pair consisting of an incoming and a local charge for
that same owner. For a discounted terminal block the only excess
is the incoming charge, since its local action would be infinite.

Let E count all excess moves. The ordinary blocks contribute at
most their distinct-owner counts and the discounted block at most n,
so `E ≤ T`. Also `2E ≤ nL`. Without a discounted block, each pair
uses two paid moves and at most L actions pay at most n moves each.
With a discounted block there are at most L−1 finite actions,
including the case of a skipped final block. Pair its incoming
excess with distinct startups among the n available. All these pairs
use disjoint charges and still consume at most nL. For L > 0,

```text
whole / clipped ≤ 1 + min(T,nL/2)/(L+T) ≤ 2−2/(n+2).
```

The second step maximizes at `T=nL/2`. For L = 0 both costs equal n.
With one primary, the old key is always the initiating minimum so
there is no crossing. With one fixed posting, a crossing that leaves
any local work would return a key inside the very interval from
which that posting is absent. Nor can a finite endpoint reach into
a discounted block when the only posting is absent throughout the
infinite suffix. These cases have E = 0.

### Alternating owners witness both decreasing bounds

For even L choose d participating primary owners, where `2 ≤ d ≤ n`.
Split them into classes of sizes floor(d/2) and ceil(d/2). In block
j, the class of parity j has primary keys aⱼ and bⱼ, with the
first a omitted. The order is `aⱼ < hⱼ < bⱼ < aⱼ₊₁`. Alternate a
designated posting gⱼ between 0 and 1. Every other posting contains
hⱼ and bⱼ, and gⱼ has neither. Give the final designated posting
an additional finite h_L larger than all primary keys.

At bⱼ there is only one miss. Its endpoint hⱼ₊₁ crosses aⱼ₊₁.
Starting at b₀ forces this whole execution. It costs
`n+L+d(L−1)+ceil(d/2)`, while clipping once per block costs at
most `n+L(1+d/2)`. Setting d = n proves sharpness of the clipping
factor as L grows for n,k ≥ 2. With additional fixed postings all
their keys follow the same nondesignated rule.

Each crossing also consumes two distinct primary values, and the
previous winner hits the next local b. Conditional exposure still
takes exactly these moves, paying k on the first center and k−p
in expectation thereafter. This gives a lower ratio

```text
A(d) = 2(k+d−p)/(2+d).
```

Use d = 2 for k ≥ 3, giving `(k+2−p)/2`, and d = n for k = 2,
giving `2−2p/(n+2)`. For n = 2 the two formulas coincide.

## Revised upper bounds

Use the [previous conditional proof](runtime-flow.md#selective-exposure-after-a-shared-advance).
Each offline block costs 1+d, where d is its owner count on an
ordinary block. A discounted terminal block uses d = n and receives
startup. Otherwise startup is charged separately at ratio 1. Recall
the four entry classes.

| Class | Event | V20 expected charge |
|---|---|---:|
| Z | Skipped ordinary block | d |
| X | Incoming crossing with local work or discounted suffix | k−p+d+min(d,n−1) |
| S | No crossing and first exposure forced complete | k+d |
| N | No crossing and previous multi-key advance allows the conditional rule | k+p(k−1)+(1+p)d |

A block N has a distinct immediately preceding block that was skipped
or had at least two owners. A short move within the same block forces
the next action to include its witness. The previous winner was
returned inside the interval and cannot be its missing witness.
When a discounted terminal witness is exposed the local final advance
is free. We carry over the original proof unchanged for n,k ≥ 3.

### Two primaries

Set `p=1/2`, `R=(k+2−p)/2` and `σ=(k+1)p−1=(k−1)/2`.
Move σ of each N block's charge to its immediate predecessor.
Classify blocks before observing any local coin. The transfer is
pathwise and preserves the total. The entry-class proof can always
charge σ to Z or to any block with d = 2, with one refinement
for equal heads below.

For d = 1, X costs at most 2R, S at most 2R and N after the credit
at most `k+1+kp−σ=2R`. Z fits even with the extra σ.
For d = 2, both X and S with σ fit 3R by direct substitution.
An N with d = 2 has the loose bound
`k+2+(k+1)p`. We save at least p² even if it in turn sponsors an N.

* **Distinct heads at entry.** If omission makes a short advance
  consuming both distinct heads, the second local action permits
  another independent omission. The expected saving on this branch
  is at least p. Moving only one head instead saves at least one
  primary charge. If omission exits the block or is ineligible, the
  unused second-action allowance suffices. Hence the loose expectation
  saves at least p². A block with fewer than two active heads enters
  this same bound by the one-move saving. The σ transfer to a successor
  can at most cancel the incoming credit.
* **Equal heads at entry.** A complete exposure exits and advances
  only equal old values, so it cannot sponsor an immediately following
  N. Sponsorship is possible with probability at most p. The incoming
  credit net of the expected outgoing transfer saves at least
  `(1−p)σ ≥ p²`. No assumption that the current coin is independent
  of the **next** block class is needed.

Consequently N with d = 2 costs at most
`k+2+(k+1)p−p²=3R`. All n = 2 cases satisfy the revised bound.

### Two fixed postings and n ≥ 3

Set `p=1/3`, `w=p/(n+2)`, `θ=1−w` and `R=2θ`.
Split every paid primary advance. Charge θ to its old-key block,
and w to its initiating block. A final move originating in a block
can spend at most wn of these initiating charges. An earlier short
local move cannot cross the boundary, so its total cost is at most
d. In a discounted block allocate θn of startup to the old-key
account and wn to the infinite final move. The same upper bounds
apply if that final block is skipped.

Before transfers, X costs at most
`2−p+2θd+wn=R(1+d)`. At d = n it saves an additional θ, since
at most n−1 old heads can arrive via a crossing. S costs at most
`2+θd+wn`, Z at most θd. An N has bound

```text
B(d) = 2+p+θd+wn+pd.
R(1+d)−B(d) = −2/3+d(2/3−w).
```

The deficit is exactly w for d = 1, while d ≥ 2 has more than
w of slack. Transfer w from each N to its immediate predecessor.
A predecessor with d = n always has room by the bounds above.
For d < n, the **last** action of a preceding block cannot move
a key in the following N, because N had no incoming crossing.
It cannot advance a later key either without eliminating that N.
Thus this last action moves at most d heads, saving at least w
from its wn allowance on every path that requires the transfer.
A skipped predecessor has no initiating action and enough slack
directly. This accounting pays every transfer without conditioning
a local expectation on its future outcome.

## Matching increasing lower bounds

### Repeat for n = 2

In each block use `c < c′ < d < d′ < s`. One primary owns c,d
and the other c′,d′. Posting zero contains only the s keys and
all other postings only the d keys. A single clipped witness per
block costs at most 3 after startup. The first block costs k+2
online. Each subsequent block starts with posting zero as the
previous winner after moving two distinct keys. Full exposure moves
both heads past the block. Omitting posting zero advances both to
the second pair, so the next exposure can omit its previous winner
with fresh probability p. That exposure always sees posting zero
and exits. Expected steady cost per block is

```text
(1−p)(k+2) + p(2k+3−p) = k+2+(k+1)p−p².
```

Divide by 3 for an increasing lower bound. It meets A(2) at p = 1/2
and the common value matches the upper bound.

### Sponsor for n ≥ 3

Use q = n−1 when k = 2 and q = 2 otherwise. Each repetition has a
q-owner block followed by a solitary-owner block. Their primary keys
and fixed sentinels have this order, with the initial a keys omitted.

```text
a₁ < … < a_q < h < b₁ < … < b_q < s < c < d
```

Primary i among the first q has aᵢ,bᵢ. One more primary has c,d.
Alternate the designated fixed posting g between zero and one.
Within a repetition it contains only s. Each other posting contains
h, every bᵢ, and d. Append a final h to the last designated posting.
Thus g witnesses both blocks separately and a clipped partition
costs at most q+3 per repetition after startup.

The incoming crossing lands at h, skipping the q distinct a values.
On the b minimum all postings except g hit, so the previous winner
may be omitted and g moves all q heads to the next repetition. On
c, g returns the next h and all other postings return d. Omitting
g now spends one extra local action at d. That short action moved
only one old key, so the second local exposure is full. Both branches
produce exactly the same next crossing. In steady state the q-owner
block costs `k−p+2q` with both primary charges and the solitary block
costs `k+1+kp`. The resulting increasing lower bound is

```text
(2k+2q+1+(k−1)p)/(q+3).
```

For k = 2 this is `2−(1−p)/(n+2)`, meeting A(n) at p = 1/3.
For k ≥ 3 it meets A(2) at `p=k/(2k+3)`. Each intersection equals
the corresponding upper bound.

The displayed limits are lower bounds even if a chosen clipped
partition is suboptimal. All constructions use fixed inputs and
can be extended to arbitrarily many repetitions, so no adaptive
adversary is required. For n = 1 no multi-key advance is possible
and the first center alone forces k+1 charges against 2 when any
one posting is empty there. With k = 1 every finite advance is
forced and the ratio is 1. Together these cases prove the table
as a supremum over finite negative inputs.

## Evidence and limitations

The [follow-up registration](runtime-flow-minimax-plan.md) at
`21644e4748d78a5d08a2071dac8e21ca5ff91076` was committed before
this sweep. The first run and an exact replay succeeded. The
[new stream](../bench/results/runtime-accounting/flow/minimax.jsonl.gz)
retains all 48,312 old inputs in order, followed by the 350 matching
adversaries at six probabilities. The [summary](../bench/results/runtime-accounting/flow/minimax-summary.json)
uses rational ratios throughout.

For each endpoint policy the forward DP agreed with its own earlier
oracle on all 35,203 archived negative instances. The clipped and
whole costs differed from one another on 374 of them.
The other 13,109 were recognized as supported. The revised expected
cost met every stated bound and agreed with unmerged coin trees on
all negative instances in the small exhaustive domain. Every one of
the 2,100 new finite cost formulas agreed. The largest observed
fraction of the clipping upper bound on Owners was 0.997406.
Finite examples illustrate the limit, while the proof establishes
sharpness.

| Revised vs previous p | Lower | Equal | Higher |
|---|---:|---:|---:|
| Old one-dimensional inputs | 0 | 4,093 | 0 |
| Old n = 2, k ≥ 2 | 1,340 | 25,535 | 0 |
| Old n ≥ 3, k = 2 | 0 | 629 | 39 |
| Old n ≥ 3, k ≥ 3 | 0 | 3,567 | 0 |
| Owners | 25 | 80 | 20 |
| Single | 0 | 80 | 20 |
| Sponsor | 20 | 80 | 0 |
| Repeat | 0 | 0 | 25 |

All 39 regressions in the old inputs occur with two fixed postings
and at least three primaries. The revised p is smaller there.
Repeat is purposely expensive for omission, and all 25 such cases
lose against the old p. Relative to **full exposure** the three old
losses persist. These outcomes illustrate why the minimax scope
and the cost model matter. They give no default policy for engine
execution and no measured query-latency result.

This work inherits the [prior-work boundaries](runtime-flow.md#prior-work-and-scope)
of the earlier experiment. It does not establish optimality beyond
the stated family or novelty of the general intersection problem.

## Replay

Regenerate the source and input plan as described in the
[registration](runtime-flow-minimax-plan.md), then from the repository
root run

```sh
a=bench/results/runtime-accounting/flow
python3 -B -m bench.vldb.component_flow.refine replay "$a/minimax-plan.json" "$a/raw.jsonl.gz" "$a/minimax.jsonl.gz" | cmp - "$a/minimax-summary.json"
```

## Continuous checks

CI pins SHA-256 of both registration documents and both summaries,
regenerates the input digests, reaggregates every archived line and
checks both uncompressed stream hashes. The commitments live in
[receipts.py](../bench/vldb/component_flow/receipts.py) under Git
revision history. They detect drift without authenticating a human
signer. The two complete algorithm replays above remain separate.

Five short tests cover ordering, clipping, infinite termination,
support, grouping, adversarial finite prices and explicit coin trees.
During test authoring one full-exposure expected price was set to 7
instead of 8. The fixture has two startup requests, two paid primary
moves and **two** complete groups of two probes each. The corrected
test counts all fixed postings on both visits. The earlier stream
checks and the model were unchanged.

```sh
python3 -B -m unittest bench.vldb.component_flow.test_flow
python3 -B -m bench.vldb.component_flow.receipts
```
