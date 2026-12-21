# Exact advice and randomization for unit clock lifetimes

How many bits about future allocations suffice to avoid a second live
clock? For this dense partner-order model the answer is the number
needed to interleave **every second charged endpoint on each axis**.
A wrong prediction can be repaired after the first unexpected allocation.
This also gives exact minimax ratios for oblivious inputs, with a finite
difference between private and public randomness.

```mermaid
flowchart LR
    subgraph Before
        A[Complete release path] --> B[One strip per endpoint]
    end
    subgraph After
        C[Interleaved second endpoints] --> D[Commit corner]
        D --> E[Finish activated side or follow next marker]
        E --> F{Other side allocated}
        F -->|no| G[Retire completed strip]
        F -->|yes| H[Finish perpendicular strips through that hit]
        H --> D
        G --> D
    end
```

## Model and answer

Use the [dense online lifetime model](crj-lifetime-balance.md) with
`m,n≥1`. Number **both axes from zero**. Each row `i<m−1` acquires
exactly one unit at one unknown partner `α_i∈{0,…,n−1}`. Each column
`j<n−1` acquires exactly one at `β_j∈{0,…,m−1}`. Every such endpoint
is mandatory, including one whose first unit is on its last request.
The last row and last column never acquire. A charged clock holds its
unit through its final payment. Immediately afterward destroy that
clock and all its state. Charge after both acquisitions and before
either drop. There is no scratch, retained output or residual fee.
Only the two increments at a committed cell become observable. In
particular all final endpoint capacities are already specified.

The promise is that the best partner-order-preserving schedule has
peak one. The all-neutral `1×1` input has zero cost and is excluded
from ratio statements. A single nontrivial axis gives a unique order.
The input is fixed before random choices. One message from an oracle
knowing the input has at most `K=2^b` possible values. It can be
shorter internally, but receives no extra channel through its length.

```text
A = floor((m−1)/2)     B = floor((n−1)/2)     N = binom(A+B,A) .
```

| Information and policies | Best worst-case ratio |
| --- | ---: |
| Deterministic, K<N | 2 |
| Deterministic, K≥N | 1 |
| Advice before private coins | 2 − 1 / ceil(N/K) |
| Randomness shared with the advice oracle | 2 − min(1,K/N) |

The randomized rows price the expectation of the peak on each fixed
input. At `b=0` both give `2−1/N`. Letting both dimensions grow proves
that no randomized policy can improve the uniform factor two of the
general lifetime theorem against oblivious inputs. This lower bound
already holds when all terminal capacities are known.

## Recognizing the promise

An input is feasible at peak at most one exactly when there is no
charged pair with

```text
α_i ≤ j   and   β_j ≤ i .
```

Necessity follows at the pre-drop snapshot of `(i,j)`. For sufficiency,
start with the unprocessed rectangle `[x,m)×[y,n)`. Everything outside
has been served. No unfinished clock currently holds a unit. If there is
no remaining `j` with `β_j≤x`, finish the whole row `x`. It can activate
only itself. Otherwise choose any such `j`. For every charged `i≥x`,
the forbidden pair implies `α_i>j≥y`. Complete column `y` instead.
Both choices restore the initial form on a smaller rectangle.
Finish a lone neutral row or column in the unique order.

Suffix minima of `β` check all `α` in linear work. During construction,
a surviving column cannot satisfy `β_j<x`, since that would leave a
live unit. A table of the last column with each given activation row
therefore suffices to choose a feasible release at every step.

An equivalent characterization of optimal release words puts row `i`
before column `j` whenever `α_i≤j`, and column `j` before row `i` if
`β_j≤i`, for charged endpoints. At `(i,j)` a row already live must
retire before that column can activate, since the latter has yet to
complete and must eventually pay. This gives the first precedence.
The other is symmetric. Conversely, completing strips in a release
word satisfying those precedences never activates a later endpoint on
the other side. Any such word supplies a valid advice message.

## A decoder that survives a wrong word

