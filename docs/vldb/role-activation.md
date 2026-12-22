# Incremental sorting with capped inverse-map traffic

The [comparison race](role-setup-race.md) can finish setup
while many cursors have saved positions. Converting every cursor
can take thousands of ordinal reads during one event. Continuing an
encounter scan can also require many reads to make one ID comparison.
Here we remove the shared pause, bound the second cost and charge
the sort's movement. This is a synthetic direct-registration service.
All examples are independent of the 46 physical inputs.

```text
Before     finish insertion -> translate every live cursor
                              -> restart backup scans at ordinal 0
After      one comparison or ordinal write per unsuccessful encounter
                   -> translate this cursor only on demand
                   -> remember the first unseen encounter ordinals
                   -> charge repeated probes and cold misses separately
```

## Prices

Use the same fixed increasing lists, minimum deliveries, active
register lifetimes and direct clocks in one direction as before.
There are $m\le128$ present owners in encounter order. The optional
absent owner cannot receive a hit and has no key. The formulas
index present owners densely. With one absent slot in the original
order, skipping it and translating positions on either side of it
take one saved ordinal and a threshold test. This additional
test is outside the prices below.

In any prefix ending between events let $L$ be the total comparisons
of [ordinary encounter scans](role-startup.md), one fresh scan
of unseen owners per minimum until equality or exhaustion. Let $F$
be the total lookup comparisons of [ordered Finger](role-threshold.md),
with its ordinary extremal and interior choices on each list. Define
$H$ as the ID comparisons **plus** byte writes of binary insertion
of the order and inverse maps. This includes $2m+\mathrm{inv}$
writes for $\mathrm{inv}$ inversions. Let $h\le H$ be actual
paid setup comparisons and writes so far.

The [implementation](role_activation.py) has two modes. **Lazy**
retains the original comparison schedule and changes how state is
translated and encounter positions are retrieved. **Paced** also
prices individual writes and reserves credit for a later skipped
index. For Paced let $A$ count every setup and lookup ID comparison
plus every map byte written. Let $D$ also include every byte read
from either ordinal map during sorting, conversion and lookup.
At each such boundary,

$$
 A\le2\min(L,h+F),\qquad D\le4\min(L,h+F).
$$

This gives standalone Finger free ordinal reads in the comparison.
Actual work still includes them. The unit prices separate index
traffic from CPU time. An ID comparison may read two keys. One
key, word or table access can cost more than moving a byte.
These bounds omit key bytes, initialization of unused storage,
manipulation of bit words, code branches, array alignment, tag and
cursor access, folding, direct literal tests and graph traversal.
The ordinal-read bound covers the registration service alone.

## Lazy conversion and the backup buffer

### One cursor at a time

