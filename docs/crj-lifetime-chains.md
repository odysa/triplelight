# Peak scheduling by chains of terminal requests

A sparse ordered product may have an arbitrarily large gap between a
good order and a poor one. A useful parameter is the number `k` of
chains needed to cover its **distinct last requests**. Other requests
may be arbitrarily parallel. Given such a cover, the following peak
bounds are sharp for the stated information models, even when the
input must be fixed before a randomized policy starts.

| Information before commitment | Upper bound | Sharp uniform factor |
| --- | ---: | ---: |
| Purchases and refunds only after commitment | `k OPT + (k−1) Δ` | `2k−1` |
| A purchase quote on each new queue head | `k OPT` | `k` |
| Quotes rounded down by at most `ε OPT`, `0≤ε≤1` | `(k+(k−1)ε) OPT` | `k+(k−1)ε` |

Here `Δ≤OPT` is the largest simultaneous new payment on the online
history. One chain needs no price information for an optimum. **Two
chains also give an exact sparse offline algorithm** by reusing the
[Monge sweep](crj-lifetime-shared.md). In particular, a missing final
corner with all other last-row and last-column cells present still
admits a factor two with quotes, with no virtual dummy payments or
delayed physical refunds.

For an arbitrary [partial matching of omissions](crj-lifetime-holes.md),
at most two extra terminal events need separate handling. An exact
offline budget test then depends only on the charged records once
the omissions and incidences have been indexed.

```mermaid
flowchart LR
    subgraph Before
        A[Sparse support] --> B[Virtual dense grid]
        B --> C[Defer refunds for missing cells]
    end
    subgraph After
        D[Real requests and predecessor edges] --> E[Chain terminal ranks]
        E --> F[Ordered queues of real requests]
        F --> G[Charge one queue and consume once]
        E --> H[Two-chain offline price sweep]
        H --> I[Expand an optimal order]
    end
```

## Public order and charges

The input is a finite acyclic precedence graph with `N` request
events and `M` arcs. For a sparse product keep the real cells and
connect consecutive partners in every row and column. A schedule is
any topological order. A terminal is an event at which one or more
clocks finish. Count coincident endings once. Every event must precede
or equal at least one terminal. This is automatic on the product.

A supplied partition splits the distinct terminal events into `k`
nonempty chains. Within a chain each terminal must reach its successor
in the graph. Different chains may have cross-precedences. Minimizing
the chain count is separate from using or checking the partition.
The [terminal cover routine](crj-lifetime-cover.md) finds a minimum
partition and a matching lower-bound certificate on the request DAG.

