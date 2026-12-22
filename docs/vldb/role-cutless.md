# Exact cost of forgetting the last literal

The [two-mask register](role-finger-state.md) recovers the start
position of the next ordered lookup. Can the same search also forget
the last delivered literal? Yes, if the demand supplies the fixed
order of its thresholds. The information needed depends on whether
the caller can observe a direct comparison after its result has
become permanent.

```text
Before   S,Q + last literal       -> direct comparison, Finger probes
After    immutable rank template   -> phase transitions
         encoded per-cursor state -> direct answers, same Finger probes
                                  -> optional comparison charge
```

## Observable service

Consider one direction of one cursor. There are $m$ nonempty
demanded owners, in increasing order of distinct minimum IDs $a_i$,
with ranks starting at zero. For each owner choose one or two
distinct literals $z_{i,1}<\cdots<z_{i,r_i}$, with $a_i\le z_{i,1}$.
All labels of different owners are disjoint. A missing owner has
constant negative direct answers and can be removed from this order.
It still counts toward the worker's dispatch width.

An increasing list delivers IDs, each with a flag indicating an
owner minimum, then its end. An arriving owner first delivers its
minimum. It may deliver subsequent aliases, including selected ones.
Apply [Finger](role-threshold.md) on each minimum, including
minimum misses, and reproduce the ordered sequence of ranks
compared. An alias changes the literal cut without probing the rank
array. An owner first reached on a completed list certifies all its
literals. If first reached in the current list it certifies precisely
its selected literals no greater than the current cut. List end
discharges any outstanding thresholds. This service answers direct
tests by owner rank and selected ordinal at any cut. It also recovers
the reached set for charging and folding.

In the **truth** version expose these verdicts. In the **metered**
version additionally expose the original comparison charge on each
direct call. A reached owner incurs this charge exactly when first
seen on the current list. The new register can bill this operation
even if its own implementation uses a phase lookup.

The histories below allow arbitrarily many fresh unrelated minima
in gaps and beyond the displayed IDs. Equivalently, scale the order
to provide gaps before assigning the actual labels. The state count
is exact for this service on promised legal streams. Immutable input
comprises this same template across all histories and the event
interface. It supplies no list lengths, graph-specific continuation
advice, saved read offsets, external clock, past list buffer, queues
or scheduler hints. Hidden counters cannot serve as extra memory.
A procedure observing a smaller set of calls, a fixed graph or a
known traversal may require fewer states. No lower bound on the
complete query engine follows.

## Partition by the first remaining candidate

For one list let $t$ be the first minimum still eligible for the next
probe, or $m$ if no candidate remains. At $t<m$ this owner is an
unseen candidate, and each higher rank is either a candidate or prior.
The number of suffix assignments is $g_m=1$ and
$g_t=2^{m-1-t}$ for $t<m$.

Each rank $i<t$ has one of these statuses.

* **Prior** certifies the whole owner. In truth mode this includes
  a recent owner whose last selected literal is already certified.
* **Skipped** has no evidence. Its unseen minimum has been passed
  by a minimum lookup on this list, so the next probe excludes it.
* **Pending phase $h$** has received its minimum in this list and
  certified exactly $h$ of its $r_i$ selected literals. Use only
  nonempty intervals
  $[a_i,z_{i,1})$, $[z_{i,1},z_{i,2})$ when applicable, and in
  metered mode $[z_{i,r_i},\infty)$. If a selected literal equals
  the minimum the initial interval is empty.

These statuses suffice. On a minimum, run Finger over precisely the
candidates, then mark the newly passed candidates skipped and move
any newly issued owner to its current phase. Every arrival, including
an alias, recomputes the reached pending phases from its literal.
No completed truth-only phase can become pending again. An end moves
skipped ranks back to candidate and pending ranks to prior. Apply a
new-owner record charge before committing a state transition. A
refusal leaves the original state available for recovery. Identity
handling and the unique paying occurrence of a promoted pair remain
outside this register.

All these distinctions are necessary. A common list end followed by
direct tests exposes every reached owner. Immediate tests separate
phases of such an owner, including the last metered phase by its
comparison flag. Once the reached owners and their phases agree, a
difference can only be in $t$. One fresh minimum above all labels
and both current cuts distinguishes the first probed rank or the
empty path. These are valid common continuations even when an alias
has already passed a candidate minimum without probing it.

## Exact count for a fixed order

For each $t$, start with the all-prior prefix. Count the other
prefixes by their **latest required start** $L$. A skipped rank
starts at its minimum, interpreted as requiring a probe just above
that minimum. A pending phase starts at its interval's left endpoint.
For each possible start of an owner $i<t$, fix that status of $i$.
At every other $j<t$ independently allow prior, skipped if $a_j<L$,
and the unique pending phase active at $L$ when it exists. Multiply
these numbers of choices and then multiply by $g_t$. Two starts at
the same value belong to the same owner and prescribe different
statuses, so their blocks are disjoint.

**Why every block is exact.** An actual cut must pass each skipped
minimum and lie in the intervals of all pending phases. At their
latest start every one of those intervals is active. Conversely,
first use a completed list for exactly the prior owners. On a new
list place the pending owners' minima and aliases in order. If
needed add a fresh unrelated minimum just above the greatest
skipped minimum and below the next relevant ID, in particular
below $a_t$ when $t<m$. Stop at $L$ or just above it for a skip.
This advances the lookup far enough to exclude every skipped rank.
If $L>a_t$, only aliases of owners already reached below $t$ need
to cross $a_t$. They advance the direct cut without advancing the
probe. The empty prefix and all-prior assignments are allowed.
This realizes the count with the same exposed order for every
history. It proves equality together with distinguishability.

