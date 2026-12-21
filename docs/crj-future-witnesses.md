# Pricing only meetings that can still matter

A cursor may keep gaining arrivals long after its early
partners have been served. Multiplying the full arrival
supports of a vertex can assign it a high price entirely
because of **already decided** pairs. Expiring those pairs
from storage addresses only part of the problem. They can
also distort which common labels get slots.

In the [reference](../bench/vldb/crj/rectangle_proof/front_join.py),
a vertex earns credit only when a new meeting can still
matter to some outstanding cell. At a cut between ordinary
diagonals this is decidable from ranks and first arrival
times. A monotone cumulative price permits exactly the same
transfer argument as in the [changing-slot join](crj-changing-witnesses.md).
A separate live roster prevents obsolete entries from being
materialized during a transfer.

In the strongest test the price change gives linear explicit
calls and peak pair count, while expiration alone leaves
both quadratic. On the older 51 weighted shapes the new price
reduces storage but **increases** calls in two cases. Both
phenomena occur at unchanged traversal cost.

The [strip comparison](crj-strip-race.md) uses the same
prices and removes the live pair table altogether. Its
linear workspace bound also covers large score tails.

```mermaid
flowchart LR
  A[First incidence on a role] --> B{Opposite rank or current rank still in the future?}
  B -->|Yes| C[Increase useful interior price]
  B -->|No| D[Keep incidence for future arrivals]
  C --> E[Select or retain labels]
  D --> E
  E --> F[Backfill only live unselected pairs]
  F --> G[Direct, sparse and mask tests]
  G --> H[Finish ordinary corner]
  H --> I[Expire keys and old rank links]
  I --> A
```

## Exact state and price

Use the [paired two-ended order](crj-two-ends.md). During
the opening and first cell take $k=0$. After finishing the
ordinary corner at rank $k-1$, including its two strips, set
the front to $k$. The partially served rectangle has no
further use for a pair $(i,j)$ with $\max(i,j)<k$. All
descending speculative diagonals also have rank at least
$k$. The criterion is conservative. Some higher ranks can
already have a verdict. Their certificates are retained
until the front passes them.

Each occurrence of vertex $v$ on a role means the first
positive arrival there. Write $a_i(v),b_j(v)$ for the
front values of the two occurrences, which need not equal
the respective role ranks. Ignore missing occurrences.
As before, exclude from the interior the first occurrence
per shore in **arrival order**. Assign the following
cumulative interior score to $v$.

$$
 z'_v=\sum_{\text{interior }(i,j)}
 [\,\max(i,j)\ge\max(a_i(v),b_j(v))\,].
$$

