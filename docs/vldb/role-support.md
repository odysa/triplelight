# Which arrivals must a weighted path join remember?

[Root retirement](role-retirement.md) frees each forward cursor
after its row, but keeps every opened reverse cursor until the
end. Three further decisions concern **which target keys still
matter**, **which columns are already decided** and **how much
information an interrupted search must retain**.

On the [frozen positive products](../../bench/results/role-prefix-panels/support.json),
a separate simulator predicts the original peak exactly on 780
cases. Discarding irrelevant direct hits alone lowers 754 of those
peaks. Keeping the resulting records separate from the storage
image, worker memory and wall clock matters. The numbers below are
forecasts for a specific record model.

```mermaid
flowchart LR
    subgraph old["Before · retire each row"]
        A[Hit] --> B[Remember every direct key]
        B --> C[Preserve reverse columns]
        C --> D[Release at query end]
    end
    subgraph new["After · track remaining direct hits"]
        H[Hit] --> I[Keep discovery and meeting state]
        H --> J[Insert only relevant direct keys]
        I --> K[Decide current pair]
        J --> K
        K --> L[Erase the two served keys]
        L --> M{Future answers settled?}
        M -->|No| N[Resume later]
        M -->|Yes| O[Credit future positives once]
        O --> P[Release reverse column]
    end
```

