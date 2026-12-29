# Joint capacity checks beyond pairs

The [certificate for all 51,040 pairs](../README.md) on subscription 29 extends to
**arbitrary sets of gaps**. Even checking every subset that avoids
both critical pairs leaves the best expected bill at 1,949. Requiring
one more correlation across checks can change the rounded answer.

At each check, one distribution over complete histories must satisfy
the cache limit at every selected gap simultaneously. Different checks
may use different distributions. Each must preserve the same distribution
of each column's complete history. Include all singleton checks and
any family of additional sets.

| What at least one check contains | Exact expected minimum |
|---|---:|
| Neither critical pair ever appears together | 1,949 |
| Only one of {56,57} and {216,217} appears together | 1,949.5 |
| Both pairs appear together, possibly in separate checks | 1,950 |

One common law across all singleton checks would already require
1,950. The [proof](PROOF.md) gives eight short witnesses for the
separate checks. The original pair witness fails on {56,58,216}
although each of its three pairs fits. One further exchange removes
this conflict without increasing its mean bill.

The new witnesses preserve entire joint histories in three blocks of
225, 2 and 1 columns. Moving the 221 fixed columns to the other
nonsingleton block gives 223, 4 and 1. Both partitions work at once.
For the new 1,949 marginals, 14 pairs of varying columns must change
their joint law across the four maximal checks. This limits the largest
block to 225 for that point.

**A parity probability recovers the full half-unit gain of a pair.**
Start with only singleton checks. Require the laws at 56 and 57 to
agree on the probability that the total load at 56 is odd. The minimum
rises from 1,949 to 1,949.5. At absolute tolerance ε in [0,1] the
increase is exactly (1−ε)/2. The [proof](PROOF.md) gives the exact
tradeoff for both pairs together, including an aggregate constraint
on their signed discrepancies. This is a constraint on a distribution,
with no claim about the space needed to represent it.

A [separate calculation](MOMENTS.md) asks what happens if the two laws
for 56 and 57 must agree on the second moment of the load at **56**,
centered at 64. Under exact agreement the increase above 1,949 is
between 1/50 and 259/7946 with column marginals shared. Every absolute
tolerance below one still gives a positive gain, enough to round to
1,950. At tolerance one the gain vanishes. This extra requirement
changes the model.

## Minimum size of a useful check across 40 subscriptions

A support is the set of gaps in a check. Level zero requires expected
capacities. Level one adds all singleton checks. Level two also adds
all pairs. The least level measures the maximum size of a check,
allowing arbitrarily many checks at that level. A strict gain means
an increase over the level-zero minimum before rounding. Integer
closure means rounding the bound up to the cost of a feasible plan.
All amounts use [logical tariff units](../../repeated-subscriptions-01/MODEL.md).

| Roster | Gaps | Forbidden singletons at the original point | Level-zero minimum | Level-one lower bound | Feasible bill | Least level for strict gain | Least level for closure |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | 324 | 29 | 1763.5 | 1763.625 | 1764 | 1 | 0 |
| 21 | 352 | 6 | 2025 | 2025.25 | 2026 | 1 | 1 |
| 22 | 194 | 11 | 1067 | 1067 | 1067 | none | 0 |
| 23 | 226 | 4 | 1329.5 | 1330 | 1330 | 1 | 0 |
| 26 | 408 | 21 | 2299 | 2299.25 | 2300 | 1 | 1 |
| 27 | 406 | 13 | 2173 | 2173.125 | 2174 | 1 | 1 |
| 28 | 292 | 12 | 1826.25 | 1826.5 | 1827 | 1 | 0 |
| 29 | 320 | 8 | 1949 | 1949 | 1950 | 2 | 2 |

For the other 32 rosters a deterministic feasible history attains the
ordinary lower bound. No strict gain is possible there, and level zero
certifies the integer minimum. All 40 minimum levels are exact.
The unrounded level-one optima on rosters 20, 21, 26, 27 and 28 might
exceed the displayed lower bounds.

