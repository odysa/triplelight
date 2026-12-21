# Restoring witness ownership during a reachability join

A query can start without a witness index and recover the decisions
of an eager index halfway through the product. Each target needs
at most one historical proposal. A global count of distinct reverse
arrivals at that proposal replaces the history of individual updates.
The result below concerns positive-length reachability on a fixed
ordered relation, with an independent weight on each endpoint. It
assumes that the required memory is granted and that the retained
tapes remain available.

The practical issue is visible even at 192 rows. In an all-positive
case, delaying promotion increases explicit calls from 637 to 13,560
with exactly 2,426 traversal events either way. Restoring the original
owners reduces the delayed count to 2,157. In a second case restoring
only paid proposals takes 13,427 calls. Including cached proposals
reduces that to 1,523. These are independent model counts. All three
constructions below have linear graph size.

```mermaid
flowchart LR
    subgraph before["Before · delayed promotion"]
      A[Linked prefix] --> B[Keep cursors]
      B --> C[First owner selected by suffix]
    end
    subgraph after["After · restore before the next row"]
      D[Linked prefix] --> E[First eligible proposal per column]
      E --> F[Validate in proposal order]
      T[Retained reverse tapes] --> F
      T --> G[Assign surviving owners by two clocks]
      F --> G
      G --> I[Restore original support counts]
      I --> J[Continue with eager order]
    end
```

## 1. Scope and invariants

We use the [weighted product](crj-rectangle-proof.md), its
first-contact probes, linked retirement and the
[ordered witness index](crj-witness-overlap.md). Direct arrivals
and one meeting of two positive-length arrivals suffice for a
positive proof. An exhausted search without a positive proof gives
a negative. A weight multiplies a decided endpoint pair once,
regardless of path multiplicity. Eligibility and orientation are
fixed before opening. The following notation is local.

* There are $m\ge n>0$ oriented rows and columns. Opening takes one
  event on each side of $n$ matched cells. Additional probes may
  reserve later reverse events as in the first-contact rule.
* An event is a neighbor or a list end. $E_F,E_R$ count advances
  on the oriented row and column tapes, and $E=E_F+E_R$. $V$
  counts explicit residual cells visited, including cached answers.
  Retain all distinct arrivals and their order. The one-based global
  serial $a(t,v)$ is the position of the first arrival of vertex $v$
  on the reverse tape of column $t$ among all distinct reverse
  column-vertex discoveries. A duplicate edge delivery to an already
  seen vertex and a list end do not advance this clock.
* Linked execution processes first-label groups in a frozen order,
  then columns in their original order within each group. It unlinks
  exhausted columns, carries their positive credits to still-open
  future rows, and replaces a row in full on its forward exhaustion.
  The eager index can omit more cells that already have a proof.
  It never advances a tape on a known answer.
* A **deep** positive is evaluated after the cell's advances. Neither
  tape reaches the opposite endpoint directly. Neither contains the
  first arrival of the other tape. There must then be an ordinary
  interior meeting. Both arrival sets have size at least two.

When an eligible cell's column still has no owner, promote the least
ID in the current intersection. This assigns the new rank to every
active unowned column that has reached that vertex. Later discoveries
of a promoted vertex also assign its rank to unowned columns. A
column cannot change its owner while active. Process discoveries
before the nomination at the same cell. Distinct promotions use
consecutive positive ranks.

We consider two eligible sets.

1. **Paid** considers deep cells which bought at least one event.
   Its delayed implementation is **Replay**.
2. **Full** also considers cached deep cells. Its delayed
   implementation is **Restore**. A dense or universal shortcut
   must stop at the first active **unowned** column. A successor
   over those columns suffices. Group, first-label and direct skips
   are still legal, as such cells cannot be deep. A rank skip already
   implies ownership. Consequently an additional explicit deep visit
   exposed by shortening a dense or universal skip can happen at most
   once per unowned column. This local bound does not compare the
   total cost of two different promotion histories.

Paid and Full are modifications of the earlier Switch policy.
In particular the original Switch may omit an unowned cached deep
cell using a dense proof. No exact simulation claim here applies
to that eligibility rule.

## 2. Two clocks are sufficient

At a completed linked row boundary consider the following history.
Record the **first** eligible cell per column in chronological order,
ignoring hypothetical ownership. Its record contains the column
$t$, the least meeting ID $v$ and the count $c$ of distinct reverse
discoveries through the decision. After that decision the column
will be owned in the eager execution, regardless of whether that
particular candidate promoted. Keep the record even if the column
later retires.

**Recovery theorem.** With these records and the retained reverse
tapes, the eager promotion sequence and every surviving owner can be
recovered exactly in $O(n+E_R)$ work and $O(n)$ auxiliary words,
assuming constant-time dictionary operations.

**Proof.** First compare the linked and eager orders. Extra skips
already have a proof and leave all advances and reservations intact.
They cannot hide a first eligible cell at an unowned column under
either rule. A reverse tape already exhausted during opening can
be closed early. Any positive answer from it has a direct reverse
hit, so it cannot cause a deep nomination. Other retirements follow
the same advancing pivots. Induct on the linked cell order.

