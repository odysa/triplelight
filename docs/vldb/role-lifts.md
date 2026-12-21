# Which ordered prefix maps preserve every decision?

The [guard](role-guard.md) gives explicit maps between filtered
and raw cuts. For a different representation one might only have
two collections of interruption certificates. Can **any** strictly
increasing maps align their decisions, consistently across a
workload? For the bipartite decision staircases of retained
reachability there is an exact test. Its cost depends on corner
counts, without expanding a tape or the Cartesian grid of cuts.
A single failed latest-preimage test does not settle this question.

The comparison is offline. It assumes the original and reduced
queries already have the same eventual answer. A map must align
the times at which that answer becomes available. It need not
identify logical postings or preserve witness IDs. Under the
paired comparison in
`bench/vldb/unified/radical/study/fixtures/prefix_debt/README.md`
a feasible map certifies a prefix-wise upper bound on rounds
for the specified sequence. Failure here only rules out this
particular proof strategy.

```mermaid
flowchart LR
  subgraph before["Independent testing"]
    A[Demand one] --> F[Choose a forward map]
    B[Demand two] --> G[Choose another map for the same cursor]
  end
  subgraph after["One shared map per raw cursor"]
    H[Cross the two staircases at corners] --> I[Endpoint thresholds]
    I --> J[Propagate requirements on shared axes]
    J --> K[Extremal lifts or contradiction]
  end
```

## Input and a conflict

A raw oriented start $i$ has positions $0,\ldots,N_i$. Its
reduced clock has positions $0,\ldots,m_i$. Distinct starts may
share the same reduced clock, with separate lifts into their raw
tapes. Each request uses one forward start $i$ and one reverse
start $j$. For a given request write $R$ for the upward-closed
set of decisive raw cuts, $Q$ for its reduced counterpart. Each
contains its terminal row and column. Encode each set by its
minimal points in increasing first coordinate order. This is the
existing [certificate interface](../../bench/vldb/crj/oracle/cut.py),
including the always decisive singleton $(0,0)$.

Seek strictly increasing integer functions
$\sigma_i:[0,m_i]\to[0,N_i]$ such that every request satisfies

$$
 (a,b)\in Q\quad\Longleftrightarrow\quad
 (\sigma_i(a),\sigma_j(b))\in R
$$

at every reduced cut. One may prescribe inclusive intervals for
any individual lifted depth, including initial and terminal
positions. Without such constraints, an initial lift may be
positive and a terminal lift can precede the raw end.

Consider the five IDs $x<y<t<s<v$ with $s\to x,y,t$ and $v\to y$.
Take globally live Marks. The forward tape from $s$ keeps $x,y$
and the list end, versus seven raw events with dead expansions.
There are no interior paths. For demand $(s,t)$ the forward
class arrival is one, while the raw arrival is three. The latest
inverse at depth one is one, so that inverse fails. The alternative
forward lift $(0,3,4,7)$ works. For $(s,y)$ alone the raw and
reduced direct depths are both two and the identity on the first
two positions works.

Both reverse searches first return $s$. Since neither demand is
decisive at the origin, any feasible reverse lift starts at zero.
The first demand therefore requires $\sigma_s(1)\ge3$ while the
second requires $\sigma_s(1)<2$. A solver acting on individual
pairs would miss the conflict.

