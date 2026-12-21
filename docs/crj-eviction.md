# Competitive replay under a hard limit on live traversal events

A bound on resident roots still lets one cursor retain a large frontier.
A bound conditional on the eviction schedule can also allow that schedule
to be arbitrarily bad. Here an ordered stream competes against **every
offline eviction schedule** with at most $h$ live event records. The
online algorithm has $k$ slots. The two limits include the current proof.

With the same number of slots on each side, a failed membership test
can expose one missing edge in an implicit bipartite graph. Keep a
matching and a small alternating forest. Use them to change which
prefixes are resident, paying again for every reloaded event. The
`near` algorithm below has a tight worst-case work ratio for this policy,
including when $h=k$. Its worst-case factor grows quadratically at equal
capacity. With twice the space the much simpler `flush` policy has the
better guarantee.

These are [executable reference algorithms](../bench/vldb/crj/eviction/).
No production path or default changes here. Their sharpness examples use
distinct RDF endpoint pairs and empty adjacency lists.

```mermaid
flowchart LR
  subgraph Before
    E[Evict between finished tests] --> C[Clone roots by residency]
    C --> P[Price one fixed residency history]
  end
  subgraph After
    S[Ordered request] --> T{Current proof}
    T -->|complete| O[Return Boolean]
    T -->|missing| M[Insert one necessary edge]
    M --> R{Cover fits}
    R -->|yes| A[Truncate tails then refill]
    R -->|no| F[Reset or report infeasibility]
    F -->|reset| T
    A --> T
    S --> B[Offline profiles]
    B --> D[Optimize service states]
    B --> K[Enumerate witness calendars]
    K --> V[Cross-check optimum]
    D --> V
  end
```

## Comparator and physical meaning

Fix a deterministic sequence of adjacency events per role and root.
A returned neighbor and an end-of-list each consume one event. A token
$(v,i)$ means the $i$th event of role-root $v$. The two roles of one ID
are independent. A state $x$ retains precisely tokens $1,\ldots,x_v$ for
each $v$. State zero is empty. Discarding a suffix is free in this work
metric. Reloading it costs its full length.

At position $t$ a request supplies two role-roots. Its unknown monotone
predicate says whether the two current prefixes suffice for a Boolean
answer. A proved negative counts as decided. A free answer needs no
tokens. The [walk adapter](../bench/vldb/crj/eviction/traversal.py)
uses discoveries, exhaustion and optional interior meetings. Its star
identity checks active-graph membership. For plus, coincident unexpanded
seeds cannot certify a cycle. It logs first arrivals, repeated edges
and list ends so that rolling back also restores queue order and the
position inside a list. All non-free prefixes are contiguous from zero.

A legal service vector $x^t$ certifies request $t$ and satisfies
$\sum_v x^t_v\le h$. The offline optimum is

$$
D_h=\min_{x^1,\ldots,x^n}\sum_{t=1}^n\sum_v
          \max(0,x^t_v-x^{t-1}_v),\qquad x^0=0.
$$

The minimization knows the full sequence and every predicate, including
future requests at a phase reset. It may prefetch and discard arbitrarily.
Between services, truncate to the componentwise minimum of the adjacent
vectors, then grow to the next vector. This stays within capacity and
attains the transition cost. No other transition can load fewer new tokens.
The optimum is finite exactly when each request individually has a
certificate of cost at most $h$. The [unbounded static optimum](crj-theory.md)
lower-bounds $D_h$ by taking each coordinate's maximum over time.

Both sides must present a valid live certificate for each occurrence.
There is no reusable table of old pair verdicts. Repeated bindings are
served in order. The output is speculative until the final request. A
refusal discards it and keeps the event charge. Candidate production,
answer storage, immutable graph storage, the adjacency cache, allocator
overheads, CPU to undo events and scheduling are all separate. An event
cap plus $O(k)$ words of metadata is a structural bound. It gives
neither a byte-for-byte process cap nor a latency guarantee. For example,
a highly compressible cursor could retain more evidence per byte.

## From a failed test to a small maintained cut

If the current pair $(s,t)$ fails at lengths $(i,j)$, every service
of this request must contain token $(s,i+1)$ on the left **or** token
$(t,j+1)$ on the right. This follows by contraposition of monotonicity.
These next events exist because exhaustion is decisive. The implication
is necessary even when neither event by itself would settle the request.
A hidden meeting staircase can expose many successive implications.

Insert an edge between those two tokens. Its implicit rectangle includes
all edges between left positions through $i+1$ and right positions through
$j+1$ for those roots. Each weaker edge is also necessary. Rectangles can
be combined. Any minimum vertex cover of the resulting bipartite graph
is already a prefix allocation. If it selects a later token while missing
an earlier one of the same role-root, all neighbors of the later token
are selected and that token can be removed.

Let $r$ denote maximum matching size. The standard alternating search from
unmatched left tokens reaches a set $Z$. The cover consisting of
unreached left tokens and reached right tokens has size $r$. Indeed every
edge is covered, no unmatched right is reached, and each matched edge
contributes exactly one token. Call this the forward extreme. Every
minimum cover selects one endpoint per matching edge and no free token.
Following alternating paths from unmatched left tokens forces every
reached right token into every minimum cover. Consequently the forward
extreme contains the largest left set and the smallest right set, by
inclusion. Exchanging roles gives the reverse extreme.

**Sparse maintenance.** Retain the matching plus one predecessor edge per
reached token on the opposite side, interpreted again as rectangles.
This is at most $2r$ edges. All retained edges descend from genuine failed
tests. Their rectangles lie inside the previous graph. The matching still
certifies rank $r$ and its edges plus the predecessors still realize
every needed alternating path. Thus the chosen extreme is unchanged by
pruning. Future extrema can differ from those of a full-history algorithm.
For example, add the four unit edges $(1,1),(2,1),(2,2),(3,2)$ in that
order with the forward tie-break. After three edges two matching edges
suffice. After the fourth, the sparse cover takes left 1 and right 2,
while the full graph forces both right tokens. Old obligations can be
forgotten because the corresponding requests have been served or will
be retested before output. The next purchase still depends on a real
failed test.

