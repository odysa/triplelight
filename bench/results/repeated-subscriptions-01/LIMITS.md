# Resetting a cache at edition boundaries

For two identical editions and 64 slots, resetting costs **at most 128 extra
units** and **at most 1.5 times the clairvoyant cost**. Both limits hold
simultaneously on a clean example with 64 distinct keys. If each key occurs
in just one batch per edition, resetting is exact for two editions.

These are logical tariff bounds. The checks in this directory use only
synthetic demand masks, up to four keys. The 64-key examples are algebraic.

## Model and notation

There are m ≥ 1 editions, K ≥ 0 unit slots and an initially empty cache.
Demands are known, with repeated requests for one key coalesced inside a
batch. Each edition has fixed demand and prices independent of payload
values. A hit is free. Misses within one batch can share service. A direct costs 2. A row
of width w costs w+1 and a column of height h costs h+1. All dimensions
are positive. The tariff for a set is the least cost covering it.

After service, the cache can keep a hit or admit any requested miss for
one write, even after shared service. No prefetch is allowed. Eviction
is free. Last hits can release slots for this batch's writes. A dirty
key cannot cross its boundary. Each retained clean key pays 1 per
boundary, also when no request occurs in the next edition. There is no
terminal benefit. No within-edition invalidation is assumed.

Let C_i be edition i's optimum from empty with free disposal. Let
R = Σ C_i be reset cost, O the unrestricted optimum, B the total paid
crossings of one optimum and G = R − O. Each cut contributes its cache
occupancy to B. Resetting can compute every C_i from demand and tariffs
alone. If all keys may become dirty together, R is also the best possible
worst-case absolute cost over invalidation patterns. The all-dirty
pattern forces reset. Ratios below require O > 0.

## Deleting a crossing

Keep a word only until its next use, chaining consecutive stays. A stay
that ends without another hit can be dropped. Delete one selected
interval spanning d ≥ 1 boundaries. At its destination add a direct
if needed. Let p and q be the indicators that the previous and next
intervals of this word are currently selected. At the origin an install
is saved if p = 0. At the destination a new install is needed if q = 1.
The cost increase is at most

    2 + q − (1 − p) − d = 1 + p + q − d.

No other demand loses a hit. Adding a direct is feasible alongside all
previous service. Capacity use only falls. Apply this operation repeatedly
with current neighbors until no crossing remains. Thus

    0 ≤ G ≤ 2B ≤ 2(m−1)K.

These bounds include arbitrary demand orders and empty editions.
A key crossing d cuts without use has one destination and pays d fees.
An interval with d ≥ 3 can be discarded for free. A two-cut interval
can help only with both adjacent stays. A one-cut interval with neither
neighbor can be discarded. This establishes existence of an optimum
without such intervals. Tied optima can still contain them.

For two editions a crossing can therefore be restricted to clean keys
present in both and repeated in at least one. If b are repeated in both
and a are repeated in at least one, then G ≤ min(K,a) + min(K,b).
Each repeated side contributes at most one. If a dirty set grows by u_i
keys at cut i, O rises by between zero and 2 Σ min(K,u_i), since the
same deletion can remove the newly forbidden stays. This assumes the
same demand, key identity and prices. Thus if the all-clean pattern is
possible, it maximizes reset regret for a fixed known demand sequence.

## Repeated editions

Suppose the ordered batches and tariffs repeat, so C_i = C and R = mC.
The first edition alone costs at least C, in addition to the crossing
fees. Hence O ≥ C+B, and mC ≤ O+2B gives

    3O ≥ (m+2)C,      R/O ≤ 3m/(m+2).

This ratio proof also works whenever C_1 ≥ R/m. For m ≥ 2 and n > 0
active keys in an identical edition, equality in the ratio requires
zero local cost after edition one. Every later demand must hit, forcing
n ≤ K, no dirty active key and B = (m−1)n. Then C = 3n. Conversely,
these conditions suffice by paying a direct and installing each key
at its first demand, then retaining all of them.

Take a single row of K ≥ 1 keys. Request each key alone twice in each
edition and keep every key clean. Each single-key batch costs 2 on a
miss. Paying a direct and installing costs 3 per key per reset. Retaining
all after first admission costs just one per key per later edition.
Thus R = 3mK, O = (m+2)K. With two editions and K = 64 this is 384 vs 256.

For m ≥ 2 let r count keys occurring in at least two distinct batches
of an edition and s count those in just one. Put a = min(K,r) and
q = min(K−a,s). The stronger bounds proved in [the refinements](bounds.md) are

    G ≤ 2(m−1)a + (m−2)q,
    2O ≥ (m+2)(C−a).

The latter gives R/O ≤ 2mC/((m+2)(C−a)) only for C−a > 0. In this
tariff a nonempty edition costs at least r+s+1 to cover first requests,
so C−a is positive. With C−a ≤ 0 retain only the cost inequality and
use the universal ratio whenever defined. For r = 0, R/O ≤ 2m/(m+2).
Both stronger bounds attain equality when r+s ≤ K, requests are all
in single-key batches, repeated keys occur twice, and all remain clean.

## Different editions

The repeated-order ratio can fail when orders change. In this tariff
the sharp general ratio for positive O is

    R/O ≤ 1 + 2(m−1)K / ((m+1)K + 1).

For B > 0 let D be the largest cut occupancy. Reaching D distinct
residents required at least D writes and D+1 units of service for
their first requests. Every offer pays one more than the maximum
number of distinct keys it covers. Therefore O ≥ B+2D+1. The bound
follows by using B ≤ (m−1)D, then D ≤ K in 2B/(B+2D+1). B = 0
already implies equality of costs.

Use one row of K ≥ 1 clean keys. In the first edition request all
keys together twice. The first batch costs K+1. Installing j keys
and serving the rest costs j + min(K+1, 2(K−j)) ≥ K in total after
that first service. Installing all attains K. Later editions request
each key alone twice. Now R = 2K+1 + 3(m−1)K and O = 2K+1 + (m−1)K.
For K = 64 and two editions this is 321 vs 193. This stronger
heterogeneous ratio needs the row and column price assumption.
The 2B bound only needs the direct option and the stated cache rules.

For m = 1, K = 0, or all crossings prohibited, O = R. If no requests
occur then both costs vanish and their ratio is undefined.

## Independent finite checks

The cache-state program enumerates every before/after state and every
subset of row and column offers. It checks 136,883 combinations in the
listed suites, 120,350 feasible local endpoint pairs and 278,860
single-key changes to cut invalidations. The counts include overlap
between suites. The twelve examples use integer masks in row-major
order, with one bit per word.

The separate interval enumerator constructs consecutive-use arcs and
tests all their subsets on smaller instances. It compares both optima
to the cache-state calculation in 7,636 cases. It checks 18,703 feasible
plans and 8,641 individual arc deletions. In arcs.json the maximum
deltas are keyed by (d, p, q). These finite checks exercise the proofs.
They do not establish behavior on an engine or a measured trace.
