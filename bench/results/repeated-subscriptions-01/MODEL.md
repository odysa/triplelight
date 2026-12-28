# Replaying one subscription under changing answers

## Inputs and scope

We reconstructed positive-length dependency reachability over 24 public
Cargo lockfile snapshots, six per project. The 20 adjacent changes give
one removal roster and one addition roster each. These are emulated
reviews related to the [dependency history experiments](../dependency-history-01/).
The four projects here use a subset of the histories. The questions come
from the graph changes themselves. All claims of independence from answer
values are **conditional on a fixed roster**. No production traffic was
sampled.

Each file has one record per roster in the same order, ten each for uv,
deno, rust and rg. Line one is roster zero. IDs are dense and local to a
roster. The graph-side export inventory had SHA-256
`e434c82ab83d4dcc7c9efc7c966401afe9dcb314096a00eb00d349542be86574`.
The released inputs suffice for the scheduling study. They omit graph IRIs,
the individual upstream queries and the engine logs.

- [Subscriptions](subscriptions.jsonl) list a row count, a column count
  (`width`), an event sequence of column IDs and the sizes of consecutive
  batches. Expand each event to every row in order. A repeated event gets
  all its own outputs. Batches may split an event.
- [Answer tables](tables.jsonl) contain the two full rectangles as old and
  new hexadecimal word strings. Pack rows vertically in groups of 64 and
  enumerate columns inside each group. Row zero is the low bit. Each word
  has 16 digits, with unused high bits zero. A change in any bit invalidates
  the entire word.
- [Single-edition plans](reset.jsonl) and [two-edition plans](carry.jsonl)
  contain selected retention intervals and integer lower bounds. The
  [verifier](certificates.py) regenerates the eligible intervals. It has
  no dependency on the solver.

The source export checked 320 whole-roster and 4,736 held slice results
including four equivalent formulations. The independent held slices cover
the old removal and new addition rosters. Counterpart slices derive from
the other whole-roster answer split in the same order. This replay checks
the scheduling and output logic against both tables. Its scope excludes
an independent SPARQL evaluation of the source histories.

Each edition has 18,108 events, 1,202,053 ordered Boolean occurrences,
442,307 distinct cells summed across rosters and 2,368 batches. Coalesce
equal word requests within a batch in first-occurrence order. There are
24,496 distinct batch-word requests per edition. The paired tables
differ in 7,410 words. The positive totals including repeated occurrences
are 350,043 and 355,695. Output checks include zeros and order.

## Charges

The word grid has height `h = ceil(rows/64)` and width `w`. Each request
asks for one word. An empty cache has K slots, each holding one word.
Use K = 64 throughout the history replay. A hit is free. Serving misses
can use a singleton for 2, any full row for w + 1, or any full column
for h + 1. Minimize their combined cost per batch. For each of at most
four choices of rows here, a column with n remaining requests costs
`min(2n, h + 1)`. This is exact because columns share no remaining
request. The tariffs model access to blocks of answers. They do not
predict how many edges a graph traversal will visit.

After service, keeping a hit is free. Admitting a requested miss costs
one write regardless of which offer served it. Every retained clean word
costs one at the update. Dirty words cannot cross. Eviction and final
disposal are free. No prefetch or within-edition invalidation occurs.
All reads precede writes in a batch, so a last hit can release a slot
for an install listed earlier in the same batch. The
[online reservation study](../shared-scan-rentals-01/) charges a separate
build price and uses a different information model.

## Exact cost

Number distinct requests in order from zero. Draw an interval from request
i to the next request j for the same word, omitting forbidden crossings.
Its occupied cuts run from batch(i) through batch(j) − 1. It costs fee
f = 1 if it crosses the edition boundary and 0 otherwise. Any retained
word evicted before its next use can instead be dropped immediately.
Thus these intervals suffice.

The model has binary variables for intervals, singleton and joint offers
and writes. It minimizes the sum of their prices. Let in and out denote
the incoming and outgoing interval variables at a request, zero if absent.

1. At each request, in plus incident service offers must be at least one.
2. At each request with an outgoing interval, in plus a write must cover out.
3. On each cut the sum of spanning intervals is at most K.

Every legal schedule yields these constraints after removing unused stays.
Conversely, pay for a write exactly when a selected stay starts without
an incoming hit. Serve misses jointly and reuse slots after last reads.
No selection violates capacity. Extra offers or writes can be discarded.
The [upper-bound check](controls.py) reconstructs these costs directly
from the sorted, unique start indices in `keep`.