The algorithm uses familiar ideas. Delling, Goldberg and Werneck
[on one-to-many shortest paths](https://www.microsoft.com/en-us/research/wp-content/uploads/2011/01/faster_batched_shortest_paths_road_networks.pdf#page=6)
describe stopping one-to-many Dijkstra after all targets have been
scanned. [Orionet §4](https://www.cs.ucr.edu/~yihans/papers/2025/SPAA25/ppsp.pdf#page=8)
shares bidirectional searches and prunes work using a query graph.
The specific issue here is interruption inside a list. We ask which
records can disappear **without changing any traversal event** of
an ordered, weighted, two-sided query. Theorem 2 gives a
state lower bound for this additional requirement.

## Fixed execution

Use one immutable graph and predicate, a fixed order and the
[role reader](../../bench/vldb/unified/trial/roles.md). Separate
roles, joint classes and raw IDs all qualify. Fix a projection and
a positive-length policy. Every seed initially enters discovery
and the expansion queue. Only a nonempty arrival marks a direct
hit. In Meeting mode keep the actual IDs of positive arrivals as
separate evidence. For Early allow a decisive forward half-round
to end a pivot. For Paired and Meeting, complete the round.

Let the ordered source and target factors contain $m$ and $n$
**distinct role keys**. Factor order is the order of first use.
Endpoint weights are positive after duplicate aggregation and
zero removal. Index both factors from zero. Row $i$ uses forward
cursor $F_i$ and visits columns $j=0,\ldots,n-1$ in order. Column
$j$ uses reverse cursor $R_j$. Retire $F_i$ after its row. Charge
two fixed records per key and the existing charge for any diagonal
table. Store the key rank and any settled flag **inside** the
factor entry. Extra bytes for those fields are real. A separate
bitmap, index or allocator capacity does not disappear under a
byte budget.

The main comparison keeps ordinary forward acquisition. It uses
a positive product, positions on, retirement on and deferral off.
With one-way execution, complete one root at a time, including a
column at a time for Reverse. There, only key filtering applies.

## Terminal support and settlement

Let $A_i$ and $B_j$ be the sums of the two roles' local binding
weights. For a positive path the contribution of a successful
pair is $W_{ij}=A_i B_j$. Process each pivot as follows.

1. On a forward event, insert a direct key only when its target
   rank exists and is at least $j$. On a reverse event require
   its source rank to exist and be at least $i$. Maintain the
   ordinary discovery sets, FIFO queues, possible literal meetings,
   list-local marks and alias streams independently.
2. Check proofs and finish exactly the same rounds as before.
   Charge the completed delivery before freeing anything. Remove
   target $j$ from the forward direct set and source $i$ from
   the reverse direct set, even if the opposite side answered.
3. For a started reverse cursor let $H_j$ be its remaining
   direct set. At this cut the following tests are sufficient.
   * **Last.** If $i+1=m$, release the cursor immediately.
   * **Exhaust.** If the reverse cursor has exhausted, $H_j$
     names every remaining success in this column.
   * **Saturate.** If $|H_j|=m-i-1$, every remaining source
     has a direct positive witness. No exhaustion is necessary.
4. On either certificate add $\sum_{h\in H_j}W_{hj}$ once,
   mark the column settled and release **all** its cursor state.
   Later pairs in that column have already been paid. For the
   forecast retain ordinary forward acquisition even on those
   pairs, and count each as reused. If the caller only needs the
   scalar, an active column list may bypass settled columns at
   the cost of its own links or another representation.

**Theorem 1.** On a complete execution with exact arithmetic,
the restricted-support algorithm returns the same scalar and
keeps the exact ordered traversal events of the baseline.
It preserves the original counts of meetings, starts and
reused positive-length pivots under the acquisition convention
above. Under the same fixed record charges its peak cannot rise.
Each additional release option weakly decreases the peak.

*Proof.* Before a visit to $(i,j)$, every surviving direct set
is the intersection of the original set with the keys that can
still be requested. This holds at acquisition. A delivery inserts
exactly the next relevant hit and expiration deletes precisely
the two keys no longer needed after that coordinate. The current
key remains visible through the complete proof check. Trimming
does not touch the expansion order, memberships of actual
meeting IDs or whether a list has ended. Thus every nonsettled
pair consumes exactly its original events.

On exhaustion, a missing hit is a certified negative. Under
saturation, every future source key belongs to the direct set
because it is a subset of a universe with exactly that size.
After either test the baseline would resolve any future pivot
before moving either cursor. Its forward direct test, if decisive,
must agree. Otherwise the reverse direct or exhaustion test
decides before testing a meeting. The cursor cannot acquire
further positives and no other column can use it. Paying its
remaining positive weights and suppressing all its future credits
counts each successful pair once. Induct over pivot order.

Every surviving record at each event is present in the baseline,
including temporary [alias exposure](role-exposure.md). Acquisitions
use the same order. Each shortcut frees records only at a pivot
boundary. This gives the pointwise and peak inequalities. ∎

A direct set can include several keys from the same expansion
class. Reusing its membership as the visited test would invalidate
the proof. Likewise, dropping a nondemanded literal could destroy
a meeting. The proof permits no such changes.

With ordinary constant expected-time map access, rank testing
takes one lookup per returned ID. Expiration takes constant
expected time per visited pair. Iterating a settled support
charges each retained key to its first insertion in that cursor.
Across all supports this takes at most the number of arrivals
in successful member visits. That statement prices **members**.
For example, a hash table scan can inspect empty capacity as
well. Charge the allocated slots touched by such an iterator
separately. There is no general latency guarantee.

### Star, inverse and exceptional outcomes

For two bound variable bags under `*`, retain the original active
diagonal payment $\sum_{x\ \mathrm{active}} a_x b_x$ and set

$$
 W_{ij}=A_iB_j-
 \sum_{\{x\,:\,S(x)=i,\ O(x)=j\}}a_x b_x.
$$

The subtraction removes every original identity, including an
inactive ID, from the part requiring a positive path. Only active
vertices receive the free diagonal payment. A residual use remains
necessary even in a class containing a diagonal if its weight
is positive. With strictly positive support, $W_{ij}=0$ exactly
when both local supports are the same singleton original ID.
There is therefore at most one such hole per row or column.

The simpler conservative implementation keeps these positions
in the remaining universe until their ordinary visit. Perform
expiration and possible closure even when a hole consumes no
events. To remove holes earlier, subtract the same positions
from **both** the maintained supports and the remaining counts.
For inverse paths exchange source and target bags before running
the argument. A missing predicate can return the active diagonal
alone. For a fresh cursor an edge back to the source can prove
a positive cycle. The seed itself cannot.

Use checked arithmetic. If settlement bypasses multiplication
at later coordinates, still check the same product range. With
nonempty factors and an existing predicate, checking the product
of the two maximum aggregated weights suffices for the coordinate
multiplications. Nonnegative residual terms ensure that any
ordering of a representable total has representable partial sums.
Budget refusals and arithmetic failures emit no partial count.
Changing the point at which an overflow is checked may change
the first failure reported in a run with multiple violations.
The proof concerns successful runs only.

## When can these changes matter?

### Trimming alone

One forward root points to $k$ ascending sinks under predicate
$p$. Request just the last sink. Give each sink a private
predecessor under another predicate $q$, keeping the incoming
roles distinct. All sinks have a globally empty outgoing role.
Live Marks suppresses their continuation expansions. At the last
hit, the cost is four fixed factor records, one cursor, its seen
root, the open list and either $k$ or one terminal records.
Peak $k+7$ falls to eight. This separation uses a projection
that can omit empty continuations.

In Raw, each old direct hit has a distinct discovery record.
In Meeting, each old direct key has at least one distinct
literal arrival. Either condition bounds the corresponding
peak ratio of old to trimmed by two **before** whole cursors
are released. Splitting the sets and deleting the support may
therefore give very different returns under different policies.

### Saturation before exhaustion

Use $k\ge2$ unit-weight targets $t_j$ and two ordered sources
$s,x$. Introduce $k$ padding vertices $p_\ell$, a vertex $z$,
and a directed clique $C$ of $2k+4$ vertices including loops.
Use the following arcs, with complete products understood.

$$
s\to C\cup\{z\},\qquad C\to C,\qquad
\{x,z,p_1,\ldots,p_k\}\to\{t_1,\ldots,t_k\}.
$$

Order the IDs $s,x,p_\ell,C,z,t_j$. Put a self-loop on every
vertex under a second predicate. This makes both role classes
singletons and every continuation globally live. The six
projections therefore traverse the same sequence of events.

Set $h=2k+5$ and $r=k+2$. The first $h$ forward deliveries
return the clique and then $z$. No direct target occurs in the
first $kh$ forward events because all clique lists precede the
list at $z$. Each reverse cursor returns $x$, the padding
vertices and $z$ in its first $r$ deliveries. It then ends its
root list and the $k+1$ empty lists at $x,p_\ell$. It finds
$s$ via $z$ on event $h$, without exhausting.

Paired and Early each spend $h$ events in each direction per
column on the first row. Meeting spends $h$ for the first
column and $r$ thereafter because $z$ is a shared literal.
No traversal is needed on the second row. At the end of each
first-row pivot the single remaining source $x$ already has
a positive witness. Waiting for exhaustion leaves $k$ reverse
cursors with $\Omega(k)$ discoveries apiece. Releasing on
saturation keeps at most one forward and one reverse cursor,
each with $O(k)$ records. The quadratic-to-linear separation
holds even after trimming and last-use release.

For **Raw Paired** the peaks are exact.

| State rule | Peak records | At $k=128$ |
| --- | ---: | ---: |
| Retire | $2k^2+18k+22$ | 35,094 |
| Trim, with or without last use and exhaustion | $k^2+14k+18$ | 18,194 |
| Trim and saturate | $8k+24$ | 1,048 |

To check the constants use one-based columns here. Charge
$2k+4$ fixed records. For $j\ge2$ the forward cursor costs
$6k+18-(j-1)$ or $4k+13-(j-1)$ records with full or trimmed
direct sets, respectively, at depth $r$ of the current reverse
cursor. Each completed forward clique list frees one record.
The reverse cursor costs $3k+9$ or $2k+8$ at depth $r$, then
$2k+10$ or $k+9$ at depth $h$. After expiration the reverse
cost in the trimmed case is $k+8$. The completed reverse
cursor remains only when saturation is disabled.

These give respective totals at $r$ of

$$
 11k+31+(j-1)(2k+9),\qquad
 8k+25+(j-1)(k+7),\qquad
 8k+25-(j-1).
$$

Earlier rounds of this column cost less. After $r$, the reverse
cursor releases $k+2$ pending lists before the last round can
restore at most three records. The forward cost stays constant
from depth $r$ through $h$ of each such column. Thus these
maxima on columns $2,\ldots,k$ occur at $k,k,2$. The first
column peaks instead at $h$, costing $10k+32$ or $7k+26$.
Before $h$ the additional forward records pay for each reverse
list end. The idle second row cannot exceed the first-row
peak. This proves the table, including $k=2$.

### Exhaustion without saturation

Add a third source $y$ with no path edges. Remove $z$ and
its incident path edges. Keep all second-predicate loops.
Each reverse cursor now exhausts after $2k+3$ events. It knows
only $x$ of the two future sources. The forward search still
stays in the clique, with no literal meetings. Saturation alone
cannot close a column on the first row. Exhaustion prepays the
positive for $x$, skips both future coordinates and again
reduces quadratic to linear peak. At $k=128$ the simulated
Raw Paired peaks are 34,329 before trimming, 17,685 after
trimming and 1,046 with exhaustion release.

## A checkpoint lower bound

Requiring the *same schedule* has a cost independent of the
answer size. Consider Paired, Early or literal Meeting, with a
fixed order and unit weights. The public state includes the query,
vertex IDs, full directed degrees, algorithm, schedule and the
following family. At a checkpoint the machine may retain $b$
bits. Afterward it can advance cursors and receive their events
in the prescribed order. Charge $a$ additional bits for **all**
other graph-dependent advice throughout the suffix, including
any unaccounted address, variable length, timing, cache, index
or peek information. Use fixed-width descriptions or include
their lengths in the budgets. Hidden transcript storage is
unavailable. The case $a=0$ is an ordered event interface.

**Theorem 2.** For $0<k<m$ and $n\ge1$ a fixed-degree family
with $m+1$ sources and $n$ target columns requires

$$
 b+a \ \ge\ n\log_2\binom{m}{k} + \log_2(1-\epsilon)
$$

bits to reproduce the suffix schedule with probability at least
$1-\epsilon$ on each input, $0\le\epsilon<1$. All inputs have the
same positive reachability matrix. The conclusion prices the
combined checkpoint and advice, including the discovery and
meeting state. It does not require a second copy of any support
already recoverable from that state.

*Construction.* Let the future source indices be $1,\ldots,m$.
Independently choose a $k$-element subset $B_j$ in each column.
Use ascending blocks of $n(k+4)$ dummy vertices, $v_j$, $u_j$,
$s_0$, $s_i$ for $i>0$, then $t_j$. Give every vertex an
additional self-loop under a second predicate to distinguish
its two roles from those of every other vertex. Use these
path edges.

* Connect $s_0$ to every dummy. Connect each $s_i$ for $i>0$
  to the first $2n$ dummies.
* Add $s_0\to v_j\to t_j$ and $u_j\to t_j$ for each column.
* For each $i>0,j$ add exactly one edge, $s_i\to t_j$ when
  $i\in B_j$ and $s_i\to u_j$ otherwise.

The degrees of $t_j$ and $u_j$ depend only on $k,m$. Each
$s_i$ makes exactly $n$ of these variable choices. Thus all
directed degrees are fixed. Every requested pair is positive.

*Cut after row zero.* Across its $n$ pivots the first forward
cursor emits exactly its dummy prefix. Reverse cursor $j$ sees
$v_j,u_j$, then the $k$ direct source IDs in sorted order, one
root-list end and $s_0$ via $v_j$. This takes $k+4$ rounds.
There is no literal intersection or earlier direct witness.
No column is exhausted or saturated. Each now knows exactly
the future support $B_j$.

In later rows a direct hit skips the pivot. The first missing
source in a column instead consumes the end of $v_j$'s list
and the first incoming ID of $u_j$. Each later missing source
consumes just the next such ID. The two events for the first
miss and one for each subsequent miss are each paired with
a dummy from the current row. Each forward row needs at most
$2n$ dummies. No meeting can hide the distinction. Even if a
column becomes settled later, every skipped suffix pivot still
corresponds to a direct hit or an already resolved column with
all remaining hits.

*Counting.* Two matrices first differing at $(i,j)$ prescribe
identical suffix observations **before** that pivot. In one
case it must be skipped and in the other a forward event is
required. Therefore a checkpoint description and advice stream
cannot serve both. This is the standard
[one-way message counting argument](https://timroughgarden.org/w15/l/l2.pdf#page=6).
For each fixed random tape at most $2^{b+a}$ of the
$\binom{m}{k}^n$ matrices can succeed. Include any
input-dependent random tape offset in the state. Averaging
over the tape and uniformly over the inputs gives the bound. ∎

An enumerative description of the matrix takes
$\lceil n\log_2\binom{m}{k}\rceil$ bits and determines the
checkpoint on this known family. Such a description can require
costly decoding and additional workspace. The theorem gives no
runtime, general graph compression or answer-only lower bound.
Indeed this family's answer can be written down in advance.

## Frozen forecasts and replay

[The ledger](../../bench/results/role-prefix-panels/support.json)
was published on `codex/vldb-gr-support-forecast` at
`577595684ea69a24d736b3f9d57614903b506364` before the new
physical trials. It covers the same thirteen positive-length
products as the [retirement grid](role-retirement.md), with two
partitions, six projections and five search policies. The
simulator reads the original sorted triples and independent
factor packets. Each trace simultaneously prices six state
rules. Each idle reverse cursor contributes its current cost to
a pivot unless an earlier release removed it. For a removed
column the current pivot has no traversal, and only the ordinary
forward charge remains.

All 780 baseline peaks match [prior physical
receipts](../../bench/results/role-prefix-panels/retirement.json).
The checks also compare weighted answers, directional event and
start counts, reused pivots and meetings. The five changed
policies below are forecasts. Last, Exhaust, Saturate and Either
use last-use release. Every changed policy trims support. The displayed
subset fixes separate roles, Marks and Meeting.

| Product | Base | Trim | Last | Exhaust | Saturate | Either |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10M skew | 93,800 | 68,640 | 67,357 | 67,357 | 65,798 | 65,798 |
| Citations | 133,124 | 90,007 | 74,627 | 74,627 | 72,539 | 72,539 |
| Ontology | 775 | 546 | 546 | 345 | 546 | 345 |
| Compact YAGO neighbors | 304 | 232 | 232 | 122 | 232 | 122 |
| Expanded YAGO label | 132 | 116 | 114 | 81 | 114 | 81 |

Across the full grid Trim strictly lowers 754 peaks and ties
26. For example Raw Reverse on 10M skew falls from 1,256,563
to 776,516 records. Among 468 paired cases, Last improves 230
over Trim, Exhaust improves 266 over Last, and Either improves
72 over Exhaust. In the combined case 20,574 of 114,624 class
pivots are already settled, with 1,754 positive coordinates
credited earlier. Those pivots already used zero traversal
events. Skipping a logical check and storing fewer records
need not speed up an actual query.

Run from the repository root. The first two commands need only
the committed files and standard Python and Rust tooling.

```sh
python3 -B -m docs.vldb.role_support
python3 -B -m unittest docs.vldb.test_role_support
rustc --edition=2021 -O -Dwarnings -C overflow-checks=yes \
  docs/vldb/role_support.rs -o /tmp/role-support
python3 -B -m docs.vldb.role_support_family /tmp/role-support
python3 -B -m docs.vldb.role_support_checks
```

The unit checks exercise 630 simulated configurations on
three synthetic families over powers of two from 2 to 128.
[The independent tiny replay](role_support_checks.py) compares
12,288 products over all directed three-vertex graphs, two
orientations, separate or joint classes, `+` or `*` and the three
paired policies. It includes duplicate IDs, zero entries and
an inactive ID. The compared traces contain 152,056 events and
4,346 meeting decisions. A second sweep over $m=4,n=3,k=2$
finds 216 distinct suffix patterns with one degree vector in
648 schedule checks.

The ledger-only check compares the committed prices and pins.
To rederive **every** figure from inputs, supply the directory
containing the original `l4-*/rows.bin` snapshots. Input digests
are checked against the registry. The optional last command
adds a [GR reader](../../bench/vldb/unified/trial/roles.md)
baseline check at $k=4,32$. All 180 such native controls matched
the independently simulated peak, events and mass.

```sh
python3 -B -m docs.vldb.role_support --rebuild /tmp/role-support "$SNAPSHOTS" \
  | cmp - bench/results/role-prefix-panels/support.json
python3 -B -m docs.vldb.role_support_family /tmp/role-support "$GR_BINARY"
```

### Larger stress inputs

Use an empty output location to derive the $k=128$ inputs
and all 90 trial forecasts. [The registered hashes](../../bench/results/role-prefix-panels/support-stress.json)
pin a sorted binary graph, a weighted request with distances
from a separate breadth-first traversal, and a table with one
price per projection and schedule. The `support` case requests
one of 128 sinks. The `early` and `end` cases request all 128
targets, with respective masses 256 and 128.

```sh
python3 -B -m docs.vldb.role_support_stress /tmp/role-support "$NEW_DIR" \
  | cmp - bench/results/role-prefix-panels/support-stress.json
```

## Physical replay

The compressed v3 release contains the literal output files for
156 panels and 2,652 successful attempts. Its [verifier](role_support_native.py)
checks the manifest digest and all compressed file digests,
sizes and attempt inventories. It matches the worker digest in
each plan and reopens the [GR controls](../../bench/results/role-prefix-panels/recovery.json.gz).
It requires exact answers, logical peaks, starts, round counts,
traversal work, residual conservation and unchanged image and
input pins. The v3 reader is `6f64b38a`. The G10 and GR controls
use the same 180-second supervisor limit. No wall-time ratio
is implied by these shared-host diagnostics.

```sh
python3 -B -m docs.vldb.role_support_native bench/results/role-recovery-v3
python3 -B -m unittest docs.vldb.test_role_panels
```

The verifier also accepts two original unpacked directories,
first the G10 run then GR. The [threshold verifier](role_capacity.py)
uses the separate directory of capacity trials and the regenerated
`$NEW_DIR` from the preceding stress command.

```sh
python3 -B -m docs.vldb.role_capacity "$THRESHOLDS" "$NEW_DIR"
```

All 780 distinct one-way and paired controls matched the forecasts,
including the 480 from additional YAGO predicates. The 26 cases
with unchanged peak were all one-way label queries, 14 forward
and 12 reverse. Twenty had zero deliveries to discard. Six did
discard deliveries without changing the peak. For the 156 Meeting
cases the largest individual peak was 144,006 under GR, 100,389
under Trim and 79,716 under Either. Each maximum occurred on the
same separate-role Raw citations packet.

| Release choice | Paired tests | Expired keys | Prepaid positives | Peak below Trim |
| --- | ---: | ---: | ---: | ---: |
| Trim | 468 | 21,724 | 0 | 0 |
| Last | 468 | 21,724 | 0 | 230 |
| Exhaust | 468 | 20,402 | 1,322 | 346 |
| Saturate | 468 | 21,120 | 604 | 230 |
| Either | 468 | 19,970 | 1,754 | 346 |

All five arms discarded 73,893,388 irrelevant direct deliveries
apiece. Each newly retained key was credited once, giving equal
totals across different expiration times. The separately generated
three $k=128$ families gave 540 successful runs at their predicted
record cap and 540 query-budget refusals exactly one below it.
The cap comparisons include the original control and the five
release choices for each of 30 policy and projection combinations.
The failures returned no partial mass.
