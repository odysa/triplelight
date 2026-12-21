# Linear-time optimization of capped native reads

A complete `(P,O)` posting can be assembled from both POS and OSP.
The [earlier proof](pos-native-routing.md) tracks two active purchases
and two call occupancies. The same conservative directory problem
has a simpler solution. Sort the possible overlaps by subject and
optimize the physical calls covering that line.

The [reference solver](../bench/vldb/wdbench/paired_interval.py)
takes linear time in the number of candidate frames without enumerating
all legal calls. It emits optional dual weights for independent checking.
The [WDBench replay](../bench/results/wd-cover-frontier/README.md)
tests equality with the older finite-capacity optimum. Improving the
solver cannot enlarge the measured saving at a fixed optimum.

```mermaid
flowchart LR
  subgraph Before
    F[Two streams of last keys] --> G[Active purchases and occupancies]
    G --> P[Prune histories]
    P --> H[Stored predecessor records]
  end
  subgraph After
    I[Two streams of last keys] --> E[Ordered nonempty overlaps]
    E --> Q[One deque per order]
    Q --> D[Prefix cost]
    D --> T[Role bits and unary advances]
    T --> R[Reverse sweep to recover calls]
    D --> Y[Differences as dual weights]
    R --> V[Independent schedule and dual checks]
    Y --> V
  end
```

## Scope and prior work

A call reads a nonempty range of consecutive whole frames in a single
order, charging the sum of their widths plus $c\ge0$. Its payload
cannot exceed $C$. Each frame has a positive width at most $C$.
Reading padding is legal. The directory is resident. Each hypothetical
matching subject must be covered by at least one paid frame in either
order, even if that ID cannot occur in the snapshot. This conservative
contract excludes adaptive row discoveries, seeking into an intersection,
partial payloads, shared cache hits, and calls across orders.

