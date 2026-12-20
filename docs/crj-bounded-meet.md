# Counting a reachability product with bounded meeting labels

**Research draft.** A common vertex can decide many endpoint pairs. Keeping
one such vertex per endpoint is sensitive to the order of its first discoveries.
Keeping two creates a counting problem because two witnesses may certify the
same pair. The method below searches for a column with **no** common witness.
It counts the remaining columns together only after that search fails. This
makes overlapping witnesses safe, even when the row acquires a new witness
partway through evaluation.

This note uses the deterministic cursor model of [the CRJ analysis](crj-theory.md).
It describes a count operator, an exact family of comparators and a lower
bound for a restricted information model. The [Python reference](../bench/vldb/crj/twolabel/)
implements label limits zero, one and two. A label limit bounds the meeting
summary. The queue and visited set can still grow to the entire graph.

## Certification before and after

```mermaid
flowchart TB
  subgraph Before["Explicit prefix oracle"]
    D["Demand cells"] --> P["Decision profiles per cell"] --> C["Prefix cut"]
  end
  subgraph After["Bounded meetings on a product"]
    A["Two weighted factors"] --> T["Retained cursor prefixes"]
    T --> I["Disjoint column index"]
    I --> R["Pivots, bulk payments, retirement"]
    A --> V["Independent final coverage check"]
    T --> V --> L["Matching lower bound"]
    L -->|tight| X["Exact optimum"]
    L -->|inconclusive| Y["Closed form or capped cut, else skip"]
  end
```

The index supports the online count. The independent verifier uses inclusion
and exclusion over final arrivals. It needs no copy of the online index.

## Conditions

Let $S,T$ be the distinct ordered keys of two independent factors, with
positive occurrence weights $a_s,b_t$. Let $L$ be the combined input length,
including any repetitions, $m=|S|$, $n=|T|$. Count $a_s b_t$ exactly once
when $t$ is reachable from $s$ under a single predicate closure. Several
walks have the same Boolean effect. This formula requires the full Cartesian
product and bag counting. A correlated condition on omitted columns or
`COUNT(DISTINCT *)` needs its own rule.

Fix graph, orientation, adjacency order and the original endpoint union
$U=S\cup T$. Each role-root owns a resumable BFS. A neighbor or a list end
costs one event. An arrival requires a nonempty walk. For each cursor keep its
first $k$ distinct arrivals outside $U$, in order, as its labels. A label
becomes available on the actual arrival event and remains available. Retiring a
column leaves $U$ unchanged. Use separate role state for coincident IDs.

For two variable endpoints the star diagonal is decided by active-graph
membership, including a negative for an off-graph ID. After this check, an
absent predicate decides every remaining key negatively. Handle absence by
intersecting the active diagonals once, with zero traversal work. Empty
factors return zero. Otherwise a prefix pair decides the cell upon a direct
arrival, a shared label, or exhaustion of either side. Label agreement
concatenates two nonempty walks in the required directions. A mismatch leaves
the remaining checks necessary. A real cycle is required for a positive
diagonal under plus.

Let $\mathrm{OPT}_k$ be the minimum sum of purchased prefix lengths deciding
the **whole product** under that rule. For exact cuts, take the one-sided
thresholds and add each shared label's two discovery times as a candidate
true point. Discard dominated points before forming staircase clauses. Thus
$\mathrm{OPT}_{\rm meet}\le\mathrm{OPT}_{k+1}\le\mathrm{OPT}_k$ where
$\mathrm{OPT}_{\rm meet}$ permits all compatible meetings. An individual
online schedule may use different pivots as $k$ changes.

## One dynamic index per product

Maintain an index of all live columns still unvisited in the current row.
It exposes insertion, deletion, total weight, and an operation that takes the
row labels $B$ and returns any column with labels disjoint from $B$, or
reports none. It groups columns by their exact label set. Equal sets use a
single representative with a list of distinct member columns. Weights affect
the running mass only.

For $k=2$ use these tests in order.

1. An empty label set works immediately. Among singleton groups inspect up
   to three distinct labels. At most two can belong to $B$.
2. Represent each distinct two-label set as an undirected edge. A label is
   heavy at degree at least three. Inspect up to three heavy labels. For
   any heavy label outside $B$, one of its first three incident edges must
   avoid $B$, because the other endpoints are distinct.
3. Otherwise $B$ contains every heavy label. Inspect up to five edges with
   both endpoints light. The labels in $B$ together can block at most four
   such edges. If all inspected edges are blocked, the list is exhausted.

