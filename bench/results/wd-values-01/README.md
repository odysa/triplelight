# Signed decimal prefix ranks on Wikidata

## What the source actually contains

A full pass over the [WDBench HDT](https://doi.org/10.5281/zenodo.13741626)
counts 1,253,567,798 SPO rows. Of these, **zero** have an xsd:integer
object and 61,271,204 have xsd:decimal objects. Of 8,604 predicates, 545
include decimals and 435 contain only decimals. Integer-only results cannot
predict performance here.

The independent fixed-grid audit read 16,654,393 distinct decimal spellings.
**16,644,861** encoded, with exact lexical recovery, no ID collisions, and
nondecreasing i128 value order after sorting by ID. These account for
61,260,752 decimal occurrences (99.983%). The other 10,452 occurrences keep
their dictionary identities. This percentage refers to decimal objects only.
The full pass measures coverage. Execution below uses six projections.

## Encoding and argument

Use `IntegerSnapshot::with_signed_decimals` with numeric range pushdown.
Accept an explicit + or - sign, a whole part with no redundant leading zero,
and an optional fraction of 1–15 digits. The unscaled coefficient must be
below C = 36 × 10^15. Other terms use the previous integer snapshot behavior.
Neither the default engine nor the persisted format uses this tag.

For each sign and scale j there are C possible coefficients. The 16 scales
fit because 16C < 2^59. Every whole number w roots a decimal prefix tree.
Level j exists exactly when w < C / 10^j. Since C is divisible by 10^15,
the entire level of 10^j spellings exists whenever its first spelling fits.
Let h be the maximum such j and S(h) = (10^(h+1) − 1) / 9.
In the trees before w, every scale deeper than h has exhausted C codes,
while every remaining scale contributes w × 10^j codes. Thus the preorder
rank of w is (15 − h)C + w S(h). Descending through digit d adds one for
the parent and d S(h−1) for completed siblings. The inverse locates the
height band and uses quotient and remainder to recover successive digits.
Time is bounded by the scale limit. No rank directory is stored.

A prefix precedes all its extensions. Its zero-only extensions are exactly
the ties at that value. Other descendants lie strictly below the next sibling
prefix. Reverse negative ranks and place them before positive ranks. This
makes every spelling distinct, including both signs of zero, with equal
values contiguous. A cut at an integer jumps over its zero chain when
strictly greater is required, including both chains at zero. Intersect cuts
before or after each endpoint, preserving fractions between adjacent integers.
In the complete POS slice, count disjoint integer and signed decimal intervals,
then test all remaining runs with ordinary promotion and multiplicity rules.
The terminal COUNT(*) guard remains in force. No SUM, AVG, MIN or MAX
speedup is inferred.

## Embedded measurements

Apple M1 Max, rustc 1.100.0, release, one process per layout. Project the
first 100,000 decimal occurrences in source order for each predicate.
Preserve lexical values and subject equality using source codes as IRIs.
The selections are biased toward early subjects. No non-decimal objects
are included. These are generated FILTER queries, not original WDBench queries.

| HDT ID | Predicate | Integer bounds | First codec coverage | Prefix coverage |
|---|---|---|---:|---:|
| 200 | P1215 | 10, 15 | 100000 | 100000 |
| 1128 | P2215 | -15, 5 | 99998 | 99998 |
| 5130 | P6257 | 125, 275 | 60239 | 100000 |
| 948 | P2044 | 121, 584 | 99999 | 100000 |
| 90 | P1090 | 0, 1 | 100000 | 100000 |
| 1138 | P2227 | -1, 0 | 100000 | 100000 |

The initial codec reserved four fixed scale bits and at most 15 coefficient
digits. Run 1 is exploratory. Matched runs 2 and 3 execute split, inline,
residual, arena. Runs 4 and 5 reverse layout order. Each pair runs the
first codec before the prefix codec, a potential ordering bias.
Each cell below is the warm median in µs for P6257 across four repeats
after one initial query. All 2,400 recorded counts across five runs,
four layouts, six predicates and four filters agreed with Python Decimal.

| Run | Codec | Arena [125,275) | Split [125,275) | Arena contradictory | Split contradictory |
|---|---|---:|---:|---:|---:|
| 2 | Fixed scale bits | 24143.54 | 21655.88 | 17549.42 | 21801.21 |
| 3 | Prefix | 25363.00 | 6.96 | 18200.81 | 6.85 |
| 4 | Fixed scale bits | 24063.75 | 20963.83 | 17521.12 | 21056.79 |
| 5 | Prefix | 24053.60 | 6.81 | 17512.71 | 6.67 |

The first codec lost on contradictory filters. Full coverage removes all
residual evaluation here. Ordinary execution over prefix IDs still regressed
on P6257 in run 5 (47,566.02 µs vs 24,053.60 µs for the half-open range).
Unoptimized resolution performs membership checks and reconstructs terms.
Run 5 split built the 600k projection in 191.0 ms vs 226.7 ms for arena
and reached 183.39 vs 224.67 MiB process RSS. Build includes parsing the
preloaded input lines into RDF, sorting and indexing. RSS includes the input.
Queries include parsing and decoded output, excluding TSV serialization.
No claim about cold I/O, persistent size or full workload throughput follows.

See [replay](replay.md) for raw data and reproducibility.
