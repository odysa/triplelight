# Width-two product requests

**Outcome.** Sampling factor orders closes the leading worst-case
randomized gap for width two in the [oracle model](../../../docs/vldb/injection/product_pairs.md).
The selected WDBench workloads did **not** reward sampling. On the
largest retrospective panel, deterministic unary-first order attained
the unit optimum and beat every random choice tested. On the weighted
panel, changing which pair to buy made no difference after closure.
Prices still mattered when choosing a basis or a representative.

## Exact finite checks

[Finite receipt](pairs.json) and [replay](../../../docs/vldb/injection/product_pair_check.py).
Each nonempty simple graph and each binary assignment is a test. In
the second row any subset of the four unary terms can be present, so
some cases duplicate the first row. We evaluate a shared transcript
once for assignments with the same response vector. For each distinct
initial graph we enumerate all vertex permutations to obtain the exact
winner probabilities. Rational recursion over paid subsets computes
the expected request count for the frozen rates. Each table row
applies separately to earlier-endpoint and smaller-label ties.

| Available rows | Catalogs | Assignments | Response vectors per catalog, summed | Recursion states | Worst expected ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pairs on four vertices | 63 | 1,008 | 424 | 4,382 | 25/18 |
| Pairs and unary on four | 1,023 | 16,368 | 10,600 | 15,962 | 25/18 |
| Pairs on five | 1,023 | 32,736 | 15,311 | 756,506 | 13/8 |

The maxima match the single hidden edge in each complete graph. The
analytic upper bound leaves finite slack on these graphs. No mixed
input with $1<c<n$ attained it in the checked families. The proof's
leading asymptotic match leaves open the exact finite minimax ratio
over all pair catalogs.

In a separate fixed-seed sample of 512 catalogs including powers and
duplicates, 2,308 probes and 96 permutation draws sufficed to reconstruct
3,812 responses. These trials use the scalar oracle only. For an
adversarial star with a pendant positive edge, expected requests with
1,023 rows fell from 512.5 for uniform classes to 3.994628 under
earlier-endpoint ties. These large examples evaluate the closed form.
The checker verifies it by enumeration through seven vertices.

## Retrospective WDBench

[Paired scores](pair-ledger.json) and [replay](../../../docs/vldb/injection/product_pair_ledger.py).
The first cohort takes the same 2,377 exact lengths as the
[earlier study](README.md). Of 1,954 products, 1,905 meet the
two-factor restriction. The other 49 require larger supports and 423
exact lengths were already outside the product grammar. The remaining
281 of 2,658 benchmark queries have no exact length in that input.
This fixed input predates later supplements. These are selected
post hoc scalar answers with no engine timings or status promotions.

The 1,905 requests split into 1,382 disjoint factor groups. Buying the
only option, an empty-residual rank row or a singleton before any pair
choice took 1,743 requests. Only 20 groups reached competition, with
51 distinct remaining pairs, 46 positive and no repeated supports.
Seventeen were single stars. Every edge in such a star has a private
vertex, so all its lengths are necessary absent other information.
For each group the replay examines all adaptive transcripts, checks
recovery at each leaf, and sums exact expectations. There were at most
eight vertices per competing graph.

| Policy | Expected paid requests | Expected random draws |
| --- | ---: | ---: |
| Cheapest certificate | 1,793 | 0 |
| Fixed order, minimal classes or polynomial priority | 1,794 | 0 |
| Unary first, stable labels | 1,793 | 0 |
| Unary first, uniform live pairs | 1,793.2500 | 20.7500 |
| Unary first, vertex permutation with label ties | 1,793.2553 | 21.2143 |
| Unary first, vertex permutation with endpoint ties | 1,793.2727 | 21.2051 |

A uniform-pair draw chooses one live edge directly. A permutation draw
orders all vertices of the original graph, including draws rejected
after the first winner retires. They are different units and neither
is included in the price. The label order is stable across trials and
derived from the pinned input. We did not optimize it for this panel.

## Earlier controls and prices

Reprice on the same 481 assigned questions and 558 attempts as in the
[recorded path study](../wd-cardinality-paths/RESULTS.md). Keep all
150 unsuccessful attempts fully charged at 1,501,141,892 units in every
row, using `1 + visits + searches` per attempt. Start from 3,699,088,569
total units. Only successful answers on eligible rows can reduce this.
The 408 counted answers include 350 width-two-or-less requests. The
first sensitivity can skip controls. In the second and third, all 24
controls stay paid and available as evidence. A further sensitivity
takes the 2,003 earlier lengths as known. All arms assume eligible
successes are identifiable ahead of time and can be reordered at
recorded price. These scores cannot predict runtime or delivery rates.

| Setup | Targets | Requests on targets | Competing groups | Stable unary first, full debit | Cheapest, full debit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Success subset | 350 | 336 | 5 | 3,644,949,772 | 3,626,754,104 |
| Retain controls | 331 | 318 | 4 | 3,644,949,773 | 3,626,754,105 |
| Retain controls and use earlier lengths | 324 | 280 | 0 | 3,506,512,588 | 3,482,985,372 |

Every evaluated policy achieved the minimum **number** of requests
on these three panels. All three randomized policies tied stable
unary-first on price. The earlier polynomial priority incurred
1,010,530 additional units in each of the first two rows and tied in
the third. The prior-informed experiment has no random choices at
all, yet moving to the cheapest certificate could remove a further
23,527,216 units. Any benefit here would have to come from pricing
or another representation. The earlier unrestricted-width study
remains stronger on total savings. As before, the cheapest certificate
knows all successful values and prices for selection. The unit
competitive theorem applies before initial knowledge or prices are
introduced.

## Replay

Use Python 3.14 and the same pinned WDBench source checkout as the
[original study](README.md). No graph, server or WDBench query text
is included here.

```sh
python3 -B -m unittest docs.vldb.injection.test_product_pair_order
python3 -B -m docs.vldb.injection.product_pair_check | cmp - bench/results/wd-product-probes/pairs.json
python3 -B -m docs.vldb.injection.product_pair_ledger "$UPSTREAM" | cmp - bench/results/wd-product-probes/pair-ledger.json
```
