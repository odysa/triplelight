# A threshold sweep for bounded competitive reachability joins

On a stream of path demands, how much extra traversal buys a hard cap
on retained events? This is an analysis of one physical operator in
TripleLight. The metric counts every reload. It excludes controller
CPU time, user-space bytes, physical block reads and the upstream cost
of producing the demands.

The [earlier phase algorithm](crj-eviction.md) keeps a matching and
reconstructs an integral cover. Its worst-case bound grows with cache
size even at a fixed capacity advantage below two. Here a failed
request updates two integer counters. The algorithm keeps one
integral prefix state and can change its orientation while the stream
continues. With any fixed positive capacity advantage, its bound is
independent of the graph and cache sizes.

```mermaid
flowchart LR
    subgraph Before
      L[Unresolved pair] --> E[Insert dependency edge]
      E --> M[Matching and cover]
      M --> B[Repair or restart the phase]
    end
    subgraph After
      U[Unresolved pair] --> I[Increment next-token heights]
      I --> A{Mass fits}
      A -->|yes| S[Keep or advance threshold]
      A -->|no| R[Lower positive heights and reverse sweep]
      R --> S
      S --> T[Truncate both roles]
      T --> G[Load missing suffixes]
      G --> P{Live proof}
      P -->|no| U
      P -->|yes| O[Return Boolean]
    end
```

## Contract and theorem