Read the records in chronological order. At $(t,v,c)$ suppress
the nomination if any already promoted vertex $u$ has
$a(t,u)\le c$. This test is equivalent to prior ownership since
the column is still active at its record. Otherwise the eager
algorithm must have selected $v$. Add the next rank $r_v$ and
remember $c_v=c$. Between these records a new promotion is
impossible. Every later eligible cell in a recorded column already
has an owner, and the first eligible cell of an unrecorded column
would have produced a record. Induction recovers all promotions,
even those originating in now-retired columns.

For each survivor $t$ minimize the following lexicographic pair over
promoted vertices it has reached.

$$
  \bigl(\max\{a(t,v),c_v\},\ r_v\bigr).
$$

The first component is the earliest reverse clock at which both
conditions hold. At equal clocks an arrival activating an earlier
promotion precedes a promotion at that clock. Promotions sharing
a clock take effect in increasing rank order. There is only one
new reverse discovery at any positive clock value. This proves
the tie rule. If no candidate exists the column remains unowned.

Each record scans one column's reverse tape for validation.
Each active column scans its tape once for assignment. A column
appears at most once in each pass. The candidate table, clocks
and owner array use $O(n)$ extra words. The retained tapes and
the optional support index are priced separately. The proof
requires only forward scans of retained evidence. It requires
no seek into a graph posting and no record per delivered event. ∎

The watermark matters even with known final discovery order.
Let the discoveries be $(0,v),(1,w),(2,w),(2,v)$ and the
proposals in order be $(0,v),(1,w)$. Propose $v$ after the first
three discoveries. If $w$ is also proposed before discovery four,
column 2 owns $w$. If proposed just after discovery four, it owns
$v$. Final tapes and proposal IDs alone cannot distinguish these
histories. In the abstract stream model with only final reverse
tapes available for free, $n$ distinct single-vertex columns can
be nominated in any order after the arrivals. Exact rank recovery
needs at least $\log_2(n!)$ bits of additional state in this
model. This counting argument makes no claim about engines that
also expose arbitrary side information or permit another traversal.

### From ownership to identical suffix calls

Retain the original number of nonempty columns as the denominator
for dense and universal tests. A vertex earns a dense layer at
half that width, rounded up, and earns universal coverage when all
such columns contain it. Include arrivals of retired columns in
these counts. They need no live ordinals or waiting assignments.
Even a dense witness with all of its hits retired can take the
first lock of a row before another witness. Preserve ranks whose
owners have all retired as well.

Rebuild the residual order by deleting expired entries from the
original order. Keep the future credit ledger, unredeemed probes
and cursor state. At the next row the restored and eager states
have the same live columns, assignments, support counts and tapes.
Locks are chosen afresh in the same order. At each cell they make
the same visibility and eligibility decisions. Induction gives
the identical suffix sequence of explicit calls as well as advances.
Physical ordinal positions, compressed jumps and index work can
differ. Section 4 shows why preserving ownership alone is
insufficient.

## 3. Sharp online selection in a logical price model

The two comparators are linked retirement throughout, and the
corresponding eager index throughout. Let $V_L,V_I$ be their
explicit calls. The second is a subsequence of the first. All
controls use the same paired advances. For a fixed $\gamma\ge1$
define one indexed surcharge

$$
  B_\gamma=m+n+\gamma E.
$$

It prices an axis build and maintenance through the end of the
query. Any activation pays it, including work on the prefix already
observed. Define the comparator costs

$$
  L=E+V_L,\qquad I=E+B_\gamma+V_I.
$$

For a delayed policy also charge $H$, one slot per column and one
unit per distinct reverse arrival inspected to compute each first
proposal, counting the whole reverse prefix of the proposing
column. Eligibility work is included in a cell visit. The surcharge
abstracts index work. For example the two reverse scans in the
recovery theorem together use at most $2E_R\le E$ arrival
inspections. Hash probes, mask tree operations, allocation traffic,
hardware costs and SPARQL planning have no separate unit prices in
this model. $\gamma$ varies the stated proxy for indexed work.

### Upper bound

After a full linked row, with $e$ events and $T$ linked calls so
far, test $T>m+n+e$. On the first crossing, activate only if the
remaining row count times the live column count is also greater
than $m+n+e$. Otherwise stay linked. Activation is irreversible.
The price is $D=E+H+V_D$ plus $B_\gamma$ if activated.

**Theorem.** For either eligible set and every $\gamma\ge1$,
$D\le(1+\gamma)\min(L,I)$. In particular at $\gamma=1$
the factor is two, including the prefix proposal charge.

**Proof.** At any completed row boundary the paired rule with
reservations has $e_R\le e_F$. Each matched opening and each
ordinary pair pays one per side. A redeemed reverse event spends
a previous extra forward payment. A still-open reservation only
increases the excess of forward payments. All $n$ columns bought
at least one reverse event. A proposing column has $d\ge2$
distinct arrivals and $d\le2(d-1)$. Hence even at the activation cut

$$
 H=n+\sum_{\text{first proposals}}d_t
 \le n+2(e_R-n)\le e-n.
$$

The same inequality holds at completion if the policy never
activates. At a crossing $m+n+e<T\le m+2n+e$ by one-row
overshoot. After activation, suffix identity gives both
$V_D\le V_L$ and $V_D\le T+V_I$. Thus

