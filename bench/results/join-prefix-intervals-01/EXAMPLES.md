# Separating examples

Each distinct label below can be represented by a different IRI. The
weights can be degrees of a separate, fixed inner predicate. Zero degree
means that term has no inner match. The unrestricted examples require
only complete sorted subject rows.

## Comparing the two extreme fillings is insufficient

Use labels 0 through 10. Two unconstrained rows each choose seven terms.
Labels 4,5,6 have supply two and every other label has supply one.
Both rows always contain 4,5,6. Give all labels weight one except
w(5)=2 and w(6)=0. Ask for the mass of the first four slots.

| First row | First four mass |
|---|---|
| 0,1,2,3,4,5,6 | 4 |
| 4,5,6,7,8,9,10 | 4 |
| 0,1,4,5,6,7,8 | 5 |

The first two rows shown are the simultaneous minimum and maximum.
Even both linear clamping tests at their relevant thresholds 4 and 7
pass. Every variable term has weight one and the three exceptional
positions are occupied by fixed labels. The unchanging total over the
three fixed labels conceals their movement across the cut. The overlap
test uses supported terms from 4 through 7 and detects this. There are
70 feasible completions. Adding one to every weight gives the same
counterexample with strictly positive weights.

## Arbitrary eligibility can preclude a partition for one prefix

Five labels have supply one. Rows in order are

| Allowed | Size |
|---|---:|
| 0,1 | 1 |
| 2,3,4 | 2 |
| 1,2 | 1 |
| 0,3 | 1 |

Label 4 is forced in row two. There are two words, (0,2,4,1,3)
and (1,3,4,2,0). The cut after two slots is interior to row two.
It is invariant precisely when w(0)+w(2)=w(1)+w(3).
This admits the all-distinct profile (1,2,4,3,9), yet fails at
(1,2,4,5,9). A partition accepting the first profile must give every
label its own class, so it cannot reject the second. The final row
has a hole in its domain. This example concerns the more general unit
network and does not refute the interval theorem.

## A physical slot alone does not fix its inner offset

Take three single-slot gaps with allowed sets {0,1}, {2}, {0,1}.
Supplies are all one and weights are (1,2,5). Ordinal 3 belongs to slot
1 in both completions, but its inner offset is either 1 or 2.
The prefix at slot 1 is not invariant.

## An invariant left boundary alone is insufficient

Take two single-slot gaps admitting both labels 0,1. Each supply is one,
and weights are (1,2). For the witness (1,0), ordinal 1 has owner slot 0
and offset 1. The prefix W(0)=0 is fixed, yet the minimum weight at that
slot is one. The alternative (0,1) moves ordinal 1 to slot 1. Ordinal 0
has common address (0,0), even though the owner's label differs.

## The record bound can be attained

Give N≥2 distinct labels supply one and use N unconstrained singleton
gaps. All label permutations are legal. At the first cut, equality of all
N weights is necessary. A partition encoded by pair-equality edges
requires N−1 edges there. The interval certificate uses exactly that many
records overall. This is a bound for this representation. It does not
lower-bound every possible encoding.
