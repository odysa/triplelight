# Retire the traversal at the last list end

A fixed product can require an exhausted root more than once.
The remaining work for that root is to answer direct tests.
Retaining the completed traversal until the final test wastes
space. Giving each cursor a separately allocated body also costs
a pointer while that body is active. We price both effects
before deciding whether to box it.

```mermaid
flowchart LR
  subgraph Before
    M[Endpoint map] --> C[Register and traversal]
    C --> F[Final use]
  end
  subgraph After
    T[Endpoint map] --> D[Register and optional pointer]
    D --> A[Active traversal]
    A --> E[Final list end]
    E --> U[Release discovery and traversal]
    D --> R[Later direct tests]
  end
```

## When the full traversal can disappear

Take the [selected demand](role-guard-forecast.md) with the
[borrowed list cut](role-front.md), or the same demand with
[direction in the map](role-sides-replay.md). Both axes have
at most 128 owners, counting a possible absent class. This
width restriction selects the two-mask register. It has one
permanent positive owner bit and one temporary deadline bit
per opposite owner. For an issued owner, the temporary bit postpones
direct credit until the active ordered list reaches the requested
literal. For an unissued owner it tracks search progress.
Every list end settles all its temporary bits.

Use forward, reverse, or lockstep paired delivery, including
literal meetings. Preserve all positive-weight occurrences in
the chosen order, any promoted representatives and every
nonidentity test. Leave free diagonal mass and the unique
nonidentity payment per pair of owners unchanged. Do not defer
opening, prepay rows or trim requests by remaining support.

**Claim.** After a cursor delivers its final list end and
empties its FIFO, keep only its permanent register and a closed
tag. The opposite side can still owe its last paired step.

The final list end is a charged event. It clears temporary
bits and supplies no positive literal. Thus every future test
of this cursor gets a final answer using its permanent bits.
This includes a later request for a nonleader alias of an
already reached owner. Such a test can demand a different
literal without changing the answer. A plus cycle requires a
positive arrival even when the two endpoints agree. A seed
alone never sets that bit.

In a paid pair, advance both sides even if the first step
closes its cursor. The direct checks now use permanent evidence
on each closed side. If either succeeds the pivot is true.
Otherwise exhaustion determines the answer before comparing
positive arrival sets. Hence this last step needs no discovery
membership from a closed side. At any subsequent pivot,
a consulted closed side supplies the direct verdict before
testing literal intersections. A skipped side is unchanged.
Induction preserves every paid event, its direction, the
decision and its weight. A folded suffix consults the surviving
permanent positives as before. Release those only at final use.

Do not infer closure from the last emitted alias, an empty
pending heap or a temporarily empty FIFO while a list is still
open. An end in a nonempty FIFO must retain discovery to
suppress future repeats. A refusal during delivery leaves the
pivot unfinished. Its partial result cannot be credited. Any
retry counted by this model starts from the original inputs.

## Occupancy and capacity

For the pinned 64-bit build let $H$ be 8, 16 or 32 register
bytes through widths 32, 64 or 128 respectively. A map key
costs 16 bytes and a live traversal core costs 336. At a cut
with $p$ present roots and $c$ closed roots, the two occupied
payloads in bytes are

$$U=(352+H)p,\qquad V=(24+H)p+336(p-c).$$

This excludes child buffers and allocator overhead. Boxing
saves strictly when $p<42c$. With no closures it adds eight
bytes per active key. Including keys, the worst multiplicative
increase for the occupied map payload is $1+8/360$, attained
when width is at most 32 and no root closes. The same upper
bound holds on separate maxima because it holds at every
common cut.

An exact strict improvement test uses the old peak $U^*$
and every observed cut $t$. Let $s_t=U^*-U_t$. The new
peak is smaller precisely when
$8p_t-336c_t<s_t$ for every cut, assuming at least one
cursor opened. Decreasing the old maximizing cut alone is
insufficient if an earlier near-tie has no closed root.
To include occupied discovery tables, recompute the old peak
with those tables and subtract their released bytes on the left.
Each closed root accounts for at least one old seed key, giving
at least 16 more bytes per closed root in this model.

For $C$ map slots at the same cut the difference is
$8C-336(C-p+c)$. A nonfull map can benefit before any root
closes. One key in three slots increases occupied payload by
eight while reducing this capacity estimate by 648. Counting
the old slots again during transfer charges the two slot
widths for both arrays but the live boxed cores only once.
These are slot prices. They do not include control bytes,
allocator rounding, unused raw buckets or unrelated query
memory.

## What the forecast tests

The [meter](role_terminal_meter.rs) follows the previous
[guard](role-guard-forecast.md), [suffix replay](role_fold.rs)
and [live prices](role_trail_meter.rs). It reads raw triples and
the factor occurrences. It does not call the measured reader.
The original records, table prices and direct-guard traffic must
all match the previous ledgers before adding a new price.
Expiration occurs only after a final end. Until then the old and
new bills coincide on discovery. Exposed but undelivered aliases
still contribute to the earlier cut. The two original projection
orders share event histories but retain distinct queue peaks for
Marks and Stream.

