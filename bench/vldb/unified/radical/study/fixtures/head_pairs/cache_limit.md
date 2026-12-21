# Why a shared cache invalidates prefix pricing

The [funded result](funded.md) applies to tape prices that are fixed by
their own prefixes. Charging current misses in a shared cache changes
that condition, even if the next price is always recomputed correctly.

```text
Fixed prices     left tape  → immutable per-position prices
                 right tape → immutable per-position prices

Shared cache     left tape  ↘
                               one LRU set → current price
                 right tape ↗
```

Consider a single request. Either the left or the right cursor must
reach n lookups to decide. Each repeatedly cycles through its own w
distinct cache lines, with disjoint line sets in the same initially
empty w-way LRU set. A hit costs 1 and a miss costs n. Assume n ≥ w ≥ 2.
At each step recompute both prices under the shared cache, retaining
unused funding. Advance the first fully paid cursor with left ties.

Both first positions miss. The first allocation of n funds both
lookups. Left runs first, then right spends its retained balance before
any further funding. Inductively after each such pair of advances both
next positions miss. Before the first wrap they are cold. After a wrap
each next line has at least 2w−2 distinct intervening lines in the
completed prefix, which evicts it since 2w−2 ≥ w. Advancing left cannot
warm the next right line. Thus each full pair repeats the same pattern
up to the final left lookup. This schedule pays (2n−1)n.

Every successful schedule must finish one cursor. That cursor alone
pays at least w compulsory misses and n−w other reads. Running it in
isolation attains wn+n−w, since its entire set fits. Accordingly the
ratio grows without bound at fixed w as n and the miss price grow.
For a *fixed* miss charge m ≥ 1 the same example tends to ratio 2m.
It does not establish unbounded ratios at a fixed cost contrast.

The [executable check](cache_limit.py) enumerates all schedule choices
by dynamic programming for w = 1 through 4 and w ≤ n ≤ 10. A first
test applying the alternating formula also to w = 1 failed for n = 2
through 10. In that case the first two misses are followed by n−1
consecutive hits on the right. The total is 3n−1 for n > 1 and a single
charge for n = 1. The test retains this exception. For w = 8 it checks
the following schedule costs against the closed form.

| n | Equal funding | Optimum | Ratio |
|---:|---:|---:|---:|
| 32 | 2,016 | 280 | 7.20 |
| 256 | 130,816 | 2,296 | 56.98 |
| 4,096 | 33,550,336 | 36,856 | 910.31 |

Run `python3 -B cache_limit.py`. These are abstract paid tapes and a
constructed tariff. No RDF graph or physical latency is asserted.
The grammar worker traces shared cache misses only as diagnostics.
Its scheduler continues to price the immutable nominal packed reads.