The [reference ranker](role_cutless.py) takes one consecutive code
block per pair of $t$ and latest start. It numbers the suffix bits
then uses mixed radices for the other choices. Encoding and decoding
use $O(m)$ arithmetic operations with $O(m^2)$ precomputed blocks.
An implementation can recompute block offsets with a scan instead
of retaining that index. Dense codes minimize fixed-width state
bits up to rounding. They do not promise fast transitions.


### Counting without materializing the blocks

Let $w_i$ be the number of allowed statuses at a sweep point and put

$$
F(w)=\sum_{t=0}^m g_t\prod_{i<t}w_i .
$$

Start at all ones. A minimum increases $w_i$ to two for a sole
selected minimum in truth mode and to three otherwise. Each unit
increase contributes $\partial_i F$, exactly one forced start
summed over all $t>i$. A selected alias starts another phase and
adds $\partial_i F$ without changing the weight. In truth mode
the final alias instead drops $w_i$ from three to two with no
new start. Adding the same derivative cancels that drop. Thus
the count equals $F$ at the end plus the sum of derivatives at
all strictly delayed selected literals.

The [second counter](role_cutless_count.py) composes
$x\mapsto g_i+w_i x$ over adjacent intervals. Evaluating at one
gives $F$. A partial derivative is the slope of the earlier
composition times the value of the later one at one. A balanced
tree therefore gives $O(m\log(m+1))$ arithmetic operations with
$O(m)$ stored integers of $O(m)$ bits each, including the sweep
after sorting. Arbitrary-precision arithmetic and this tree are
offline costs. Neither is included in per-cursor bit counts.

### Maximum over all orders

Fix $t$. At a minimum $a_i$ there are at most two forced
openings with at most $3^i$ assignments of earlier ranks. The
all-prior case plus these openings give at most $3^t$. A strictly
delayed alias can open one new phase for at most $3^{t-1}$
assignments. There are at most $q$ such openings per owner,
with $q=1$ for truth and $q=2$ for metered. Put all minima
first, all first selected literals next, and all second
selected literals last. Every bound then holds with equality.
The final truth-only alias ends a phase without opening one.

Writing $G(z)=z^m+(z^m-2^m)/(z-2)$, summing the prefix prices
with suffix multiplicities gives $G(3)+qG'(3)$. For $m>0$ this is

| Service | States | Bits at $m=16$ | At 32 | At 64 | At 128 |
|---|---|---:|---:|---:|---:|
| Truth and ordered probes | $3^m+2m3^{m-1}$ | 29 | 56 | 107 | 210 |
| Also direct comparison flags | $2^m+4m3^{m-1}$ | 30 | 57 | 108 | 211 |

At $m=0$ there is one state. One 64-bit word always suffices through
37 owners for truth and 36 for metered. At these thresholds a
physical implementation might still prefer the explicit cut and
two bit masks for constant-cost direct probes.

## Priced template and checks

A standalone order template can reserve three u64 columns per
owner for the minimum and selected literals plus one bit per
owner for the presence of a second literal. This costs
$24m+\lceil m/8\rceil$ bytes before headers, alignment and lookup
support. Each cursor sharing the order can reuse this immutable
template. Direction, factor-order maps, comparisons and workspace
must be charged separately. A ranker that stores the quadratic
block index must also pay for its offsets and entries. The
bit result does not imply an overall space reduction.

The optional input is the [independent horizon census](https://github.com/odysa/triplelight/blob/8cfdb35137b5b4d29f0068c461f135c36f57e709/docs/vldb/role-horizon.md).
That earlier direct-answer model allows forgetting which minimum
probes would occur next. Here the next comparison path remains
observable, including after nonminimum arrivals. Use the 46 inputs,
two path forms, two directions and two key families once each.
Raw uses literal owners. Group uses all members of each class in
the abstract stream for attainability. A more restricted projected
reader can have fewer reachable states.

| Orders | Axes | Metered fits 32 bits | Meter costs extra bits | Largest truth / metered bits | Template sum in bytes |
|---|---:|---:|---:|---:|---:|
| Group | 184 | 176 | 134 | 135 / 204 | 66,544 |
| Raw | 184 | 168 | 136 | 138 / 209 | 91,352 |

The sums price distinct **occurrences** of orders, with no sharing
between rows of the census. The largest template for an axis at
most 128 ranks is 3,088 bytes. Eight raw axes exceed that limit
and cost 3,161 bytes apiece. This supplements the width forecast
without changing the wide worker fallback.

[History enumeration](role_cutless_verify.py) independently tests
all 292 interleavings through three ordered owners each with two
delayed aliases. It chooses completed and current owners, inserts
unrelated minima, and checks prefixes, end results, probes,
distinguishing observations and code round trips. It covers
19,536 truth and 30,397 metered states. [Separate checks](test_role_cutless.py)
include mixed one- and two-literal owners, selected minima,
random larger alphabets, sharpness and out-of-range codes.

```sh
python3 -B -m unittest docs.vldb.test_role_cutless
python3 -B -m docs.vldb.role_cutless_verify
git show 8cfdb35137b5b4d29f0068c461f135c36f57e709:bench/results/role-prefix-panels/horizon.json > "$OUT/horizon.json"
python3 -B -m docs.vldb.role_cutless_count "$OUT/horizon.json"
```
