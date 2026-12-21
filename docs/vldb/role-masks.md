# Exact meetings after filtering the adjacency lists

An ordered reachability search can keep just two kinds of first
arrival even if it tests meetings by literal term equality. On the
[role partitions](role-classes.md), the same first arrivals can be
extracted from one shared bitmap over nonminimum members. This note
separates three quantities that have different costs in an engine.
They are the truth of a meeting at an interrupted pair of cursors,
the number of logical events and the work of finding those events.

```mermaid
flowchart LR
  subgraph before["Before · materialize a sorted adjacency"]
    A[Opposite role classes] --> B[Expand all members]
    B --> C[Sort or merge]
    C --> D[Examine every ID]
  end
  subgraph after["After · keep arrivals in the same ID order"]
    E[Opposite role minima] --> F[Emit minimum and open its alias stream]
    G[Joint class minima among aliases] --> F
    F --> H[Merge opened streams]
    H --> I[Keep all minima and first live continuations]
    I --> J[Record ID for a literal meeting]
  end
```

## Empty continuations

Fix the immutable graph, predicate $p$, FIFO order and endpoint
conventions of [prefix transport](role-prefixes.md). The forward
list of $v$ returns successors $x$. The subject class $S(x)$
determines a continuation and the object class $O(x)$ determines
a direct arrival. Reverse interchanges the roles. The classes use
all predicate-tagged neighbors, with the empty fiber one class in
each role. A finer partition with the same ordered-list property
also works in the proof. For a given direction make one choice.

| Policy | Newly discovered classes to enqueue |
|---|---|
| Charge | Every previously unseen continuation class. The empty class costs one list end on expansion. |
| Global | Only unseen classes with an edge in this direction for some predicate |
| Predicate | Only unseen classes with an edge in this direction for $p$ |

Call the classes eligible for enqueueing *live*, ignoring whether
they have been seen yet. Always expand the seed once, even if it is
dead. Keep its end like every other expanded list's end. Do the free
tests on original IDs first, including active-graph membership on a
star diagonal. A dead continuation can still be the desired endpoint.

In each ordered forward list, **Cells** keeps the first occurrence
of each $O$ and the first occurrence of each joint cell $(S,O)$
with live $S$. **Marks** keeps the first occurrence of each $O$
and the first occurrence of each live $S$. Both use union, so the
same event can supply both roles. Extra fixed marks are harmless.
Only the latter role test changes for a dead continuation.

The proof of [the prefix lemma](role-prefixes.md) applies with one
more deletion. For a dead continuation first discovered after
seeding, erase its expansion entirely. Its list for $p$ is empty,
so this erases an end and leaves the relative order of other events
unchanged. It cannot discover a new ID. Every remaining live
continuation and every direct arrival is still delivered by its
first occurrence. Thus the per-root prefix map $\phi$ is monotone,
increases by at most one per raw step and sends exhaustion to
exhaustion. Class maxima still transport retained and evictable
prefixes, including the same live-event capacity. Literal
intersections below use two *positive* arrivals. The start of
a search contributes no arrival.

## Exact equivalence at every cut

**Lemma.** Suppose every list in both directions follows one total
ID order. For a single raw forward tape and a single raw reverse
tape take any two interruption depths $i,j$. Let $F_i,R_j$ be the
sets of actual IDs returned by then, and use primes for their
filtered tapes. Under any of the above masks and policies,

$$
 F_i\cap R_j\ne\emptyset
 \quad\Longleftrightarrow\quad
 F'_{\phi_F(i)}\cap R'_{\phi_R(j)}\ne\emptyset.
$$

Only the **existence** of a meeting is guaranteed. The sets may differ.
It concerns mapped cuts before taking maxima over different roots.
Direct class hits can occur earlier than direct term hits.

*Proof.* Every retained arrival was returned in the corresponding
raw prefix. In the other direction, let $z$ be any raw meeting,
using a list out of $v$ and a list into $u$. Choose the least
common ID $x$ of these two lists. Both cuts have reached it, since
$x\le z$. The two edges $v\to x\to u$ make $x$ live in both
directions even under the predicate policy. Any earlier forward
neighbor with $S$ equal to $S(x)$ would also lead to $u$.
Any earlier reverse neighbor with $O$ equal to $O(x)$ would also
be a successor of $v$. Either contradicts minimality. So each list
retains $x$. A skipped duplicate expansion has already delivered it
during that class's first expansion. ∎