Covering points with weighted intervals is classical. For a discussion
of its dynamic programming formulation and integral linear relaxation,
see [Chekuri and Inamdar, 2022, p. 3](https://toc.cs.uchicago.edu/articles/v018a018/v018a018.pdf#page=3).
Maintaining extrema over sliding windows is also established, for
example [Lemire, 2006](https://arxiv.org/abs/cs/0610046).
[Bockelman on high-latency I/O](https://inspirehep.net/files/15c01ae29c42b5b643566811c66ca88d#page=4)
discusses trading extra bytes for fewer requests. We use these ideas.
Our specific results concern the implicit native call family, how the
call price limits its live start set, a packed traceback, and the
information required by a single forward pass under the stated model.

The closest implementation here is TripleLight's
[one-order grouped fetch planner](../crates/triplelight-storage/src/disk_index/reader/fetch.rs),
introduced in [#518](https://github.com/odysa/triplelight/pull/518).
It already optimizes a prescribed list of native frames using an
offset-adjusted monotone deque. We extend that idea to two competing
orders on a common subject axis. The prior reader breaks price ties
toward fewer calls. The two-order rule below instead drops the older
start whenever the scalar prices tie. We give the distinct single-order
bound for the reader's original rule in Section 7.

## 1. A line of obligations

As in the [two-order model](pos-native-routing.md#3-split-a-single-list-at-subject-boundaries),
for each role map every last-key fence to its largest permitted
subject. Consecutive thresholds partition the possible subjects into
disjoint intervals of the form $(h_{i-1},h_i]$. Intersecting the two
partitions gives an ordered stream of nonempty cells, called events.
An event names one frame in each role. Let $m,n$ be the frame counts,
$N=m+n$, and $E$ the number of events. The two-pointer sweep emits
$E\le N-1$ for nonempty orders, or zero if either order is empty.

The events incident to a given frame are consecutive. A call reading
frames $i$ through $j$ in one order therefore covers **one interval**
of event numbers. Frames with no events cannot help at either end of
a call, since trimming them strictly saves bytes. Between two useful
frames they can be valuable padding. A call can cover events from both
sides of such a gap only by paying for all of it.

Initially allow two calls on the same role to overlap. If one contains
the other, discard the contained call. Otherwise trim the earlier
call through the frame just before the later one begins. Either action
preserves every covered event, respects the cap and strictly decreases
the price. Thus an optimum buys each frame at most once. Conversely
any purchased mask can be split into legal calls by taking each
longest feasible contiguous prefix. This is optimal for that mask by
the [prefix argument](pos-native-routing.md#2-whole-lists-multiple-requests).

## 2. Prefix recurrence

Use zero-based frame ranks. In each role let $W_i$ be the total width
of all its frames before rank $i$. Number events from one. For every
frame with an incident event write $f_i$ for its first event. Let
$D_t$ be the least total cost covering events $1,\ldots,t$, permitting
overshoot beyond $t$. Set $D_0=0$.

At event $t$ let $j$ be the current frame on a particular role.
Minimize the following expression over the two roles, using that
role's own indices and prefix sums.

$$
D_t=\min_{\text{role}}\left[
 c+W_{j+1}+
 \min_{\substack{i\le j,\ f_i\ \mathrm{defined}\\W_{j+1}-W_i\le C}}
   (D_{f_i-1}-W_i)
 \right].
$$

To see necessity, take a call covering event $t$ and trim it after
$j$. Any later frames of that role cover only later events. Trim
irrelevant leading frames too. All events before $f_i$ had to be
covered by the remaining calls. In the other direction, take any
optimal prefix through $f_i-1$ and append that call. This covers
every required event even if the prefix overshoots. The preceding
overlap argument permits this reasoning without extra mask state.

**Window algorithm.** At the first event of frame $i$, insert
$g_i=D_{f_i-1}-W_i$. Expire starts with $W_i<W_{j+1}-C$. Discard
older starts with $g$ at least the new value. The new start expires
no earlier and costs no more at any common future event. Retain
the latest start on a tie. The surviving starts have strictly
increasing offsets, ranks and $g$ values. The front gives the inner
minimum. Each frame enters at most once and can leave at most once.
The two streams together take $O(N)$ amortized word operations.

## 3. An independently checkable dual

Give event $t$ weight $y_t=D_t-D_{t-1}$. It is nonnegative because
each prefix adds a requirement. If a legal call spans events $l$
through $r$, its total weight is $D_r-D_{l-1}$, at most its price by
appending it after a least-cost prefix. Calls covering no events
satisfy the same inequality. Summing over any covering plan proves
its cost is at least $\sum_t y_t=D_E$. An explicit feasible plan
at that value certifies the optimum.

The [independent checker](../bench/vldb/wdbench/paired_dual.py)
walks the overlap relation backwards. It verifies each event has a
purchased endpoint and adds the supplied weight separately to the two
incident frames. In each file subtract frame widths from the assigned
weights. The sum of these differences on **every** cap-feasible
contiguous subarray must be at most $c$. A heap of prefix sums checks
the largest such excess at each end, removing expired minima. The
reported count of checked intervals is the size of this implicit
family. The checker need not enumerate it. Its heap and weight vectors
are separate from the streaming solver's space bound.

## 4. A price-dependent bound on the live starts

Assume positive integer widths, integer cap $C$ and nonnegative integer
call price $c$, all in the same units. For any two active starts
$i<k$ at a common event, the earlier start can buy through frame
$k-1$ in **one** call. It covers all events from $f_i$ up to $f_k-1$.
Consequently

$$
D_{f_k-1}\le D_{f_i-1}+c+W_k-W_i,\qquad g_k-g_i\le c.
$$

Strict increase leaves at most $c+1$ surviving integer scores. The
same starts occupy distinct byte positions in a window of length $C$.
There are at most $K=\min(C,c+1)$ entries per role. In particular
a zero call price needs at most one live start per role.

**Sharp queue example.** Use $c\ge1$, $C=2c+1$, and one matching
event per rank on each side, with diagonal pairs of widths. Start
with $(C,1)$, use $c$ copies of $(1,2)$, then $(C-c,C)$. For every
prefix before the last pair, buying B alone is optimal. Switching
from B to A would save at most $c$ bytes but pay another call, and
buying the first A frame costs a full call and cap. The A starts
at the $c$ middle frames and the last frame have scores separated
by exactly one and still fit together. All $c+1$ remain at the last
event. This is an abstract interval construction.

### Packed score state

Each deque holds its endpoint triples directly. For interior differences
of consecutive starts, the sums of positive byte offsets, rank offsets
and score increments are bounded by $C-1$, $C-1$ and $c$ respectively.
Rank differences cannot exceed byte differences. The
[packed representation](../bench/vldb/wdbench/paired_delta.py)
stores each positive difference in seven-bit chunks and marks the
last byte with a high bit. This allows both front and back removal.
Backward decoding consumes the marked byte followed by preceding
unmarked chunks, stopping before the preceding marked byte.

If $r$ differences sum to at most $P$, their encodings occupy at most
$r+r\log_{128}(P/r)$ bytes by concavity. This bound increases for
$1\le r\le P$. For allocation take $J=\min(C-1,c,\text{frames}-1)$
gaps, or zero for an empty role.

**Exact integer reservation.** Consider a single stream of at most
$J\le P$ positive differences. The maximum encoded length has a
representative with exactly $J$ differences. If there are fewer,
append ones while the sum is below $P$. Otherwise split a value
$v\ge2$ into $v-1$ and one. Its length falls by at most one byte
and the new one contributes a byte. With no gaps the maximum is zero.

Start each difference at one. The initial length is $J$ bytes.
The first extra byte for any difference costs 127 units out of the
remaining $P-J$. The next costs $128\cdot127$ units, then
$128^2\cdot127$, and so on. Each extra byte has the same value.
Taking increases in order of cost attains the maximum because the
cheapest increments already satisfy all prerequisites. Count each
level with one division and a cap of $J$. This takes logarithmically
many steps in the largest width or price and constant time at a fixed
machine size.

At $C=262144$ and $c=64$, 64 gaps need at most $64+64+15=143$ bytes
for each of the offset and rank streams, and 64 bytes for the score
stream. Thus 350 bytes of variable storage per role suffice. This
adds independent maxima without assuming simultaneous attainment.
Endpoint integers, current fences, counters and Python object
overhead are separate.

The score uses $O(K\log(1+(C+c)/K))$ bits for the gap streams, plus
a constant number of words for endpoints, positions and the running
cost. A word must hold the largest cumulative offset or price. Ordinary
word deques give the linear operation bound. The Python packed variant
uses work proportional to the encoded bytes it writes and reads, linear
for fixed machine-size widths and prices. Only the score-only option
requires a single forward pass with no access to earlier fences.

## 5. Information needed by one forward pass

Consider deterministic exact scoring on the abstract interval
stream. The algorithm sees pairs of widths in order and cannot reread
the prefix, inspect the future or write scratch data outside its
charged memory. It may know both total file sizes, the number of
frames, the prices and **all** overlap positions in advance. It
returns the scalar optimum at the end. This restriction would not
hold for an engine with arbitrary access to its resident directory.

Let $n=\min(c-1,\lfloor(C-1)/3\rfloor)\ge2$ and $S=C-n-1\ge2n$.
Choose any positive composition $(a_1,\ldots,a_n)$ of $S$. The prefix
has diagonal overlap pairs with widths

$$
(C,1),\ (a_1,a_1+1),\ldots,(a_n,a_n+1).
$$

For any $1\le x<S$ append one diagonal pair $(C-S+x,C)$ followed
by one frame per role with no events and widths $(S-x,1)$. Total
widths are $2C+S$ and $2C+1$, independent of the composition and of
$x$. Let $j$ be the first index where $\sum_{i\le j}a_i\ge x$.

**Claim.** The optimum is $1+S+(C-S+x)+2c+j$.

Each of the two cap-sized frames needs a full isolated call and can
be replaced strictly more cheaply by its opposite on a fresh call.
Hence B covers the initial pair and A covers the final pair. The
minimum possible sum of widths is now $1+S+(C-S+x)$. Two calls
suffice by buying B through the first $j$ middle pairs, then A for
the rest. The full B prefix fits exactly if $j=n$. The A suffix
fits by the definition of $j$. This costs $j<c$ over the minimum
widths plus two calls. Thus any third call loses. With two calls
B must cover a prefix and A a suffix. The A cap forces at least $j$
middle pairs into B. Extra B frames cost at least one more byte and
any duplicate purchase strictly increases the width. This proves
the claim.

Two distinct compositions first differ at some cumulative boundary
before the last one. Take $x$ to be one more than the smaller boundary.
This common suffix gives different indices $j$ and hence different
exact answers. The prefix states must all be distinct. Therefore
a one-pass exact algorithm needs at least

$$
\log_2 {S-1\choose n-1}
=\Omega(K\log(1+C/K))
$$

bits for growing $K$. When $c\le C$ this matches the variable-space
upper bound up to constants, apart from scalar bookkeeping. The
argument is for an interval stream with positive integer widths.
It makes no claim that every composition occurs as a compressed RDF
file, or that other computational models need the same space.

## 6. Recovering calls in linear time

For each event retain one role bit. Within that role the winning
start rank can only increase or stay fixed because it comes from
the front of an advancing deque. Store its increment as a run of
zeroes after a delimiter bit, followed by the role bit. The two
initial ranks are zero. Across both roles increments sum to at most
$m+n$. Thus the entire trace occupies at most $2E+m+n$ bits plus
terminal positions. The decoder reads one record per event backwards.

At a selected event the reverse sweep supplies the ending rank. Mark
the contiguous range from the recorded start to that rank. All earlier
events whose rank on this role remains at least the start belong to
the just-selected interval. Pop their records to undo the increments.
The first earlier event below the start is exactly the predecessor
prefix in the recurrence. Repeat until no event remains. Each step
and every purchased frame is processed at most once. The current
Python implementation also materializes a byte per input frame for
the output masks. Recovering the plan uses reverse access to the
same fences. The one-pass scoring bound excludes this trace, output
and the separate audit.

## 7. The single-order tie break

For the existing grouped reader, each arrival is a **required** frame
$[s_i,e_i)$ with $s_{i+1}\ge e_i$. It optimizes the pair (bytes plus
$c$ per call, number of calls) lexicographically. Write $N_i$ for the
chosen number of calls through required frame $i$ and $N_0=0$ for the
empty prefix. Use one-based frame numbering in this section. A deque
entry has key $(g_i,N_{i-1})$ with $g_i=D_{i-1}-s_i$. The reader pops
older entries with greater or equal keys, appends, and then expires
out-of-capacity front entries.

If $j_i$ is the winning start then $N_i=N_{j_i-1}+1$. Winning starts
never decrease. Thus $N_i$ is nondecreasing by induction, including
where price ties change which plan is chosen.

Let $h$ be the surviving front after frame $i-1$. At any earlier step
from $h$ through $i-1$, the front could not exceed $h$. Hence the
stored call counts in the current deque range from $N_{h-1}$ to at most
$N_{h-1}+1$, in nondecreasing order. The next key has precisely the
upper count, and its scalar component is

$$
g_i=g_h+c-(s_i-e_{i-1})\le g_h+c.
$$

All previous survivors are in the same scalar band by the earlier
one-call argument. If the new key falls below $g_h$, all old keys
are removed. Otherwise the band holds immediately after appending,
even before expiry. At most $c+1$ distinct scalar values fit. A repeated
scalar requires a strict increase in call count. There is at most one
such increase across the entire deque. Thus **$c+2$ entries suffice,
including transient appends**. The first frame is immediate. Intersect
the bound with the number of requested frames.

This bound is attained for unit frames separated by descending gaps
$c,c-1,\ldots,0$ when the cap fits the entire sequence. Starting at the
first frame remains optimal throughout. The deque keys are
$(0,0),(0,1),(1,1),\ldots,(c,1)$. This is a synthetic width example.
The two-order stream can switch the winning role, so the monotonicity
argument for the selected call count is specific to the one-order case.