### Reading the ledger

* `ends` counts cursors reaching exhaustion, including a closure
  before immediate retirement. `present`, `active` and `closed`
  are three separate maxima. The last counts present entries
  whose traversal has been released. The maximum of one count
  need not occur at either other maximum.
* `records_returned` sums released discovery keys and stored
  positive literals over all closures. This includes the root.
  The queue and list have already emptied. `refundable` is the
  largest number of such records held by simultaneously present
  closed entries in the original schedule. One cursor record
  and a logical record per supported direct owner remain.
* `occupied` and `usable` report the two discovery table peaks
  after refunds. `aligned` and `reserved` include the active and
  closed direct headers at those simultaneous cuts. The decoder
  adds the fixed selection and considers temporary growth during
  setup separately. A setup peak cannot disappear through an
  earlier cursor release.
* `stored` and `boxed` compare key plus cursor payload and exclude
  all child tables. `old_with_tables` and `with_tables` add those
  tables back at the same cut, counting the register inside the
  cursor just once. Decoding adds selection. These are sums of
  occupied slots, independent of bucket counts.
* `stored_slots` and `boxed_slots` use the separate largest
  reservations of the two endpoint maps reached so far. We
  model 3, 7, 14, 28 and subsequent doublings, keeping slots
  through retirement. The `growth` variants price both arrays
  at a map expansion. The `with_slots` variants add discovery
  capacity at the same cut but exclude temporary map transfers.
  These estimates assume idealized growth without tombstones.
  A deployment can report its own capacities separately.

Control widths over 128 retain the hash fallback and pay 424
bytes per key and cursor pair. The boxed price then equals
the control and the release counts are zero apart from `ends`.
The four arms cover Forward, Reverse, Paired and Meeting.
The [completion products](role-terminal-cases.md) have a separate
denominator and a separate registration.

### Checks before measuring

A first development version considered only search cuts.
It violated the prior record bound on 138 trials because setup
uses scratch while forming star diagonals, sometimes before any
search opens. The meter now starts with the same setup peak
as its control. It includes that cost even on identity-only
products. The change raised 150 forecast record peaks. All other
forecast fields matched the earlier run. Every replay checks both directions of the record
bound. The new peak cannot exceed the old one, and the old
peak cannot exceed the new peak plus the largest simultaneous
refundable record count.

```sh
python3 -B -m docs.vldb.role_terminal "$SNAPSHOT_ROOT" > terminal.json
cmp terminal.json bench/results/role-prefix-panels/terminal.json
python3 -B -m docs.vldb.role_terminal
python3 -B -m unittest docs.vldb.test_role_terminal docs.vldb.test_role_terminal_cases
```

The first command needs the original registered row streams
under the [panel paths](role_guard_prices.py) and a Rust compiler.
The other checks use the committed packet and earlier ledgers
without accessing the graphs.

## Pre-run contrasts

Each total sums separately attained per-query peaks. Count a
win or a loss only against the same query and a fixed accounting
rule. The ordinary panel contains 1,248 attempts. Of the 960
additional attempts 48 open no cursor and 16 use the unchanged
wide fallback.

| Peak measure | Ordinary old | Ordinary release | Lower | Higher | Additional old | Additional release | Lower | Higher |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Logical records | 30,661,254 | 30,643,584 | 464 | 0 | 3,551,585 | 2,366,721 | 70 | 0 |
| Occupied discovery, register and selection | 310,282,544 | 310,054,544 | 500 | 0 | 37,760,760 | 21,933,272 | 93 | 0 |
| Occupied key and cursor | 2,315,520 | 1,426,240 | 368 | 880 | 5,682,296 | 3,725,152 | 93 | 803 |
| Occupied key, cursor, discovery and selection | 312,541,680 | 311,419,952 | 380 | 828 | 43,016,920 | 25,232,200 | 93 | 803 |
| Corresponding reserved capacity | 446,200,192 | 442,992,896 | 1,248 | 0 | 73,228,400 | 40,141,856 | 896 | 0 |

Only the first row counts records. Other rows use bytes under
their stated model. Releasing the core is monotone on discovery.
The permanent pointer causes **828 larger occupied peaks** after
including selection, keys and cursors in the ordinary panel.
The idealized capacity comparison instead favors boxing on every
active narrow trial. No prediction here concerns latency or
resident memory.

All record savings occur in two-sided traversals. In the
ordinary panel, Paired improves on 224 of 312 trials and
Meeting on 240 of 312. A single one-way root with no promoted
outer alias runs to completion before the next one begins.
Dropping its evidence at the final end cannot erase a peak
already charged during that traversal. Such a job can still
gain on reserved slot capacity because unused slots become
smaller.
