# Many uncertain pairs in one release

The [matching sensitivity test](crj-lifetime-scenarios.md)
uses one possible sharing failure per release. Here **any
number of priced pairs may share an endpoint**. The choice of
objective matters.

* Exact minimum worst **additive regret** reduces to at most
  `2q+2` ordinary or adjusted peak optimizations for `q` pairs.
  The ledger and the release witness stay sparse.
* Exact **relative** cost admits a polynomial grid algorithm
  for equal ticket weights. With arbitrary positive integer
  tickets, determining whether the minimax ratio reaches a
  given threshold is NP-hard already on two rows, even for
  deterministic policies allowed to change course after any cell.

```mermaid
flowchart LR
    subgraph Before
        A[One pair per clock] --> B[One split per scenario]
    end
    subgraph After
        C[Arbitrary priced cells] --> D[Additive regret]
        D --> E[Split the opening suffix]
        E --> F[Separate row and column charges]
        F --> G[Monge sweep]
        C --> H[Worst ratio]
        H --> I[Equal fees and an opening count]
        H --> J[Unequal fees and an interior worst subset]
    end
```

## Model

Use the [shared allocation contract](crj-lifetime-shared.md).
Every cell of an `m×n` product is mandatory, including zero-price
positions. Rows and columns each see partners in increasing
order. Known objects may have multiple triggers, retain some
value and refund the rest on their last designated retirement.

At each of `q` specified cells `e`, a ticket of positive integer
weight `w_e` can be shared through both endpoint retirements,
or split into two tickets, one expiring at each endpoint. Both
copies cost `w_e` and all purchases precede refunds. The hidden
set `S` of split cells is fixed. The outcome at a cell is revealed
only when its processing is irrevocable. No other observation
reveals it. Write `w(X)=Σ_{e∈X} w_e` and `A(S)` for the offline
peak optimum on the same input. Set `A=A(∅)`.