The ordinary minima sum to 41,045.25. The level-one lower bounds sum
to 41,046.75. Rounding separately by roster before summing gives
exactly 41,047 and 41,050 respectively. With further checks that last
sum reaches 41,051 exactly when some check on roster 29 contains one
of its critical pairs. This comparison uses the original relaxation
without additional moment constraints.

**A rejected point need not improve the optimum.** The eight original
mixtures from the [ordinary price study](../../subscription-prices-01/README.md)
have 104 individually forbidden positions. In each case a single law
fits all remaining gaps simultaneously. Of the 417,017 within-roster
pairs, 33,488 fail membership because one or both endpoints already
fail. The parent's counts of violated positive-weight event inequalities
refer to a narrower family. Roster 22 has 11 forbidden positions but
a feasible ordinary minimum. Roster 29 has eight, all removed by choosing
other minimizing marginals.

## Independent replay

Keep this directory under subscription-mixed-01 alongside its two
linked archives. From this directory run Python 3.12 or 3.14 with
assertions enabled. Only the standard library is required.

~~~sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py
~~~

For a separately trusted digest of this supplement's SHA256SUMS,
supply it with the optional argument `--pin "$PIN"`. An unpinned run
checks internal consistency alone. The [input list](inputs.json) pins
the parent's two JSON inputs and both earlier manifests. It verifies
the five required data files against their own hashes, those manifests
and the parent's input list. No scripts or stored result tables from
the other releases are loaded. [Replay](replay.py) checks its local
manifest and rebuilds both receipts byte for byte.

* [Inventory](inventory.py) expands requests, compares old and new word
  slices, rejects dirty crossings and enumerates row-service choices for
  billing. Gaps include each final empty position.
* [Lower bounds](bounds.py) independently minimize each priced objective
  with a flow and cut certificate. At height two full-row offers must
  be dominated. At height one the network keeps an explicit row decision.
  For nonseparable costs the ordinary upper bound uses distributions over
  whole schedules and their bills. The 32 deterministic cases require no
  assumption of additive column costs.
* [Membership](geometry.py) takes the product of supported complete
  column histories. There are at most 128 assignments in these tests.
  A gap becomes a bit set of accepted assignments. Intersecting the bit
  sets represents simultaneous checks. For each distinct intersection
  an exact rational linear program checks the required marginals. A
  feasible result is checked by substitution. An infeasible result
  requires a rational functional that separates every allowed assignment
  from the target.
* [Enumeration](audit.py) groups identical bit sets into at most twelve
  nontrivial classes. A class of n gaps admits 2ⁿ−1 nonempty choices.
  Gaps accepting every assignment are free. The multiplicities sum to
  2ᵀ for each T-gap case. The original eight mixtures need 240 distinct
  systems and the five further points on roster 29 need 412. Each
  maximal feasible support also gets a direct replay of every assignment
  receiving positive probability.
* [Controls](controls.py) compare 512 binary-cube decisions against
  enumeration of 6,435 multisets, including a feasible law with no
  admissible complementary pair. They exhaust 8,208 histories in 17
  small pricing models, including a binding row offer. Thirteen malformed
  inputs or certificates must fail. They also test eight switches on
  each partition, partial swaps, the failed triple, a common law across
  all checks and incorrect moment divisors.

[The report](report.json) records rows as roster ID, gap count, feasible
peak slots, feasible bill, ordinary numerator and level-one lower
numerator. Divide the last two by eight. Minimal rejections encode all
failed supports. The fixed-price controls try every nonempty subset of
the released singleton rows while retaining the ordinary price changes.
Deltas are in eighths. On rosters 20, 21, 26 and 27 no proper subset
with those price changes improves the ordinary bound. Other prices
could change that conclusion. [The control receipt](controls.json)
records the synthetic and block checks.

## Scope

This is a retrospective scheduling calculation for fixed, emulated
dependency reviews and supplied answer tables. Schedules may use future
requests and answer changes. The replay verifies the arithmetic conditional
on those files. It does not validate the original graphs, SPARQL answers
or workload extraction. No running time, memory, database behavior,
online policy or general prevalence of these conflicts is inferred.