The [implementation](../bench/vldb/crj/eviction/frontier.py) keeps the
matching across insertions. At a minimum cover, adding either missing
next token suffices for the newly inserted rectangle. Hence the new rank
is unchanged or one larger, requiring at most one augmentation.
Alternating search needs only the earliest unmatched left token per
root, which subsumes every later unmatched token's neighbors. As earlier
left positions are reached, pop newly usable rectangles in descending
left endpoint order. Each right root exposes only its previously unseen
neighbor suffix. At most $r$ matched right tokens and one free right
token enter a search. Sorting plus a constant number of such searches
uses $O((k+1)\log(k+2))$ expected time per repair and $O(k+1)$ auxiliary
words, assuming usual expected constant-time hash access. This includes
the transient rank $k+1$ obstruction. No complete rectangle is built.

## Online policies and guarantees

Write $p=\lfloor k/2\rfloor$. Each policy starts empty and retests the
current request after every change. `flush` requires $k\ge2$. All other
policies work for every positive integer $k$.

* `flush` pays both next events unconditionally on every failed test.
  If $p$ rounds are resident and another test fails, drop all state
  before retrying that request.
* `cut` starts with the empty matching. On failure insert the next edge
  and replace the current state with the forward extreme.
* `hybrid` starts like `flush`. After $p$ pairs, hand the matching of
  these pairs plus the next missing edge to `cut` without first flushing.
* `alternate` makes the same handoff. Begin with the forward extreme.
  Whenever rank increases again choose the opposite extreme. Maintain
  that preference while rank stays fixed.
* `near` also begins with the forward extreme. On each later rank
  increase choose the extreme requiring fewer new tokens, breaking ties
  toward forward. Keep this orientation at the same rank.

For cut-based policies, reaching rank $k+1$ triggers a reset before
moving any cursors. If a fresh phase containing only the current request
overflows, report refusal. A phase is the work from an empty state until
the next reset or the end. A reset may interrupt an unresolved request.
It never erases the work already charged.

**Theorem.** For the row's rank cap $q$ and phase bound $B$ below, on
every stream with finite $D_h$ and $1\le h\le q$ the policy terminates
successfully, keeps at most $k$ live records, and spends

$$
                     W\le {B\over q+1-h}\ D_h .
$$

| Policy | $q$ | $B$ |
|---|---:|---:|
| `flush` | $p$ | $2p$ |
| `cut` | $k$ | $k(k+1)$ |
| `hybrid` | $k$ | $k(k+1)-p^2$ |
| `alternate` and `near` | $k$ | $\big(k(k+3)-p(p-1)\big)/2$ |

The constant in each row is tight for that particular policy, as a
supremum over finite streams. This does not establish optimality among
online algorithms.

### Proof of phase costs

In a paired prefix, each failure gives two fresh endpoints, disjoint
from every earlier pair of that phase. The edges form a matching and
the actual allocation contains both ends of every edge. The handoff
failure adds a $(p+1)$st disjoint edge. Taking all left endpoints of
the matching is a feasible prefix cover of size $p+1$, so the handoff
buys exactly one token after discarding the unneeded side.

While rank stays $r$ and the current preference is forward, the next
minimum cover also minimizes the old sparse graph. By extremality it
can only lose forward tokens and gain reverse tokens. At least one
change is required by the failed test. The symmetric statement holds
for reverse preference. This strict progress permits only finitely many
repairs per rank. Truncation on both sides precedes growth, so the peak
never exceeds the larger of the two adjacent sizes.

For `cut` each new rank $r$ costs at most $r$ to enter and at most
$r$ more until it ends. Summing through the phase's final rank $d$
gives $d(d+1)$. For `hybrid` use $2d$ through the paired prefix.
For $d>p$ the handoff saves $p$ compared to charging a full $p+1$
on entry, giving

$$
2p+1+(p+1)+\sum_{r=p+2}^{d}2r=d(d+1)-p^2 .
$$

For the two changing orientations, consider a forward-preferred rank
$r$ that ends with $x$ reverse tokens. At most $x$ reverse tokens
were bought since entry. When rank increases, the old cover plus the
new right token is optimal. Hence the reverse extreme contains **every**
old right token and only a subset of the old left tokens. Its transition
costs at most $r+1-x$. Both `alternate` and `near` spend at most that.
Thus an entire rank after entry, **including the next transition**,
costs at most $r+1$. Exchange roles at a reverse-preferred rank. At
the last rank $d$, charge at most $d$ after entry. For $d>p$ this gives

$$
2p+1+\sum_{r=p+2}^{d}r+d=\big(d(d+3)-p(p-1)\big)/2 .
$$

Let $B_d$ denote these partial bills, including $2d$ in a paired prefix.
In each row $B_d/d$ is nondecreasing for positive $d$, by the formulas.
Thus $B_d\le dB/q$.

### Proof across the boundary request

Let $b_i$ be the index of the unresolved request causing reset $i$.
The previous phase up to **and including** that failure contains a
matching of $q+1$ edges, each necessary for some service in the closed
interval $[b_{i-1},b_i]$, with the initial interval starting at request
one. This also holds for `flush` by disjointness of its paired rounds.
At service times throughout that interval OPT must therefore have held
at least $q+1$ distinct tokens in total. A phase containing only one
request could not force such a matching under the feasibility promise.
Thus a retry cannot reset again on that request.

Charge the first phase to all OPT purchases through service $b_1$.
For the next phase count only purchases **strictly after** service
$b_1$ through service $b_2$, and similarly thereafter. Everything OPT
used for the shared request $b_1$ is already accounted for by its
at most $h$ live tokens at that service. New purchases in this interval
must number at least $q+1-h$. These charged time intervals are disjoint
even if the algorithm reset in the middle of a test and OPT knows the
entire future.

With $m>0$ resets and final rank $d$, the final partial matching needs
at least $\max(0,d-h)$ further purchases. Consequently

