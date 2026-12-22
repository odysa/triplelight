# Auditing the rank and chronology experiments

The [packed register](role-popcount.md) changes the charge at which
an exhausted row can fold its remaining selected slots. Skipping
[nonleaders](role-leaders.md) changes a lookup on each positive
delivery. A separate [chronology experiment](role-overlap.md)
changes which literal is tried first on a resumed meeting test.
The switches act at different points in the same traversal.

```text
Before   raw SPO -> selected search -> fold decisions -> terminal totals
After    same SPO -> first-hit census --------> mask and leader prices
                  -> all hit-rank positions -> paired chronology prices
                  -> final distinct sets ---> expected history appends
                  -> live sets at every cut -> joint record and byte peaks
         same inputs -> compressed reader -> receipts -> compare by request
```

## Inputs and comparisons

Following the [registration](https://github.com/odysa/triplelight/blob/95f4610834f81b49f489eb0250aff9459f6d56e6/docs/vldb/role-chronology.md),
cross the same 26 ordinary and 20 additional weighted products with
plus and star. The [checker](role_rank_native.py) verifies the
compressed image and demand digests against the earlier guards,
requires explicit active-graph evidence on identities and checks
every request and job against its selected panel. An ordinary
source term and a promoted source may share one cursor. Their
positions within the product and the unique paying target of
each cell remain significant.

* Mask and Leaders each run Forward, Reverse, Paired and Meeting
  in six projections. These are 2,208 requests each. Compare
  every fold charge including capacity and every masked alias.
  Usable capacity for the packed fold is the reached population.
  The wide fallback uses the combined hash policy.
* Combined and Leaders each rerun Meeting in the two deterministic
  directions. Every one of these four arms has 552 requests.
  Compare every resumed probe and hit total for the smaller side.
  Fresh probes must be unchanged. For the unordered arms only
  demand that the sum of calls lie in the rank envelope. Requiring
  exact equality across separately seeded tables is invalid.

These counts include every empty and zero-charge schedule. They
give 6,624 requests across the six arms. The number of paid
arrivals and list ends, the start counts, the event-free reuses
after folding, direct charges and the final weighted mass are
independently valued for each request. Equal aggregate event totals
do not establish the entire sequence of delivered literals.

## Memory units

Mask charges the same logical record per reached demand class
as the narrow first-hit map. Its two 128-bit masks, final ID and
padding take 48 bytes per active cursor on the measured target.
The map version reports 16 bytes of clock state and separately
charges the generation payload in the discovery tables. A request
with no started cursor reports zero extra cursor bytes. Both
accounting systems exclude allocator and runtime overheads.

Chronology retains a literal set and an additional ordered sequence.
An insertion changes both. On the registered worker, an enum with
two distinct vector variants occupies 32 bytes per vector header
on this target. The vector elements occupy eight bytes each.
The independent [pending observer](role-threshold.md) counts all
first appends by summing the terminal positive-set sizes with
retirement disabled. Guarded last-use retirement cannot lead to a
second activation. Thus the totals agree even though the final
live bytes can differ. The earlier rank journal prices the high
water marks of occupied words, usable capacity, transient payload
during growth, simultaneous headers and the copy bound. Actual
reallocation may extend in place.

Let $B$ be the independently predicted logical record peak
without the additional sequences and $H$ the maximum number of
live vector words. Adding one record per live word places the new
peak in $[B,B+H]$. The maxima need not be simultaneous. In paired
controls the audit also checks that
the extra occupied and usable table bytes never exceed their
respective independent history peaks. Comparing the two orders
holds every reported field other than the order and the two probe
counts fixed, after excluding three clocks. The checker treats
peak tables, selected-product vectors, headers and temporary
growing vectors as separate measurements. Adding them does not
give resident memory.

## Joint peaks

An additional [observer](role_trail_meter.rs) computes the exact
joint logical and payload peaks. Its [prices](../../bench/results/role-prefix-panels/trail.json)
are a separate derivation added after the original registration.
They use the original snapshots, demand packets, selected search
and cursor accounting. The observer reads no compressed image,
native search trace, allocation counters or endpoint times.

For each live cursor, let $s$ count visited continuation keys
including the seed, $l$ distinct positive literals, and $d$
demanded direct owners first reached. Registering an alias never
adds an owner. A positive return to the seed can add a literal.
All three sets grow until the cursor retires. The existing
[record observer](role_fold_meter.rs) prices $d$ under the
narrow policy. Both ordered modes add $l$ records at the same
cut. Demand setup, temporary row expansion, queue changes,
forward release at last use, and all retained reverse cursors
contribute to the maximum. An exhausted row's aggregate suffix
cannot advance any cursor, so the original explicit sequence
suffices. Across the 552 Meeting configurations the replay
finds 56 cases with a strict gap below $B+H$.

In the release layout, one visited key and one map entry each use
16 bytes. A literal and its optional duplicate in a vector each
use eight. Set $d'=d$ in the direct-map arm and zero under a
packed mask, whose payload is already charged in the cursor.
Set $h=l$ for either ordered scan and zero for the unordered scan.
The observed table model at a cut is the sum over live cursors of

$$
16(s+d')+8(l+h).
$$

For usable payload, replace $s,d',l$ by the measured append-only
hash capacity curve $C$ and $h$ by the vector capacity $V$.
Both capacities vanish at zero. For $1\le n\le3$, $C(n)=3$.
Above that $C(n)$ rounds up to a member of $7,14,28,\ldots$.
The vector rounds positive counts up to $4,8,16,\ldots$.
On a growth, charge the old vector allocation alongside the
new table capacity. Do this before taking the maximum. Neither
replaced hash buckets nor allocator internals enter this model.
Cursor headers and masks remain separate from table storage.
These formulas assume the measured layout and growth rules.

Independently replay the selection buffer. On first encounter of
a factor class, append a 24-byte group and a 16-byte candidate.
On star append one additional candidate only on the first distinct
sibling, even if the sibling is never promoted. Each shore has
independently growing buffers. Account for one prior buffer at
each growth. Call the resulting high water mark $A$ and final
capacity $C'$. If $k$ cursors are at most simultaneously live,
the peak additional selection payload is
$\max(A,C'+kW)$, where $W$ is 16 for a map or 48 for a mask.
Indeed all buffer growth precedes any active cursor. A separately
retiring Reverse search holds at most one root by finishing each
column class with exactly its original request subsequence.

The [independent replay](role_trail.py) advances both directions
one event at a time on a second cursor and checks its exhaustion,
literal count, visited count and direct decisions against the
first cursor. The [receipt checker](role_rank_native.py) demands
exact record, selection, occupied and usable prices for every
schedule, plus the transient table payload for ordered arms.
Every unordered run must have the registered logical peak. The
verifier keeps the original interval test as a separate check.

## Replaying a complete release

```sh
python3 -B -m unittest docs.vldb.test_role_rank_native
python3 -B -m docs.vldb.role_trail
python3 -B -m docs.vldb.role_trail "$ROW_ROOT" > trail.json
cmp trail.json bench/results/role-prefix-panels/trail.json
python3 -B -m docs.vldb.role_rank_native "$ARCHIVE" --manifest "$INDEX_SHA256"
```

The optional live mode reads a private copy of a partially
transferred campaign with `--partial`. It requires the worker
binary and drivers, verifies every completed attempt available
there, and reports an incomplete experiment even if all expected
trials have appeared. The public mode checks the compressed
inventory and allows no missing rows.

## Measured tradeoffs

All 6,624 trials from the [measured revision](https://github.com/odysa/triplelight/commit/eec45222a686a01d05a115c5eaa3a888908fd7d0)
passed the independent [audit](../../bench/results/role-prefix-panels/rank-audit.json).
Use `ARCHIVE=bench/results/role-recovery-v10` and
`INDEX_SHA256=e0b3859359522f631191c78e77fa2450f079b1b67b4743241ce63f3b27f0de52`
for the complete command above.

On 552 matched oldest-first Meeting runs, Leaders reduced occupied
discovery-table peaks in 488 and increased the selection component
peak in 536. All 488 table reductions coincided with higher selection
peaks. The component maxima can occur at different times. Subtracting
them would give an invalid estimate of net memory savings. Pair visits
fell by 176 over 35 runs and stayed constant on 517.

On the 312 ordinary Meeting runs, reversing the witness list reduced
total probes from 4,933,388 to 4,502,968 under either representation.
Each direction won 24 times and 264 runs tied. All 240 supplemental
comparisons tied. This is a skew-sensitive aggregate saving. It gives
no per-query dominance or wall-time guarantee. Search schedules and
weighted answers passed the same exact checks in both directions.