Use the [shared-object pricing model](crj-lifetime-shared.md#scope)
with terminal events in place of owner names. Each object has a fixed
positive size, a nonempty set of triggers, a nonempty set of owner
terminals and a fixed residue between zero and its size. Its first
trigger buys it. Its last owner refunds the excess over the residue.
Every trigger must reach at least one owner, allowing equality. This
ensures the entire object is still present when each trigger runs,
including the last one. **Bill all new purchases before making any
refunds at the same event.** The realized graph, triggers, ownership,
sizes and residues are immutable for all comparator orders.

The scheduler knows the graph, terminals and partition. After a
commitment it sees paid object tokens with their prices and refunds
identified by token. It receives no advance list of ownership,
incidence, purchases or incoming refunds. A quote, when available,
reports the total new payment for a candidate if served immediately.
It does not expose object identities or names of owners.

## Queue construction

For each chain `i` of length `s_i` compute `a_i(v)`, the zero-based
position of its first terminal reachable from event `v`. Use `s_i`
if none is reachable. Initialize each terminal at its rank and take
minimum ranks over successors in reverse topological order. At a
terminal of rank `j` the minimum over **proper** successors must be
`j+1`, including the sentinel when last. This both verifies the
chain and computes the ranks. To verify trigger safety offline,
compare these ranks to each object's maximum owner index per chain.

Queue `i` contains exactly the events with `a_i(v)<s_i`. Bucket them
by increasing rank and keep a fixed topological order within each
bucket. A predecessor of a queued event has no greater rank and is
earlier in the same queue. Therefore every first unserved event of a
queue is available. It reaches the first unfinished terminal of that
chain. For this last statement, earlier terminal buckets have all
been consumed, and the first unfinished terminal is itself in the
queue. A queue empties exactly when its last terminal has finished.
Every event occurs in at least one queue.

## Online policy and proof

On selecting queue `i`, serve its first unserved event once, marking it
consumed everywhere. Tag all its new objects with `i`. The account
`A_i` holds their current total, including any permanent residues.
A later refund reduces the original account even if the associated
queue has since emptied. Initially every account is zero.

At each decision minimize `A_i + p_i` among nonempty queues. Use
`p_i=0` without quotes. Otherwise ask for a price the first time the
current event becomes head **on this queue**, and reuse it until
the event is served. Ties can be arbitrary. If the same event later
heads another queue, that queue can ask for a fresh price.

**Witness account.** Fix an optimal comparator. Among the terminals
unfinished online just before this step, find the first one to
complete in the comparator. Let its chain be `i` and inspect its
offline pre-refund instant. Every trigger used to charge account `i`
reaches this terminal. Indeed the paid event was a head on this
chain in an earlier or the same terminal bucket. All those objects
are therefore purchased offline by that instant. An object still
having an unfinished owner online cannot already have lost it in
the comparator. For a fully refunded object any residue remains.
Hence `A_i≤OPT`.

This holds also **just after the chosen payment but before its
refunds** with the same witness. Any new account-`i` purchases were
made at its own head, which reaches the witness terminal. Safety
ensures each such object still has an owner at that instant. If a
different queue was selected, account `i` does not grow.

**A stale quote.** Write `q_i` for the exact new cost at the time
the current head on queue `i` was first quoted. The comparator
witness just used actually covers

```text
A_i + q_i ≤ OPT
```

on the pre-step accounts. Every quoted object has the head as a
trigger, hence is bought by the witness terminal. Since that head
is still unserved, at least one owner is unfinished online. Every
object bought online in the meantime is tagged to some *other*
queue. A purchase from queue `i` would have consumed its head.
Thus the quoted and account amounts are disjoint. This explains
why the proof allows overlapping trigger sets and never needs an
in-place price update.

**Summing the accounts.** With exact quotes the chosen score is at
most `OPT` and the new purchase cannot exceed its stored quote.
If estimated quotes differ from exact ones by errors of range at most
`η` across the current heads, the chosen **exact** score is at most
`OPT+η`. In particular a common shift cancels, and rounding down by
at most `η` suffices. Without prices the least account is at most
`OPT` before growing, so use `η=Δ` instead. Each purchase simultaneous
at any one online event must be present at full size when that
event executes offline, giving `Δ≤OPT`.

An account can grow only when selected. All `k` accounts thus remain
at most `OPT+η`. At each pre-refund instant the witness account
costs at most `OPT`. Adding gives the claimed `k OPT + (k−1)η`.
There is no requirement that the competing accounts coexist in the
offline schedule, or that the charges be independent.

**Work.** Given the cover and topological order,
[the implementation](../bench/vldb/crj/rectangle_proof/lifetime_chains.py)
uses `O(k(N+M))` construction work. The `k` rank tables and queues
use `O(kN)` words. Lazy removal scans each entry once. Choosing among
heads takes `O(k)` per event. With `p` total trigger and owner
incidences, a manager with direct event lists and indexed tokens
processes activations and refunds in `O(p)` work, or `O(kp)` with
quotes. Each event is quoted at most once per queue containing it,
so at most `kN` quotes and `k` membership tests per trigger incidence
beyond delivery. The manager uses `O(N+p)` words. These are algorithmic
counts, excluding computation of the actual price data. If quoting
requires speculative search, its cost must be included separately.

## Sharp examples on sparse partner demands

Take `k` unrelated rows. Row `i` has just two requests `P_i,Q_i`
in that order, each on a distinct private column. Every cell is a
column terminal. There are `k` terminal chains and the `P_i` form an
antichain of size `k`. The product, terminal lists and all partner
orders are public. Fix a hidden row `h`. Use no residues.

* Each `P_i` costs one. Its ticket is owned by its private column and
  the private column of `Q_h`.
* Each `Q_i` for `i≠h` costs `ε` and has the same ownership convention
  with its own column and the one at `Q_h`. Omit zero-price tickets.
  The event `Q_h` is free.

Every ticket has a single trigger and just two owners. Even the axis
of the owners is the same throughout. The overlap is deliberately
high at one hidden column. Serving row `h` first and then other rows
in order costs one. Each other ticket is bought and refunded at its
own event, after the common owner is gone. No order can improve on
one because the first purchases are billed before refunds.

Quote one on every `P_i` and zero on every `Q_i`. These quotes are
truthful at `ε=0` and understate by at most `ε` generally. Simulate
any deterministic policy until the last `Q_i` with all earlier
`Q_i` paying `ε` and no refunds. Choose that last index as `h`.
All earlier payments, quotes and lack of refunds now agree with the
one fixed instance. Before the hidden completion, every `P_i` has
occurred and so has every other `Q_i`, with all payments still live.
Thus the peak is `k+(k−1)ε`. Use `ε=1` and remove the quotes for
the blind bound. These are lower bounds against arbitrary topological
schedules.

**Randomization.** Serialize `g` copies using real zero-price
partners. After its two requests each row visits a common collector
column in row order. A fresh gate row then visits that column followed
by one fresh distributor column for each row of the next block. Each
next row starts with its own distributor visit. Use increasing block
numbers for rows and for the corresponding columns, placing distributor
columns before the receiving private columns and collector columns
after them. Omit the first distribution and final collection.
All previous tasks precede the next block's private requests.

The width remains `k`. Use row position within a block to put all
ordinary terminal events onto `k` chains. Each position precedes its
counterpart in the next block through collection and distribution.
Place gate terminals on the chain for the last row position, which
starts the next block at the last distributor. Private first requests
within one block remain incomparable. Both a cheap and an expensive
row permutation can be realized by finishing the incoming gate first,
visiting the rows' private sequences, then collecting in row order.

Choose independent uniform hidden indices on the blocks and fix any
random tape for the learner. Conditional on earlier blocks the
no-refund simulation identifies a last hidden index with probability
`1/k`. With probability at least `1−(1−1/k)^g` at least one block
therefore attains the full adverse peak. The optimum is one on every
instance since tickets do not cross block boundaries. Averaging over
the inputs and then over the tape shows that some fixed input has
expected peak at least

```text
1 + (k+(k−1)ε−1) (1−(1−1/k)^g) .
```

This tends to the stated upper bound. All charges can be scaled to
integers for rational `ε`. The obstruction uses shared ownership by
a foreign terminal. The [forest result](crj-lifetime-tree.md) gives
different bounds when each clock holds only its own charges.

## Exact sparse solution for two chains

Take `m,n` terminals on the two chains. For each event `v` use its
pair of earliest reachable ranks `(a(v),b(v))`. For each object take
the minimum of the first and second ranks over its triggers, and the
maximum owner rank on each chain. An absent owner gets `−1`. At
prefix lengths `i,j` the mandatory purchases are exactly those with
a trigger reaching one of the included terminals, and the mandatory
refunds are those with every owner included.

Add a final formal completion on each chain after all events.
The sentinels `m,n` now denote those completions. This gives a legal
[shared allocation grid](crj-lifetime-shared.md#release-prices) of
dimensions `m+1,n+1`. Every trigger reaches an owner, so its mapped
coordinates satisfy the grid's trigger test. A coincidence of ranks
between different events needs no separation. The mapped cells are
just descriptions of mandatory strips. They need not contain real
requests.

The optimum over grid words equals the optimum on the original DAG.

* Read any actual order in its terminal order, with the two formal
  completions appended. At each terminal, every trigger forced by
  the **new** prefix has been served. Every refund already taken
  belongs to the **old** prefix just before this step. Therefore
  the trial price on the word is no larger than the actual peak.
  This includes simultaneous purchases and refunds.
* Conversely, read a word. At a move on one chain, execute the
  as-yet unserved predecessors of its requested terminal, including
  that terminal itself, in topological order. A formal completion
  executes all remaining real events. No price outside the enlarged
  prefix is bought. All previous refunds are available and any
  additional physical retirements help. Thus the entire batch stays
  within the word's pre-refund trial. Cross-chain precedence can
  cause an early physical completion. A later empty move then costs
  nothing to execute.

No enumeration of `mn` cells is required. Rank construction and
mapping use `O(N+M+p)` work and words. With `q` objects, the previous
sweep decides a given budget in `O(n+(m+q) log(2+n))` time and
`O(n)` temporary words. Integer binary search up to the total charge
then finds the optimum. Expanding a word scans the buckets once in
`O(N)` work. The equivalence proves the peak and provides a feasible
order. Formal release letters need not record the actual order of
all physical retirements.

**Missing identity corner.** Suppose the row and column axes each
have at least two positions. Every last-row and last-column request
except their missing intersection is present. Arbitrary interior
holes are allowed. The nonfinal row terminals form one chain along
the last column. The nonfinal column terminals form the other along
the last row. The two remaining clock endings coincide with the ends
of those chains. Thus no third chain is needed. This covers a
sorted literal identity omission with equal maxima. It allows the
offline algorithm above and a quoted online factor two. Compare the
[discounted rule](crj-lifetime-identities.md), which uses different
information and assumes private endpoint charges.

This difference is material even for exact prices. Suppose only
the last row and last column buy unit private tickets, each at its
own last real request with no residue. The actual peak is one on
every order. Postponing both refunds to a virtual lower-right corner
forces those two fees to coexist.

## Checks

Regenerate the [receipt](../bench/results/crj-rectangle-proof/lifetime-chains.json)
with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_chains_cases
```

The [literal comparator](../bench/vldb/crj/rectangle_proof/lifetime_chains_checks.py)
enumerates legal physical orders and prices intervals by first trigger
and last actual owner. It tests every nonempty subset of a `3×3`
support, and every forward graph on one through four labeled events
with every terminal subset containing all sinks. On each template
it finds a minimum partition by enumeration and draws three fixed-seed shared
profiles. The checks cover blind scheduling, exact prices and
rounding down to multiples of three. The two-chain cases include
splitting a single chain when there are two or more terminals.

| Templates | Count | Physical orders priced | Online events | Exact word expansions |
| --- | ---: | ---: | ---: | ---: |
| Sparse supports | 511 | 8,631 | 20,736 | 1,239 |
| General graphs | 340 | 3,579 | 11,970 | 855 |

There were 5,958 checks of a stale price including activation by a
different account. The
[sharpness controls](../bench/vldb/crj/rectangle_proof/lifetime_chains_cases.py)
cover 13,085 order and price combinations through width four,
300 three-block assignments and three larger instances through
width 64. The single-block runs test five prices between zero and
the full unit. The larger instances check both attainable extremes.

A conditional transfer uses the [nominal fees](crj-lifetime-matching.md)
of 2,192 for each clock on its first actual partner and 5,440 shared
between both endpoints of `(i,(i+1) mod n)` at that request.
All residues are zero. Keep either all off-diagonal cells, or only
the two cyclic neighbors of each row plus the last row and column,
omitting all identities. Charges are illustrative. There are no
timing measurements or claims of physical aliasing.

| Support | Events | Exact optimum | Blind | Quoted | Quote calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| All off-diagonal, 4 | 12 | 24,032 | 29,472 | 26,224 | 13 |
| All off-diagonal, 8 | 56 | 41,568 | 47,008 | 43,760 | 61 |
| All off-diagonal, 32 | 992 | 146,784 | 152,224 | 148,976 | 1,021 |
| Cyclic neighbors, 32 | 122 | 21,840 | 29,472 | 21,840 | 151 |
| Cyclic neighbors, 8,192 | 32,762 | 21,840 | 29,472 | 21,840 | 40,951 |

The last case uses 49,142 queue entries and 24,576 trigger records.
Computing the quotes visits 40,954 trigger records beyond normal
delivery. Queue-local quotes can outnumber physical requests.