Mark the charged rows with **odd zero-based indices** `1,3,5,…` and
the analogous columns. These are the second, fourth, sixth and later
even positions when counting from one. Every pair of consecutive
charged endpoints contains a marker. An odd number of charged endpoints
can leave its last endpoint unmarked. Neutral endpoints never get
markers. Record only the interleaving of marked retirements in an
optimum. The order within one axis is fixed, so there are `N` possible
messages and a lexicographic rank uses `ceil(log₂ N)` bits. Standard
subset ranking counts completions starting with each next symbol by
binomial coefficients. Its arithmetic and the memory for the advice
are external to the clock objective.

Use the same clean remaining rectangle as in the feasibility proof.
When only a neutral axis remains, handle its partners in order.
Otherwise do the following.

1. Commit the corner `(x,y)`. If either clock activates, finish that
   clock's strip. The forbidden-pair condition excludes another
   activation anywhere along it.
2. With an empty corner, use the side with the earliest **unretired**
   marker in the supplied order. If one side has no marker left use
   the other. If neither does, choose rows. A forced earlier retirement
   can remove a marker out of advice order. Skip that marker thereafter.
3. For a row choice visit `(x,y+1),(x,y+2),…`. Either finish normally
   or stop immediately upon the first column activation at `(x,j)`.
   The opposite choice uses the transposed procedure.

With correct advice step 3 cannot activate a column. Such an activation
would require `β_j=x`, with `y<j<n−1`. In every optimum column `j`
must retire before row `x`. In particular columns `y,y+1` both retire
before row `x`. They contain the first unretired marked column,
which therefore precedes **every** remaining row marker. The rule would
have chosen columns. This proof does not require earlier releases to
coincide with the advised complete path. It uses only the remaining
markers. The argument for a column choice is identical after swapping
axes.

For example, take `m=3,n=4` with `α=(3,3)` and `β=(0,1,0)`.
The first corner forces column zero. The marker at column **one**
still warns that columns one and two must go first. Marking only
column zero instead would leave no warning, and a row choice now
activates column two while column one is still unfinished.

**Recovery after a wrong guess.** Suppose `j` did activate on a row
sweep. Row `x` cannot have activated yet, since both would then be live
at that cell. All earlier columns of this sweep are uncharged. Finish
columns `y,y+1,…,j` in that order, beginning each at row `x+1`.
The prefix through row `x` was already committed in all of them.
No later charged row `i>x` can activate at any `k≤j`, since
`α_i≤k≤j` and `β_j=x<i` would violate the criterion at `(i,j)`.
Each earlier column therefore pays at most its own unit alongside the
held unit of `j` and is destroyed before proceeding. After completing
`j`, the rectangle starting at `(x,j+1)` is clean again. A repair
actually costs peak two since the earlier column `y` is mandatory
and must still pay. Transpose for the other direction.

This procedure never restores a destroyed clock. It does not probe
an uncommitted partner. At each pause the decoder needs only the current
strip or the current repair interval, the two boundaries and the
remaining marker positions. Its work apart from decoding the advice
is linear in the number of committed cells. Any guess has peak at most
two and one correct guess is available on every promised input.

## Hidden words and exact advice prices

Construct one input for each interleaving of `A` row symbols and `B`
column symbols. Start at `x=y=0`. While both symbol types remain,
apply the next symbol.

* For a row symbol set `α_x=y+1`, `α_(x+1)=y` and increase `x` by two.
* For a column symbol set `β_y=x+1`, `β_(y+1)=x` and increase `y` by two.

Once one type runs out the suffix is determined. Assign every unassigned
charged row its unit at the last column and every unassigned charged
column its unit at the last row. This also handles an extra unpaired
endpoint. The two neutral endpoints remain free.

Offline finishes the two indicated strips, earlier then later, at each
step. Each of these strips activates only its own unit. In particular
no later trap charges an earlier opposite strip. The remaining terminal
units can be served sequentially. Thus the optimum is one, including
rectangular and odd dimensions with a positive denominator.

Consider two words at their first disagreement. All earlier traps
coincide. There are two charged endpoints available on both axes at
the current `(x,y)`. Until at least one of `(x,y+1)` or `(x+1,y)`
is committed, a legal order can have seen only cells with `i<x` or
`j<y`, or the corner. Their observations agree, including terminal
drops. Unassigned terminal activations cannot leak a bit earlier.