Until the order becomes available, use the same two masks as in
the comparison race. $S$ contains issued owners. $Q$ marks first
arrivals on this list and tested lower unseen keys. The
[conversion invariant](role-setup-race.md#conversion-invariant)
recovers the ordered state by translating $S\cup Q$ once and
filling unseen ranks below the greatest recent rank.

Use a bit per root to indicate register order. Once a map
becomes available, convert only the register processing the current
minimum. Other registers still use encounter positions for direct
tests and folds. They can process a list end or an alias, or retire,
without conversion. Translate each surviving register on its first
subsequent minimum lookup. A freshly opened register can start in
the new order. No rank is translated again on a resume. The
literal clock still advances on aliases. Pending retries keep the
staged masks private.

If preparation finishes during a scan, retain the original $S$
for that scan. Delete $S\cup Q$ from the temporary mask of lower
encounter positions **before** conversion. Any unseen bits removed
this way are already translated in $Q$. A Linear miss that needs
the temporary mask therefore reads only remaining positions.
A hit or an ordered decision discards that temporary information.
There are at most $m$ inverse reads to convert state during any
one event, including the interrupted temporary. This bound excludes
lookup reads. The total number of conversion reads $M$ is at most
the number of pre-activation Linear comparisons. Each remapped bit
was set by a comparison in that cursor, and the two translated sets
are disjoint. Retirement and ends can only remove obligations.

### Through 64 owners

Keep an extra encounter-ordered copy of $S$, initialized from the
original $S$ at conversion. Advance an encounter scan by isolating
the least remaining unseen bit. Updating this copy after a hit needs
no map read. Retain the encounter ordinal from the winning comparison.
This works for an ordered win too, which already had to read the
encounter ordinal to find the compared ID.

### Eight positions in one word

For wider factors the alternative below also uses eight bytes.
One Finger lookup makes at most two extremal comparisons and
seven interior ones. The half-open interior has length at most
126, and every unsuccessful interior comparison leaves at most
half its previous length. A backup step follows only a **nonterminal**
ordered comparison. Thus at most eight encounter positions are
needed in one post-activation backup scan.

Maintain a first unexamined encounter position $j\in[0,m]$ and
a queue of the unseen positions below $j$ in increasing order.
Initially $j=0$. Start each new scan at the front of the queue.
To fetch a missing next entry, read inverse bytes starting at $j$,
advancing it after each read. Skip seen owners and append the
first unseen position. Pass its already read rank directly to the
comparison. At each successful issue, delete its encounter position
from the queue if present. No refill occurs until a subsequent
request for the missing entry. The interrupted scan instead uses
the saved original $S$ and leaves the queue at its initial state.

Advancing $j$ processes every passed position exactly once and
appends exactly the unseen ones. An issue removes its position
whether discovered by Finger or Linear. The queue is never longer
than the largest requested prefix, even across list ends. It is
unnecessary to restart $j$ since $S$ only grows in this cursor.

The low 56 bits of one word hold eight seven-bit ordinals, least
significant first. Zero-fill unused fields. An all-zero payload
represents the singleton containing ordinal zero. Use the impossible
pair $(1,1)$, encoded as 129, for the empty queue. Otherwise the
last nonzero field gives the length, at least one. The high byte
stores $j$ including 128. To find a removal, XOR the payload
with eight repetitions of the ordinal. Let $x$ be the result and
$U=\sum_{i=0}^7 2^{7i}$. Use the least marked high bit of

$$
 (x-U)\ \mathbin{\&}\ \neg x\ \mathbin{\&}\ (U\ll6)
$$

under wrapping subtraction. Ignore positions outside the active
length. Before the first zero field subtraction causes no borrow
and the high bit cannot be marked. That zero field is marked.
Later borrow effects cannot alter the first match. This is the
standard [zero-field test](https://graphics.stanford.edu/~seander/bithacks.html#ZeroInWord)
on seven-bit lanes. See also [Vigna's broadword primitives](https://vigna.di.unimi.it/ftp/papers/Broadword.pdf#page=3).
After deletion shift higher entries down one field. Restore
the empty code after removing the last position.

## Two guarantees at every completed event

Paced spends one setup unit per unsuccessful Linear comparison
until preparation finishes. One unit does exactly one insertion
comparison, single-byte shift, placement or inverse write. Keep
the insertion interval and next shift or inverse position between
steps. A partial map has no readers except its builder. Every
setup unit reads at most one ordinal, and a placement reads none.

Let $q$ be the successful Linear comparisons before activation.
The total pre-activation Linear work is $h+q$. Continuing a scan
across activation preserves the remaining Linear order. Write
$L_2=L-h-q$ for the available remaining Linear comparisons,
including the interrupted suffix. Let $P$ be the post-activation
ordered comparisons and $B$ the backup comparisons actually made.
Then $q+P\le F$. Each completed pre-activation hit needs at least
one standalone ordered comparison. All later probes start at
exactly the same ordered state as standalone Finger and use at
most its comparisons. This includes the lookup that activates the
order if it needs a probe after conversion.

### Protect one future inverse read

Use the original [post-conversion race](role-setup-race.md#after-conversion)
with credit $b$ initially zero. Take at most $b$ ordered comparisons
and then alternate ordered and backup, ordered first. Stop at the
first verdict. For each scan let $w$ count comparisons paid and
$\widehat\ell$ be a lower bound on the remaining Linear length.
Use the known length on an ordered miss or backup win. On an
ordered hit use the number of backup comparisons already made plus
one, since none has found the winning owner.

For the queue variant set $z_i=1$ on an ordered hit. Otherwise set
$z_i=0$. Use $b'=\min(9,b+2\widehat\ell-w-z_i)$. This debit
reserves one unit for a later skip through the inverse map. The
new credit is nonnegative. On an ordered hit after $u$ backup
comparisons, $w\le b+2u+1$ and $\widehat\ell=u+1$. The other
cases follow the original credit proof. A free miss at an empty
candidate set may leave the credit unchanged.

Sum $z=\sum z_i$. Each backup is preceded by a distinct
nonterminal ordered comparison. Each ordered hit uses a distinct
terminal ordered comparison. Thus

$$
 B+z\le P,\qquad P+B+z\le 2L_2,
$$

where the second inequality telescopes the credit from zero.
This gives $A=2h+q+P+B\le2\min(L,h+F)$.

### Read count

Sorting reads at most $h$ ordinal bytes. Conversion reads at most
$M\le h+q$. Each of $P+B$ comparisons uses one map byte, including
a backup that obtains its rank by appending a fresh position.

Let $J$ be additional inverse reads of positions skipped while
extending the queue. The advancing index inspects each such
position once in that cursor. Its owner must already have been
issued. An ordinary post-activation backup win is never responsible
for a skip. Such an issue comes from the inspected prefix, so $j$
is already past its position. All other issues come from the $q$
early hits, the $z$ reserved ordered hits, and at most one backup
hit in the interrupted scan using the original $S$. If that last
exception occurs, the map is complete and at least one placement
had no ordinal read. Consequently sorting reads plus $J$ are
at most $h+q+z$, including on a prefix where setup has yet to
finish. For the dense buffer $J=z=0$.

Adding the four terms,

$$
 D \le 4h+3q+2(P+B)+z.
$$

The final two terms are at most $4L_2$ by the credit bound and
at most $4P$ by $B+z\le P$. Together with $q+P\le F$ this
proves the second inequality. Both guarantees can be summed over
directions with a separate minimum for each one. They require
persistent state through suspensions. Restarting an interrupted
scan from the beginning invalidates the accounting.

## Cut, time to activation and a failed control

The [checker](role_activation_checks.py) uses raw histories
and both standalone streams. At every completed event it checks
the logical state, queue contents, primary price, combined price,
conversion burst and reserve inequalities. The following counts
are synthetic Python results.

**A delayed conversion.** Use 128 owners in order
$1064,\ldots,1127,1000,\ldots,1063$. On each of 127 roots
deliver the first 64 keys. No comparison has yet failed. Open
a disposable root and issue unrelated minima 1 in successive
singleton lists until setup finishes. Close it. Then deliver
1128 to each old root. Each old register has exactly 64 bits
to remap. The comparison-only schedule spends 690 setup
comparisons and 4,352 map writes. Paced spreads both across
failed comparisons. In both cases the map is available midway
through a 128-owner backup scan.

| Price | Lazy | Paced |
|---|---:|---:|
| Small misses to activate | 6 | 40 |
| ID comparisons through the cut | 9,509 | 13,861 |
| State reads at the cut | 0 | 0 |
| State reads on subsequent arrivals | 8,128 | 8,128 |
| Maximum state reads in one event | 64 | 64 |
| All ordinal reads through the last arrival | 13,043 | 13,043 |

Both modes defer the 8,128 reads. The eager alternative would
pay them together at activation. Revisiting every old root pays
the entire charge eventually. Paced can delay the first cheap
ordered answer. Its guarantee does not imply an earlier answer
or monotonically fewer comparisons.

**First unseen.** On the [quadratic restart example](role-setup-race.md#when-switching-makes-an-index-scan-quadratic),
Lazy uses the same 261 ID comparisons after activation. The
8,000 inverse lookups in the original schedule now cost 125
ordinary inverse reads and one skipped ordinal. The cache performs
125 appends, 125 removal checks and 125 deletions. Paced takes 260
comparisons and reads the same 126 inverse bytes in this suffix.
The suffix can spend credit earned before the cut.

**An unreserved skip.** Force the queue on nine owners
in order $2,6,4,8,10,12,14,16,18$. Activate on four singleton
misses on one root, then retire it. Setup costs 17 comparisons
and 19 writes, leaving zero credit. On 127 new roots deliver 2
then 6, retiring each root. For the first key the ordered probe
wins immediately. Without a reserve this earns one credit.
For the second key, the ordinary scheme spends two ordered
comparisons then one backup. The backup skips 2 and hits 6.
Thus these two arrivals together pay four comparisons, four
ordinal reads for them and a fifth read for the skip. Credit
is back at zero. The reserve removes one comparison and the
corresponding map read, bringing this charge from nine to seven.

| Totals at the final boundary | No reserve | Paced |
|---|---:|---:|
| Standalone Linear | 290 | 290 |
| Primary price $A$ | 580 | 453 |
| Combined price $D$ | 1,242 | 988 |
| Four times standalone Linear | 1,160 | 1,160 |

Both modes meet the primary inequality. Only the reserved one
meets the combined inequality on this input. The credit cap
and the queue are the same in this comparison.

**Sharpness for this policy.** Move 6 to the front, making
$6,2,4,8,\ldots,18$. After activation give each fresh root a
single 6. Standalone Linear takes one comparison. Finger with
no credit first compares against 2. The backup immediately hits
6. Each pays one associated read and no skip. Any initial credit
is spent after a bounded number of roots because Finger alone
takes four comparisons and the backup length is one. Consequently
$A/L\to2$ and $D/L\to4$ for an unbounded succession of roots on
a fixed axis. The physical two-sided mask contract caps both axes
at 128, so this limiting family is outside that fixed-size
contract. There is no optimality claim against all policies.

## Layout and checks

The conversion flag is a logical bit per root. A bitset for 128
roots uses 16 bytes per direction. The [factor slot](https://github.com/odysa/triplelight/blob/ddefb5d39539837e1625949ccd6fc0e40bd3f8fb/bench/vldb/unified/hybrid/reach/axis.rs)
contains one u64, a bool and two ordinal bytes. An implementation
could instead address a flag in the same root's slot if it can
reach that stable slot at every register use. Check the layout
on the target before relying on padding.

Here are field sizes assuming eight-byte alignment, two fixed
masks, one 64-bit literal, a dense copy through width 64 or one
queue word above it. The flag lives outside the cursor.

| Width | Original fused header | With backup |
|---:|---:|---:|
| 16 | 16 | 16 |
| 32 | 16 | 24 |
| 64 | 24 | 32 |
| 128 | 40 | 48 |

The activation rule still needs insertion controls, credits
and the transient original mask during the interrupted comparison.
Suspending a lookup requires saving its pending masks, positions,
compared ordinal and probe progress as well. A queue miss can
skip up to $m-1$ positions at once. A query needing both lazy
conversion and the first cold scan can pay both. The prefix
bounds do not limit individual response time. No Rust allocation
or query latency is measured here.

```sh
python3 -B -m unittest docs.vldb.test_role_setup_race docs.vldb.test_role_activation
python3 -B -m docs.vldb.role_activation_checks
```