For exterior-only meetings, eligibility can exclude the least
common ID. Keep the [additional eligible marks](role-prefixes.md)
for a fixed number of witness seats. Both the endpoint exclusion
set and the mark policy have to stay fixed throughout a comparison.

### If directions disagree on the order

There is an exact local criterion for literal subsequences when
each list has a fixed order but the orders can disagree. For every
forward and reverse list pair, place each common ID at its pair of
one-based positions. Keep both occurrences of every coordinatewise
minimal point. Union these requirements over all list pairs.
This set is necessary and sufficient for preserving literal
intersection at *every pair of local prefix cuts*. At the two
positions of a minimal point it alone is common to both prefixes,
so deleting either occurrence breaks that test. Conversely every
nonempty intersection contains a minimal point. Adding these
requirements to the role marks restores the lemma by the same
argument for duplicate expansions. This criterion need not be
minimal for one particular traversal.

If $v$ points to $k$ twins that all lead to $u$, and the two lists
enumerate the twins in opposite orders, all $k$ points are minimal.
The usual two role marks would keep the first twin of each list,
which differ for $k>1$. Even checking every list pair to construct
these additional marks can take quadratic work in the number of
lists. The following extraction assumes a common numeric order.

### Class overlap can be strictly stronger

Let $y,z$ precede two disjoint groups $a_i,b_i$ of size $k\ge1$,
and let all of them precede $x,v,u$. Use exactly the edges

$$
 v\to y,\quad v\to x,\quad z\to u,\quad x\to u,
 \qquad v\to a_i,\quad b_i\to u,\quad a_i\to a_i,\quad b_i\to b_i.
$$

On $(v,u)$ the first two deliveries $y,z$ suffice for an overlap
test. Indeed $O(y)=O(x)$ and $S(z)=S(x)$, with $x$ in the
intersection. No direct proof is that cheap. Literal meetings
need $x$ at depths $(k+2,k+2)$. No private neighbor can meet the
other side. Reaching the opposite endpoint directly requires
finishing the first list and the $k$ private self-loop lists before
using $x$, costing at least $3k+4$ events in either direction.
Optimum and paired costs are both two for overlap, and both
$2k+4$ for literal comparison. This separation holds under all
six filters. Testing overlap may require a substantial index.
Charge it separately from these event counts.

## A shared terminal bitmap

In the forward direction let an owner $j$ be a nonempty incoming
class. Every $p$-list containing one of its members contains all,
because all members have identical predecessor fibers. Therefore
the first occurrence of $O=j$ is the class minimum, and the first
member in a joint cell $(i,j)$ is its global minimum. The latter
depends on the two classes, independently of which source reached
$j$. For a representative list, request just its owners in order
of increasing minima. Reverse swaps incoming and outgoing.