$$
D_h\ge q+1+(m-1)(q+1-h)+\max(0,d-h)
   =m(q+1-h)+\max(d,h).
$$

With no reset, $D_h\ge d$ directly. Either way,
$W\le mB+B_d\le BD_h/(q+1-h)$. The zero-work case needs no division.

### Sharpness on distinct empty-list requests

The [generator](../bench/vldb/crj/eviction/witness.py) uses a known
predicate and no incident edges at the tested roots. Other triples
can establish the terms and predicate. The test is plus, so either empty
probe settles a request. In one cut phase name fresh positions
$L_1,\ldots,L_{k+1}$ and $R_1,\ldots,R_{k+1}$.

1. Issue diagonal pairs through $p+1$, using $p=0$ here for `cut`.
   The first cut takes all left positions.
2. At rank $r$ with all left positions selected, issue
   $(L_{r+1},R_j)$ for $1\le j\le r$. The matching and this star
   force a full move to the right. If the rank begins with all right
   positions, use the transposed star.
3. Unless $r=k$, append $(L_{r+1},R_{r+1})$. This adds a matched
   position. With the forward tie-break every entry takes all left
   positions. With the changing rules entry preserves the side just
   acquired, at cost one. After entry every active vertex is matched,
   so pruning leaves only the diagonal matching. Repeat the star step.

Consequently each fixed-preference rank spends $r$ after entry and
every later transition costs the new rank. Both changing rules spend
$r$ after each entry but each transition costs one. The total is exactly
$B$. The last star's center is exposed. Reuse it as the first position
on that side of the next phase, with a fresh opposite endpoint. This
forces rank $k+1$ and starts the next phase with the same request.

For `flush` use $p$ disjoint diagonal requests per phase. Its boundary
is the next disjoint request. In all constructions designate the last
star's side as the side to carry, transposing the labeling when necessary.
For `flush` choose the left and regard position $p+1$ as the next
boundary. All opposite labels are fresh across phases. On the carry
side use the boundary root first, then the first $h-1$ carry labels
of the preceding phase, then fresh labels. No pair repeats.

OPT keeps the first $h$ carry labels of a phase. They cover every
request involving only the first $h$ positions. For each later index
buy a single token. In the initial diagonal run take the carry-side
token. During star steps take the new center, which also covers the
following diagonal. Retain the first $h-1$ carry labels, recycling the
last slot. The terminal center is on the carry side by construction.
For `flush` simply buy the next carry token throughout. At the boundary
OPT now has precisely the next phase's first $h$ carry labels. Through
$m$ boundaries this costs $h+m(q+1-h)$, matching the lower bound.
Online spends $mB$ plus the first step or pair of the next phase.
The ratio approaches the claimed constant.

## Two independent exact offline solvers

The [state solver](../bench/vldb/crj/eviction/offline.py) keeps every
vector of total length at most $h$, omitting only levels past all
useful thresholds for that root. Retaining intermediate lengths matters.
For example, with $h=3$ and forced lengths 3, 2, 3 on roots A, B, A,
one A token survives the middle request and the optimum costs seven.
At each service propagate costs down the vector lattice for free, then
up for one per arc, then discard uncertified vectors. This is the exact
transition via coordinatewise minima proved above. The state space can
be exponential.

The calendar solver chooses one minimal true point of total length at
most $h$ per occurrence. Each point mandates a bundle of unit tokens.
Every feasible service dominates such a choice. For a fixed sequence,
keep optional tokens needed soonest, truncating at capacity. A later
needed optional token can be exchanged for an earlier one until the
earlier next use. At that use the saved load can pay for restoring the
later token if necessary. Neither is mandatory in between. Repeating
this exchange proves optimality. All earlier levels of one role are
needed no later than a deeper one. Favor shallower levels on ties to
preserve prefixes. The solver processes ranges of levels together,
allowing very large event counts on short sequences. Partial assignments
are pruned only when their distinct mandatory tokens already cost at
least the incumbent. The number of possible calendars can be exponential.
Both solvers distinguish a state-space limit from an infeasible request.

## Checks and evidence boundaries

```sh
python3 -B -m unittest discover -s bench/vldb/crj/eviction -t .
python3 -B -m bench.vldb.crj.eviction.checks
```

The [report](../bench/results/crj-eviction/checks.json) pins the uncompressed
SHA-256 of the [ledger](../bench/results/crj-eviction/checks.jsonl.gz).
Use `--output` with a new directory to regenerate both. Columns and
per-run fields are in the report. A null optimum denotes impossibility.
All failed runs record served positions, abandoned events and the peak.
No runtime measurements are included.

The grid check takes each of the six monotone staircases on levels
0 through 2 independently on four cells, including the free function.
It tests a fixed order with one repeat on all 1,296 assignments. The
graph check uses all 512 directed graphs on three active vertices
including loops, both orientations, both closure types and both proof
models. Each of those 4,096 streams has 11 requests including two
repeats. The offline answers agree with direct transitive closure.
The online BFS results and all event counters match hidden-predicate
replay. Both dynamic solvers agree for capacities 1, 2 and 4 throughout,
16,176 checks. A further 348 rotating tight streams cover capacities
through 12 and every eligible comparator size.

### What the graph cases show at four slots

| Rule | Completed of 4,096 | Events on completions | Events abandoned | Worst ratio to the row's $D_q$ |
|---|---:|---:|---:|---:|
| `flush` | 2,632 | 45,192 | 12,776 | 3 |
| `cut` | 3,866 | 108,288 | 8,006 | 79/11 |
| `hybrid` | 3,866 | 89,250 | 6,846 | 23/4 |
| `alternate` | 3,866 | 92,732 | 6,126 | 58/11 |
| `near` | 3,866 | 83,006 | 5,836 | 57/11 |