Choosing `(x+1,y)` first in a row trap activates row `x+1`.
That row cannot finish before `x`, whose unit is still due at
`(x,y+1)`. The charges necessarily overlap. In a column trap the
opposite choice has the same consequence. Hence a deterministic
strategy with one fixed message succeeds on at most one hidden word,
even if it uses arbitrary interior cells and retains the entire past.
This is an all-or-nothing use of the
[string guessing method](https://doi.org/10.1016/j.tcs.2014.06.006).

For any input let `p` be the probability of peak one. Every other
outcome costs at least two, so its expected peak is at least `2−p`.
For the recovering decoder this is equality.

* Deterministically, fewer than `N` messages leave a hidden path
  unsupported. With `N` messages the exact marker rank suffices.
* With private randomness, fix a message. Its success probabilities
  over the hidden inputs sum to at most one by fixing the random tape
  and averaging. Some message serves at least `ceil(N/K)` hidden inputs,
  and one has success probability at most `1/ceil(N/K)`. Randomizing
  the pre-coin advice does not improve on its best fixed message for
  each input. Conversely split the marker ranks into at most `K`
  balanced parts. Send the part containing an optimal word and choose
  a rank in that part uniformly.
* With shared randomness, fix the shared tape. Even the union of all
  messages accounts for at most `K` successful hidden paths in total
  probability. Average over the tape and divide by `N`. Conversely
  choose a uniformly rotated window of `min(K,N)` consecutive ranks
  on the cyclic rank order. When an optimal word lies in that window
  send its position. Otherwise choose an arbitrary position and recover.

In the last two lower bounds the hard input is fixed independently of
the random choices. The private and shared cases differ, for example,
at `m=n=10` and two bits. Among `N=70` words the respective ratios
are `35/18` and `68/35`.

## A different lower bound when all joint increments are known

Drop the unit promise's requirement that all but the last two clocks
must charge. Instead reveal the sum of both increments on **every**
cell in advance. For a `2g×2g` product split the diagonal into `g`
disjoint two-by-two blocks. In each block independently choose one
row or column trap as above. Each off-diagonal cell in that block
acquires one unit. All other increments are zero. The split between
endpoints remains hidden. Offline can complete the charged two
endpoints, then the uncharged pair, before moving to the next diagonal
block. The optimum is one.

The first differing block again hides its orientation until an
off-diagonal commitment. For `2^g` hidden paths the same counting
argument gives a no-advice randomized lower bound `2−2^(−g)`. This
is a separate information model. If both all joint acquisitions and
all terminal refunds are supplied, each order's cost is known and
there is an exact offline solution.

## Independent checks

The [decoder](../bench/vldb/crj/rectangle_proof/lifetime_markers.py)
is a generator. It receives two bits only after yielding the next
pair. The [interpreter](../bench/vldb/crj/rectangle_proof/lifetime_marker_checks.py)
validates both partner positions, charges the pre-drop peak, destroys
completed endpoints and resumes after each commit, including inside
repairs.

The [ledger](../bench/results/crj-rectangle-proof/lifetime-markers.json)
covers 557,787 activation profiles on 27 shapes including singleton,
one-axis, odd and nonsquare cases. It compares 9,190 profiles against
the independent dynamic program over all progress states and checks
5,553 feasible release paths on those dimensions. Across all shapes,
37,840 profiles admit peak at most one. These include the single
zero-cost case. The 169,254 marker plays perform 81,578 repairs,
including 6,796 plays with multiple repairs.

For 85 further dimension settings the interpreter checks every
hidden input against every possible guessed word. Across 32,341
combinations, each peak is one for a matching word and two otherwise.
All 15,736 distinct pairs of hidden inputs within a shape pass the
indistinguishable-prefix check. The separate diagonal construction
has 510 instances and 104,424 checked joint increments.

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_marker_checks > "$work/markers.json"
cmp "$work/markers.json" bench/results/crj-rectangle-proof/lifetime-markers.json
```
