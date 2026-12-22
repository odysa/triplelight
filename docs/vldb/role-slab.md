# A paid directory for cursor pages

A larger page can survive an insertion with room for more
cursors. Its unused slots can also outlive their funding.
We compare segmented layouts against the [sealed cursor
model](role-terminal.md), using the [ordered transition
tapes](role-dense.md) and a separate count of root lookups.
These are counterfactual payload and operation prices. There
is no worker deployment or execution-time result for these layouts.

```text
earlier     owner rank -> position -> vector of live bodies
                                 \-> vector of closed masks
segmented   owner rank -> position -> page, offset -> live body
                                 \-> closed mask in directory
indexed     owner rank -> descriptor -> one live body or permanent bits
```

## Charges and scope

Use the same two ordered axes, selection, retirement and
terminal evidence as in the sealed model. Both widths are
at most 128, including a possible absent owner. Denote the
maximum by $W$. A direct register costs $H=8,16,32$ bytes at
$W\le32,64,128$, respectively, choosing the smallest band that
fits. Put $B=336+H$. In each direction separately, write $w$
for its own width, $a$ for active cursors, $c$ for closed
cursors and $p=a+c$. The sealed map pays

$$
  U=336a+(24+H)p,\qquad Q=336a+(24+H)C
$$

for occupied and usable payload. The append capacity $C$ starts
at zero, then follows $3,7,14,28,56,112,224$, growing at the
first $p>C$ and never shrinking. The proof needs this price
curve. It cannot certify a hash implementation whose usable
slots fall below that curve after deletions. Add the same
discovery charges at every cut. Apply the same outer selection
charges, including its separate setup peak.

A directory has $D=\min(w,C)$ slots. Each holds one 24-byte
descriptor, with space for an explicit tag and either a
two-word slice handle or up to two permanent-bit words.
Assume eight-byte alignment and exactly $B$ bytes per reserved
live slot. For example, an initialized segment can use empty
bodies holding no heap storage in its unused positions. The
price assumes a destructor-safe empty state at that width.
There is no need for a spare ID, an invalid pointer or a
particular option niche. Any implementation must verify its
concrete widths, including the factor slots. The container
headers, stack, allocator rounding, transient growth inside
the discovery tables and unrelated query state remain outside
the comparison. Constant counters include the directory length,
live, closed and page counts and the sealed peak so far.

## Finding and removing a cursor

Use two one-byte lanes per existing factor slot. The first
maps an owner to its position and includes a high bit for
closed status. The second inverts positions. This is in
addition to an eight-byte ID, presence and two existing rank
bytes. An entry with two further one-byte lanes still needs
only 15 bytes before rounding up to 16. The charges assume
those slots already exist. All mappings have constant lookup
cost once the factor rank is known.

* **Indexed singletons.** Positions are in $[0,p)$. Decode
  byte 255 as absent if $p<128$. If $p=128$ every rank is
  present and 255 is closed slot 127. On removal copy the
  final descriptor into the hole, using the inverse to repair
  the displaced owner's entry and the descriptor tag to
  restore the correct high bit. Invalidate the retiring rank.
  This resolves any old 255 before querying the smaller
  directory. Closure frees just the body, leaves the
  permanent bits in the same descriptor and flips one owner
  byte. There is no live-body move.
* **Multiple positions per page.** Active positions grow from
  the front of an inverse array, closed ones from the back.
  They cannot collide since $p\le w$. The low seven bits now
  index within the selected set. Decode 255 as absent unless
  $c=128$. Since $c=128$ also implies all ranks are present,
  retirement repairs this case as above. Active positions
  use two additional byte lanes for page number and offset
  unless all pages have one slot. Pack the page descriptors
  from the start of the directory and closed masks from the
  end. Active removal fills the hole from the live tail,
  updating both owner maps for the moved body. Closed
  removal does the same with a permanent mask. On closure
  remove a live position and insert a closed one. Release
  vacant trailing pages before taking a slot for that mask.

The [model](role_slab.py) charges moves on removal and charges
every live descriptor, including retained empty pages, when
growing the directory. It reserves the new directory, moves
descriptors, releases the old directory and only then allocates
a new page. No live body changes address on directory growth.
Its [indexed alternative](role_slab_owner.py) also avoids
body moves on removal. Store the latest map slot per owner.
Only positions in occupied ranges require a valid inverse.

## A simultaneous upper bound

For indexed singletons the occupied and usable costs are
$Ba+24p$ and $Ba+24D$. Both are below or equal to the sealed
charges, saving $Hc$ occupied bytes. For multiple positions
per page let $q$ count reserved body slots and $d$ page
descriptors. The same conclusions hold precisely when

$$
  d\le a+\lfloor Hc/24\rfloor,\qquad
  q\le L(a,C)=\min\left(w,\ a+
  \left\lfloor\frac{H(C-a)+24(C-D)}B\right\rfloor\right)
