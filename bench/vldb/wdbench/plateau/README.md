# Which deliveries received no service?

This small oracle uses one graph of 18 triples and 15 vertices. It predicts
all 168 combinations of 28 requests and six schedule choices. The original
12 requests include mirrored inverse paths. Sixteen more requests cover a
five-copy posting, a paid copy returning late, a zero-duration tie, zero-hop semantics, and a
larger opening census. [The table](counters.tsv) reports logical events
and service ticks. It contains no engine timings.

```sh
python3 -IB -W error oracle.py > replay.tsv
cmp counters.tsv replay.tsv
python3 -IB -W error check.py
python3 -IB -W error oracle.py --export fixtures
```

Use Python 3.10 or newer and a fresh export directory. The export contains
one N-Triples file and 28 pairs of SPARQL requests and typed JSON result
bags. The small integer j denotes the IRI `urn:n` with a two-digit suffix.
Use the supplied term order. Reversing a case swaps endpoints and uses the
inverse of the same predicate.

## Derivation independent of the pricing algorithm

A bid addresses one pair of retained FIFO cursors. Both selected heads
receive the same nonnegative duration. A cursor holds its current head
until it delivers, including across switches to other pairs. Give each
direction and root a running total. On each bid add the duration to both
totals. For each winning side count one untouched delivery if its total
is zero, then reset only that side. The delivery mask may select both.

By induction, just before a reset that total is the cumulative service
of exactly the current occurrence. The previous reset delivered its
predecessor. Other cursors never charge this total. This proves the
calculation with no need to reconstruct postings or overlap claims. A
zero-duration winner can already have received service before parking.

For the integer clock a head with positive reserve share retains that
positive share until its first positive private payment. The payment
leaves the private-state tag even when it finishes the quota. A zero
share with no private payment retains zero until delivery. Consequently
the count above gives `bid_untouched`. [The check](check.py) exercises
both ways the count can differ from the number of free rounds.

Let Z be the number of free rounds, T the number of ties, R the total
rounds, S the number of saturated positions and D the number of deliveries
made in the saturated state. Each first transition to saturation needs
positive service and delivers one occurrence. A later selected occurrence
of an already saturated position has zero delay and therefore delivers
in a free round. The two sides use distinct keys. An untouched copy has
a positive personal quota unless its position is saturated. Each free
round has at most two winners and each second winner consumes a tie.
The same argument applies to the positive rounds. Thus

```text
bid_untouched ≤ D − S ≤ Z + min(Z, T)
S ≤ (R − Z) + min(R − Z, T)
```

These bounds use the specific pair clock and delivery rules above. An
implementation that silently discards an occurrence on a cursor switch
would invalidate the running-total argument.

## Excess copies

For each oriented position i let d_i count its delivered occurrences
including END. A key consists of direction, expanded node and previous
neighbor. Count only actual deliveries. Parked copies that never return
contribute nothing. Let X be the sum of max(d_i − m, 0), where m is
the width. This is `bid_excess`. The oracle computes a histogram of
finished replies. Equivalently, an online grant increments X when the
previous delivery count already equals or exceeds m.

**Each excess delivery occurs after saturation.** Suppose a position
delivered m copies without having saturated. All completed copies must
then have paid their personal quotas. Their total adjusted mass is at
least (m − 1)Q. In the ordinary case their reserve shares sum to at most
Q. In the clipped case at most one copy is heavy and every other
copy has mass Q. The sum of the ceilings of the quotas therefore
funds at least ceil((m − 1)Q / √m) private ticks. That suffices for
activation at ceil(Q√m) − Q and for the common threshold
ceil(((m − 1)Q + F) / √m) − F for every integer claim F ≥ 0.
This contradicts the absence of saturation. Every copy after the mth
therefore uses a previously saturated position.

Let E count all replies, U all distinct delivered keys, I all positions
whose first reply saturated, and n the larger opening root count.
The following bounds provide independent aggregate checks.

    max(0, E − mU, D − (m − 1)S − I) ≤ X ≤ min(D − S, (n − m)S)

Each key has at most n copies. Only saturated keys can contribute
excess. These observations give the upper bound. Summing d_i − m
over all keys gives the first nontrivial lower bound. Saturating keys
alone have at least D + S − I deliveries because S − I of them
delivered at least once before saturating. This gives the second.

At most max(0, n − 2)S deliveries can be untouched. A position
must saturate to admit a head with no service. Its reserve took Q
positive ticks and its activation needed a positive private payment
for any m ≥ 2. If one head alone drained the reserve, that head was
already delivered at depletion, so another paid the private tick.
Otherwise two heads already shared the reserve. Each of these heads
occupies one of at most n root slots, even when parked. For one root
per direction the linear special case never reaches saturation.

