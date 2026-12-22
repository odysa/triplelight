# Mandatory requests in the independent reference workload

The [conditional test](../../../docs/vldb/injection/product_mandatory.md)
certifies 1,442 mandatory requests among the 2,059 WDBench queries
whose simplified length has the form of a single nonconstant product.
On a separate, previously recorded price ledger, the mandatory phase
bought 270 successful requests before any ordering choice arose.
Every tested order for the remainder reached the same minimum of
327 purchases including that prefix. Atom count and two estimates
learned from these purchases all **lost to chronological order on
cost**. No new answer,
query completion, time, or storage result follows from this study.

## Scope

This [plan](../../../docs/vldb/injection/product_prefix_plan.md) was
recorded locally at `e83880d9a7b9bdb0688e08533082dd2ffd7d2195` before
the new scoring. The previous stages of the [same study](README.md)
had already inspected this data. These are retrospective controls.

[Structural and price receipt](mandatory-scores.json). The 2,658
original labels comprise 1,485 products of width one, 524 of width
two, 47 of width three, three of width four, and 599 outside this
grammar. Width counts distinct factors. Branch weights and repeated
powers are retained. Mandatory status is relative to the full catalog
of 2,059 products, with no additional graph facts.

| Prior disclosure | Observed products | Mandatory | Optional | Implied without a new purchase |
| --- | ---: | ---: | ---: | ---: |
| None | 0 | 1,442 | 617 | 0 |
| Earlier 2,377 measured lengths | 1,954 | 92 | 9 | 4 |

All 617 initial optional rows have an omission witness taking value
zero. Of those, 269 also have a positive witness. Among nine optional
rows after disclosure, seven have a zero witness and eight a positive
one. Neither analysis needed a branch in the blocker search.