All four cut policies complete exactly the 3,866 streams with finite
$D_4$. Their summed $D_4$ is 30,978. For `flush`, only the 2,076
instances with finite $D_2$ enter the worst-ratio comparison. It also
completes 556 instances outside that guarantee. Among all 2,632
shared completions, `near` buys 42,286 events against 45,192 for
`flush`, with 1,522 wins, 724 losses and 386 ties. Against `hybrid`
it loses 186 of 3,866 comparisons. Always alternating improves the
worst-case bound but spends 3,482 more events in aggregate than
`hybrid` here. These cases include correlated orientations and closure
families. Treat the counts as finite enumerations.

## Relationship to prior work

* The retained-prefix argument specializes [Koufogiannakis and Young,
  Algorithmica 2013](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf).
  The [earlier root-slot theorem](crj-theory.md) charges replay against
  the online algorithm's own residency episodes. Here the comparator
  chooses its own evictions.
* [Sleator and Tarjan, 1985](https://www.cs.cmu.edu/~sleator/papers/amortized-efficiency.pdf)
  compare paging capacities. [Epstein, van Stee and Tamir, 2009,
  Section 5](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf#page=12)
  already load both options on disjoint two-page requests under resource
  augmentation. Our `flush` analysis counts the shared boundary service,
  yielding $2p/(p+1-h)$ even at $h=p$. Requests here can reveal several
  necessary pairs successively, with hidden thresholds and prefix closure.
* [Chiplunkar and Vishwanathan, 2012](https://arxiv.org/abs/1206.5392)
  analyze arbitrary set requests on uniform metrics. Their deterministic
  bound specializes to $k(\binom{k+2}{2}-1)$ for two choices. Our smaller
  bound exploits separate forward and reverse roles. Their unrestricted
  lower bound does not transfer directly.
* Maximum matching and the alternating-path cover are classical
  [Kőnig–Egerváry duality](https://iuuk.mff.cuni.cz/~ipenev/KGLectureNotes.pdf#page=82).
  See also [Picard and Queyranne on minimum cuts](https://publications.polymtl.ca/5993/).
  The fixed-calendar exchange is the tool-loading rule of
  [Tang and Denardo, 1988](https://doi.org/10.1287/opre.36.5.767), extending
  [Bélády's page replacement algorithm](https://doi.org/10.1147/sj.52.0078).

The candidate contribution is the bounded online repair rule on hidden
prefix certificates, its sparse maintained evidence and the tight charge
across evictions. The literature search does not establish priority.
The main remaining questions are how close any online policy can come to
the dynamic optimum and whether the extra bookkeeping pays for itself
on actual executor traces.

## Bounding evictions with one temporal cut per price vector

The exact solvers above enumerate either service states or witness
calendars. A third solver computes **certified lower and upper bounds**
without either enumeration. Equality gives an exact optimum. The
method can also split a request's witness choices and repeat. Timing
indices in this section are request positions, with each index denoting
a completed service. There is no charge for residence between two
requests without an intermediate service.

```mermaid
flowchart TB
  subgraph Before
    R[All feasible prefix states] --> D[Downward and upward DP]
    W[All witness calendars] --> K[Keep soonest next use]
  end
  subgraph After
    C[Clipped witnesses] --> M[Temporal minimum cut]
    P[Storage prices] --> M
    M --> L[Lower bound]
    M --> A[One feasible calendar]
    A --> H[Exact interval pricing]
    H --> U[Upper bound]
    H --> P
    L --> G{Gap left}
    U --> G
    G -->|yes| B[Split an occurrence]
    B --> C
  end
```

### Fixed calendar dual

Let $C_t$ be the mandatory token set of one minimal witness at request
$t$. Discard a witness if $|C_t|>h$. An empty choice list proves
infeasibility. For a fixed calendar $C$, write $G$ for all open gaps
between consecutive uses of one token. Keeping the token throughout
such a gap saves one load, occupying a slot at every intermediate
service. Empty gaps cost no space. Thus maximum saved loads equal

$$
\max\sum_{g\in G}z_g,\qquad 0\le z_g\le1,\qquad
\sum_{g\ni t} z_g\le h-|C_t| .
$$

An integral solution gives legal service sets in the relaxation ignoring
prefix closure. At each service compress each role's set to a prefix of
the same cardinality. It still contains its mandatory prefix. The new
overlap between two consecutive sets of the same role is the minimum
of their sizes, at least the old overlap. This restores prefix closure
without increasing purchases.

Each gap column has consecutive ones. The constraint matrix is totally
unimodular, as seen by alternating signs on any chosen subset of time
rows before adjoining identity rows. The primal and dual admit integral
optima. See the [consecutive-ones argument](https://ethz.ch/content/dam/ethz/special-interest/math/operations-research/ifor-dam/documents/Solutions2.pdf)
and [Crama et al., 1994](https://orbi.uliege.be/handle/2268/217334)
for the connection to tool switching. In the dual, a price $\lambda_t$
multiplies the residual slots and a nonnegative variable for each unit
upper bound covers any deficit below one on that gap. No price need
exceed one. Subtracting optimal savings from $\sum_t |C_t|$ gives the
fixed calendar cost

$$
 A(C)=\max_{0\le\lambda\le1} Q(C,\lambda),\qquad
 Q=\left|\bigcup_t C_t\right|
   +\sum_{g\in G}\min\left(1,\sum_{t\in g}\lambda_t\right)
   -\sum_t\lambda_t(h-|C_t|).
$$

Binary prices suffice for this maximum. Each marked internal position
with price one ends one interval and starts the next. Count its service
in **both** intervals. The formula becomes the sum of the token union
sizes of these intervals minus $h$ per mark. A token adds one for its
first use, one whenever mandatory at a mark and one for each gap hit
by at least one mark. Endpoint prices can be zero. The one-request
case simply costs that request's mandatory size.

The [pricing DP](../bench/vldb/crj/eviction/intervals.py) maximizes this
sum over all splits. For a final interval $[i,j]$ add its union size to
the best price through $i$, subtracting $h$ if $i$ is an interior split.
Use zero prior price for $i=1$. With $j$ increasing, each role's largest
level in $[i,j]$ is a decreasing staircase as $i$ increases. Keep its
breakpoints on a monotone stack. Each new level raises a suffix of the
lower steps and removes their breakpoints. Apply the corresponding
range additions to a tree holding the best score over all active
starts. Each role occurrence contributes at most one push and one
eventual pop. With two roles per request this costs $O(n\log(n+1))$
time and $O(n)$ space, independent of numerical event lengths.

### Hidden choices and the temporal network

Since $D_h=\min_C A(C)$, for any price vector $\lambda$ we have

$$
  \min_C Q(C,\lambda)\le D_h\le A(C_\lambda),
$$

where $C_\lambda$ minimizes that priced objective. The left side
includes a **common** witness choice at each shared boundary. Solving
unrelated static cuts to the left and right can disagree on the
boundary's mandatory tokens.

A [single min-cut](../bench/vldb/crj/eviction/temporal.py) minimizes
$Q$. Write $\lambda_t=p_t/d$ with integer prices and common denominator
$d>0$. Temporarily drop the shared capacity constraint while retaining
only feasible per-request choices. Price a load at $d$ and a live record
at time $t$ at $p_t$. For a fixed calendar, a gap costs the smaller of
reloading and paying the intermediate prices. This exactly gives
$dQ+h\sum p_t$. The same prefix compression argument works on these
priced solutions because compression preserves occupancy at each time.

Make one copy of each role at each of its request positions. Use only
positive levels appearing in some feasible witness for that role,
ordered by depth. A gap between consecutive levels has width $w$.
All its tokens have identical mandatory use patterns under every
calendar. They can make the same retention decisions. Lower levels are
needed at least as often as higher ones, so their gaps are contained
in the higher levels' gaps whenever both are optional over the same
position. Prefer retention on price ties. This gives an optimal priced
plan that uses entire level ranges and keeps prefixes.

Let $u<t$ be consecutive appearances of this role and let
$z_u,z_t$ denote whether a level range is held there. With

$$
s=\max\left(0,d-\sum_{u<i<t}p_i\right)
$$

the least cost attributable to this transition and the current holding is

$$
 w\left[(d-s+p_t)z_t+s\max(0,z_t-z_u)\right].
$$

For the first occurrence use $s=0$. A previously held range can be
kept for the intervening prices or reloaded. If absent now, drop it
right after its previous use. The two terms are a unary charge and
one directed arc. Keep the usual purchase convention with forward
tokens on the sink side and reverse tokens on the source side. The arc
goes from previous to current for forward, in reverse time for reverse.
Add prefix implications and the usual adjacent staircase clauses within
each service. A clipped staircase can require a strictly positive level
on either axis, so also force these minimum levels. Independent feasible
witnesses cost at most $h(nd+\sum p_t)$, giving a safe finite implication
capacity one larger.

Decode a feasible point below each cut allocation. Any cheaper priced
realization of this calendar would induce a cheaper cut, and every cut
already pays for its selected points. Hence the projected calendar attains
the priced minimum exactly. The verifier recomputes its gap cost with
separate stacks of prior token uses. For role $v$ with $n_v$ occurrences
and $m_v$ distinct useful positive levels, the network has
$O(n+\sum_v n_v m_v)$ vertices and arcs plus the staircase clauses.
It can be quadratic in the number of occurrences.

Start with zero prices, solve the temporal cut, and add the worst
partition of the resulting calendar to the running average, initially
one empty partition. Keep the highest rounded-up lower bound and the
lowest feasible upper bound. This gives a valid interval at any stop.
If needed, branch at a **single occurrence**, splitting its ordered
list of choices into two disjoint parts. Take the smaller of the two
lower bounds and the smaller upper bound, intersecting with the
parent interval. A completely fixed calendar is exact via the pricing
DP. The branch tree can be exponential. There is no claim of convergence
to an exact answer from price updates alone.

### A gap even for every mixture of partitions

For $h=2$ take the ordered pairs
$(0,0),(1,1),(0,1),(1,0),(0,0)$. Each pair with source 0 needs either
axis at depth two. Each pair with source 1 needs either axis at depth
one. Both exact solvers give six. Compare two calendars. A uses reverse
tokens throughout. B takes the forward axis for source 0 and the
reverse axis for source 1. Number the eight partitions by a bit mask
marking positions 2, 3 and 4 in ascending order of bit significance.

| Calendar | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 4 | 5 | 6 | 5 | 4 | 4 | 5 | 4 |
| B | 4 | 5 | 4 | 5 | 5 | 6 | 5 | 6 |

Every column average is at most five, so every distribution over
partitions has a calendar of expected price at most five. This also
bounds **every fractional price vector**. Add a uniform random offset
in $[0,1)$ to the cumulative sums of its entries and mark positions
where the integer part increases. Each position has its prescribed
marginal. Every consecutive gap is hit with probability exactly its
total price capped at one, simultaneously realizing the expression for
$Q$ in expectation. Thus the temporal lower bound cannot certify six
on this input without more information.

### Independent verification

```sh
python3 -B -m unittest discover -s bench/vldb/crj/eviction -t .
python3 -B -m bench.vldb.crj.eviction.price_checks | cmp - bench/results/crj-eviction/intervals.json
```

The [interval ledger](../bench/results/crj-eviction/intervals.json)
retains every nonzero gap. It checks the same 16,176 capacity-instance
pairs against the independent dynamic solvers above. All infeasible
classifications agree. On the 9,150 feasible cases, eight price passes
certify 8,957 exact values. Up to seven branch nodes per remaining case
raise that to 9,103. The 47 surviving intervals all contain the exact
answer. The example above is grid case 1,147. Tests also compare
temporal cut values with explicit token charges, enumerate all splits
on short calendars, and check large coordinates through one billion.

## Materializing a virtual prefix schedule

A change of minimum cover can refill cursors whose next use is distant.
[The physical adapter](../bench/vldb/crj/eviction/materialize.py)
separates these refills from actual traversal. Its inputs are a stream
of virtual resize commands and probes, with the original capacity $k$.

```mermaid
flowchart LR
  subgraph Before
    R[Replace cover] --> F[Materialize every prefix]
    F --> Q[Probe current demand]
  end
  subgraph After
    V[Virtual cover] --> H[Hold size requests]
    H --> P{Current physical proof}
    P -->|yes| O[Answer]
    P -->|no| D[Discard only surplus suffixes]
    D --> A[Fetch cheaper missing endpoint first]
    A --> P
    P -->|failed after covering both endpoints| V
  end
```

Let $v$ and $p$ be the virtual and physical prefix vectors, each initially
zero. Virtual shrinkage can discard the same physical suffix immediately
(`defer`), or keep it as surplus until a fetch needs room (`retain`).
Probe residents first. Fetch only the missing events of the cheaper
current endpoint and check again before fetching the other one. To
preserve the exact scheduler trajectory, mask every arrival and list
exhaustion beyond $\min(p_i,v_i)$. Both policies see the same definitive
verdict as the virtual test. Monotonicity says that an earlier decisive
subprefix proves the full virtual cell.

**Accounting.** Physical loads always bring a coordinate toward, at most
to, its virtual level. Only coordinates exceeding their virtual levels
pay for these loads with discards. This always suffices because
$\sum_i v_i\le k$. Take $\Phi=\sum_i (v_i-p_i)^+$. Each physical purchase
decreases $\Phi$ by one. Physical discards and virtual shrinks cannot
increase it, and each virtual purchase increases it by at most one.
Thus physical purchases never exceed virtual purchases, even at an
aborted prefix. The extra live dictionaries have $O(k)$ entries.

A third mode (`bypass`) lets the physical proof use all current arrivals,
including surplus. Such a proof can finish a request at a virtual cell
which would have failed. If neither side proves it, continue fetching
until physical lengths cover both virtual endpoints. Only then report a
failure. Thus every failure still produces a necessary matching edge,
so all phase bounds apply to the modified trajectory. The deficit proof
still compares that trajectory's physical and virtual costs. A different
trajectory can cost more than `retain`. For example, take edges
$(0,2),(0,3),(1,0),(1,1),(2,0),(2,1)$ and demands $(1,3),(0,0)$ under
plus with no meetings. On `near` at $k=5$ the eager, deferred, retained
and bypass costs are 26, 24, 19 and 20. Both requests are true.

During one occurrence, keep just maximal failed cells. They form an
antichain of size at most $k+1$, indexed by the first length. A dominated
test needs no traversal. With one-sided certificates the two failed axis
maxima can be combined. With meetings this is unsound. Cells $(2,0)$ and
$(0,2)$ may both fail while $(1,1)$ succeeds. Discard the failure set
after every decision. A negative reachability answer is a **decided**
cell. The adapter carries no cross-occurrence answer table. The tests
also preserve an initial clipping bug, where a zero-based first arrival
leaked through a length-zero prefix. Arrival positions now start at one.

## Frozen WDBench replay protocol

Use the [original and expanded prefix captures](crj-prefix-inspection.md)
and the same immutable graph. Keep inputs, traces and emitted per-pair
files private. The capture command checks the original query hashes,
manifest, reader hash, raw trace hashes, ordered demands, both strategies'
ordered verdicts and the prior typed results against the independent
reference. It replays the paired trace's events through index 512 for
each role-root against sorted on-disk lists and continues each such
cursor to index 512 or exhaustion. Every inspected event is charged
once in the capture even though the same prefix supports both models.
Captured paired and meeting event sequences can differ.

For every distinct demand, emit direct axis positions and, separately,
the nondominated interior meetings with $x+y\le512$. A missing axis
uses the sentinel 513. A direct discovery, exhaustion or interior meeting
must agree with the stored Boolean. Without any such certificate at
the cap, use only the obstruction at that cap. A reported minimum of
513 is a lower bound. These clipped staircases are exact on every
allocation with $x+y\le512$, enough for the following frozen design.

* Profile capacities 64, 96, 128, 192, 256 and 512. Record all blocked
  demands and the zero-based position of the first obstruction. Start
  every stream empty. With at most 2,000 requests use eight temporal
  price passes for each feasible case, otherwise keep the largest minimum
  request cost and the sum of individual minima as bounds.
* Use the first, central and last six keys for independent empty-cache
  windows. Round the central start down. Compare each temporal estimate
  with the exact calendar solver when at most 100,000 calendars exist.
  Keep larger instances marked `limit`. Window optima concern windows
  alone.
* Run `flush` and `near` at $k=128,256$ on **all** demand sequences,
  including blocked cases. For each policy observe eager, deferred and
  retained verdicts in lockstep. Run bypass separately. Keep every
  refusal, all work to that point and its serviced prefix length.
  A refused run produces no query result.

These are logical event experiments on archived distinct demand keys.
They exercise the scheduler with a hidden staircase for each Boolean
verdict. They measure neither engine latency nor memory in bytes.
They cannot verify a new execution of an entire SPARQL query or replace
the full WDBench corpus comparison. All ten queries have already been
studied, so this evidence is exploratory.

```sh
umask 077
python3 -B -m bench.vldb.crj.eviction.capture "$source" "$store" "$reader" \
  "$original" "$expanded" "$private" > "$receipts"
python3 -B -m bench.vldb.crj.eviction.batches ranges "$private" \
  > "$out/ranges.jsonl"
python3 -B -m bench.vldb.crj.eviction.batches schedules "$private" \
  > "$out/schedules.jsonl"
python3 -B -m bench.vldb.crj.eviction.batches verify
```

`$private` is a new directory. `$original` and `$expanded` contain the
corresponding private `paired.trace` and `meeting.trace` files. Set
`$out` to `bench/results/crj-eviction` in a fresh worktree. The optional
`--flow "$flow"` argument to `ranges` accepts the prefix flow accelerator,
which is checked in Python. The final command checks public aggregate
consistency. Reproducing the actual counts requires the private files.

### Piecewise dynamic bounds

Pricing all 413,014 keys of `c2rpqs/143` in one temporal network
would require storing all its time layers at once. Instead,
[partition](../bench/vldb/crj/eviction/segments.py) the ordered stream
into consecutive pieces of 8,192, with a possibly shorter last piece.
Run at most eight temporal cuts on each piece independently from empty.
Let $L_i,U_i$ be bounds for piece $i$. For each role $v$ let $H_i(v)$
be its largest level among feasible **minimal** witnesses in that piece.
Define $H_{<i}(v)=\max_{j<i}H_j(v)$, using zero for unseen roles, and
$C_i=\min(h,\sum_v \min(H_{<i}(v),H_i(v)))$. Then

$$
 \sum_i \max(0,L_i-C_i)\ \le\ D_h\ \le\ \sum_i U_i .
$$

Fix the witness calendar of an optimum, choosing a dominated minimal
point at every service. Defer any purchases in advance of first need
until that need, keeping no more tokens at any instant. This is feasible
because first needs are prefix closed within each role. Split the
calendar at the piece boundaries. To replay a piece from empty, buy
missing inherited tokens when first required. This adds at most one
purchase per inherited token used in that piece. There are at most $h$
at the boundary. Such tokens occur in both the prior and current level
ranges, giving the other term in $C_i$. Each extra load is charged at
its destination, even if its previous use was many pieces earlier. This
proves the lower bound. Concatenate feasible piece solutions with free
discards for the upper bound. A blocked piece implies infeasibility.

### What was measured

The [ranges](../bench/results/crj-eviction/ranges.jsonl) cover 416,443
distinct keys summed across ten eligible batches. A shared inspection
of the two proof families checked 508,516 captured events, examined
1,209,359 events in all and issued 147,699 page requests. All minimum
capacities are exact within the capture. Both proof families require
424 slots on `/143`, 179 on `/234`, and between 68 and 75 elsewhere.
At 256 slots `/143` has 172 obstructions, starting at index 3,926 in
both models. Every stream is impossible at 64. Among 360 six-key
windows, 32 were blocked. All 328 feasible windows had exact calendar
costs. Temporal bounds closed on 322 and contained the true answer
with a nonzero gap on six.

The full batch `/143` dominates the total. At 512 slots the initial
single-request estimates for this batch were [424, 8,237,220] without
meetings and [424, 8,233,886] with meetings. The following intervals
use 51 pieces per model and capacity. Each lower bound uses checked
flows. Each upper bound uses the returned calendars.

| Proof model | [448 slots](../bench/results/crj-eviction/segments-448.jsonl) | [512 slots](../bench/results/crj-eviction/segments-512.jsonl) |
|---|---:|---:|
| Direct | [5,397,773, 5,571,792] | [5,323,534, 5,492,467] |
| Meetings | [5,394,240, 5,568,544] | [5,320,190, 5,489,741] |

The [phase ledger](../bench/results/crj-eviction/schedules.jsonl)
counts each batch twice, once under each allowed proof family.
Totals in the next table include only completed comparisons. The ledger
retains the refused prefixes and their costs. A win means fewer
purchases for `bypass` than for `retain`.

| Policy | $k$ | Complete / tried | Eager | Defer | Retain | Bypass | Wins / losses / ties |
|---|---:|---:|---:|---:|---:|---:|---:|
| Flush | 128 | 0 / 20 | — | — | — | — | — |
| Near | 128 | 16 / 20 | 2,728,544 | 2,526,544 | 723,694 | 722,261 | 8 / 7 / 1 |
| Flush | 256 | 16 / 20 | 232,912 | 230,416 | 181,078 | 178,426 | 12 / 2 / 2 |
| Near | 256 | 18 / 20 | 2,700,296 | 2,451,148 | 432,087 | 435,054 | 5 / 9 / 4 |

The [height trials](../bench/results/crj-eviction/height-cache.jsonl)
apply the same retention rule to the integer threshold sweep. The
frozen scheduler came from `44fbe3381f049430d8f30e84f78787bfed48f467`.
All 38 strict virtual traces agreed in every aggregate counter with a
separate eager replay. Each adapter test also checked every served
verdict. At $(k,h)=(128,96)$ the smaller nine batches were attempted.
Both model runs on `/234` refused. At $(512,448)$ all ten were tried
and completed, including `/143`. The [summary](../bench/results/crj-eviction/study.json)
sums costs over common completions, with an independent empty start
per batch. The ratios use the sum of comparator costs under the same
proof family. They describe these batches only.

| Model | $k,h$ | Complete / tried | Eager | Retain | Bypass | Bypass losses vs retain | Comparator lower | Comparator upper |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Direct | 128, 96 | 8 / 9 | 256,912 | 100,933 | 100,354 | 1 | 42,316 | 44,288 |
| Meetings | 128, 96 | 8 / 9 | 250,582 | 99,118 | 99,050 | 4 | 41,563 | 43,511 |
| Direct | 512, 448 | 10 / 10 | 39,110,975 | 13,225,298 | 13,064,084 | 3 | 5,420,182 | 5,595,193 |
| Meetings | 512, 448 | 10 / 10 | 39,053,187 | 13,188,127 | 13,029,386 | 4 | 5,416,083 | 5,591,259 |

At the larger budget, bypass cost between 2.33 and 2.42 times the
dynamic optimum in both models. Retaining suffixes already removed
about two thirds of eager purchases. Bypass saved a further 1.2%
in aggregate but sometimes increased work. On `/143` with meetings
it reduced event loads from 13,112,152 to 12,954,906 while the largest
antichain of failed tests grew from 28 to 374 cells. Its 38,679,359
repairs remain a reason to measure scheduler time separately.

```sh
python3 -B -m bench.vldb.crj.eviction.segments "$private" --flow "$flow" \
  > "$out/segments-512.jsonl"
python3 -B -m bench.vldb.crj.eviction.segments "$private" --flow "$flow" --all --slots 448 \
  > "$out/segments-448.jsonl"
python3 -B -m bench.vldb.crj.eviction.cache_checks "$private" --subset small \
  > "$out/height-cache.jsonl"
python3 -B -m bench.vldb.crj.eviction.cache_checks "$private" --subset large \
  >> "$out/height-cache.jsonl"
python3 -B -m bench.vldb.crj.eviction.study | cmp - "$out/study.json"
```

The cache replay requires the height modules from the frozen scheduler
or their compatible integrated versions. The last command needs only
the public ledgers. It checks provenance, dimensions, costs, completion,
accounting, and the capacity and antichain limits. It cannot reconstruct
the private graph.

## Replacing time layers by an envelope of intervals

An alternative [priced network](../bench/vldb/crj/eviction/envelope.py)
computes the same relaxation while avoiding copies of every global
level at every occurrence.

```mermaid
flowchart LR
  subgraph Before
    T[Occurrence] --> G[All global levels of its role]
    G --> N[Next occurrence levels]
  end
  subgraph After
    Q[Occurrence] --> L[Local candidate levels]
    L --> S[Overlapping price strips]
    S --> B[Bill largest selected level per strip]
  end
```

Use integral prices $0\le p_i\le d$ with denominator $d>0$, and
$P_i=\sum_{j<i}p_j$. For each role, represent a witness of level $x_i$
by a rectangle

$$
 [P_i,P_i+p_i+d)\times[0,x_i).
$$

The sum of their union areas, computed **separately per role**, is
exactly the fixed-calendar priced cost before subtracting $h\sum_i p_i$.
To see this, fix one token height. The starts and ends of its intervals
are both nondecreasing. Each occurrence adds its own length minus
overlap with the previous occurrence requiring that token. This overlap
is $\max(0,d-\sum_{i<j<i'}p_j)$ between uses $i,i'$, exactly the
saving from retaining the token instead of buying it again. Prefix
feasibility follows from the same gap nesting as for the temporal cut.

Sweep elementary strips between consecutive distinct interval endpoints.
Each strip has a contiguous range of active occurrences in the role's
list. Connect each local selected level to the same level of a shared
prefix chain for that strip. Bill the largest implied level times the
strip width by incremental unary arcs. For a singleton strip the local
variables already suffice. The original clipped pair clauses operate on
the local variables. Any cut projects to a feasible calendar with cost
at most that cut's bill. Conversely each calendar has a cut of exactly
its area. This proves equality of minima. The implementation checks the
projected calendar by independently charging its next-use gaps.

For role $v$, let $n_v$ count its occurrences and $\ell_v$ sum the
numbers of local candidate levels. A local interval has integral width
at most $2d$ and intersects at most $2n_v$ nonempty elementary strips.
Thus extra nodes and arcs total
$O(\sum_v\min(d,n_v)\ell_v)$, plus the original demand constraints.
This counts network size. Sorting and solving the flow are separate.

The [comparison](../bench/results/crj-eviction/envelopes.json) agrees
on all 9,150 feasible prices and retains 7,026 blocked cases. The
strip network has fewer arcs on 7,594 instances and more on 1,397.
Each size regression records the family index, slots, temporal and
strip vertex counts, then temporal and strip arc counts. At 256
successive increasing levels and zero prices the arc count fell from
131,072 to 1,023. At a constant level with fee one and denominator
256 it rose from 767 to 66,301. The construction therefore remains a
separate ablation. The WDBench intervals above used time layers.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/eviction -t .
python3 -B -m bench.vldb.crj.eviction.envelope_checks | cmp - "$out/envelopes.json"
```

## Which physical policies inherit a bad virtual example?

The [fixed rotations](vldb/sweep.md) force an eager threshold sweep
to spend a factor quadratic in inverse slack. A virtual lower bound
alone does not show the same loss after delaying loads. The
[cache replay](../bench/vldb/crj/eviction/sweep_cache.py) regenerates
those rotations with a separate list construction, then computes
the cost of each physical policy over both the core and the full
sequence with its final matching.

The [15 receipts](../bench/results/crj-eviction/sweep-cache.jsonl)
include the original zero-scale examples and interleaved replicas.
The table gives full-stream costs. Every demand used a separate
live check even when the key had already occurred. Each row has an
exact offline comparator by an explicit calendar and a matching of
equal cost. The core on its own has only the calendar upper bound.

| $n$ | Scale | $K$ | $h$ | Eager | Defer | Retain | Bypass | $D_h$ |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 0 | 9 | 8 | 177 | 176 | 133 | 18 | 13 |
| 16 | 0 | 33 | 32 | 8,773 | 8,768 | 8,017 | 66 | 49 |
| 32 | 0 | 65 | 64 | 67,824 | 67,744 | 64,705 | 130 | 97 |
| 8 | 1 | 359 | 322 | 45,954 | 25,099 | 586 | 501 | 500 |
| 12 | 1 | 727 | 674 | 208,082 | 110,487 | 1,213 | 1,037 | 1,036 |
| 8 | 2 | 701 | 628 | 90,718 | 48,982 | 1,137 | 976 | 975 |

The particularly small bypass costs motivated the
[FIFO construction](vldb/bypass.md), which explicitly controls
physical residency using extra demands. On its largest measured
instance bypass paid 3,858,617 events against exactly 29,184 offline.
The upper and lower bounds have the same quadratic dependence on
inverse slack for this specific physical policy and tie order.
Both families use repeated demands for empty-list negatives.
Deduplicating all keys or retaining answers after evicting proofs
changes this model.

```sh
python3 -B -m bench.vldb.crj.eviction.sweep_cache | cmp - "$out/sweep-cache.jsonl"
python3 -B -m bench.vldb.crj.eviction.bypass_checks | cmp - "$out/bypass.jsonl"
```

Both commands need the height controller used above. For the first
ledger, the demand hash covers a compact JSON array of integer pairs.
For the second, each phase hashes the concatenation of two unsigned
64-bit little-endian words per pair, source then target. No private
graph inputs are needed for these synthetic checks.
