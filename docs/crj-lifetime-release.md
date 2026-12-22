# Recovering an optimal release order

The [sparse growth oracle](crj-lifetime-activation.md) can also
return a schedule. A budget query returns a word of `m+n` letters
or reports infeasibility. Calling it at the minimum budget yields
an optimal order using `O(m+n+q)` words of scratch, including
the positive input ledger. An independent price check costs
`O(m+n+q)` even if a billion pairs remain implicit.

```mermaid
flowchart LR
    subgraph Before
        A[Threshold] --> B[Boundary flags] --> C[Price decision]
    end
    subgraph After
        D[Threshold] --> E[Label every reachable middle port]
        E --> F[Forward to the exit]
        F --> G[Split at one certified port]
        G --> H[Release word]
        H --> I[Independent sparse price check]
        H --> J[Optional full pair replay]
    end
```

## One label instead of parent pointers

Cut the release grid at the middle column `j=floor(n/2)`. Split
any stripe crossing that boundary. The extra stripe costs at most
one extra `m` in the partition proxy, since neither new stripe
acquires any additional occupied row. On the cut replace each
reachable flag at row `i` by the nonzero integer `i+1`, keeping
zero for unreachable. Continue forwards, propagating **one** valid
label where previously a Boolean sufficed.

* On an occupied row, either allowed predecessor suffices.
* In a free block, any enabled incoming port on the adjacent side
  reaches an entire exit edge. An entry on the opposite side can
  reach its suffix starting at the same ordinal.
* For a nontrivial [signed transfer](crj-lifetime-transfer.md),
  descend within any successful range-maximum node to an actual
  eligible index. By the two-port criterion the entry connects
  to this exit. Propagate the entry's label. The descent costs
  at most another logarithmic search.

Inductively every nonzero label proves the existence of a path
from the origin through its named cut vertex to the current port.
After reaching the lower-right exit at budget `T`, its label `i+1`
gives certified subproblems from `(0,0)` to `(i,j)` and from `(i,j)`
to `(m,n)`. The two independently reconstructed segments can be
concatenated. Future prices depend only on the cut vertex.

## Cropping without forgetting fees

A subproblem stores its top-left balance, local positive points
and the full remaining acquisition totals and refunds of its rows
and columns. At its left side, a row total may include cells **to
the right** of the subproblem. Likewise a column total can include
charges below the subproblem. For example, after cropping away a
right-hand suffix, a row with no local marks can still have a
positive purchase. Even the final bottom boundary must check
column acquisitions before granting refunds.

The top-left child inherits the relevant parent totals. The
bottom-right child subtracts from each of its rows the local growth
in already crossed columns and symmetrically for columns. Its new
starting balance is the old balance plus the leading row totals
and leading column totals, less both sets of leading refunds and
one copy of every local point in their intersection. The two
discarded off-diagonal blocks therefore need no storage after
cropping. This is a single scan over the parent ledger and axes.

With just one column left, scan the two sides top to bottom.
While the left prefix is feasible and the crossing itself fits,
keep its latest valid crossing position. Each forbidden downward
step on the right invalidates every crossing at or above it.
Hence a surviving position suffices and none survives on failure.
A certified zero-height child has only one order.

## Work and memory

Process children in depth-first order and drop the parent view.
All pending subproblems use disjoint sublists of each axis and
disjoint subsets of the ledger. A constant number of additional
copies during splitting still fits `O(m+n+q)` words. With
`N=m+n+2`, the total reconstruction time for **one fixed budget**
is

```text
O(((m+n) log(2+n) + √(mnq)) log N).
```

Each level has total perimeter `O(m+n)`. At depth `d` every
width is at most `ceil(n/2^d)`. For row counts `m_i`, widths
`n_i` and internal point counts `q_i` on that level,

```text
Σ_i √(m_i n_i q_i) ≤ √(ceil(n/2^d)) Σ_i √(m_i q_i)
                   ≤ √(ceil(n/2^d) m q).
```

The last term sums geometrically through the final level. Apply
the stripe bound at each node. Binary search for the budget is a
separate cost and only requires Boolean ports.