If the lift must stay in the inverse image of each filtered
depth, the first demand alone fails. Its latest inverse already
ends too early. More generally, for sorted roles with unrestricted
literal meetings, condition (1) of the [guard analysis](role-guard.md#direct-proof-at-each-cut)
is necessary and sufficient for such a lift with immediate
class hits. Failure on an axis cannot be repaired by choosing an
earlier inverse on that axis, and the other lift must still map
zero to zero. The distinction matters when interpreting a feasible
unconstrained map as an actual posting subsequence.

## Sparse feasibility test

Reject $N_i<m_i$. Let $D_i=N_i-m_i$ and set

$$
 d_i(a)=\sigma_i(a)-a .
$$

Strict integer increase is equivalent to nondecreasing $d_i$ in
$[0,D_i]$. Reflect each reverse axis once, using
$e_j(u)=D_j-d_j(m_j-u)$. This too is nondecreasing. Two kinds of
thresholds will suffice.

| Literal | Meaning | Nondecreasing function tested |
|---|---|---|
| $X(i,a,r)$ | $\sigma_i(a)\ge r$ | $d_i(a)\ge r-a$ |
| $Y(j,b,s)$ | $\sigma_j(b)< s$ | $e_j(m_j-b)\ge D_j+b+1-s$ |

A threshold at most zero is true. One above its slack $D$ is
false. Eliminate these constants as they arise. For any staircase,
the neighboring minimal points $(u,s),(r,v)$ with $u<r$ and
$s>v$ give a maximal undecided cut $(r-1,s-1)$. These are all
the maximal undecided cuts.

* For each minimal decisive $(a,b)$ of $Q$ and each maximal
  undecided $(r-1,s-1)$ of $R$, impose
  $Y(j,b,s)\Rightarrow X(i,a,r)$. The image must escape that
  undecided rectangle.
* For each maximal undecided $(a,b)$ of $Q$ and minimal decisive
  $(r,s)$ of $R$, impose $X(i,a,r)\Rightarrow Y(j,b,s)$.
  The image cannot dominate that decisive cut.

These conditions are necessary. They suffice by monotonicity
since every decisive cut dominates a minimal one and every
undecided cut lies below a maximal one. To pin a lift to an
interval $[l,h]$, require its lower bound and forbid exceeding
$h$. For forward this sets $X(a,l)$ true and $X(a,h+1)$ false.
For reverse set $Y(b,l)$ false and $Y(b,h+1)$ true. The omitted
root argument is the one with the prescribed bound.

Every remaining bit tests a nondecreasing function at position
$u$ against threshold $z$. On the same axis, activation of $(u,z)$
implies activation of every $(u',z')$ with $u'\ge u$ and
$z'\le z$. Start with the true constant and follow all explicit
and same-axis implications. Reaching the false constant rules
out a solution.

**Reconstruction.** Otherwise assign each function at position
$w$ the largest reached threshold at any $u\le w$, default zero.
Every reached threshold is satisfied. Any other queried threshold
made true by this rule would already have been reached by a
same-axis implication. Thus this assignment satisfies the entire
system, including the original verdict constraints. Every
solution must satisfy all reached bits and preserve order, so
the reconstruction is pointwise least in the transformed variables.
It yields the **smallest forward and largest reverse lifts
simultaneously**. No choice of threshold values at unobserved
coordinates is needed beyond the step function just described.

## Complexity and scope

Write $Q^+$ and $R^+$ for minimal decisive cuts and $Q^-$ and
$R^-$ for maximal undecided ones. Let $M$ include the input size
and the sum, over the requests, of

$$
  |Q^+|\,|R^-|+|Q^-|\,|R^+|.
$$

There are $O(M)$ explicit implications and threshold incidences.
Avoid writing the possibly quadratic same-axis relation. Sort each
axis's threshold pairs by their position and keep the minimum
pending threshold in each subtree of a balanced binary tree.
When $(u,z)$ activates, search the suffix of positions at least
$u$ for thresholds at most $z$. Remove each reported point
permanently. A search reporting $k$ points visits at most
$O((1+k)\log(2+M))$ tree nodes, from one boundary path and a
path per report. Each bit activates once and every point is
removed at most once.

Total time is $O(M\log(2+M))$ and space $O(M)$ in a unit-cost
word model. Sorting can assign dense IDs to labels. The Python
implementation uses ordinary expected-time hashing for labels
and explicit arcs. Lift queries use binary search over the jumps.
The method can still be quadratic in the number of input corners
of a single request. It uses no array sized by the numeric tape
lengths.

Implication closure and geometric reporting are established
tools. See [Dowling and Gallier on Horn satisfiability](https://www.sciencedirect.com/science/article/pii/0743106684900141)
and [McCreight on dynamic three-sided searches](https://courses.cs.duke.edu/cps234/fall08/handouts/SMJ000257.pdf#page=1).
Here all coordinates are known before propagation and a static
tree with deletions suffices. The reduction also resembles
[monotone two-variable constraints](https://hochbaum.ieor.berkeley.edu/html/pub/HNaorSICOMP94.pdf#page=1).
The specific test combines the two opposing decision staircases,
the global reflection by orientation and sparse displacement
constraints. The same orientation convention must apply to every
use of a raw start. A general nonbipartite system need not admit
this implication-only form.

## Replay

The [solver](role_lifts.py) takes a dictionary of oriented
starts, a list of raw and reduced certificate pairs and optional
coordinate windows. The [tests](test_role_lifts.py) enumerate
strict maps directly and compare every decision on every cut.
They also check the simultaneous extremal property.

```sh
python3 -B -m docs.vldb.test_role_lifts
python3 -B -m unittest docs.vldb.test_role_lifts
```

| Family | Systems | Candidate maps | Feasible systems | Feasible maps |
|---|---:|---:|---:|---:|
| Every single demand through raw length three in each direction | 2,369 | 16,393 | 1,037 | 4,940 |
| Fixed-seed two-by-two coupled workloads with windows | 512 | 41,472 | 125 | 676 |

Other checks reproduce the five-term conflict and solve a
two-axis instance of lengths $10^{12}$ and $10^{18}$ with
prescribed endpoints and one interior corner. The large case
tests coordinate compression alone.