The policies in the two upper bounds are deterministic and
commit to the visit order. Equivalently use release words for
the optima, since [projection and expansion](crj-lifetime-shared.md#release-prices)
are independent of `S`. All guarantees concern peak charge.

Each release move opens a set `X` of newly covered priced pairs.
When completing row `i` after `j` column releases, these are
the specified cells in row `i` at columns `j` and later. The
column rule is symmetric. For a fixed release word these sets
partition the tickets. Their settled charges are independent
of all split choices, and the trial on a move of full-sharing
price `b` is

```text
b + w(X ∩ S).
```

The same formula yields lower bounds on policies that **commit
to a whole strip** at each decision. Follow such a policy on
full sharing and project its actual retirements to a word.
For any move in that word and any split set confined to its
`X`, the policy sees no different answer before committing the
strip containing the move. Earlier visits in that strip cannot
change the commitment. This also covers a forced tail that
retires several opposite clocks. The projected move price on
that split set is a lower bound for the actual paid peak.
Thus if a worst input for a proposed word can always be confined
to one `X`, feedback between completed strips gives no advantage.

## Additive regret

For a fixed move maximize `b+w(X∩S)−A(S)`. First remove failures
outside `X`. This cannot increase the comparator. Then add the
missing failures inside `X`. Each adds its full weight to the
trial and increases the comparator by at most that weight, as
seen by reusing its previous optimal word. Thus `S=X` is worst
for that move. Taking the maximum over moves gives exactly the
word's worst regret.

For each possible opening set write

```text
φ(X) = w(X) − (A(X)−A).
```

The worst regret of a word is its peak under the adjusted move
price `b+φ(X)`, minus `A`. Moreover `φ(∅)=0` and adding a ticket
to any set increases `φ` by between zero and that ticket's weight.

Process each row's tickets from right to left. For ticket `e`
let `u_e` be the increment of `φ` when prepending it to the
suffix seen so far. Define `v_e` by scanning its column from
bottom to top. There are only `2q` increments. For every row
move `φ(X)=Σ_{e∈X}u_e`, and similarly with `v` on a column
move. The two charges for one ticket can differ.

### Directional prices still permit clipping

Fix a ticket of weight `w` at `(r,c)` with charges `u,v`.
On a vertical move completing row `i`, as the column prefix
increases past `c` its contribution changes by

```text
+w  for i<r       the future row has yet to open the ticket
−u  for i=r       the current row no longer owes the surcharge
−w  for i>r       the ticket is already closed.
```

Since `0≤u≤w` these changes are nonincreasing in `i`, exactly
the [Monge condition](crj-lifetime-monge.md#why-the-previous-path-can-be-shortened).
Known object prices are Monge and contributions add. The
rightmost crossing and path recovery therefore remain exact.

In the [shared tree](crj-lifetime-shared.md#sparse-sweep-with-conditional-refunds)
the ticket initially contributes zero through index `2c`,
`w+v` at `2c+1`, and `w` thereafter. On entering row `r` add
`w+u` through `2c`. After the crossing remove `u` on the same
prefix, `v` from `2c+1` and `w` from later positions. The first
update needs a global shift and one suffix. The second uses a
global shift and two suffixes. In particular the price at an
odd trial leaf stays at least its following settled price,
which preserves the search for settled crossings.

The [solver](../bench/vldb/crj/rectangle_proof/lifetime_regret.py)
computes the initial optimum and a word. Within each growing
suffix, keep an optimal witness and its prices. Adding a split
only increases the first covering move's price. If that still
fits the old peak, the same word certifies the new optimum and
needs one price update. Otherwise solve that suffix afresh.
Each row or column starts from the original witness. Roll
back only the changed entries, so screening adds linear work
between fresh solves.

Let `I` count known object descriptions, including explicit
trigger and owner incidences, `D=m+n+q+I`, and `U` bound the
sum of all possible charges. With `k≤2q` fresh solves, the
time is `O((k+2)D log(2+n) log(2+U))` and storage is `O(D)`
words. Input tickets are supplied in row-major order. No
sorting or dense expansion is required. The additive optimum
is attained by expanding the adjusted optimal word.

## Relative cost with equal ticket weights

Assume `q≥1` and every uncertain ticket has weight `p`.
For a move with opening set `X` only consider split subsets
of `X`, again because any other split can only hurt the
comparison. This time a strict subset may suffice.

For a bound `L` on an **alternative** word, find the maximum
number `C_X(L)` of tickets from `X` that can be split with
some word costing at most `L`. A candidate move on this
alternative word of baseline price `a` opening `Y` is forbidden
if `a>L`. Otherwise reward it by

```text
min( |X∩Y|, floor((L−a)/p) ).
```

Along a path the `Y` sets partition all tickets. Thus all
these rewards can be realized simultaneously and no greater
reward is possible. A maximum-sum grid path gives `C_X(L)`,
or reports infeasibility. The proposed move's worst ratio is

```text
max_L (b+p C_X(L)) / L
```

over feasible `L` of the form `a+pj` for any grid move and
`0≤j≤|Y|`. Indeed every input optimum has this form. Conversely,
a reward witness has some comparator of cost **at most** `L`,
so the ratio against the true optimum is at least the candidate.
A final minimum-bottleneck grid path over these worst move ratios
gives the exact policy.

This [second solver](../bench/vldb/crj/rectangle_proof/lifetime_unit_ratio.py)
uses a full grid. There are `E=2mn+m+n` moves,
`G≤2q+1` distinct opening sets, and `L₀≤E(1+Δ)` price levels
for maximum incidence count `Δ`. The main reward passes
visit `O(E G L₀)` edges, each using arithmetic and intersection
and population count on `q` bits. Explicit construction checks
all incidences for each edge. This is a polynomial result with
larger costs than the sparse additive sweep.

## Relative cost with unequal ticket weights

Here is a lower bound using
[Karp's exact zero-one Knapsack problem, item 18](https://sites.cc.gatech.edu/classes/AY2010/cs6505_spring/lectures/karp.pdf#page=11)
on positive integers. Given positive weights and target `B>0`,
append one weight `3B`. The target is unchanged and the new
total `W` satisfies `W>3B`. Write the resulting list as
`w_1,…,w_l`. Let `P=4W`, `Q=P+B`, `R=W+B` and `A=6W+B`.

Take a `2×(l+1)` product. Use the following known allocations,
with no retention.

| Cell | Amount | Refund when |
| --- | ---: | --- |
| `(0,0)` | `P` | Row 0 retires |
| `(0,0)` | `R` | Column 0 retires |
| `(1,1)` | `Q` | Column 1 retires |

Uncertain tickets are `(0,j)` of size `w_j` for `1≤j≤l` and
`(1,0)` of size `W`. Let `z` be the total split weight in the
top row and `e∈{0,W}` the extra charge at the large bottom ticket.

There are two relevant orders.

* Finish row 0 first. At its last cell pay
  `P+R+W+z=A+z`. The forced bottom row next costs
  `R+2W+e` at column 0 and `Q+2W=A` at column 1, then
  weakly less. This order costs `A+z`.
* Finish column 0, then row 0. The first two strips cost
  `P+R+W+e=A+e` and `P+2W+z=A+z−B`. The next move costs
  `A` again. This order costs `A+max(e,z−B)`.

If both columns zero and one finish before row zero, then
`P` and `Q` overlap, costing at least `8W+B`. This exceeds
even `A+W`. All other interleavings are bounded below by
the two relevant orders via their retirement words. Thus the
offline optimum is the smaller of the two displayed prices.

For row zero first, `e=0` is always worst at a fixed `z`.
The ratio there is

```text
1 + z/A                for z≤B
1 + B/(A+z−B)          for z≥B.
```

It reaches `1+B/A` exactly at the target weight. Consequently
a no-instance admits a fixed policy **strictly below** that
threshold.

For a yes-instance fix the top-row outcomes with `z=B`.
The outcome at `(1,0)` is still hidden until a deterministic
policy commits to finishing column zero. Even a policy that
interrupts strips may first complete only row zero or column
zero. If the policy completes row zero first, choose `e=0` and
obtain ratio `1+B/A`. Otherwise choose `e=W` and obtain at
least `(A+W)/(A+B)>1+B/A`, using `W>3B`. These are two
fixed completions of the same prefix. The argument requires no
change of outcomes during execution.

Thus testing whether the deterministic minimax ratio is at
least `1+B/A` decides the original instance in either policy
model. This is a binary-weight hardness result. It supplies
neither a constant approximation gap nor a corresponding
lower bound for randomized policies.

## Checks

The [independent replay](../bench/vldb/crj/rectangle_proof/lifetime_regret_checks.py)
recomputes the price of each word on each hidden assignment,
without the suffix adjustment. For additive pricing it covers
all weights in `{0,1,2}` on 1×1, 1×3, 3×1, 2×2, 2×3, 3×2,
with zero denoting absence, and 192 seeded cases with known
background objects. This checks 746,540 word and assignment
combinations. On 1,273 tickets the row and column adjustments
differed. A 2,048² diagonal control with a large known initial
allocation required no fresh solves after the baseline.

The equal-price ratio oracle agrees on 742,560 further
combinations, including every nonempty support through 3×3.
The two-row construction has 82,176 direct word-price checks.
The [receipt](../bench/results/crj-rectangle-proof/lifetime-regret.json)
can be regenerated with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_regret_checks
```
