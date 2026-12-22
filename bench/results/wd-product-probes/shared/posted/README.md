# Posted factor prices on WDBench and synthetic catalogs

The [algorithm](../../../../../docs/vldb/injection/shared/posted/README.md)
achieves the best possible leading coefficient for unit factor prices.
On the measured WDBench products, **there was no random choice to make**.
Exactly one of 1,863 first uses could be avoided in the larger panel,
none on the path trace. After the initial vertex cover and free
deductions the policies had only one action left across both panels
for each price scheme. Stable scalar inference bought fewer complete
probes than any new policy. This is negative evidence for using
these guarantees alone to choose a physical query plan.

The [analysis schedule](../../../../../docs/vldb/injection/shared/posted/plan.md)
was stored locally at `e82266fa74912aa5fb9326a8316eec24ed84d644`
after the earlier [measurements](../README.md).
[Workload receipt](workload.json). Prices are either one per
first use or one per atom of the canonical factor at its first
use. Both exclude later occurrences entirely. A separate scalar
ledger charges each probe even when its factor set is free.

## First 2,377 exact lengths

From the 2,658-query corpus keep the same earlier 2,377 lengths
as the preceding analysis. Of these, 374 are unsupported and
49 are sums. Another 49 monomials require more than two distinct
factors. Charge all 472 outside rows as one scalar each and keep
the 281 unknown lengths out of the price comparison.
The remaining 1,905 unary or pair products decompose into 1,382
independent graphs. No policy received any earlier values.

| Policy | Probes on 1,905 | Factors | Atom price | Scalars with fixed successes |
| --- | ---: | ---: | ---: | ---: |
| Buy all | 1,905 | 1,863 | 3,611 | 2,377 |
| Cheaper scalar certificate | 1,793 | 1,862 | 3,610 | 2,265 |
| Stable scalar inference | 1,794 | 1,863 | 3,611 | 2,266 |
| Earlier protected closure | 1,904 | 1,862 | 3,610 | 2,376 |
| Each of four posted-price policies | 1,904 | 1,862 | 3,610 | 2,376 |

The unit-price cover used 1,586 centers, leaving 277 outside
vertices and 111 search groups. With atom prices it used 1,583
centers including 44 repairs, leaving 280 vertices and 113
groups. Both had just two graphs with overlapping groups.
Each choice of cover led to 1,383 distinct closed states across
all 1,382 graphs and no disagreement or refusal.

## Earlier path measurements

Retain the [original failed heap and larger diagnostic](../../../wd-cardinality-paths/RESULTS.md)
separately. Here use the latter's 408 successes. Withhold its
24 successful controls as fixed charges and supply no prior answers.
Of the other 384, exclude 16 unsupported cases, 27 sums and 10
wider monomials. This leaves 331 successful purchases available.
All 150 failures still cost 1,501,141,892. With the 77 fixed
successes the constant debit is 1,784,950,095. A scalar's debit
is one plus its recorded searches and visits.

| Policy | Probes on 331 | Factors | Atom price | Total scalar debit |
| --- | ---: | ---: | ---: | ---: |
| Buy all | 331 | 339 | 709 | 3,699,088,569 |
| Cheaper scalar certificate | 318 | 339 | 709 | 3,626,754,105 |
| Stable scalar inference | 318 | 339 | 709 | 3,644,949,773 |
| Earlier protected closure | 331 | 339 | 709 | 3,699,088,569 |
| Each of four posted-price policies | 331 | 339 | 709 | 3,699,088,569 |

Here all 250 graphs closed immediately after buying the cover and
taking the neighbors of observed positive centers. The unit cover
used 295 centers, the atom cover 291 including 14 repairs.
Both again had two graphs with overlapping groups. Neither had a
choice of groups. Withholding the controls also changes the
comparison against the earlier 341-target scalar experiment.
We do not splice the two scores. No measured failure gained
status or credit, and no elapsed-time or cache claim follows.

## Where the algorithm actually chooses

The separate [finite receipt](finite.json) uses all nonempty
subsets of the ten unary and pair supports on four vertices, all
nonempty subsets of the ten pairs on five vertices, and 200
seeded catalogs with duplicates on up to six vertices.
Unused vertices disappear. Each binary assignment induces an
answer vector. For every distinct vector, enumerate every
vertex disclosure and keep those distinguishing the vector
from every other answer. Check that their intersection itself
suffices and equals the formula in the proof. This reference
procedure does not use ranks or residuals.

Score each vector three times, at unit prices and at increasing
and decreasing powers of three in vertex order. Use exact
transition probabilities, summing over distinct closed exposed
sets. Verify every predicted answer. Check the mandatory sponsor,
exposure, witness and per-variable risk inequalities separately.

| Family | Distinct vectors across catalogs | Priced cases | States | States offering choices | Cases with differing expected payments |
| --- | ---: | ---: | ---: | ---: | ---: |
| Four | 10,600 | 31,800 | 34,389 | 349 | 37 |
| Five | 15,311 | 45,933 | 64,436 | 5,826 | 1,510 |
| Six | 6,402 | 19,206 | 21,953 | 672 | 119 |

No check failed. The largest ratios on the six-vertex sample
were $5/3$ for the minimum-price, inverse-square and rounded tuned
choices, and $1691/800$ for the inverse-price choice. Different
inputs can realize each maximum. These summaries carry no
out-of-sample interpretation.

The lower family has 2, 4, 6 or 8 centers, one or three private
leaves each, price 1 or 17 per leaf. Test every hiding position.
At eight centers, three leaves and price 17, the offline charge
is 59. The largest deterministic charge is 416. The average
over hiding positions is 237.5 under all four policies, as forced
by the proof. The randomized algorithms give this same expected
charge **on every position** by symmetry. The fixed deterministic
order instead has a position eliciting all 416.

## Exact implementation and replay

The tuned executable rounds $p$ to the nearest $q/64$ using
integer inequalities. With $p$ fixed to that rational exponent
it rounds each $d^p$ upward on a $2^{-16}$ grid by six integer
square roots. Its rate is therefore between $1/(1+2^{-16})$
and one times the exact rate for $q/64$. The risk test uses
two such margins, one on the rates summed for the optional
vertex and one for the remaining mandatory price.
The proof for exact $p$ describes an ideal policy.
Relative to that policy, rounding the exponent changes the
ratio of any two rates by at most
$(\sum_v g_v)^{1/128}$ for these positive integer prices.
For exponents one and two the implementations use the exact
rates directly. Scalar decisions never inspect the witness
checks or unread answers.

From the repository root, use the same
[pinned WDBench checkout](../README.md) at `$SOURCE`.

```sh
m=docs.vldb.injection.shared.posted
r=bench/results/wd-product-probes/shared/posted
python3 -B -m unittest "$m.test_posted"
python3 -B -m "$m.finite" | cmp - "$r/finite.json"
python3 -B -m "$m.workload" "$SOURCE" | cmp - "$r/workload.json"
```