$$
 D-L\le B_\gamma+H\le \gamma E+T\le\gamma L,
 \qquad
 D-I\le T+H\le m+n+2E\le I.
$$

When there is no activation, $D=L+H\le2L$. Whether there was
no crossing or the remaining area prevented activation,
$V_L\le2(m+n+E)+n$. Therefore
$D\le E+(E-n)+2(m+n+E)+n\le2I$. ∎

A denied upgrade is outside this theorem. A successfully allocated
index that later drops maintenance also changes the comparison.
If the history does not fit, a safe linked continuation can still
answer but has no selection bound here. Setting a runtime memory
limit and forcing restoration require separate tests.

### Randomization cannot improve the worst case under this price

This statement is about **one irreversible activation** within
the fixed order and charged protocol. A selector observes delivered
prefixes, known endpoint factors, and can even know every vertex
degree, graph size and active ID. It cannot inspect future postings,
reorder demands, drop a purchased index or elect to skip its
maintenance. An adversary chooses the graph before random bits.
The benchmark is the better of the two stated comparators.

For $n\ge36$ build two graphs with $n$ rows and columns, all
weights one. In the first use
$s_i\to x_i\to h\to y_j\to t_j$ for every $i,j$.
Give $x_0$ another $2n$ terminal neighbors sorted after $h$.
Put $P=2\ell+2n$ dummy predecessors of $h$ before all $x_i$.
Separately add $x'\to q$ and $\ell$ terminal successors of $q$.
In the other graph swap only the destinations of
$x_{n-1}\to h$ and $x'\to q$. Keep all IDs and in- and
out-degrees fixed. Sources and targets are in ascending subscript
order, and all first labels are private.

The first row advances each reverse cursor twice after opening to
reach $h$. Its forward cursor sees $h$ then the dummy neighbors.
In each ordinary later row the first column suffices for two
additional pairs, at which point the forward cursor has reached
$h$. The extra reverse steps encounter only list ends or dummy
predecessors. All eager columns therefore already own $h$.
Through the penultimate row, including the initial matched probes
on the last endpoints, the inputs give the same $10n-8$ events.
In the exchanged graph the last forward tape must exhaust on
the first column. It buys $2\ell+4$ additional events, each with
a reverse partner, before the long predecessor list can run out.

| Graph | $E$ | $V_L$ | $V_I$ |
|---|---:|---:|---:|
| All positive | $10n-4$ | $n^2$ | $2n-1$ |
| Exchanged | $4\ell+10n$ | $n(n-1)+1$ | $2n-1$ |

Write $a=L_+/I_+-1$, $b=I_-/L_--1$ when the positive graph
prefers eager and the exchanged graph prefers linked. Let $p$ be
the probability of activation before the final row, common to
the two histories. Activation can never use fewer explicit calls
than the corresponding eager plan. Without early activation the
last row cannot save the cost of installing the index since its
entire length is at most $n$. Dropping nonnegative history charges,
the expected ratios on these inputs are at least

$$
  1+(1-p)a,\qquad 1+pb.
$$

Balancing gives $1+ab/(a+b)$. For this two-input game the bound is
attainable by choosing eager from the start with probability
$a/(a+b)$ and otherwise staying linked, with no restoration history
for either fixed arm. As $\ell=n^3$ and $n$ grows,
$a\to\infty$ and $b\to\gamma$. The worst-case factor
$1+\gamma$ follows, even allowing randomized selectors.

Both worlds were replayed at $(n,\ell)=(36,1296),(48,2304)$.
At the second point the checker verifies 472 identical events and
identical degrees, then 476 versus 9,696 total events. The exact
two-world value for $\gamma=1$ is $40778461/28288151$.
The arithmetic extrapolation at $n=65536,\ell=n^3$ gives
1.999626. The latter uses formulas only.

### Relationship to prior work