At the next first incidence, count all opposite interior
occurrences if the arriving rank is at least $k$. Otherwise
count only those whose rank is at least $k$. A side's first
occurrence contributes no interior score on its arrival.
Whenever an opposite count excludes that occurrence,
subtract it only if present in the range being counted.
This adds precisely the displayed indicator at its first
opportunity. The score never decreases. Let $P'_K$ be the
sum of all $z'_v$ except the largest $K$. It is at most
the [unfiltered tail](crj-changing-witnesses.md#incidence-accounting)
$P_K$, since every individual score can only decrease under
filtering.

### Delayed insertions without scanning dead products

For each label and each shore use an append-only vector of
all ranks in incidence order. Keep a linked subsequence
consisting of those ranks at least $k$. Expiry buckets keyed
by rank remove an occurrence from this subsequence just
after the corresponding ordinary corner. An arrival on a
role of rank below $k$ enters only the vector. It may yet
form a useful pair with a later rank.

For a vertex's last processed rectangle $[0,a)\times[0,b)$
and new dimensions $f,r_v$, use the same two difference
rectangles as in the changing-slot join. For every newly
added opposite occurrence with ordinal $j\in[b,r_v)$,
enumerate forward ordinals below $a$. Use the full vector
prefix if the new rank is at least $k$, otherwise use only
the linked subsequence up to that boundary. For every new
forward ordinal $i\in[a,f)$ do the symmetric operation over
all opposite ordinals. Advance the stored dimensions even
when no pair survives. Thus the total number of outer loop
iterations over the entire execution is at most $I$, the
number of distinct role incidences. Every inner iteration
attempts a live insertion.

Deduplicate by rank pair across labels. A newly distinct
pair gets a single expiry entry at $\max(i,j)$. The key
cannot be revived after expiry, even by a later demotion
of a selected label. With a live-key limit $B$, attempt
only insertions fitting the remaining capacity. On the
first denial freeze the labels and continue using exact
retained intersection. A partially filled batch can remain
in the set. The failed owner transfer never commits.
Unlike the earlier bound on cumulative attempts, this
one limits simultaneous **distinct keys**. The smallest
budget avoiding fallback equals the measured uncapped
peak. Until the first denied insertion, executions see
exactly the same sequence of updates.

Correctness follows by induction. A newly acquired
meeting is represented by a selected label, by an
inserted key or by a pair already outside the possible
demand region. The last case can never return. On a
label transfer the same alternatives hold for every
earlier meeting. Strip counts, early diagonal signs,
proof resumption and paid event order therefore remain
unchanged. Vertex incidences, tape contents and earlier
answer credits survive pair expiration.

## What the price pays for

Write $N$ for total ranks and $E$ for paid events. Let
$D$ count actual interior insertions with multiplicity
across labels. Define $C$ by summing, over vertices, the
cumulative score at the last completed backfill or
unselected insertion opportunity, even if the batch
was empty. Count a vertex never so processed at zero.
For $K$ slots use the same admission test with score
$z'_v$ and list-length allowance $f_v+r_v$. Then before
any refusal,

$$
 P'_K\le C\le(K+1)P'_K+I,\qquad D\le C.
$$

Indeed the minimum selected score never decreases after
the slots fill. Every unselected label's price is at
most the final $(K+1)$-st price plus its list lengths.
Applying the [transfer proof](crj-changing-witnesses.md#deterministic-bound)
to these prices bounds $C$ and the role-list inspections
by $6I+2C$. The lower bound on $C$ holds because every
final nonowner has its complete current price included.
Each surviving interior insertion was also live when
the corresponding two incidences first coexisted,
and its score was charged by this backfill at the latest.
This proves $D\le C$. An earlier opportunity can expire
while a label holds a slot. Thus $D$ need **not** pay
for the transfers, and $P'_K\le D$ is not assumed.

Every explicit free call on a strip can still charge
a distinct direct arrival or a stored pair. Including
paid interruptions and free diagonals, the resulting
bound is

$$
 V\le\min(m,n)+3E/2+I+D.
$$

For fixed $K$ with packed successors this gives expected
work $O((N+E+(K+1)P'_K)\log(2+N))$ under the earlier
unit event and expected dictionary assumptions. Space
is $O(N+E+M)$, where $M$ is the peak number of distinct
keys. The bucket heads, links and incidence vectors cost
$O(N+I)$. With refusal allowed, $M\le B$ still holds
but the time bound can fail after fallback. The number
of live keys is independent of physical allocator
fragmentation or page residency.

Prior stream processing work uses end-of-substream
information to release state, including
[Tucker et al., TKDE 2003](https://dsf.berkeley.edu/cs286/papers/punctuations-tkde2003.pdf#page=1)
and the expiration strategies in
[Golab and Özsu, VLDB 2003](https://cs.uwaterloo.ca/~tozsu/publications/stream/vldb03.pdf#page=3).
Here a rank falling behind the front still participates
in future proofs. It is the **pair** whose relevance
expires, and its first coexistence determines the price
used to allocate slots.

## Two graph separations

The [fixtures](../bench/vldb/crj/rectangle_proof/front_shapes.py)
are directed, use positive paths and disable mixed suffix
probing. A formula for an unexecuted large comparator below
is always labeled as such. In both examples every diagonal
is positive after its first paired step. The guard spends
nothing on additional tail rounds. Thus these examples
isolate the accounting and slot decision, independently of
the speculative budget.

### A completed square

Start with $n$ old sources and $n$ old targets meeting at
$H$. Add a final source $s_*$ and target $t_*$ meeting at
$Q$. Use $H\leftrightarrow Q$. Add $2n$ dummy vertices
with an arc in each direction to $Q$ and no other arcs.
Order $Q$ first, then the dummies, $H$ and the endpoints.
Every demanded pair is positive.

Use one slot. $H$ acquires it at the opening. On the
new row each old reverse role reaches $Q$ at event three.
The reverse scan sees $H$, a list end, then $Q$.
The new forward role on $s_*$ spends two additional
events per old target, too few to reach $H$. The new
column is symmetric. The event count is $10n+2$ and
there are $3n+1$ calls, one per diagonal and two strips
of length $n$.

For the exact optimum take each old role to depth three
and each new role to depth one. For a lower bound, group
the new forward role with all old reverse roles. If it
stops before depth $2n+3$ it cannot reach $H$, so each
old reverse role needs depth at least three. A depth-zero
forward role forces a further direct hit at $s_*$ in
each reverse role. If the new role reaches depth $2n+3$,
each omitted old reverse first event requires a distinct
direct target arrival after that depth. The group therefore
costs at least $3n+1$. The other direction is disjoint,
giving $\mathrm{OPT}=6n+2$.

The scores of $H,Q$ are $(n-1)^2,n^2$ before filtering.
The gap $2n-1$ is smaller than the $2n+2$ list-length
allowance, so $Q$ never replaces $H$. Full materialization
emits $n^2$ interior cells at $Q$. All concern old pairs.
The first $Q$ incidence on each shore was the special
endpoint. Every subsequent interior at $Q$ arrives at
front $n$ with both ranks below $n$. Thus $P'_1=0$,
and expiration alone prevents every interior insertion.
The peak of $2n+1$ keys consists of the two $Q$ borders.
The dummy vertices support only the special corner.

### Expiration alone still leaves quadratic work

Take $n=4a$, $a\ge2$, and $m=2a$. Keep the previous
graph with $3n$ dummies. Append $m$ late sources $X_i$
and targets $Y_i$ in order, starting at $i=0$.
Add three vertices $Z,J,K'$ ordered directly after $H$,
before all endpoints. Add

* $X_i\to Z\to Y_j$ for all late endpoints,
* $X_i\to K'$ and $K'$ to every old and special target,
* every old and special source to $J$ and $J\to Y_i$.

No further edges occur. The input axes are old endpoints
first, special next and late last. The prime distinguishes
the graph vertex $K'$ from slot capacity $K=4$.

```mermaid
flowchart LR
  S[Old sources] --> H
  H --> T[Old targets]
  A[Special source] --> Q
  Q --> B[Special target]
  H <--> Q
  Q <--> D[3n dummy vertices]
  X[Late sources] --> Z
  Z --> Y[Late targets]
  X --> K[Bridge K']
  K --> T
  K --> B
  S --> J
  A --> J
  J --> Y
```

**Event price.** The opening reaches $H,Q,Z$ on the
respective diagonal blocks. On the special row, old
reverse roles now see $H,K'$, a list end and $Q$.
The special source sees $Q,J$, an end and then dummies.
Each old target needs three more paired rounds. The
special column is symmetric. Every late row thereafter
needs one round at its first old target to reach $K'$.
Every late column similarly reaches $J$. No later cell
buys another event. Thus

$$
 E=2(n+1+m)+12n+4m=17n+2.
$$

**Optimum.** Old roles at depth four, the special
roles at two and late roles at two suffice, giving
$8n+4+4m=10n+4$. To prove necessity, group the special
forward role, all old reverse roles and all late forward
roles. The complementary group is symmetric.

If the special role stops short of depth $3n+4$, all old
reverse roles need at least four. If the special role is
zero they must also reach its key directly after depth four.
For each late forward role shorter than two there is no
meeting through $Z$ with any old reverse role. Each old
reverse role must discover that late source directly after
depth four, a distinct charge paying the deficit of at
most two. This group costs at least $4n+1+2m$, and at
least $4n+2+2m$ if the special depth is at least two.

If instead the special forward role reaches depth
$3n+4$, it has just reached $H$. Pay for one event on
each old reverse role or a distinct later direct arrival
from this special role. Short late roles still force
direct discoveries by every old reverse role after
depth four. This gives at least $4n+4+2m$.
Finally, if either special depth is below two, every
opposite late role must go beyond two. Its first two
arrivals $Z,J$ or $Z,K'$ cannot meet that special
prefix. The complementary group's bound then gains at
least $m$ in place of a possible total deficit of two.
This proves the optimum in every case.

**Selection.** The old and late blocks first select
$H,Z$. All positive scores except those of
$H,Q,Z,J,K'$ are zero. In particular each dummy is
reached on at most one tape per shore. The first old
role on each axis advances another $m$ times during the
late block, still within the length-$n+1$ list at $H$.
It discovers only additional opposite endpoints there.

With full-support prices, $Q$ occupies the third slot
during the special column. During late step $i$ the
support of $K'$ becomes $(i+1,n+1)$ and that of $J$
becomes $(n+1,i+1)$. Both raw scores become $in$.
At step one the row arrives first and gives $K'$ the
last slot. The column then ties it. At a later column,
$J$ first replaces $Z$ when

$$
 in>(m-1)^2+n+i+2=an+i+3.
$$

The first such step is $i=a+1$. Indeed $Z$ is cheaper
than $H,Q$ and becomes cheaper than $K'$ by then. The
replacement occurs at the first old row on that column.
The old labels cannot certify a late-late cell after
losing $Z$.

With useful prices, $Q$ has score zero just as in the
smaller construction. $H,Z,K',J$ all fit. The two
bridges are selected during the first old contacts
at late step one. No replacement is needed.

**Calls.** Both schedules have $3n+1$ calls before
the late block and $m$ more corner verdicts. At step
zero neither bridge has repeated on both shores, so
the two strips cost $2(n+1)$ calls. Thereafter useful
pricing requires just two strip calls per step. With
full prices, steps $1,\ldots,a$ need one row call
and $n+1$ column calls. Step $a+1$ needs two bridge
calls and $a+1$ newly exposed late cells. Later step
$i$ needs $2+2i$ calls. Hence

$$
 V_{\rm useful}=26a+1,\qquad V_{\rm expire}=7a^2+22a.
$$

These numbers include both free contacts returned by the
index and calls that advance a tape.

**Storage.** The first late step stores two full borders
of length $n+1$ in addition to the two earlier sparse
entries at $Z$. This gives a peak of $2n+4$ with useful
prices. To see that no earlier front exceeds it, the
opening stores two cells each for $H,Z$ and one for
$Q$. The $H$ keys expire before the special strips.
The two special strips add at most $2n$ border cells,
with the dummies duplicating the special corner. Before
the first late step all special keys have expired. With
useful prices both bridges become selected on the next
step, preventing further additions.

Under full prices, $J$ accumulates $an$ explicit
interiors before admission. With expiration each of
those columns' keys lasts only to its own corner.
The transfer of $Z$ exposes a rectangle of $m^2$ cells.
The $(a+1)^2$ cells strictly behind the current front
have expired, as have the initial sparse entries for
$Z$. No other live keys remain at that transfer. Its
interior contribution is $(m-1)^2-a^2$. Thus even after
expiration the peak is

$$
 M_{\rm expire}=\max(2n+4,\,3a^2-2a-1),
$$

and $7a^2-4a+1$ interior emissions remain. Without
expiration there would be $8a^2-4a+1$. Useful pricing
has $P'_4=0$ and no interior emissions. Each variant
preserves the exact same paid traversal.

## Experiments and limitations

The [panel records](../bench/results/crj-rectangle-proof/front-panel.jsonl)
check both formulas at $n=8,12,16,24,32,64,128,256$
with and without the late block. The late formulas
require $n$ divisible by four. The [wide runs](../bench/results/crj-rectangle-proof/front-wide.jsonl)
execute useful pricing at $n=32{,}768$ both unconstrained
and at the predicted peak live limit. Both runs of each
input return identical counters, chronology and exact count.
The legacy columns at this scale are **formulas**.

| Input | Positive cells | OPT | Paid events | Useful calls | Useful peak | Expiry-only calls by formula | Expiry-only peak by formula |
|---|---:|---:|---:|---:|---:|---:|---:|
| Completed square | 1,073,807,361 | 196,610 | 327,682 | 98,305 | 65,537 | 98,305 | 65,537 |
| Late block | 2,416,017,409 | 327,684 | 557,058 | 212,993 | 65,540 | 469,942,272 | 201,310,207 |

The late run uses 229,381 insertion attempts and creates
131,079 distinct keys over its lifetime. The exact live
budget is lower because it may reuse storage. These cells belong to
synthetic demand products. The
reported peaks count live pair keys, with no conversion
to Rust bytes or CPU time.

### Costs on the unchanged 51 weighted products

Every policy preserves the same 85,436 paid events.
The table sums operations and per-input peaks over
the panel. The peak column therefore does not describe
simultaneous residency across inputs. All arms use two
slots. The `retain` control keeps every emitted distinct
key. The other controls expire keys after each ordinary
corner. `expire` retains the full-support price, `useful`
changes it, and `mixed` also applies mixed suffixes.
The two bounded controls start from `useful`.

| Policy | Calls | Membership tests | Emissions | Sum of peak keys | Fallback cases |
|---|---:|---:|---:|---:|---:|
| retain | 21,564 | 79,622 | 51,890 | 38,096 | 0 |
| expire | 21,564 | 79,622 | 37,931 | 17,123 | 0 |
| useful | 22,027 | 80,548 | 35,086 | 15,727 | 0 |
| linear, $N$ keys | 22,685 | 89,772 | 13,014 | 2,825 | 5 |
| room, $8N$ keys | 22,992 | 95,887 | 17,173 | 6,047 | 1 |
| mixed | 16,067 | 68,628 | 35,086 | 15,727 | 0 |

Memberships are ordinary verdict and new-arrival probes.
Mask tests, tree reads, sparse checks and suffix checks
have their own counters. The two regressions are Shared
at widths 48 and 192. `useful` spends 497 and 6,031 calls
against 459 and 5,606 for `expire`. A larger budget also
need not reduce calls. At width 192 the $8N$ variant makes
6,996 calls against 6,689 at $N$ because the two policies
freeze at different label assignments. A smaller insertion
total under fallback does not imply less total work.

### Independent checks

The [checker](../bench/vldb/crj/rectangle_proof/front_checks.py)
reconstructs the first arrival front of each occurrence
using precomputed prefix staircases, an explicit replay
of all obligations and no live-pair index. It enumerates
all supported interior pairs to check the cumulative
indicator and evaluates the exact minimum cut separately.
For small input graphs, independent relational closure
supplies the expected scalar. The retained [receipt](../bench/results/crj-rectangle-proof/front-checks.json)
includes the following controls.

* 12,288 executions on every three-term graph with two
  weighted products, plus 6,144 seeded random runs.
* 120 unrestricted executions on the two delayed families
  through $n=16$, including widths outside the call-formula
  regime for the separate optimum check.
* 790 peak-budget executions, with all 750 smaller budgets
  entering exact fallback. Separately 556 combinations of
  event and pair limits give 552 explicit event refusals
  and four exact answers, each after the expected paid
  prefix.
* 23,040 abstract incidence prefixes with independently
  enumerated surviving pairs and 112 slot replacements.

The [panel driver](../bench/vldb/crj/rectangle_proof/front_panel.py)
checks complete ordered event sequences before retaining
a digest. Each event uses three bytes for direction, final
exhaustion and list-end indication, then little-endian
unsigned 64-bit root and neighbor, using zero for a list
end. The list-end indication distinguishes an actual ID
zero.

```bash
set -euo pipefail
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
nice -n19 python3 -B -m "$proof.front_checks" | cmp - "$out/front-checks.json"
nice -n19 python3 -B -m "$proof.front_panel" | cmp - "$out/front-panel.jsonl"
nice -n19 python3 -B -m "$proof.front_panel" --wide | cmp - "$out/front-wide.jsonl"
```