At the initial stage 1,442 of 1,448 disjoint factor groups
contain only products of width at most two. These groups cover
1,552 labels. Of them 1,419 groups covering 1,482 labels meet the
[star criterion](../../../docs/vldb/injection/product_mandatory.md#5-exactly-the-solvable-catalogs-at-width-two)
for recovery at optimal cost with arbitrary hidden prices. The
remaining 23 groups fail that worst-case test. The six larger-width
groups lie outside its scope.

## Accounting

We replay the [1,280 MiB path diagnostic](../wd-cardinality-paths/RESULTS.md).
Its earlier 768 MiB failure still receives no credit. Among 481
assigned labels, the 558 attempts include 408 counts, 141 timeouts,
three cycle refusals, three missing seeds, two nested refusals and
one search cap. Logical price is one plus recorded searches and visits
per attempt. All 150 unsuccessful attempts remain charged at
1,501,141,892 total. The 408 successful attempts cost 2,197,946,677.
The inherited field `completed_debit` includes 415,952,453 units of
failed attempts preceding eventual successes, so adding that field to
the failure bill would double-charge those attempts.

The 24 controls are always paid, 19 in the grammar. Another 43
successes outside the grammar are fixed. Their cost plus all failed
attempts is 1,781,406,606 in every arm. The simulator opens only the
selected terminal scalars. Earlier observations, when used, cost
nothing here. The order of availability, deadlines, and prices under
a changed execution schedule are unknown. These totals serve only
as a comparison on the frozen trace.

## Effect of acquiring mandatory labels first

The second arm discloses 2,003 earlier exact lengths, many outside
the grammar. This removes nine further candidate targets, seven with
recorded successful attempts. Each wave below uses only information
available at its start. Unavailable labels are removed from the
decision space while retaining their historical charges. Reverse order
within each wave gives the same closure.

| Stage | Paid controls only | Also earlier lengths |
| --- | ---: | ---: |
| Candidate products excluding prior observations | 399 | 390 |
| Candidates with recorded successes | 341 | 334 |
| Products inferred before purchase | 0 | 19 |
| Wave one, successful / unavailable | 242 / 52 | 233 / 48 |
| Wave two, successful / unavailable | 28 / 4 | 14 / 1 |
| Successful mandatory cost | 1,688,641,226 | 1,585,884,418 |
| Remaining labels, successful / unavailable | 71 / 2 | 70 / 5 |
| Remaining groups after closure | 12 | 7 |
| Cheapest remaining successful certificate | 155,458,456 | 102,273,214 |

All 71 and 70 successful remainder labels are positive. Thus in
hindsight the choice there reduces to completing a basis. Prices,
including which requests eventually succeeded, remain hidden at
decision time. In the two arms 253 of 431 and 1,692 of 1,969 factor
lengths are determined when the ordering is frozen. For work-based
estimates 279 and 258 positive paid products supply evidence on 300
and 279 distinct factors respectively. The [scoring function](../../../docs/vldb/injection/product_forecast.py)
includes the declared exact medians, multiplicities and fallbacks.

## Price and negative findings

Every policy below the full replay charges 394 and 355 successful
requests respectively, including the fixed 67. The oracle needs
327 and 288 successes beyond those fixed requests. Every purchased
mandatory answer occurs in the oracle certificate.

| Residual policy | Paid controls only | Also earlier lengths |
| --- | ---: | ---: |
| Full trace, 408 successes | 3,699,088,569 | 3,699,088,569 |
| Stable label | 3,643,701,956 | 3,493,091,454 |
| Chronological | 3,635,468,897 | 3,480,181,500 |
| Parsed atom count | 3,636,250,975 | 3,480,426,709 |
| Estimated component lengths | 3,636,250,975 | 3,480,426,709 |
| Estimated component work | 3,636,250,975 | 3,480,426,709 |
| Full information for certificate selection | 3,625,506,288 | 3,469,564,238 |

The two learned estimates and atom count choose identical paid labels.
Their total costs exceed chronological by 782,078 and 245,209 units.
Chronological itself exceeds the oracle by 9,962,609 and 10,617,262.
Thus learning this particular static price proxy added no advantage
beyond counting atoms. The best replay policy also ties the earlier
chronological baseline on price.

Every inferred successful length agrees with its measured value,
14 in the controls-only arm, 17 plus 29 when earlier results are given.
Two unavailable targets inferred in the second arm agree with the
earlier projection arithmetic. Every residual ordering there except
stable label order also infers the same unavailable target checked
by the algebraic study. In the complete structural panel the four
implied requests overlap two projection and two algebraic deductions.
The [cross-check](mandatory-crosscheck.json) uses the field `later`
for these comparisons with subsequent mathematical studies of the
same trace. They do not constitute new direct successes or typed
bag verifications.

## Finite verification

[Exhaustive receipt](mandatory-grid.json) and [independent value
oracle](../../../docs/vldb/injection/product_mandatory_check.py).
For each nonempty squarefree catalog the first two rows enumerate
all observed subsets and all compatible observed signatures obtained
with latent coordinates in $\{0,2\}$. For each transcript we compare
every pending label with direct enumeration on $\{0,1,2,4\}$. The
last row runs the all-input star test without enumerating priors.
Some families overlap.

| Catalog type | Catalogs | Transcripts | Label checks | Distinct full signatures, summed | Universally solvable catalogs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pairs and unary, three variables | 63 | 2,653 | 4,593 | 324 | 31 |
| Pairs only, four variables | 63 | 3,191 | 5,322 | 424 | 25 |
| Pairs and unary, four variables | 1,023 | — | — | 10,600 | 170 |

Within this test family the finite alternatives suffice. At values
zero or two, every feasible sign change can use zero and two again.
On positive observed edges the fixed product is four. A unary
or odd cycle fixes all factors in its connected positive component
to two. In every free bipartite component, including an isolated
positive vertex, multiplying one color by two and halving the other
preserves the observed edges. A product varying with a free parameter
already changes under one such adjustment. Thus the larger grid can
witness a missing rank constraint as well. These checks include the
sign and feasibility of the returned omission witnesses.

The original 35 Boolean checks included only one unsatisfiable
formula. The [second series](mandatory-crosscheck.json) added four
deliberate contradictions in both clause orders, including a repeat
of that first contradiction. They required 25, 25, 61, 61, 133, 133,
65 and 57 rank systems respectively. Direct Boolean search agreed
throughout. A unit test forces a one-system budget to verify explicit
refusal. These controls make no claim about typical search size on
other catalogs.

## Replay

Use Python 3.14 and `UPSTREAM` pointing to the pinned WDBench
source checkout from the [first study](README.md). The latter two
commands use the published benchmark evidence. No graph reads are
required.

```sh
p=docs.vldb.injection
r=bench/results/wd-product-probes
python3 -B -m unittest "$p.test_product_mandatory"
python3 -B -m "$p.product_mandatory_check" | cmp - "$r/mandatory-grid.json"
python3 -B -m "$p.product_prefix_replay" "$UPSTREAM" | cmp - "$r/mandatory-scores.json"
python3 -B -m "$p.product_omissions" "$UPSTREAM" | cmp - "$r/mandatory-crosscheck.json"
```