The selection principle belongs to the rent-or-buy literature.
[Lotker, Patt-Shamir and Rawitz](https://arxiv.org/abs/0802.2832)
model choices with a setup cost and a running rate, including
randomized switching. [Schnaitter and Polyzotis](https://vldb.org/pvldb/vol5/p478_karlschnaitter_vldb2012.pdf)
apply online selection to database index configurations over
workloads, including administrator feedback. Our specific question
is whether a partly processed **single join** can recover the
history-dependent decisions of its eager physical operator.
Here activating commits to paying for a still-unknown mandatory
event suffix. The degree-preserving graph pair exploits that
commitment. It does not imply a lower bound for conventional
fixed-price ski rental, all index advisers or arbitrary graph
engines. We make no priority claim for the threshold rule.

## 4. Three independent failure modes

The [graph generators](../bench/vldb/crj/rectangle_proof/owner_shapes.py)
use consecutive zero-based row and column subscripts and unit
weights. All endpoint pairs are demanded. Each source starts with
one private $x_i$ and each target ends with one private $y_j$ unless
otherwise specified below. Dummies used as predecessors are
distinct from the terminal padding. The common total order in the
generator puts small named witnesses before dummy predecessors,
then $x_i,y_j$, the endpoints and terminal padding. Every event
bound below uses one token per neighbor or list end on each
root's retained FIFO tape. OPT is the unrestricted meeting
prefix optimum for this order. It is independent of the two-arm
selector price in Section 3.

### Decoy · delayed promotion without history

For $n=3a>144$ let $b<h<c$. Set
$x_i\to h,c$ except that $x_9\to b,c$ instead. Each of the first
$a$ private $y_j$ has both $b,h$ as predecessors. Each remaining
$y_j$ has $c$ only. Add $3n-4$ common predecessor dummies of
$b,h,c$ and $3n$ terminal neighbors of $x_0$.

On row 0 the first block's reverse tapes reach $b$ then $h$.
The others reach $c$. The row's padded tape reaches $h,c$ and
stays inside $x_0$'s list. That row takes $3a+2(2a)=7a$
pairs beyond opening. Each later row needs three more pairs in
total, first to reach $h$ or $b$, then $c$. Hence
$E=38a-6$. Eager promotion chooses $h$ for the first block.
Only the atypical row has $a-1$ additional conflicts.

Linked processing spends $n$ calls per row. At the end of row
count $k$, $T=kn$ and $m+n+e=26a+6(k-1)$, so row count nine
is the first crossing. The next row chooses $b$ if ownership starts
from scratch. Every remaining row then has $a-1$ conflicts. The
first block is too small for a dense shortcut.

| Approach | Explicit calls |
|---|---:|
| Immediate | $3n+a-3$ |
| Delayed, start ranks from scratch | $9n+2+(n-10)(a+1)$ |
| Replay or Restore | $9n+(a-1)+2(n-9)$ |

For OPT, give every forward tape four events, each first-block
reverse tape four and each remaining reverse tape three. This
costs $7n+a$. A short forward tape misses $c$ and forces a
distinct extra $x_i$ or $s_i$ on each of the last $2a$ reverse
tapes. A short reverse tape misses the hub used by normal rows
and forces a distinct extra $y_j$ or $t_j$ from each of $n-1$
normal forward tapes. In both cases a missing prefix of up to
four events costs at least as much on the opposite shore. The
assigned surplus events are disjoint across deficient roots.

### Cached · considering only paid nominations

Let $n=3a\ge48$, $h<c$. Source 0 points to $h,c$ then $n$
terminal dummies. Each other $x_i$ points to $h,c$.
The first target has predecessor $h$ directly. The next $a$
targets have private $y_j$ with predecessor $h$. The remaining
$2a-1$ targets have predecessor $c$ directly. Use $3n-3$
common predecessor dummies of $h,c$.

Row 0 primes the interior block to $h$ in two pairs per column.
These cells meet the first row label, so they do not nominate.
On each later row the first target brings the row to $h$, and
the first $c$ target brings it to $c$, using three pairs overall.
The interior block now has only cached deep hits. Its $h$ support
$a+1$ is below half. The event count is $8n+4a-6$.
The first linked row visits $n-1$ cells. Later linked rows visit
all $n$, since a later discovery of $c$ does not change the
frozen first-label exclusions. The guard activates after six rows.

| Approach | Explicit calls |
|---|---:|
| Paid | $an+2n-2$ |
| Replay | $6n-1+(n-6)(a+2)$ |
| Full | $a+2n-1$ |
| Restore | $6n-1+2(n-6)$ |

The price $4n-2+5a$ gives source 0 two events, other sources
four, interior targets three and other targets one. A short
source missing $c$ forces at least one surplus event per $c$
target. Each deficient target forces a different literal $y_j$
or $t_j$ beyond the fourth event of every ordinary source.
The same disjoint accounting proves optimality.

The first attempted formula for Replay omitted linked calls on
later positive discoveries. At 12 rows it predicted 70, the Paid
count, but the area guard keeps all 143 linked calls. The two
delayed formulas above count the immutable exclusions explicitly
and apply only in the stated size range.

### Threshold · compacting the support denominator

For $n=6a\ge132$, let $c<p<h<b$. Include $c\to p$.
All $x_i$ point to $c,h$ except that $x_0$ points to $c,b$.
Add $3n-5$ common predecessor dummies of $c,h,b$ and $3n$
terminal neighbors of $x_0$. The private $y_j$ have the following
incoming sets in order.

| Width | Predecessors | Reverse depth paid on row 0 | First owner |
|---:|---|---:|---|
| $2a$ | $h,b$ | 4 | $b$ |
| $a$ | $p,h$ | 6, reaching $c$ via $p$ | $c$ |
| $a$ | $c$ | 3 | $c$ |
| $2a$ | None | 3, exhausted | Retired |

For row 0 the table costs $17a$ extra pairs after opening. Each
later row needs three. Thus $E=82a-6$. The original denominator
$6a$ makes $h$ dense on $3a$ columns. Shrinking to the $4a$
survivors makes $c$ dense too, with $2a$ hits. It appears first
on each ordinary forward tape. A lock on $c$ then leaves the
first $2a$ columns with inaccessible owner $b$. They all need
explicit visits. A lock on $h$ instead settles that whole block.

Linked processing has $(4k+2)a$ calls after $k$ rows, crossing
$58a+6(k-1)$ after 15. Immediate Full uses $2n-1$ calls.
Restore has $62a+n-15$. Keeping the same restored owners but
reducing the support denominator gives $62a+2a(n-15)$ calls.
At 156 rows this is 8,944 versus 1,753.

The displayed reverse depths and four per forward tape cost
$47a$. To justify optimality first consider a short forward
prefix below four. It misses $h$ or $b$ as applicable in the
first block. Each first-block reverse tape must pay a distinct
extra arrival beyond depth four for that source. If source 0
stays within its $x_0$ list, every positive column needs at
least the displayed reverse depth to certify that row.
If it passes the list it has already paid $3n=18a$ extra,
more than the entire $17a$ positive reverse budget. Finally
any short negative column forces all forward exhaustions.
Source 0's padding plus at least one excess per ordinary source
then pays even the full $23a$ reverse budget. These cases
cover every possible deficit.

### What the checks establish

[The independent replay](../bench/vldb/crj/rectangle_proof/owner_checks.py)
compares all recovered owner maps, including unused ranks,
with eager states at row boundaries. It checks that each
restored suffix has the same explicit sequence as eager, that
the complete event streams match, and that the charged
inequalities hold for $\gamma=1,2,3$. It uses assignment scans
and full-grid visibility tests, with no timings. The
[receipt](../bench/results/crj-rectangle-proof/owner-history.json)
includes each negative control, including cases that finish
without a useful upgrade.

* [Arrival-stream verification](../bench/vldb/crj/rectangle_proof/owner_streams.py)
  covers 60,521 prefixes with two columns and two labels, every
  distinct discovery and every eligible column-label offer at
  most once, with arbitrary irreversible retirements. Of these,
  50,560 involve a retired candidate. Another 512 seeded streams
  exercise repeated offers and larger alphabets.
* The small-graph census covers every directed three-vertex graph
  including loops, three target shapes, both sweeps and 30 larger
  endpoint layouts from the weighted controls. These checks concern
  order and decisions, independently of multiplicity. Of 3,102 inputs, 1,984 require residual work.
  Across Replay and Restore, 10,906 linked row cuts are compared,
  42 containing retired candidates. There are twelve actual
  upgrades in this census.
* The three graph families check the formulas above. Full
  staircase cuts at 12 and 18 for the first two families and
  12, 18 and 24 for Threshold independently check their prices.
  The larger prices use the proofs. The two selector worlds and
  the formula-only extrapolations have separate receipt entries.

Run at repository root.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.owner_checks \
    | cmp - bench/results/crj-rectangle-proof/owner-history.json
```

## 5. Native verification and pressure

At revision `96668d2532c9db39b4727518a9efce9981f943c2` the
[transfer verifier](../bench/vldb/crj/rectangle_proof/transfer_units.py)
checks [224 full records and 17 reduced caps](../bench/results/crj-rectangle-proof/transfer-units.json).
The matrix has two sweeps at $n=12,132,156,192$ on Decoy, Cached,
Threshold and Evict. All seven arms use exactly 46,760 events
apiece over the full panel. Each delayed plan upgrades 24 times,
enters the short tail twice
and remains below the trigger six times.

| Arm | Explicit calls | Nominations recorded | Restored ranks | Restored owners |
|---|---:|---:|---:|---:|
| Retire | 576,984 | – | – | – |
| Switch | 12,148 | – | – | – |
| Rent | 62,242 | – | – | – |
| Paid | 38,236 | – | – | – |
| Replay | 68,686 | 2,780 | 33 | 2,717 |
| Full | 12,152 | – | – | – |
| Restore | 43,438 | 3,436 | 39 | 3,360 |

Replay regresses against Rent in aggregate. Restore still takes
more explicit calls than eager Full. These totals give equal
weight to runs only in the sense that they sum the work,
so the largest products have the most influence.

The fourth graph, **Evict**, retires the first nominating column.
From private $x_i$, source 0 reaches $h'$ and all other sources
reach $h$. Vertex $h'$ points to every $y_j$ and precedes $h$,
which points to all $y_j$ except $y_0$. Exactly $n^2-n+1$ cells
are positive. Reverse column 0 promotes $h'$ and later retires.
At 132 rows in row order, 132 proposals include one from the
retired column. Its promotion assigns 131 live columns.

The price $7n+5$ buys all forward depths three, reverse column
0's exhaustion at nine and every other reverse depth four.
Without column 0's exhaustion, $n-1$ forward tapes would have
to exhaust at $4n+1$ each. Among the remaining columns a short
row forces at least $n-1$ distinct extra reverse arrivals. A
short column forces an extra arrival on each ordinary forward
tape, and two each if omitted. This covers all shortfalls for
$n\ge4$.

The native ledger charges 20 bytes per original column in the
tested layout. During an upgrade each retired nonempty column
retains eight bytes of promotion capacity in the rank request.
Full and Restore add one bit per internal node of the complete
power-of-two tree, rounded up to 64-bit words, for unowned
survivors. Charges are internal accounting. The audit reconstructs
the counts from the synthetic edges, including ranks that survive
their originating columns. Native unit output gives totals only.
The model compares exact event order across its own controls.

The Threshold pressure input at 132 rows has 11 refused attempts.
At 108,000 bytes the matched opening stops at 256 events.
At 111,000 and 113,000 the optional index is declined, with 41
complete streaming decisions before refusal. At 114,000 through
142,000 the history releases at event 386, 514 or 1,034.
At 147,000 the rank index releases at 1,422, then mandatory
progress fails at 1,423. The audit uses the reported refusal and
release locations as inputs. It checks completed decisions,
charges and tape-prefix counters, without treating interrupted
calls as answers.

[Earlier pressure evidence](../bench/results/crj-rectangle-proof/transfer-early.json)
retains a failure that led to a change in the native implementation.
Checking for mandatory growth only at the start of a cell
missed a later round in the same cell. Caps 149,603, 149,604
and 152,244 all refused after 1,423 events, including the
149,604-byte peak of Retire. The revised check before every
paid round releases at 1,422 events and 1,418 completed visits.
All three now finish at 1,798 events and 6,962 visits with a
149,056-byte peak. At 167,514 and above in the panel the same
answer takes 1,481 visits. This confirms the value of release and
the possible extra scan work. The theorem in Section 3 assumes
uninterrupted maintenance.

The old six-cap capture came from an uncommitted patch on
`038d5c59df40317ec46ff2033f2771e80a9a4e75`, with patch
SHA-256 `d1690b389a49152f5fdee4402a72d88c92e231a7bd3a7780b696c6c49f7deaa7`.
The receipt preserves normalized counters for those six attempts.
It cannot be regenerated from the repaired revision alone.

A separate weighted test checks raw event and decision order,
bag counts, closure and a min-cut on each small instance.
[Paid](../bench/results/crj-rectangle-proof/contact-paid.json)
and [Full](../bench/results/crj-rectangle-proof/contact-full.json)
each take 40 explicit calls. [Replay](../bench/results/crj-rectangle-proof/contact-replay.json)
and [Restore](../bench/results/crj-rectangle-proof/contact-restore.json)
each take 72. Every policy uses 316 events in its 28 cases.
The delayed plans certify four opening products and remain linked
in the other 24, without a history transfer. No latency claim
follows from these debug checks.

Use the [weighted setup](crj-rectangle-proof.md) at the revision
above. The unit and query workers respectively had SHA-256
`3340b9aeaecf5562a0d035ef7a8d9b10aae6a2ed1f8d6051ffab451ad4b8c157`
and `3e44da22bff157d27f6519ef4450edb921d5ca5ee3c41c7e3e57f2f9aaa5b203`.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
"$unit" path::crj::rectangle::tests::contact::transfer:: \
    --test-threads 1 --nocapture > "$private/transfer.log"
python3 -B -m "$proof.transfer_units" "$private/transfer.log" \
    | cmp - "$out/transfer-units.json"
for policy in paid replay full restore
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
```

## 6. What if a selector can release and rebuild?

Allow installation at each row boundary and release even within a
row, at zero teardown cost. An interval of active maintenance ending
after $e$ total events costs $m+n+\gamma e$. This prices a fresh
build including past work on every installation, followed by
maintenance until release or completion. Charge the same events
and explicit calls as in Section 3. Allow the selector to observe
all degrees, axis weights, IDs, dimensions and the delivered event
prefix. Future postings remain hidden. Compare against the same
two fixed controls. A selector must run one of them at each step,
with the same demand order. This restriction matters even on the
small graph below, where a specialized shortcut could check a
single common label without building the index.

```mermaid
flowchart LR
    subgraph prior["Section 3"]
      L[Linked] -->|install once| I[Maintain through completion]
    end
    subgraph now["Section 6"]
      A[Linked] -->|row boundary| B[Fresh installation]
      B --> C[Maintenance]
      C -->|release even mid-row| A
      C --> D[Completion]
    end
```

**Results.** For $\gamma=1$ no deterministic selector beats two,
however many times it rebuilds. For fixed $\gamma\ge1$ even a
randomized selector with $o(\log n)$ expected releases per input
cannot beat $1+\gamma$. Section 3 attains those factors without
releasing. The lower bounds allow free proposal bookkeeping.
They leave open randomized selection with unrestricted switching
and do not apply to a partially retained index that can restart
at a discount. These are logical prices. They make no assumption
about actual memory pressure or the cost of freeing allocations.

### Degree-preserving choices

Take $n$ sources and $n$ targets with unit weights. Use
$s_i\to x_i\to h\to t_j$ for every $i,j$. A disconnected arc
to a private leaf for each row allows an exchange of destinations
with $x_i\to h$, giving that row a **short negative**. A separate
supply of paths $a\to q_0\to\cdots\to q_\ell$ similarly gives
a **long negative** of length parameter $\ell\ge1$ by exchanging
$a\to q_0$ with $x_i\to h$. To shorten this arm to $d<\ell$,
exchange $q_{d-1}\to q_d$ with another disconnected arc to a
leaf. These constructions preserve every in-degree and out-degree.
Use fresh vertices throughout. Put $4n+2\sum\ell$ dummy predecessors
of $h$ ahead of every possible $x_i$ or substitute in sorted order.
Here the sum ranges over the entire common supply of arms.

The matched opening costs $2n$. Each row then advances against
the first target. Its reverse tape has already reached $h$ and
never gets past the padding. On a positive row the forward tape
pays a list end and a discovery of $h$, meeting all targets.
Linked retirement still visits the entire frozen group. Paid
and Full skip its remainder. On a negative row the first visit
exhausts the forward tape. Both controls finish the row at once.

| Row type | Additional events | Linked visits | Indexed visits |
|---|---:|---:|---:|
| Positive | 4 | $n$ | 1 |
| Short negative | 8 | 1 | 1 |
| Long negative | $4\ell+8$ | 1 | 1 |

A truncation to $d$ changes no event before offset $4d+4$
within the row, counting the paired reverse event first.
No row needs a deep nomination. The active index helps here
through the group shortcut alone. Write $p$ for the number of
positive rows. Then $V_L=n+(n-1)p$ and $V_I=n$.

### Deterministic selection, even with unlimited releases

Let $n=r^4$, $M=r^5$, $J=r^6$. The first row is always a long
negative of length $M$. Reserve another arm of length $J$.
Consider first the graph whose other rows are positive. It has
$E_0=6n+4(1+M)$. Put

$$
  K=\left\lceil\frac{3E_0+5n}{n-1}\right\rceil,
  \qquad U=10n+4(M+J).
$$

For sufficiently large $r$, $K<n-1$. If the first $K$ positive
rows all start inactive the cost is at least
$E_0+n+K(n-1)\ge2(2E_0+3n)=2I$. Otherwise, after $k<K$
such rows replace the first row starting active by the arm
of length $J$ and make all later rows short negatives. The prefix
through activation is unchanged, including the opening. If active
through this row, the selector pays at least $8J$ including
maintenance. Linked pays at most $U+n+K(n-1)$, so the ratio
approaches at least two.

Suppose instead that the selector releases after $q$ events of
this row. Truncate the arm to
$d=\min(J,\max(1,\lfloor q/4\rfloor))$ and make all later rows
positive. The release sees the same prefix. The current row
has at most twelve events left. Let $e\ge4M$ be the cumulative
clock at release. If there is no further activation, all $n-2$
positive rows run linked. The selector pays at least $n(n-2)$
against $I\le2U+3n=o(n^2)$.

Otherwise make all rows from the next activation onward short
negatives. Nothing observed through that activation changes.
Now $E\le e+12+8n$. All positive rows run linked, so the
selector pays all of $V_L$. Two intervals end at clock at least
$e$. Hence

$$
  D\ge E+V_L+4n+2e\ge3E+V_L+4n-2(12+8n).
$$

Since $\min(L,I)=E+\min(V_L,E+3n)$, this gives
$D\ge2\min(L,I)+n-2(12+8n)$. The loss divided by the comparator
vanishes as $E\ge4M$. These continuations specify a single fixed
input for each deterministic selector. Empty active intervals
save no visits and can only add cost. ∎

### Randomized selection with a release budget

Fix integer $R\ge3$ and let $d=\lfloor(\log_R n)/2\rfloor$.
In the common input, stage $i=1,\ldots,d$ consists of
$k_i=R^{2i-1}$ positive rows, then one long negative of length
$\ell_i=nR^{2i}$. Fill remaining rows with positives. This fits
for large $n$ since the number of designated positives is at
most $nR/(R^2-1)$. Define $K_i=\sum_{j\le i}k_j$.
On this one input let $p_i$ be the probability of no active
time in the positive block and $q_i$ the probability of any
release during that stage, including its long negative. Count
each boundary release in only one stage, including in stage $i$
a release after the last positive and before the long negative.
If the expected number of releases is at most $b$, then
$\sum_i q_i\le b$.

Consider these two fixed continuations per stage.

* $P_i$ preserves the earlier stages and uses only positives from
  the current block on. Its event count is
  $E_i^+=6n+4(i-1+\sum_{j<i}\ell_j)$. The eager price is
  $I_i^+=(1+\gamma)E_i^++3n$.
* $N_i$ preserves the current long negative as well, then uses
  only short negatives. Its event count is
  $E_i^-=6n+4(n-K_i+\sum_{j\le i}\ell_j)$. Linked pays
  $L_i^-=E_i^-+n+(n-1)K_i$. The clock at the end of stage $i$
  is $e_i=E_i^--8(n-K_i-i)$.

Couple the selector's coins across these inputs. The observed
prefix in $P_i$ is shared through the positive block, and in
$N_i$ through the entire stage. Let $\alpha$ be a claimed
expected ratio valid on every input. Write $X_i=(n-1)k_i$ and
$Y_i=2n+\gamma e_i$. The positive block costs $X_i$ extra
without activation. An activation there followed by no release
through the long negative costs at least $Y_i$. Therefore

$$
  \alpha I_i^+\ge E_i^++n+p_i X_i,\qquad
  \alpha L_i^-\ge E_i^-+n+(1-p_i-q_i)Y_i.
$$

Eliminating $p_i$ and summing yields a finite certificate

$$
  b\ \ge\ \sum_{i=1}^d\left[
  1+\frac{E_i^-+n}{Y_i}+\frac{E_i^++n}{X_i}
  -\alpha\left(\frac{L_i^-}{Y_i}+\frac{I_i^+}{X_i}\right)
  \right].
$$

Uniformly in the stage, the constant part is
$1+1/\gamma+O_\gamma(1/R)$ and the coefficient of $-\alpha$
is $1/\gamma+O_\gamma(1/R)$. Indeed the previous arms have
total length $O(nR^{2i-2})$, the positive extra $X_i$ has
order $nR^{2i-1}$, and $e_i$ has order $nR^{2i}$. Thus a
fixed improvement below $1+\gamma$ requires
$\Omega(\log n)$ expected releases on the common input, by
choosing $R$ sufficiently large before increasing $n$. The
input never depends on the realized random choices. ∎

### Reproducible checks

[Graph construction](../bench/vldb/crj/rectangle_proof/rebuild_worlds.py)
checks degree equality, decisions against closure, calls and
event identity between all three controls. It verifies 2,151
continuation comparisons across two small deterministic cases,
including each possible release event, and five stage clocks
on three randomized constructions. These are finite prefix
checks, without sampling online algorithms. The larger instances
in the [receipt](../bench/results/crj-rectangle-proof/rebuild-bounds.json)
use exact rational formulas only. For example at $r=512$ the
deterministic lower bound exceeds 1.984. The large symbolic
scales illustrate convergence and are not measured workloads.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.rebuild_bounds \
    | cmp - bench/results/crj-rectangle-proof/rebuild-bounds.json
```

## 7. Composing recovery with row suspension

The [window](crj-rectangle-proof.md) saves opening arrivals and
recycles completed row tapes. Recovery in Section 2 requires the
**column** prefixes, plus the chronological proposals already
computed while the corresponding row was present. It never
reconstructs an earlier row. This gives a composition rule.
At every linked row boundary, keep the unopened flags, first
arrivals of future rows, credited total, per-row deferred credits,
reservations, proposal ledger and all reverse tapes. Reconstruct
the owners as before. At each subsequent row expand its suspended
opening, settle every retained obligation, then release the row.
By the suspension invariant and the two-clock induction, the
complete decision and event stream equals that of full retained
Restore. Sorted lookup changes no chosen rank when key order and
masses are preserved. Both executions must be funded. There is no
prediction here of which auxiliary table a memory limit may deny.

```mermaid
flowchart LR
  subgraph before["Restore"]
    P[Complete row prefixes] --> H[Nomination history]
    H --> A[Recover owners]
  end
  subgraph after["Recover"]
    W[One suspended term per row] --> R[One resumed row]
    R --> T[Proposal at the current clock]
    T --> S[Release completed row]
    S --> R
    T --> C[Recover owners at row boundary]
    B[Retained column tapes] --> C
  end
```

[Independent unit replay](../bench/results/crj-rectangle-proof/recover-units.json)
at native revision `d139e50295e7171e05a5462268c35a119cd2ab31`
uses full row tapes for the reference, including per-cell demand,
event and verdict order. The table counts both sweeps separately.
The byte columns are reported native peak charges. The full
allocator prediction for the private chains does not extend to
these ranked upgrades.

| Case | Sweep | Count | OPT | Events | Visits | Restore bytes | Recover bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| Credit 127 | Row | 95,005 | 766 | 1,270 | 1,370 | 135,536 | 86,696 |
| Credit 127 | Column | 95,005 | 766 | 1,270 | 1,370 | 125,296 | 78,504 |
| Anchor 127 | Row | 95,637 | 767 | 1,276 | 1,323 | 133,808 | 86,800 |
| Anchor 127 | Column | 95,637 | 767 | 1,276 | 1,323 | 133,808 | 86,800 |

All eight traces agreed with the independently computed order
hashes. The Credit row sweep carried one future positive and
replaced it on exhaustion. Anchor transferred and redeemed one
reservation in both orientations. A further eight Recover-only
captures covered Decoy, Cached, Threshold and Evict at width 192
in both orders. In Evict row order, 192 nominations include a
retired candidate. One promotion reconstructed 191 surviving
assignments with 2,304 traversal events and 2,465 visits.
The [weighted panel](../bench/results/crj-rectangle-proof/contact-recover.json)
checked 28 smaller cases with full transitive closure and exact
meeting cuts. They cover suspension and retained fallthrough, with
zero proposals. The larger unit cases supply the upgrade evidence.

The unit worker SHA-256 was
`2b586fc744a00f6e9e6faf2286e7986d544347ef0730ba33783adc28371f7526`
and the query worker SHA-256 was
`52c52c51419015fdb47c91b13cbeb664699429f96089ccf9328b4833a2f7e67d`.
The same workers also reproduced the preceding Window, Compact
and Sorted receipts byte for byte. With the weighted setup from
Section 5, run the three native fixture modules in one invocation.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
TL_CRJ_FRAME=control TL_CRJ_FRAME_ORDER=1 \
    "$unit" path::crj::rectangle::tests::contact::rent:: \
    path::crj::rectangle::tests::contact::transfer:: \
    path::crj::rectangle::tests::contact::window:: \
    --test-threads 1 --nocapture > "$private/recover.log"
for task in recover window
do
    python3 -B -m "$proof.${task}_units" "$private/recover.log" \
        | cmp - "$out/$task-units.json"
done
python3 -B -m "$proof.capture_weighted" "$private/recover" \
    --factor contact-recover --root "$native" --worker "$worker" \
    --profile "$profile" --library "$library"
python3 -B -m "$proof.contact_traces" "$private/recover" \
    --policy recover | cmp - "$out/contact-recover.json"
```