Use the [rank and select representation](role-classes.md#what-to-compare)
or another means of enumerating aliases in each owner by increasing
ID. Concatenate the alias blocks by increasing owner minimum. This
logical order need not be the physical order of the last level of a
wavelet matrix. Offset and rank translation must be available or
charged separately. For each alias place one bit if it is the first
member of its joint cell and its continuation is live. Test first
occurrence against the owner minimum too. The minimum itself is
implicit and always delivered.

* Charge and Global each use a single plane. Its length equals
  the number of aliases with a nonempty incoming fiber.
* Predicate uses one alias block for each $(j,p)$ present on the
  incoming side. Let $P_j$ be that predicate set, $n_j$ the class
  size and $M$ the triple count. Every $(j,p)$ contributes at least
  $n_j$ triples. The plane therefore has length
  $\sum_j |P_j|(n_j-1)\le M-\sum_j|P_j|$. This bound excludes the
  cost of locating the blocks and certifying which continuations
  have a $p$-edge. A zero bit needs no such lookup at delivery.

Merge streams lazily. Before a new minimum, drain every pending
smaller alias and advance its owner stream. Then deliver the minimum
and activate that owner's marked aliases. Every unopened alias
exceeds its own minimum. Hence the resulting stream contains the
Cells exactly in ID order. Applying first live $S$ to that stream
and retaining all minima gives Marks, since each first live $S$ is
necessarily first in its joint cell.

If $q$ cells have been processed from $r$ opened owners, ordinary
heap maintenance takes $O(q\log(1+r))$ comparisons and $O(r)$
stream state. This excludes finding the owner minima, scanning
or selecting bits, resolving IDs, and storing seen classes.
A short Marks prefix may still require many Cells. For $k$ rows
and $k$ columns, let a root reach $k^2$ intermediate IDs in row
order. Each intermediate leads to its private *row* endpoint
shared by that row. A separate source points to all intermediates
in its column. There are $k^2$ different joint cells and only
$2k-1$ role marks. The last row's first mark is at position
$k(k-1)+1$.

### An alternative for contiguous owner ranges

For global liveness one can trade much more space for a shorter
Marks prefix. In owner order put one record per live joint cell,
including live minima. Its color is $S$. Number the $N$ distinct
cell minima in decreasing ID order with priorities $1,\ldots,N$
and store the inverse map. For a contiguous range of
owners the first distinct live continuations are exactly the sorted
categorical range maxima. [Patil et al., Theorem 1](https://www.ittc.ku.edu/~jsv/Papers/PTS14.CategoricalRangeMaxQueries.pdf#page=2)
already give the first $b$ in $O(b)$ time after a linear-*word*
index in the word RAM. Resolve the interval via owner boundaries
and merge with the sorted minima, suppressing duplicate IDs.
Request $1,2,4,\ldots$ maxima, stopping at the number of colors
and discarding absent colors of priority $-\infty$. This gives
$O(b)$ work through $b$ Marks in one run, assuming constant-time
boundary and minimum access. This is a theoretical alternative.

For multiple disjoint runs activate a run at its first minimum.
Among the first $b$ global Marks at most $b$ runs start. A live
color reported within a run before the cut has a global first
occurrence before the cut too. Thus each started run contributes
at most $b$ colors to consider plus lookahead. Duplication across
$r$ started runs can cost $O(r(b+1))$ candidates before the merge.
The arrays below have little contiguity, which weakens the case
for a linear-word auxiliary index.

## Four graph checks

The [array audit](role_arrays.py) rebuilds exact full tagged roles
from strict unsigned SPO order. It constructs each dense plane and
uses word scans, lazy heap activation and a seen set. For every
nonempty representative list in both directions it compares the
ordered output with direct tests on all original neighbors. The
[receipt](role-arrays.json) stores input and plane SHA-256 values
and aggregate counts. Inputs are pilot arrays. The compact and
expanded YAGO arrays are related views, so these tables
describe four workloads with shared data.

Each entry counts neighbors summed once over each representative
and predicate. There is no per-search repetition, no empty seed
and no charge for list ends in this table. “Full” expands every
member in the representative lists. F and R denote directions.
The ordered triples in each cell are Charge / Global / Predicate.

| Input | Lists | Full | Owner minima | Cells | Marks |
|---|---:|---:|---:|---:|---:|
| Citations F | 24,090 | 351,264 | 350,257 | 351,142 / 351,084 / 351,084 | 351,096 / 351,072 / 351,072 |
| Citations R | 22,434 | 351,788 | 350,257 | 351,501 / 351,300 / 351,300 | 351,352 / 351,286 / 351,286 |
| GO-basic F | 36,907 | 55,412 | 55,232 | 55,401 / 55,401 / 55,397 | 55,401 / 55,401 / 55,397 |
| GO-basic R | 24,077 | 71,312 | 55,232 | 61,541 / 60,609 / 59,563 | 61,123 / 60,608 / 59,562 |
| Compact F | 128,669 | 217,971 | 174,043 | 176,193 / 175,969 / 175,540 | 176,019 / 175,945 / 175,518 |
| Compact R | 100,523 | 255,731 | 174,043 | 200,571 / 197,185 / 196,130 | 199,364 / 197,124 / 196,079 |
| Expanded F | 136,655 | 920,067 | 182,409 | 184,559 / 184,335 / 183,906 | 184,385 / 184,311 / 183,884 |
| Expanded R | 108,764 | 264,097 | 182,409 | 208,937 / 205,551 / 204,496 | 207,730 / 205,490 / 204,445 |

For expanded YAGO the forward reduction comes mostly from keeping
one member per joint cell. Filtering dead continuations or keeping
only first roles saves little more. With at least eight owner minima
in the list, its 246 forward lists contain 2,783 owner occurrences
in 2,692 contiguous runs. Its 1,923 reverse lists contain 39,109
occurrences in 34,532 runs. Citations forward barely shrinks at all.

### Space prices

For a plane with $n$ bits and $z$ ones, let
$B(n)=8(\lceil n/64\rceil+\lceil n/512\rceil)$ bytes match the
word and sample counts in [the bit directory](../../bench/vldb/unified/succinct/bits.rs).
The dense price is $B(n)$. The alternative for $z>0$ uses standard
[Elias–Fano coding](https://pages.di.unipi.it/pibiri/papers/RDF20.pdf#page=5)
of the one positions. Set $\ell=\lfloor\log_2(n/z)\rfloor$.
With the high plane ending at the largest possible high quotient
and low bits rounded independently, its price in bytes is

$$
 B\left(z+\left\lfloor(n-1)/2^\ell\right\rfloor\right)
  +8\left\lceil z\ell/64\right\rceil .
$$

An empty set of ones costs zero in this formula. These are layout
prices only. The audit constructs unpadded dense bytes. Neither
price includes headers, block offsets, the two class maps,
predicate membership, a merge heap or lifetime costs.

| Global plane | Alias bits | Ones | Dense B | Elias–Fano B |
|---|---:|---:|---:|---:|
| Citations F | 746 | 614 | 112 | 200 |
| Citations R | 969 | 666 | 144 | 240 |
| GO-basic F | 175 | 165 | 32 | 56 |
| GO-basic R | 14,043 | 4,625 | 1,984 | 2,224 |
| Compact F | 43,216 | 1,843 | 6,088 | 1,568 |
| Compact R | 79,449 | 22,415 | 11,184 | 11,552 |
| Expanded F | 736,353 | 1,843 | 103,560 | 2,520 |
| Expanded R | 79,449 | 22,415 | 11,184 | 11,552 |

For expanded YAGO forward the predicate plane has 736,407 bits
and 1,433 ones. The two prices are 103,568 and 2,024 bytes.
The useful choice flips by direction even on a single graph.

## Replay

The [five-panel replay](role-events.md) prices actual interrupted
searches and checks the minimum for each filter independently.

Use exact input hashes in the receipt. Each `rows.bin` is a sequence
of little-endian unsigned 64-bit triples in strict SPO order with
no header. The Python replay uses SQLite temporary space and reads
one whole input at a time.

```sh
python3 -B -m unittest docs.vldb.test_role_prefixes docs.vldb.test_role_masks
python3 -B -m docs.vldb.role_arrays \
  compact="$SOURCE/l4-pilot-compact/rows.bin" \
  expanded="$SOURCE/l4-pilot-expanded/rows.bin" \
  citations="$SOURCE/l4-pilot-citations/rows.bin" \
  ontology="$SOURCE/l4-pilot-ontology/rows.bin" > "$OUT/role-arrays.json"
cmp docs/vldb/role-arrays.json "$OUT/role-arrays.json"
```

The [mask suite](test_role_masks.py) also checks all 512 directed
three-term graphs, both orientations, positive and reflexive closure,
and the presence or absence of another predicate on a self-loop.
These are 4,096 weighted products per filter and 24,576 total.
There are 1,543,488 pairs of raw cut positions per filter and
9,260,928 across all six. Every literal existence test agrees.
Cells and Marks happen to tie on those small cases.

| Policy | Strictly cheaper offline batches per filter | Total paired events per filter |
|---|---:|---:|
| Charge | 1,328 | 35,684 |
| Global | 1,508 | 35,252 |
| Predicate | 1,516 | 35,244 |

Additional tests cover ID boundaries, joins across words, charged
empty seeds, exterior marks and both asymptotic separations above.
None of the counts predicts latency, space for a full index or
performance on a distribution of queries.