Use the [ordered replay model](crj-eviction.md#comparator-and-physical-meaning).
Each forward or reverse root has its own deterministic event stream.
A retained state consists of one prefix per root and role. The empty
state costs zero. Extending a prefix by one costs one even if that event
was seen earlier. Truncation is free. Each occurrence needs a live proof.
Neither side may reuse a verdict after losing its proof. We count
neighbor and list-end events. Undo must restore the cursor, queue and
first-discovery state exactly.

A request specifies a left and right root. The controller can ask
whether the two retained prefixes suffice and, if so, obtain a Boolean.
A negative answer is a success. Decidability is monotone in both
lengths. Exhausting either side suffices, so both next events exist
after an unresolved test. This includes endpoint discovery, exhaustion,
and compatible interior meetings on the same predicate. The predicate
is hidden. The algorithm gets no staircase, future demand or graph
lookahead. A free identity under star requires the usual active-graph
check, while plus needs a genuine positive walk.

Write $D_h$ for the least number of purchases by any offline service
sequence with $h$ event slots, starting empty. Offline can prefetch,
choose different certificates and replace its entire state at each
request. Define, for positive integers $h<k$,

$$
m=1+\left\lfloor \frac{2h}{k+1-h}\right\rfloor,\qquad
L=m+2,\qquad B=hL,\qquad b=1+\lfloor B/m\rfloor.
$$

**Theorem.** If $D_h$ is finite, the deterministic
[integer sweep](../bench/vldb/crj/eviction/heights.py) serves every
request, keeps at most $k$ live events at every instant, and buys

$$
W\ \le\ \left(1+\frac{2(k-2)}{b+2}\right)m(m+2)D_h.
$$

In addition to live events it uses $O(hL)$ words of counters, root
identifiers and auxiliary state. It keeps the speculative output
separately. For $k=\lceil(1+\epsilon)h\rceil$ with
$0<\epsilon\le1$, work is $O(\epsilon^{-2})D_h$ and extra space is
$O(h/\epsilon)$ words. The additive term in the work guarantee is
zero. For $k>2h$ one may use the guarantee at $2h$ by leaving surplus
slots unused. The proof also works mathematically at $k=h$ with
$m=2h+1$. The artifact below restricts its parameter to $k>h$.

**Scope.** The controller can refuse on streams with infinite $D_h$,
including some that fit $k$. A refusal certifies infeasibility at
$h$. It cancels the entire speculative answer. This is a reference
implementation. The result gives no wall-clock guarantee or fixed
byte bound for the production Rust executor.

## Live state and updates

A token is a role, a root and a one-based event position. Give every
token an integer height $z_i$ in $[0,m]$, initially zero. Along a
root they are nonincreasing. Store only positive heights. Let
$M=\sum_i z_i$. A threshold $t\in\{1,\ldots,m\}$ makes the following
tokens live.

| Role | Live when |
| --- | --- |
| Forward | $z_i\ge t$ |
| Reverse | $z_i\ge m+1-t$ |

Each token occurs in exactly $z_i$ thresholds. For $M\le B$ the
average load is at most $B/m=h+2h/m<k+1$. The loads are integers,
so at least one threshold fits $k$. Begin at the smallest fitting
threshold and sweep upward. A downward sweep begins at the largest
one. Use the same threshold until its load exceeds $k$.

When a test fails at prefix lengths $x,y$, let $u,v$ be the next
forward and reverse tokens. Every service state for this occurrence
contains $u$ or $v$. Otherwise its two prefixes would be contained in
the failed ones. Also $z_u\le t-1$ and $z_v\le m-t$.

1. Raise each of $z_u,z_v$ by one. Restore nonincreasing order within
   each root. The sum of the two old heights is at most $m-1$, so each
   new height is at most $m$. This adds exactly two units of mass.
2. If $M>B$, lower every positive height by one and reverse the sweep.
   Before lowering there are at least $\lfloor B/m\rfloor+1\ge h+1$
   positive tokens. This removes at least the overflow, which is at
   most two. The old threshold fits after lowering because final
   heights are componentwise at most their pre-update values.
3. Use the first fitting threshold in the current sweep direction.
   Between lowerings every rejected threshold stays infeasible, so
   the search never needs to wrap around. At a reversal begin at the
   new extreme. Only the final choice is materialized. Truncate on
   both sides before loading any additional events. Retry the test.
   If both relevant lengths are unchanged, its outcome is unchanged.

The two next tokens are the first non-live positions. Every earlier
height strictly exceeds the relevant next height. Consequently the
increment already respects order. An implementation may equivalently
raise the first member of the equal-height block. This also proves
that an unpurchased counter never causes an access beyond the last
event of a finite traversal.

The positive-token count, including during the update, is at most
$B+2$. Two arrays of threshold populations let the controller test
load without a scan over roots. At a switch, reconstruct the two
live prefix maps from the counters. A direct implementation scans
$O(B+m)$ entries then. This cost can dominate event service.


## Proof of work and termination

Fix an optimal offline path. Write $a_i\in\{0,1\}$ for membership
of token $i$ in its service state for the current request. Hold
that state fixed throughout the retries for this request. Define

$$
\Phi(z,a)=\sum_i\left[z_i(z_i+1)-2La_i z_i+L(L-1)a_i\right].
$$

Terms for absent offline tokens are nonnegative. For present tokens
the term is $(L-z_i)(L-1-z_i)\ge0$. Only finitely many terms are
nonzero. The potential starts at zero.

**Local repair.** The increment changes the potential by

$$
2(z_u+z_v+2)-2L(a_u+a_v)
\ \le\ 2(m+1)-2L=-2.
$$

Here the heights on the left are pre-increment values. The inequality
uses the necessary two-token disjunction. Sorting within a root could
only decrease the potential, since the offline ones form a prefix.

**Global lowering.** With $M$ measured after the increment and before
the lowering, the potential change is

$$
-2M+2L\sum_{i:z_i>0}a_i \le -2M+2Lh\le-2.
$$

**Movement of the comparator.** Inserting an offline token increases
the potential by at most $L(L-1)$. A deletion increases it by at most
$2Lm-L(L-1)=L(L-3)$. The number of deletions is at most the number
of purchases, since the comparator starts empty. If $T$ is the
number of repairs and $D$ the number of lowerings, write $Q$ for the final live size.
Every live token has a positive height. Its final potential contribution
is at least two, even when the comparator owns it, since $z_i\le L-2$.
Retain this terminal credit when summing.

$$
2(T+D+Q)\le [L(L-1)+L(L-3)]D_h,\qquad
T+D+Q\le A=m(m+2)D_h .
$$

This bound charges movement across the entire stream, even when
evictions occur inside a single request.

**Finite refusal.** At the start of any request, compare to a
hypothetical fixed feasible vector of size at most $h$. Its potential
is at most $(m+1)M+hL(L-1)\le2hL(L-1)$. After $hL(L-1)$ unsuccessful
repairs another failed test would permit a further decrement of at
least two from a nonpositive potential. This is impossible. Refusing
at that point therefore proves that no such vector exists. When the
predicate is free or the first live test suffices there is no repair.

### Why switching does not multiply the bound by the cache size

An epoch ends with the repair that lowers all positive heights. Charge
the resulting threshold change to that ending epoch. First consider
an upward sweep.

* In every nonterminal repair the forward cutoff can only increase.
  The forward heights gain one unit in total. At most one forward
  event can therefore enter. The reverse cutoff can only decrease
  and reverse heights are nondecreasing. No live reverse token leaves.
* At the terminal repair each final height is between the old height
  minus one and the old height. The previous threshold fits, so the
  new largest fitting threshold $t'$ is at least the old $t$. No
  forward token enters. If $t'=t$, no reverse token enters either.
  If $t'>t$, the reverse cutoff drops by at least one, retaining
  **every** previously live reverse token.

Thus all reverse purchases in that completed epoch are distinct
members of a single state of size at most $k$, either just before or
just after its terminal repair. The opposite sweep exchanges roles.
The side with the increasing cutoff buys at most $T-D$ events across
all epochs since it cannot buy on a terminal repair. The other side
buys at most $kD$ in completed epochs. In the last unfinished epoch
every purchase on that side remains live at the end, so it contributes
at most $Q$. Charging that final partial epoch to the terminal potential
avoids an additive cache-sized term. Thus

$$
W \le T-D+kD+Q \le A+(k-2)D.
$$

Each lowering removes at least $b$ mass units. Since $bD\le2T$,
we have $(b+2)D\le2(T+D)\le2A$. Substitution proves the theorem.

## A lower bound and the remaining gap

Even one-hop RDF demands give the classical deterministic paging
obstruction. Take $k+1$ disjoint directed arcs with the same predicate.
Request positive reachability from the tail to the head of a single
arc at a time. Its first forward or reverse event suffices. Neither
can help a different arc. With $k$ slots some arc lacks both first
events. Request such an arc at each step. Against a deterministic
controller the resulting length-$N$ sequence is fixed and costs it at
least $N$ purchases.

For this fixed sequence, consider a randomized feasible comparator
using only forward events. After a request for arc $i$ it retains
$i$ and a uniformly random $(h-1)$-subset of the other $k$ arcs.
Initialize at cost $h$. If the next requested arc $j$ is missing,
replace $i$ by $j$, otherwise leave the set alone. For $j\ne i$,
the retained set contains $i$ after the transition exactly when
$j$ was present, with probability $(h-1)/k$. Conditional on either
case, symmetry gives a uniform choice among the remaining arcs.
This proves the invariant. The expected cost per transition is at
most $(k-h+1)/k$. Some deterministic offline path does at least as well
as this expectation. Letting $N$ grow yields a lower bound

$$
\frac{k}{k-h+1}.
$$

In particular the worst-case dependence on $\epsilon$ is at least
linear in $1/\epsilon$ for growing $h$. The quadratic upper bound
leaves a factor of order $1/\epsilon$ open. This argument uses
repeated requests and the live-proof rule. It gives no lower bound
for a system allowed to memoize free verdict bits indefinitely.


## Prior results and interpretation

The [paging model of Sleator and Tarjan](https://www.cs.cmu.edu/~sleator/papers/amortized-efficiency.pdf)
motivates comparing distinct capacities. The example above embeds
the ordinary paging lower bound using disjoint arcs.
[Epstein, van Stee and Tamir, Section 5](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf#page=12)
already buy both alternatives under resource augmentation for two-page
requests. [Chiplunkar and Vishwanathan](https://arxiv.org/abs/1206.5392)
treat general request sets on a uniform metric. Lower bounds for
unrestricted pairs cannot automatically be applied to role-separated
prefixes. Even one of our requests can reveal a sequence of missing
disjunctions before it becomes decidable.

There is a related fractional formulation. Insert a covering
constraint $x_u+x_v\ge1$ on each failure and a cardinality constraint.
Within the current request every such covering constraint is necessary
for a valid integral service. Drop them when changing requests.
[Bhattacharya, Buchbinder, Levin and Saranurak, Theorem 1.1](https://arxiv.org/pdf/2304.01889#page=2)
give a fractional movement result for positive bodies with extra
packing capacity. That theorem permits fractional coordinates.
Using prefix cursors requires a rounding and movement argument.
The construction here updates integers and needs only the two
frontier positions. The contribution under test is the combination
of failure-driven updates, complementary integer thresholds, and
reversal at a mass overflow with a bound on total actual purchases.
The potential and threshold techniques in isolation are familiar.
We make no claim of optimality or priority.

## Reproducible checks

```sh
python3 -B -m unittest discover -s bench/vldb/crj/eviction -t .
python3 -B -m bench.vldb.crj.eviction.checks
python3 -B -m bench.vldb.crj.eviction.height_checks
```

The [public ledger](../bench/results/crj-eviction/heights/checks.json)
is backed by a [per-instance record](../bench/results/crj-eviction/heights/checks.jsonl.gz).
We compare 1,296 abstract grids and 4,096 directed graph cases at six
capacity pairs, giving 32,352 attempts. Graph cases enumerate all
512 directed graphs on three vertices, both orientations, star and
plus, and endpoint-only and meeting evidence. The independent dynamic
program and calendar enumeration agree on offline cost. An additional
replay uses live, reversible BFS cursors with no access to the offline
profiles. Each completed output is checked against transitive closure.
The controls share the same requests and online capacity.

The table includes only graph cases. The middle columns sum event costs
over the subset with finite $D_h$. The refusal columns cover **all**
4,096 attempts per row and include paid events discarded on fallback.
The maximum ratio is per instance with a positive finite denominator.

| $k/h$ | Finite | $\sum D_h$ | Sweep | `near` | Wins / losses | Max ratio | Refusals | Wasted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2/1 | 360 | 2,564 | 3,516 | 3,884 | 208 / 116 | 2 | 3,376 | 34,956 |
| 3/2 | 2,076 | 16,698 | 32,946 | 33,388 | 966 / 870 | 3 | 1,516 | 56,222 |
| 4/2 | 2,076 | 16,698 | 32,940 | 29,030 | 552 / 1,310 | 2.9 | 934 | 28,202 |
| 5/4 | 3,866 | 30,978 | 76,378 | 81,550 | 2,008 / 1,582 | 4.3 | 76 | 12,002 |
| 6/4 | 3,866 | 30,978 | 65,676 | 72,262 | 1,866 / 1,596 | 3.6 | 56 | 5,816 |
| 8/4 | 3,866 | 30,978 | 59,340 | 61,018 | 1,874 / 1,626 | 11/3 | 36 | 2,912 |

The aggregate reverses at $4/2$. Even the largest observed ratio at
$5/4$ is far below the proven bound of 61.25. With that setting 13,146
of 100,074 repairs leave the relevant prefix lengths unchanged. These
observations motivate fewer controller operations and reuse of spare
slots. They cannot support a latency or throughput claim. The cases
are correlated enumerations, and $D_h$ can change with $h$.