## Billing and execution

The word contains one `r` per row in order and one `c` per column.
The [independent checker](../bench/vldb/crj/rectangle_proof/lifetime_release.py)
records the positions of those letters. Purchase a positive cell at
the earlier position of its two endpoints. Accumulate its two
contributions as refunds at the respective letter positions,
subtract the specified retentions from those refunds, then check
the prefix maximum **after purchases and before refunds**. This
takes one scan of each input array and no grid expansion.

To expand an order, process the remaining partners of the indicated
strip in increasing order. Once only one strip remains on either
axis, the rest of the actual pair order is forced. The checker can
normalize to the head-pair interface by replacing the first
instruction that would finish an entire axis, and all instructions
after it, by the remaining opposite strips up to the last pair.
Report uppercase letters and leave that pair implicit.

For an arbitrary release word, the price with delayed refunds can
exceed the realized price. For example, on a 1×3 product with
unit column charges and zero row charges, `rccc` bills three at
once. Each actual column finishes immediately and the peak is one.
Normalization yields `CC` and the last pair. Eager releases cannot
raise the price and the word at the minimum budget cannot improve
further, since every actual schedule is in the offline comparison.
Thus both peaks agree on the constructed optimum.

## Tests and transfer

The [witness receipt](../bench/results/crj-rectangle-proof/lifetime-release.json)
covers 5,000 signed blocks. Independent sets of source IDs check the
chosen label at all 129,450 ports, including 44,554 reachable from
several sources. The price checks cover all binary increment pairs
on both 2×3 and 3×2 products plus 3,000 seeded products through 6×6
with joint growth and residuals. Each of these 11,192 cases agrees
with exhaustive schedules. Expanding a word and its normalized form
gives identical partner orders and the expected peak with immediate
retirement. All 15 weighted path examples retain every per-pair
history and count under the recovered optimum.

At the already known optimal budgets on the generated 32,768²
hub and reverse permutation, each returned word has 65,536 letters.
The respective reconstruction totals are 557,025 and 11,517,520
occupied-row positions. These counts exclude price discovery and
independent validation one below the optimum. The receipt records
SHA-256 of the ASCII words without a line terminator.

### Four archived allocation profiles

The [matching analysis](crj-lifetime-matching.md) bounds the effect
of changing the exceptional partner permutation at these prices.

The [head-pair completion study](https://github.com/odysa/triplelight/blob/9427393b9e2628fa8f863f608416468895324c58/bench/vldb/unified/radical/results/spans/heads/completion.md)
records four distinct profiles over 30 trials. We independently
reconstruct its stated nominal bytes for these cases. Each clock
starts with 2,192 bytes at its first partner and adds 5,440 bytes
at its sole omitted edge. Proof mode adds another 3,216 bytes per
clock from opening to query end. The fixed cost is common across
orders.

| Profile | Positive cells | Fixed | Variable optimum | Total |
| --- | ---: | ---: | ---: | ---: |
| Scalar 4×4 | 9 | 71,014 | 32,720 | 103,734 |
| Scalar 8×8 | 22 | 78,958 | 41,568 | 120,526 |
| Scalar 32×32 | 94 | 189,342 | 146,784 | 336,126 |
| Proof 32×32 | 94 | 282,774 | 352,608 | 635,382 |

At side eight the archived word `RRCCRCRCCCRRRC` and recovered
`RRCCRRCCCCRRCR` both attain 120,526. See the
[completion receipt](../bench/results/crj-rectangle-proof/lifetime-completion.json)
for the other words. This comparison checks prices on the supplied
model. Obtaining the profile has its own peak, and these new words
have no native execution measurements.

## Reproduce

From a checkout with the recorded commit available, run

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_release_checks
work=$(mktemp -d)
commit=9427393b9e2628fa8f863f608416468895324c58
panel=bench/vldb/unified/radical/results/spans/heads/completion.tsv
git show "$commit:$panel" > "$work/completion.tsv"
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_completion "$work/completion.tsv"
```