## An integer certificate

Work in eighths of a unit. Place prices pᵢ in [0,16] on coverage,
qᵢ in [0,8] on the write constraints and zₜ ≥ 0 on cuts. Use qᵢ = 0
without an outgoing interval. A byte encodes 9pᵢ + qᵢ. Positive cut
prices are stored in increasing index order.

Multiply the constraints by their prices, choosing signs so that each
term added to the objective is nonpositive on a feasible solution.
Minimizing this lower estimate independently over each unit box gives

```text
w(i,j) = 8 fee(i,j) + qᵢ − qⱼ − pⱼ + sum of z on the interval
L = Σ pᵢ − K Σ zₜ
    + Σ offers min(0, 8 price − Σ covered pᵢ)
    + Σ intervals min(0, w(i,j)).
```

Singleton and write box terms vanish by the price limits. For a fixed
interval value v use v times its coefficient in place of its box term.
The checker requires a branch to fix a real, previously unfixed interval
and include both children 0 and 1. Every leaf must prove a lower bound
of at least the feasible cost after rounding **up** to an integer.
The arithmetic uses only integers. It checks a leaf even if another
branch already attains the reported cost.

All 40 single-edition costs are certified at their roots. For the historical
pair, the roots sum to 41,045.25. Rounding each independently gives
41,047. The four remaining roster IDs 21, 26, 27 and 29 use 4, 36, 29
and 3 leaves. Including the other 36 gives 108 leaves and proves 41,051.
The maximum depth is nine.

## Pricing the boundary

A single-edition witness can bound what we lose by clearing the slots.
Let C be its integer cost, L its scaled bound and T its number of batches.
Copy the prices twice, initially leaving the boundary cut at zero.
For each potentially clean word with first and last requests f and l,
raise q at the first edition's last request by s. Use s = 8 if l has
no predecessor. Otherwise use the old incoming coefficient w clipped
to [0,8]. This change costs nothing in the old lower bound. It decreases
only that incoming coefficient, by no more than its positive slack.

Let Z be the sum of earlier cut prices on the suffix from l to the end
and the prefix before f. The new interval can lower the bound by

```text
d = max(0, p_f + q_f − 8 − s − Z).
```

The end is the first request of the second edition. At most K words can
cross. Set the boundary cut price to the (K+1)th largest discount,
using zero if absent. At price z the loss is Kz + Σ max(0,d − z).
Hence it equals the sum D of the K largest discounts, padding with zeros.
The [checker](boundary.py) constructs the full prices and verifies that
the two-edition lower bound is exactly 2L − D. The cost gap is at most

```text
floor((2(8C − L) + D) / 8).
```

The rounding slack matters. A bound rounded up before doubling can
overstate the strength of the certificate. Each d is at most 16.
A word used once has q_f = 0 and s = 8, hence zero discount.
An all-clean calculation works without reading either answer table.
Removing dirty words from the candidate set can only tighten it.

We also use the [first-use cover and capacity bounds](LIMITS.md).
For two identical editions their minimum is the least of 2K,
floor(2C/3) and the cost of covering first requests of eligible repeated
words in their actual batches. Taking the smaller result per roster gives
3,162 before changes are known, versus 3,206 from those bounds alone
and 3,163 from prices alone. With exact invalidations the figures are
463, 939 and 469. Large slack remains. Different valid prices for the
same optimum can give different forecasts.

## Periodic slots

The [ordinary compiler](program.py) assigns free slots to intervals after
all old reads in the batch. Tag zero requests direct service. The high
two bits of another tag mean install (1), read and release (2), or read
and continue (3). The low six bits name a slot. The alternative bit
format marks outgoing intervals and requires a directory for current
owners. The ordinary checker runs both formats in lockstep. It compares
the full ordered bit stream, including repeated occurrences.

The [periodic compiler](build.py) keeps the same ordinary intervals.
A candidate word must install on its first request and hit on its last.
This restriction matters. Each chosen link holds a slot until the first
batch a and again after the last batch b. Let Pₜ count ordinary slots
after batch t. With r links, capacity is equivalent to covering cut t
by at least `max(0, Pₜ + r − K)` chosen spans [a,b).