**Neither excess nor untouched bounds the other.** A charged pending
head may still be the third delivery at width two. A fresh head
can be untouched even though the number of deliveries is within
the width. Both effects occur on this graph.

## Original requests

For width two the only nonzero untouched counts are the following.
The excess counts coincide on these original requests.
Each also holds in the mirrored case.

| Schedule | Request | Free rounds | Untouched | Bids of untouched replies |
| --- | --- | ---: | ---: | --- |
| paired | paired-third | 5 | 4 | 26–29 |
| paired | meeting-third | 8 | 8 | 38–45 |
| meeting | meeting-third | 5 | 4 | 20–23 |

The intended `-reuse` cases have one free round and zero untouched
deliveries. On bid 13 the parked copy paid 49,634 ticks. On bid 14 a
different root caused the first physical reply to be read at saturation.
The parked copy consumes that reply on bid 15 for zero additional ticks.
The original requests have n equal to two or three, where n is the larger
of the distinct root counts. Both `plateau4` and `saturated` therefore use
the same width. Both counters are zero for those policies on every original request.

## Same-graph controls

- `alias-five` uses the six positive-path demands `(5,11), (30,16),
  (40,7), (20,8), (4,9), (4,9)`. The output is `(5,11), (4,9), (4,9)`.
  The five sources reach the first posting at 5 in the stated order.
  Even at full width the fifth copy has zero service. Four entries
  can exhaust the five-copy price at this posting because of the claim.
- `paid-late` uses `(5,5), (4,11), (30,16), (4,14)`. Paired width
  two delivers a third copy on bid 11. Root 4 has already paid 27,146
  ticks. There is one excess delivery and zero untouched deliveries.
- `tie-plus` uses `(30,11), (40,12), (5,5), (5,5)`. Under paired width two,
  the final bid delivers both sides for zero ticks. The two keys share
  node 5 and an empty predecessor. Their directions distinguish replies
  5 and 1. Thus one free round yields two untouched deliveries. Forward
  takes 12 rounds and inverse takes 13. Do not assume direction symmetry.
  `tie-star` has identical bags and ticks but omits the final tied bid.
- `self-plus` and `self-star` test two distinct noncyclic roots and the
  self-loop at 5. Only the loop qualifies for positive reachability. Star
  accepts all four bindings with no posting bids. Domain count probes
  remain outside the posting ledger.
- `padded-paired` and `padded-meeting` append two self rows on star.
  They change the opening census to five without buying more postings
  for the self rows. Full, four and two now have distinct tick totals.
- A corrupted first posting at 5 after 12 removes the two duplicate
  bindings for the third demand. A separate control suppresses only
  the third root's cached copy and loses `(40,14)` under paired width
  two. The mutations are directional. Replacing every future first
  saturation by END can also corrupt other keys after divergence.

| Width | Service at the five copies of the first posting at 5 | Paired X / untouched | Meeting X / untouched |
| --- | --- | ---: | ---: |
| 2 | 65,536 / 27,146 / 0 / 0 / 0 | 7 / 8 | 6 / 7 |
| 4 | 65,536 / 32,768 / 32,768 / 0 / 0 | 1 / 2 | 1 / 2 |
| 5 | 65,536 / 29,309 / 29,309 / 22,389 / 0 | 0 / 1 | 0 / 1 |

The final two columns count all postings in `alias-five`.

## Independence, refusal and limits

[The price computation](ledger.py) reconstructs reserve shares, personal
balances and activation claims from service history. It assigns an overlap
to whichever endpoint first activates, with forward priority at a tie.
Ceilings use exact square inequalities. [The scheduler](oracle.py) prepares
complete BFS levels, exposes only prefixes, and records all actual replies
before checking the next verdict. Independent boolean matrix squaring
grades each bag. These choices avoid copying the native mutable credit
forest or its FIFO implementation. They still depend on the same published
price rule, complete telemetry, sorted adjacency order and materialized
demand order.

The executable logical position cap rejects the two intended third-copy
cases at 20 positions, before bid 15 and after four verdicts. In either
orientation the expected final bag consists of input rows 2, 3, 5, 6
and 7, using one-based numbering. The verifier also rejects all 3,560
smaller logical caps across its matrix and accepts each exact cap.

The [native tests](../../../../crates/triplelight-exec/src/path/crj/tests/plateau_oracle.rs)
exercise byte-budget refusals, the five-copy case and the zero-hop and tie controls.
A refused batch must preserve the original rows and release its memory.
Logical position counts cannot predict byte allocations.

[The worker probe](../probe_plateau.py) checks every row on both interfaces.
See the [build and replay instructions](../../../results/crj-ticks-01/README.md#reproduce).