$$

with $d+c\le D$ for feasibility. Substitute $Ba+24(d+c)$
and $Bq+24D$ into the respective inequalities. This prices
the occupied portion of the active bodies separately from
all reserved slots. Empty initialized payload is reserved.
A proposed larger page would exceed $Q$ immediately unless
the physical width already binds.

**Online choice.** When opening position $j$ would exceed the
existing pages, grow to $L(j,C)$, or cap the increase at four
slots. The current page prefix is full in either case. A new
descriptor fits since $d\le j-1$ and $j+c\le D$. Drop vacant
tail pages on deletion. While a page starting at $j$ remains
nonempty, $a\ge j$ and $C$ has not decreased. The expression
$L$ is nondecreasing in both arguments since $H<B$.
Consequently the page remains funded even when $a$ drops
through levels inside it. Furthermore $d\le a$ at every cut.
The lazy option can retain additional empty tail pages while
all three inequalities hold. If it must shrink, a nonempty
tail is always funded by the same argument. A once-only
extra page can thus be released in amortized constant work
per preceding page allocation.

**Overlapping directories.** Even the peak while growing from
$C$ to $C'$ is bounded by the new sealed charge **without**
charging the old sealed map again. The old segmented capacity
was at most the old $Q$. Growth appends one active root and
adds at most $24\min(w,C')$ overlapping bytes. It suffices that

$$
336+(24+H)(C'-C)-24\min(w,C')\ge0.
$$

The smallest left side is 112 bytes. For each $H$ check the
capacity steps above up through the first one covering its
band, at the largest possible $w=4H$. This minimizes the
expression for that band. Equality to 112 occurs at
$14\to28$ with $H=8$ and at $28\to56$ with $H=16$.
The same comparison holds after adding the other direction
and discovery tables. Growth is complete before paying for
the new page. Charging the new seed's discovery slots even
during directory growth is conservative.


## Keeping an outer singleton

A different rule limits the peak over every prefix. It can
exceed the immediate charge during an idle interval. Use it
only when one outer root is retired before the next can open.
This holds for grouped reverse traversal and for a forward
outer sweep with one selected source per owner. In particular
a promoted source can invalidate the latter condition. On
that axis disable parking for the entire request in this case.

Park a released outer singleton in its existing page. Before
retirement, place its permanent evidence in the page and
count the descriptor plus $H/2$ occupied bytes. Afterwards
only the descriptor remains occupied. Its 24 bytes can exceed
the instantaneous occupied charge $U=0$ on this axis. Only
the earlier occupied peak covers that interval. Charge all $B$ usable
bytes until the page is released or reused. Neither the
outer directory nor the opposing one can grow until a new
outer opening. A parked outer page never needs to be copied.
An active retirement reduces occupancy. The old active peak
already covers the page during the following idle interval.

There is one exception to a simple reuse argument. On closure,
a paid opposite step may remain. It can grow discovery even
when the outer end already decided the pivot. Track the
maximum $P$ so far of both sealed map charges plus usable
discovery. At the next reservation, before granting any
increase to discovery $u$, let $Q$ be the current total of
the two sealed maps, excluding discovery, and $A$ the two
segmented capacities with the page still parked.

* `turn-index` checks the sufficient upper bound $Q+336+u$.
  The parked singleton's active page is covered by restoring
  the single body in the old charge.
* `turn-tight` checks $A+u$. Release the parked page before
  the increase exactly if this would exceed
  $\max(P,Q+u)$. Save at most 16 bytes of permanent bits on
  the stack, release the page and overwrite the descriptor
  in place with that mask. No allocation is necessary.

The old active state covers the identical table cost at
closure, and the opposite capacity is constant until its
last delivery or release. The test can be performed at that
delivery's actual reservation. No prediction of the opposing
hit is needed. The compressed transition trace stores the
highest charge up to the next owner transition. Using that
peak gives the same decision, since at most this one final
step can grow discovery in the interval. The occupied peak
also remains bounded. With a closed root the descriptor and
permanent mask cost at most $24+H$, and after retiring it
there is no more discovery growth before the next opening.
Together with the directory inequality this bounds the
peak throughout every prefix, even including the old and
new directories at growth.

**Restricted optimality.** Fix the opposing indexed layout,
the outer directory and the same prefix ceiling for the
combined usable price. Permit one previously opened page
to remain parked or to be discarded. Prohibit transferring
another allocation to this slot. A failed exact test forces
every such policy to have discarded the page by this cut.
Reusing it costs no new body allocation whenever all tests
pass. Thus `turn-tight` uses the least possible number of
outer page allocations in this restricted model. The claim
excludes sharing a pool with the other axis, changing the
growth rule or allowing a larger transient peak.

### Two reproducible failures

The [small graph generator](role_slab_cases.py) verifies the
[saved pressures](../../bench/results/role-prefix-panels/slab-cases.json)
with the ordered observer. All numbers below exclude the
unchanged factor setup. The queries use Raw, positive closure
and Meeting.

* On `pulse(14)`, 14 sources active through an unrelated
  predicate have empty queried lists. The single target has
  14 other predecessors. Every negative pair pays one step
  per side. Before the last pair, the reverse search holds
  the seed and 13 discoveries in 14 usable slots. The last
  forward list ends. The last reverse arrival doubles the
  reverse seen capacity. Keeping the released forward page
  throughout needs 1,344 bytes against a 1,248-byte sealed
  peak. The exact test discards the page once and peaks at
  1,168. Adding one more row in `pulse(15)` forces a further
  opening, three pages in all counting the reverse one.
* The two-by-seven `product(40)` has eleven reachable
  pairs. Both sides pay 104 events. Retaining even
  one-slot pages after arbitrary closures needs 6,304 bytes
  against 5,696 sealed. The exact outer rule with indexed
  opposite slots needs 5,616. The issue can be invisible
  when counting cursor payload alone, where the two
  segmented choices both peak at 1,936 against 2,000.

## Checking the traces

The [access observer](role_slab_access.rs) executes each root
acquisition, candidate closed-row test and retirement under the
[ordered rule](role-leaders.md). Its [counts](../../bench/results/role-prefix-panels/root-access.json)
separate absent, active and closed owners for both directions.
Each opening must match an absent acquisition. An inverse
lookup and a map repair are charged when filling a hole.
The directory mover charges every descriptor it relocates.
The transition tape can visit further inert cells after a
fold. Those cells have no state transitions and contribute
no root accesses to the separate folded count.

The [complete prices](../../bench/results/role-prefix-panels/slab-results.json)
cover 1,248 ordinary and 944 supplemental requests with
eligible widths. The remaining sixteen supplemental requests
use the hash fallback and are excluded. Marks and Stream
are separate requests. All peak columns below sum maxima
per request. “Combined” includes discovery and selection,
including selection setup growth. The sealed ordinary peaks
sum to 1,584,448 usable bytes for both cursor directories
and bodies, 1,667,584 during their replacement and
442,992,896 combined. The last column counts requests where
the combined peak exceeded the sealed one.

| Ordinary choice | Pages opened | Body slots allocated | Map peak with growth | Combined bytes | Higher |
|---|---:|---:|---:|---:|---:|
| Keep geometrically growing pages | 3,524 | 4,580 | 1,541,248 | 442,929,280 | 24 |
| Retain one-slot pages | 4,484 | 4,484 | 1,484,032 | 442,896,256 | 0 |
| Drop empty four-slot pages | 23,952 | 28,596 | 2,032,480 | 443,402,752 | 512 |
| Grow to $L$ and drop empties | 24,864 | 25,200 | 1,505,024 | 442,913,408 | 0 |
| Indexed singletons | 24,936 | 24,936 | 1,484,032 | 442,896,256 | 0 |
| Park outer, cap opposite growth at four and $L$ | 6,580 | 6,916 | 1,505,024 | 442,913,408 | 0 |
| Park outer, indexed opposite, conservative check | 6,652 | 6,652 | 1,484,032 | 442,896,256 | 0 |
| Park outer, indexed opposite, exact check | 6,572 | 6,572 | 1,484,032 | 442,896,256 | 0 |

The exact check permits 18,364 reuses in 24,936 openings
and refuses 140 parks. The ordinary requests require
249,184 status reads, 119,160 page accesses, 117,772 closed
entry accesses, 78,144 lane initializations and 106,044 owner
writes. No non-tail retirement requires a descriptor swap
for this choice on the panel. Its 2,808 directory allocations
move 150,528 descriptor bytes. Those charges matter even though
no live body moves. The combined saving is just 96,640 bytes
across all 1,248 ordinary requests. On the supplemental cases
the same rule makes 13,714 page allocations for 20,292 openings.
The combined peak falls on 896 requests, ties on 48 idle
requests and totals 34,654,624 against 35,439,392 bytes.
Geometric retention instead regresses on ten supplemental
requests.

The fixed step versions open one slot first, then add
up to the named step. The geometric version initially
reserves one and then doubles total reserved slots, capped
at the width. Retaining means leaving empty pages until
their descriptors must make room for permanent masks.
The ordered access counts assume the same physical discharges
and charged comparisons as the original terminal tape.
They establish no change in elapsed time, cache miss rate,
total process memory or allocation success.

```sh
python3 -B -m unittest docs.vldb.test_role_slab
python3 -B -m docs.vldb.role_slab_access
python3 -B -m docs.vldb.role_slab_cases | cmp - bench/results/role-prefix-panels/slab-cases.json
python3 -B -m docs.vldb.role_slab | cmp - bench/results/role-prefix-panels/slab-results.json
```

With the registered source streams locally available, pass
their root to `python3 -B -m docs.vldb.role_slab_access` to
regenerate the root counts.