For fixed r sweep the cuts. At a deficit choose an available unselected
span ending farthest right. Consider a feasible completion containing
every earlier choice. It must add some span covering this cut. Swap that
span for the greedy choice if necessary. Earlier cuts are covered by the
choices already made and future coverage cannot fall. Repeat until all
deficits are met. Failure to find a span, or a need for more than r,
proves infeasibility. Pad to r arbitrarily if needed. A subset of feasible
links consumes no more capacity, so binary search yields maximum
**cardinality** under this eligibility rule.

Number incoming links from zero. Ordinary last reads free their slots
before new writes, except for linked terminal reads. At a linked first
use, use the corresponding reserved incoming slot. The pressure test
ensures all other installs fit. At the boundary, map each incoming slot
to the outgoing slot holding the same key and pair remaining slots in
order. Store the outgoing mask and one six-bit destination per set bit,
rounding the destinations to whole 64-bit words. Omit the header when
there are no links. The [decoder](rotate.py) checks the permutation. It
treats a linked slot's first install as conditional. Logical addresses
rotate while payloads stay put.

The [fixed variant](fixed.py) requires matching addresses on both sides.
Tags 1 through 63 denote conditional installs in slots 0 through 62, so
ordinary intervals still have 64 slots. Place each linked prefix and
suffix in its own slot. Assign each remaining chain to a compatible slot
with earliest deadline. If this fails, drop the highest numbered link
and retry. The pinned variant considers only uninterrupted chains.
The opposite variants reverse key tie order in the span selection.
These are heuristics. Choosing the larger fixed link count per roster
between the main and pinned variants gives 1,169 in hindsight.
Maximizing link count need not maximize savings.

A valid survivor replaces its first write by a unit fee. Removing a
miss cannot increase joint service cost. A broken link falls back to
the original install, with its slot still reserved. Induction on
complete editions proves raw cost never exceeds reset. For example,
with one row, three keys, one slot and batches `ABC A`, reset can keep
A. Even if A survives, covering BC still costs four. Both two-edition
costs are ten. A clean link can save nothing.

Reusing the stream requires identical ordering, row layout, slot numbering,
word identity and an uninterrupted successful prior execution. The caller
must bind the program to its roster and generation and supply a reliable
invalidation set. A missed invalidation can produce a wrong answer.
The replay derives invalidations by comparing complete tables. It checks
stored keys and expected values for verification. The quoted prices leave
out producing, shipping and looking up that set, checking generations,
scratch space, directory lookups and rotating any address map. The
`count_all`, `count_dirty` and `remap` fields of the report separately
charge one per planned link, one per dirty link and one per changed
address, respectively.

## Finding the witnesses

Verification is primary. A separate optional Python program searches for
plans and prices from scratch. We used Python 3.12 with SciPy 1.18.1 and
NumPy 2.5.5 in an isolated environment. Supply two new output paths.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python3.12 -IB -Werror discover.py reset /path/to/new-reset.jsonl
python3.12 -IB -Werror discover.py carry /path/to/new-carry.jsonl
```

The first command opens the subscriptions and has no answer input.
The second uses the tables to identify dirty words. Neither reads the
released witnesses. The search solves a linear relaxation, requests a
binary solution if any interval is fractional and converts multipliers
to eighths. On a gap it branches on the most fractional interval. It
stops with an error if it exceeds 255 nodes, a 25-second solver limit
per call or the precision of the price format. A first development run
failed while serializing a solver integer. Converting the count to a
Python integer fixed the export. Both final searches reproduced their
released files byte for byte locally. Other builds can choose different
optimal schedules. Each output passes the same integer verifier before
the program writes it.

## Related methods

This study uses familiar [interval models for offline caching](https://www.pdl.cmu.edu/PDL-FTP/associated/pomacs32-berger.pdf)
and the idea of [choosing materialized results across related queries](https://arxiv.org/abs/cs/0003006).
[File-bundle caching](https://arxiv.org/abs/2011.03212) also treats
multi-item requests. Our service buys a cover of the missed words and
can admit any requested result after that shared service. Periodic reuse
has a close analogue in [cyclic register allocation](https://www.sciencedirect.com/science/article/pii/S0166218X99001055).
We use standard interval covering, slot assignment, linear bounds and
branching. The question here is how much knowing an invalidation pattern
can improve this particular service and what evidence from one edition
can bound the gain.
