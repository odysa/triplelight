# Which cache limits must hold together?

A dependency reviewer can retain 64 answer words between batches. In
the Rust subscription numbered 29 there are 51,040 pairs of positions
at which we could check the cache jointly. **Exactly two pairs change
the best bound, even if all the other pairs are checked.** Each adds
half a unit. Together they certify the optimum without rounding.

| Pairs checked in addition to all individual gaps | Exact minimum in the relaxation |
| --- | ---: |
| None, or all 51,038 other pairs | 1,949 |
| Also (56,57) or (216,217) | 1,949.5 |
| Both special pairs | 1,950 |

This holds for **every subset** of pairs. A check at one gap or pair
can use the complete distribution of each column's history. It asks
whether some joint distribution with those marginals meets the limit at
the selected positions. Different checks may use different couplings.
Enforcing a single coupling everywhere would impose the original
capacity constraints. The 320 positions include the final empty gap.

The [subscription archive](../repeated-subscriptions-01/README.md) and
[ordinary price study](../subscription-prices-01/README.md) already
established the integer optimum. Here the question is how much
information a price must combine to certify it. This replay uses their
demands, answer tables, schedules, ordinary prices and mixtures. It
does not rely on stored optimum values or signed exclusion witnesses.

## How two positions defeat separate checks

Two relaxed histories with equal probability have bills of 1,939 and
1,959. Swapping a column's **entire history** between them preserves
its distribution and the mean bill.

| Gap after batch | First history | Second history | Mean |
| --- | ---: | ---: | ---: |
| 56 | 67 | 61 | 64 |
| 57 | 66 | 62 | 64 |
| 216 | 66 | 62 | 64 |
| 217 | 65 | 63 | 64 |

For each of the 320 gaps, some choice of swaps makes both histories fit
there. At gaps 56 and 57 the combined load starts odd and every column
swap changes it by an even number. Both means are tight, so a feasible
coupling would have to load exactly 128 words across the pair in every
realization. The same obstruction occurs at gaps 216 and 217.

The [proof](PROOF.md) gives two explicit inequalities and three matching
upper witnesses. The upper witnesses come from exchanging one stay for
another in the second history and optionally dropping one stay in the
first. These small changes show why the other 51,038 pairs together
cannot extract any further gain.

## Results across all 40 subscriptions

Each entry in the last column rounds a lower bound up **separately for
each subscription** before adding. Feasible plans cost 41,051 in total.
Clearing the cache at the update costs 41,244.

| Prices allowed | Sum of checked lower bounds | Sum of ceilings |
| --- | ---: | ---: |
| Ordinary capacity prices | 41,045.25 | 41,047 |
| Also individual-gap inequalities | 41,046.75 | 41,050 |
| Also (56,57) on roster 29 | 41,047.25 | **41,051** |
| Also (216,217) on roster 29 | 41,047.75 | **41,051** |

Individual-gap inequalities improve six unrounded bounds and close three
of four integer shortfalls. Roster 29 accounts for the fourth. Its
upper witness proves 41,050 is the best possible sum of ceilings using
only individual-gap checks in this model. The unrounded strengthened
sums may admit further improvements on other rosters. The
[report](report.json) includes all forty rows and the attempted price
changes, including rejected and weaker trials. Numerators are in eighths
of a logical tariff unit.

### Why the initial scan was misleading

The eight nontrivial mixtures released with the earlier price study all
violate some individual-gap inequality by ½ for the event groupings.
On these points the best two-gap violation is also ½ on every roster.
All expected capacity constraints hold. The other 32 certificates
are single feasible histories.

| Grouping on the eight mixtures | Violated single positions | Violated pairs with both weights positive |
| --- | ---: | ---: |
| Stays considered separately | 0 | 0 |
| Common destination event | 104 | 2,524 |
| Common source event, reversing time | 104 | 2,593 |

The scan covers all 417,017 distinct time-ordered pairs within those
rosters. Every violated pair includes an individually violated position.
Reoptimizing the mixture on the same ordinary minimum exposes the
conflict on roster 29. At this new point the exact column check rules
out 15 pairs. The event inequalities detect the same eight on either
time orientation. **Seven conflicts are invisible** to that family.
Neither quarter-weight variant adds a detection here. Exchanging a
single stay removes 13 of the 15 conflicts without changing the bill.

### Price controls on roster 29

| Gap pairs | No change | Remove capacity prices only | Charge inequalities only | Both changes |
| --- | ---: | ---: | ---: | ---: |
| (56,57) | 1,949 | 1,940 | 1,925 | 1,949.5 |
| (216,217) | 1,949 | 1,933 | 1,932.5 | 1,949.5 |
| Both | 1,949 | 1,924 | 1,908.5 | 1,950 |

Both changes separately worsen the bound. Two state calculations, one
selecting incoming hits and one selecting outgoing stays, agree on all
admitted price trials. Each new row cancels five service discounts and
preserves submodularity.

## Reproduce

Keep this directory alongside the two linked archives. From this directory
use Python 3.12 or 3.14 with assertions enabled. No external packages,
graph downloads or database process are required.

~~~sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror replay.py --search
~~~

Both invocations check the [input hashes](inputs.json), rebuild the
report byte for byte and run [negative controls](negatives.py). The
second also reconstructs six individual-gap directions, both mixed
inequalities and the changes used to generate [all alternative
histories](witnesses.json). The default verifier uses no LP solver.
Discovery uses the sibling archive's exact rational simplex.

This is a retrospective check of a logical read, write and validation
model. The histories can use future requests and changes. No engine
defaults, wall-clock performance, SPARQL answer checks or memory usage
are evaluated here.
