# A canonical branch set at the first overloaded event

Consider the [fixed forward emitter](pos-page-cut-proof.md) on one
completion permutation. A solution partitions each increasing chain
of logical ranks into contiguous intervals. Each extra cut costs one
pair. Let $K$ be the number of chains. We use at most 64 here, so
the 96 open slots never bind. The test is whether all compulsory
prefixes can fit the separate 496-page allocation. An interval's
last arrival immediately closes it. Releasing a finished prefix
earlier cannot increase its later occupancy.

A direct terminal charges no occupancy at its own event. A staged
nonsingleton charges the whole appended interval at the terminal,
then releases it. Singletons bypass. At all other events the run's
charge is the page-rounded size of the prefix through the most recent
arrival. These rules also specify the state at an event of a different
chain.

## Postponement lemma

Let $D$ be the cuts already fixed. At the first overloaded event
$t$, consider the current interval $[s,j]$ of each chain with positive
charge. Its most recent rank by this event is $k$. A break at $e$
deletes the link from $e$ to $e+1$. Form a set with one candidate
per contributing chain.

| Condition | Candidate break |
|---|---|
| Another chain has the event | $k$ |
| This chain receives a direct-mode body | $k$ |
| This chain stages an append and $s<k$ | $k-1$ |
| This chain receives its first staged body | $k$ |

The first, second and fourth rows have $k<j$ because a closed interval
would have zero charge. In the third row, choosing $k-1$ may save
**zero** pages immediately. Keep that option. Splitting once there
and then bypassing the newly isolated body may be necessary.

**Claim.** If $D$ has a feasible refinement using $d$ more breaks,
then some feasible refinement using at most $d$ more breaks contains
a candidate from the table.

**Proof.** A feasible refinement must reduce the contribution of
some positive chain at $t$. Fix one such chain. In the first two
rows a reduction requires a new cut at or before $k$ inside the
current interval. In the third row a cut at $k$ alone leaves the
full staged prefix at this event. A reduction therefore requires
a cut at or before $k-1$. In the last row only the outbound cut
can turn the incoming body into a singleton.

If the indicated candidate is absent, move the latest one of these
new cuts to the candidate. Before $t$ the changed plan still refines
$D$. Any split weakly decreases occupancy, since every prefix is
either absent or a suffix of the old prefix. All events before $t$
already fit under $D$. At $t$, cutting after $k$ in the first two
rows releases the whole charged prefix. In the third row the changed
interval starts at $k$, so its current charge can only decrease.
After $t$ the changed interval starts at least as late as the one
in the feasible refinement. All other cuts after the candidate
remain in place. Each new charge is bounded by the corresponding
old charge. This proves feasibility and preserves the cut count.

The proof uses the hereditary occupancy rule and a uniform cost per
cut. It would need reconsideration for nonuniform request costs,
partial writes, a transfer penalty depending on the preceding run,
or reordering across a descent.

## Search and certification

The [search](../bench/vldb/packed_study/page_branch/search.rs)
starts at the unbroken chains and branches on the above candidates.
It sweeps until the next violation, immediately retrying the event
when an older prefix is removed. Consuming an incoming singleton or
direct terminal skips to the next event. No later refinement can
introduce a new violation before the current event.

With a budget of $d$ extra cuts there are at most
$\sum_{i=0}^d K^i$ nodes in the unrestricted branch tree, since each
step permanently deletes one link and there is at most one active
prefix per chain. The decision problem is therefore fixed-parameter
tractable in $(K,d)$ by direct enumeration. This bound is exponential
and can be large even with ten chains. A bounded depth-first traversal
proves optimality only if it covers every necessary branch or if a
known lower bound matches a feasible solution.

The implementation also uses per-interval capacity and a conditional
price bound. At the current event $t$, all future candidates in a
chain must occur no earlier than the most recent rank already
processed in that chain. This follows directly from the table,
including when the chain is about to stage an append. Hence the
earlier links within the pending prefix can be fixed when certifying
the remaining **canonical** descendants. The postponement lemma
ensures that this restriction retains an optimal global branch.

## Pricing only the unprocessed suffix