Keep lists of heavy labels, incident edges and light-light edges with direct
removal handles. A transition across degree two affects at most three incident
edges immediately before or after the update. Leaving a large degree unchanged
requires only the changed edge's update. The test returns an actual column in
expected constant time using linear space and expected constant-time maps.
The forced-label argument is a specialization of dynamic hitting-set
kernelization. See Bannach, Heinrich, Reischuk and Tantau,
[Algorithmica 84, 3459–3488 (2022), Theorem 1, Lemma 4 and §4.2](https://link.springer.com/article/10.1007/s00453-022-00986-0).

## Counting and retirement

Optionally zip the distinct factors in first-occurrence order. Skip free
pairs. Fully resolve each matched pair with paired events, retaining both
prefixes even on failure to find a walk. **Pay no counts during this phase.**
Build the index from all columns, including any exhausted by matching.
Each matched pair has untouched role-roots when it starts.

Process each distinct source $s$ in order. Let $i$ be its rank.

1. If the index has no column disjoint from the current row labels, add
   $a_s$ times its remaining mass. Finish the row.
2. Otherwise take one disjoint column $t$ out of the index **before** any
   cursor advance. Check every existing certificate. While undecided, advance
   both roots by one event, unconditionally, update labels and recheck.
3. If the reverse cursor exhausted, retire $t$ permanently. Scan its distinct
   arrivals and pay $a_x b_t$ for all $x\in S$ of rank at least $i$.
   This includes the current cell when positive. Otherwise pay the current
   cell individually if positive and append $t$ to a list of surviving
   visitors to restore after this row.
4. If the forward cursor exhausted, scan its distinct arrivals and pay only
   targets still in the index. Finish the row. Otherwise return to step 1
   with the current labels.

For star, include an active root once in each exhaustion scan if it is
missing among positive arrivals. Restore just the removed survivors, using
their final label sets. A membership flag per column suffices for step 4.
The index already contains every unvisited survivor. No pass over all
columns occurs at row boundaries.

**Theorem.** With a fixed label limit, the algorithm counts exactly using
$W\le 2\mathrm{OPT}_k$ paid events. With expected constant-time dictionary
operations, unit-cost cursor events, direct iteration over arrivals and
word-sized checked weights, sums and products, expected work and storage
are $O_k(L+W)$.

**Proof.** Initially every cell is unpaid. A retired column paid all its
positive cells in the current and later rows. Every other removed column
settled exactly one cell this row. The index therefore contains precisely the
remaining unpaid columns for this row. Step 1 charges a set of **columns**,
so a column meeting through both labels contributes only once. The step ends
the row. Step 4 applies to the same unpaid set and follows reverse retirement,
which handles simultaneous exhaustion. No column whose labels change is in
the index while they change. Row labels change only between index queries.
Restoration preserves the invariant at the next row. This proves the count.

Every paid round starts on a key uncertified under the fixed rule. For any
feasible offline vector $u$, at least one selected length is below its
coordinate in $u$. Therefore the sum of remaining positive deficits drops
by at least one per round. Retain all needed progress, including matching
probes. Paid work is twice the number of rounds, giving the bound by
[Koufogiannakis and Young's covering argument](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf).
A row cursor discarded after its final use retains its conceptual length.

For the operation bound, charge at most $\min(m,n)$ matching probes and at
most $\min(m,n)$ free diagonal inspections separately. For each remaining
explicit row pivot use one of these charges.

* A direct match has an arrival of one endpoint from the other. Each such
  event identifies a single ordered demand in its role.
* A match relying only on labels started disjoint, so it acquired a new
  exterior arrival during this inspection. This event cannot be an endpoint
  arrival.
* A negative finishes a row or retires a column. Charge that cursor's final
  list end, including when the event occurred during matching. Each cursor
  can be charged this way at most once.

Thus the number of explicit row pivots is at most $W+\min(m,n)$. Each
cursor's arrivals are scanned at most once for retirement, with at most one
additional seed charged to the final list end. Per event only its own cursor's
labels can change. Each pivot costs a constant number of index operations,
including the later restoration. Each row has at most one bulk payment.
This accounts for the work after a decisive pivot as well as all free
inspections. Memory includes all retained frontier and visited entries. The
statement excludes graph construction, input plan changes, actual disk
latency, cache effects and eviction. ∎

### Extension to arbitrary fixed label limits

Here is a self-contained specialization of the same forced-core principle.
It uses constants that can grow quickly with $k$. Split by distinct set
cardinality $d\le k$. For a family of distinct $d$-sets, start with the
whole family $F_d$. For $j=d-1,\ldots,0$ consider each $j$-subset $C$
occurring in $F_{j+1}$. If its incidence count exceeds $k^{d-j}$, put it
in a family $H_j$ of forced cores. Remove every set containing a forced
core at this level to obtain $F_j$.

Every $(j+1)$-subset occurs in at most $k^{d-j-1}$ members of $F_{j+1}$,
by distinctness at the top and the removal rule thereafter. Consequently
if $C\in H_j$ avoids $B$, at most $k^{d-j}$ sets incident to $C$ in
$F_{j+1}$ can intersect $B$. Inspect the first $k^{d-j}+1$ incident sets
to return a real witness. Find such a core by recursively querying each
$H_j$ at its smaller rank. Also test the at most $k^d$ survivors in $F_0$.
Every removed disjoint set contains a disjoint forced core, so this suffices.
Rank zero checks the empty set directly.

Store incidence lists for all relevant subsets, deleting empty records.
One update touches boundedly many subsets per set. Only a threshold
crossing changes forced status. On a crossing, at most $k^{d-j}+1$
incident sets can change membership in $F_j$. Test those sets against
their own boundedly many cores. Changes propagate downwards and into
strictly smaller-rank recursive structures. For fixed $k$ the depth and
fan-out of this update tree depend only on $k$, and each level has
$O_k(n)$ entries. This gives expected $O_k(1)$ operations with a map
per level. The specialized two-label implementation avoids the recursive
constants.

## A strict hierarchy even with one common hub

Use $n\ge d\ge1$ disjoint sources and targets. For each source give the
first $d-1$ outgoing edges private sinks, the next edge a common hub $h$,
and the next $q$ edges more private sinks. Arrange the reverse list of
each target symmetrically with private sources and the same $h$. Give
the early leaves smaller IDs than $h$ and the later leaves larger ones.
Only the paths through $h$ connect the two sets.

**Proposition.** $\mathrm{OPT}_{\rm meet}=\mathrm{OPT}_d=2nd$. Fully
resolving a perfect matching first attains this cost online. With one
fewer label, $\mathrm{OPT}_{d-1}\ge n(d+q+1)$.

**Proof.** Buying $d$ events at every root suffices. Suppose $z>0$
sources buy fewer. Their early sinks cannot occur in any reverse search.
Every target must discover those $z$ sources directly after its first
$d$ events. The cost is at least $(n-z)d+n(d+z)\ge2nd$. Exchange roles
for short target prefixes. Matching uses exactly $d$ paired rounds per
key. All row counts then follow in bulk. With $d-1$ labels there is no
shared label. Every pair needs a direct discovery, which requires at least
the root's $d+q$ neighbors and a list end. At least $n$ roots must do
this because the disjoint matched pairs share no role-roots. ∎

The same lower bound for unrestricted meetings works when the common hub's
rank $d_v$ varies across roots. Require disjoint factors, every earlier
neighbor a dead end in that search direction outside the factors, and
$d_v$ at most the opposite factor size. Each short source saves at most
$n$ events but forces at least one extra event at each target. The symmetric
argument applies if targets fall short. Thus the exact cost is $\sum_v d_v$
when all $d_v\le k$. This gives the two-label verifier a closed form even
for large products. Matching can overspend when ranks differ.

## An exact certificate from the final prefixes

First replay a trace and verify full-product coverage. Choose a matching of
original demands. The verifier uses the zipped factors even when the trace
took another order. For each matched pair let $c$ be the sum of its two
final prefix lengths. Require zero work on unmatched roots and zero $c$
on free matches. Every other match must have $c>0$.

**Proposition.** If no matched pair can be decided more cheaply in isolation
under the same label rule, $W=\mathrm{OPT}_k$. Verification takes at most
$2W$ extra cursor events and $O_k(L+W)$ expected total operations after replay.

**Proof.** Any feasible allocation pays at least $c$ on those two roots.
Matched pairs own disjoint role-roots, so summing gives a lower bound of
$W$, already feasible. To refute tightness of one nonfree match it suffices
to read at most $c-1$ events of each stream. Reject this certificate upon
direct arrival, exhaustion or a shared label with discovery times summing
to less than $c$. These tests cover every strictly cheaper allocation.
The matching sums the $c$ values to $W$. ∎

This check covers a common second hub even with nonterminal first neighbors.
Two equal paid lengths alone prove little. A label arriving at ranks one and
two can cost three offline while a paired round schedule spends four. A
failed check leaves the full product optimum open. Fall back to the exact
cut or record an oracle skip. This certificate is computed after execution.

## Why randomizing direction alone cannot beat two

**Restricted information model.** The scheduler knows all vertex IDs, the
sorted-order rule, all in- and out-degrees and one bound pair. Its only
further graph observations are successive events of the two designated
streams. It may choose one stream per step and stop after either step.
An answer must be correct with probability one on every graph. In this
model the worst-case expected event ratio against unrestricted prefix
meetings is at least two as a supremum. Paired progress attains the bound.

This is the two-chain instance of the weighted hiding argument in
[Angelopoulos, Dürr and Lidbetter, The Expanding Search Ratio of a Graph,
extended version, Lemma 1](https://arxiv.org/pdf/1602.06258#page=11).
The additional issue here is realizing those streams in the **same directed
edge relation** with consistent reverse lists and public degrees.

Take $N=2M+1$. On the source side use IDs ordered as
$a_1<\dots<a_N<u<A_1<\dots<A_N$. On the disjoint sink side use
$b_1<\dots<b_N<v<B_1<\dots<B_N$. The negative instance contains exactly
$u\to b_i$, $a_i\to v$ and $A_i\to B_i$ for $1\le i\le N$. Query $(u,v)$.
Make two positive instances for each $r=1,\ldots,M$ by exchanging edge
heads, preserving every degree.

* Forward case. Swap heads of $u\to b_r$ and $a_N\to v$. For all $i>r$
  swap heads of $u\to b_i$ and $A_i\to B_i$.
* Reverse case. Swap heads of $u\to b_N$ and $a_r\to v$. For all $i>r$
  swap heads of $a_i\to v$ and $A_i\to B_i$.

The direct edge $u\to v$ is at rank $r$ of the chosen list and rank $N$
of the other. Each earlier observation agrees with the negative instance.
The direct edge is the only path, giving optimum $r$.

Fix the random tape on which all these finitely many instances are answered
correctly. Such tapes have probability one. Consider the first $2M$ choices
on the negative instance. For each positive case it takes at least the
position of its designated event to differ, counting an unseen position as
$2M+1$. Early stopping on the negative instance would give the same answer
on some still-indistinguishable positive. Each position can expose at most
one case. Total work over the positive instances is therefore at least
$\sum_{j=1}^{2M} j=M(2M+1)$. Taking expectations and dividing by the sum
of optima $M(M+1)$ gives some fixed input with expected ratio at least
$(2M+1)/(M+1)$, tending to two.

**Endpoint preflights.** Add disjoint chains of $\ell\ge1$ edges from a
fresh $s$ to $u$ and from $v$ to a fresh $t$. Query $(s,t)$ with $M\ge2\ell$.
All lists in both orientations at distance strictly below $\ell$ from
either endpoint are identical across instances. Reveal them at no charge.
This includes every membership probe touching the original endpoints, the
direct test and the two-hop intersection. Only the two internal streams
can distinguish a positive, giving the same lower bound on total work.

Under the original prefix accounting, each stream reaches its inner root
at event $2\ell-1$ and starts that root's list at event $2\ell+1$.
Meeting across the hidden edge therefore costs $r+4\ell-1$. Finishing
either inner list would cost at least $2\ell+N+1$ on that side alone.
Before then a certificate requires seeing the hidden edge from one side
and reaching the opposite inner root from the other. Hence the cost is
optimal. The ratio lower bound becomes $(2M+1)/(M+8\ell-1)$, tending
to two even for $\ell=o(M)$. The construction also works with all edges
and the demand reversed. A membership seek at $(u,v)$ defeats it. Real
stores have such operations, block summaries and alternative plans.

## Reproduction

From the repository root with the oracle package present, run

```sh
python3 -B -m unittest discover -s bench/vldb/crj/twolabel -t .
python3 -B -m bench.vldb.crj.twolabel replay graph.json pivots.jsonl \
    --factors factors.jsonl --matching
```

The first command checks 4,096 directed graph, factor and orientation
configurations, 1,000 seeded larger cases, all three label limits with
matching on and off, and 21,844 possible negative transcripts through
$2M=14$. It also exercises updates crossing degree thresholds, bulk counts
after pivots, forged traces, mixed hub ranks, absent predicates, tight
matching certificates and both orientations of chains up to five edges.
On the generated balanced
4,096-by-4,096 products with weight eight per key, matching counts
1,073,741,824 witness pairs in bulk. At hub depth one the reference spends
8,192 events with one label. At depth two it spends 16,384 events with
two labels. These are logical counts from deterministic tests.

The second command needs private v1 traces and the [factor sidecar](crj-theory.md#verifying-an-implicit-product).
Use `paired`, `hub` or `two` in the trace for zero, one or two labels.
Both meeting variants use decision reason `hub`. Omit `--matching` for
arbitrary pivot order. The verifier reconstructs every event and checks
the final full product independently. Sum weight products for each shared
label, subtract one product for each shared unordered label pair, then add
direct and identity points outside that union. Repeat with unit weights
on unfinished roots to prove coverage. This establishes terminal coverage.
The pivot stream alone cannot show when a bulk payment occurred.

The online caps are 4,096 distinct pivots and 65,536 events per trace. The
two-label offline fallback limits expansion to 65,536 cells and 500,000
profile events. An oracle skip leaves a null ratio even with verified
coverage. Keep all skips and distinguish verified traces from verified
optima. Check the actual SPARQL result independently.