Use the sparse nonnegative event prices $h_u$ from the
[rounded control](pos-page-cut-results.md). Put
$H(t)=\sum_{u<t}h_u$, $H_i=H(t_i)$ and $a=1$ for staged terminals
or zero for direct terminals. Let $Q(s,k)$ be the rounded bytes of
ranks $s$ through $k$. An interval $[s,j]$ may extend only to a
physically legal terminal, taking its final service rule into
account. Let $\ell_s$ be its latest legal endpoint, or $s$ for
singleton-only service.

For a fresh run starting at $s$, let $F_s$ be the minimum priced
cost through the end of that chain. Include $S=2^{46}$ per run.
Use zero cost beyond the chain. For a run anchored at $s$ that
must continue past $k$, define $R(s,k)$ as the minimum remaining
charge starting at $t_k$, **excluding** its own setup. Use infinity
when $k\ge\ell_s$. For $s\le k<\ell_s$,

$$
R(s,k)=Q(s,k)(H_{k+1}-H_k)
  +\min\{aQ(s,k+1)h_{t_{k+1}}+F_{k+2},\ R(s,k+1)\}.
$$

The two alternatives finish at the next arrival or continue again.
Thus $F_s=S+\min\{F_{s+1},R(s,s)\}$. The [suffix
table](../bench/vldb/packed_study/page_branch/dual.rs) computes
these entries backward. Each chain has its own zero boundary even
when the next chain starts at the following rank.

At a branch node, $K+|D|$ setup charges already count all fixed
intervals including each current suffix. A completed chain requires
no more charge. An unopened suffix at $s$ adds $F_s-S$. For a
pending interval from $s$ through rank $k$, the extra cost from
event $t$ onward is

$$
\min\{F_{k+1},\
R(s,k)-Q(s,k)(H(t)-H_k)\}.
$$

The first term closes at $k$, the latest prior arrival. The second
subtracts the expired portion of an interval that will continue.
All discounted charges are for events strictly before $t$. Add
these per-chain minima and the setup charges. Subtract
$B\sum_{u\ge t}h_u$ for the remaining capacity. Any feasible
canonical continuation fits every remaining event, so the result
divided by $S$ is a lower bound. The worker prunes only when this
value exceeds the incumbent minus one pair. A separate greedy
longest-legal-prefix count bounds the remaining number of intervals
using the same anchors.

For $A=\sum_s(\ell_s-s)$ stored continuations, preprocessing takes
$O(n+A)$ time and words for the price table. The event-to-chain
clock costs $O(nK)$ additional words in this offline implementation.
A bound costs $O(K)$ per visited node. The ordered arm may evaluate
up to $K$ trial children before choosing a traversal order.

```mermaid
flowchart LR
    subgraph Previous
        R[Rounded prices] --> L[Root lower bound]
        E[Staged eviction] --> U[Feasible count]
    end
    subgraph Search
        R --> T[Remaining-price table]
        U --> I[Incumbent plan]
        L --> P[First overload]
        P --> C[One useful break per active prefix]
        T --> D[Conditional pruning]
        C --> D
        D -->|Unresolved| P
        D -->|Feasible| I
        D --> V[Recorded branch tree]
    end
    subgraph Check
        V --> X[Independent coverage and suffix minima]
        I --> Y[Independent event replay]
    end
```

## Independent verification

The [small tests](../bench/vldb/packed_study/page_branch/tests.rs)
enumerate every permitted cut set to verify the unrestricted optimum,
individual-cap minimum and root support. The [witness
checker](../bench/vldb/packed_study/page_branch_check.py) reconstructs
the occupancy of every improved and returned plan using clock
difference arrays. The [proof checker](../bench/vldb/packed_study/page_branch_proof.py)
uses a shortest completed tree for each exact claim beyond the
original page lower bound. It checks **sets** of necessary child
breaks, independently of the traversal order. For leaves it computes
the remaining price by walking candidate terminal ranks, with no
backward continuation recurrence. Subtrees whose fixed cut count
already reaches the final feasible witness need no additional
inspection. An incomplete cover, insufficient price or uncovered
feasible improvement causes verification to fail.
