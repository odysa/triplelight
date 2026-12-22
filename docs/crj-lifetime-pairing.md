# Known partner positions, hidden sharing

Suppose every priced pair can use either a shared unit or two
separate units. Its positions are public. Whether reuse succeeds
becomes known only when the visit is irrevocable. Under these
assumptions **reacting to the outcomes gives no minimax benefit**,
even with arbitrary legal interleaving of individual visits.

For an ordered square of side `n≥1` with one priced pair in every
row and column, the sharp worst-case expected ratio against a
fixed input is

```text
3/2 − 1 / 2^(1+floor(n/2)).
```

The deterministic ratio is `3/2` for `n≥2` and one for `n=1`.
For a particular permutation the exact ratios depend on a family
of minimal sharing sets. Its size also gives the exact price of
advice before execution.

```mermaid
flowchart LR
    subgraph Before
        A[All storage choices known] --> B[Find one optimal word]
    end
    subgraph After
        C[Public partner permutation] --> D[Find peak with full sharing]
        D --> E[Keep minimal sharing sets at that peak]
        E --> F[Sample representative words]
        E --> G[Count assignments compatible with success]
        G --> H[Lower bound even with adaptive visits]
    end
```

## What is known

Use the [ordered product](crj-lifetime-shared.md#scope) with
the [matching positions](crj-lifetime-matching.md#charges-and-prefixes)
`(i,π(i))` known in advance. Use the column index as the pair's
label. All `n²` cells are mandatory, all other charges are zero.
For a fixed hidden set `H` the visit to a labeled cell has one
of two effects.

* For a label in `H` buy one unit, held through the retirement
  of **both** endpoints.
* For any other label buy two units, each held through its own
  endpoint's retirement.

Bill before refunds, including on the final cell. Empty cells
in this accounting still enforce both partner orders. The policy
can see the outcome of every paid visit after committing to it.
There are no free tests, other observations of hidden choices, or
advance access to a sharing flag. The comparator knows `H`.
The randomized objective is the worst, over **fixed** `H`, of
expected peak divided by the comparator's peak on that input.

## Minimal sharing sets

Use a [release word](crj-lifetime-shared.md#release-prices).
Rows consume labels `π(0),…,π(n−1)` and columns consume
`0,…,n−1`. A label opens at its first consumption and closes at
its second. With all labels shared the peak is the greatest
number open. Call the optimum `M`. With any choice of `H` a
closing step has the same price as for full sharing. An opening
costs the new number open plus one if its label is split. Every
word attaining `M` with full sharing thus costs at most `M+1`.

For each such word collect all labels opening when the new open
count is `M`. Call this its critical set. Retain the
inclusion-minimal distinct critical sets `𝒞`, one representative
word per set, and put `N=|𝒞|`.

The input optimum is `M` exactly when `H` contains some member
of `𝒞`, and `M+1` otherwise. This follows from the opening
prices, and equivalence between the optimal word and actual
ordered visits. In particular for `H∈𝒞` every word of price
`M` has critical set **exactly** `H`.

## Why early probes cannot improve the guarantee

Consider a successful actual schedule on a **minimal** input
`H∈𝒞`, meaning that the schedule pays peak `M`. At a purchase
count every already triggered label whose two endpoints have
not both retired. Call this the live count. Each contributes at
least one unit. A split label with neither endpoint retired
contributes two. Call a shared label pending if it has been
triggered and neither endpoint has retired. Count at the instant
after purchases and before retirements whenever they coincide.

Project the actual schedule to the word of endpoint retirements
in their actual order, breaking the final tie. By [release
normalization](crj-lifetime-shared.md#release-prices) this
word costs at most `M`. Consequently every shared label is
critical there. At the first retirement of either endpoint of
any such label, the word has `M` open labels immediately after
that retirement. Each is already live physically before the
refund, since completing an endpoint required visiting the pair.

**At most one shared label can be pending.** Otherwise consider
the first endpoint retirement of either pending label, using
the projected order. The other pending label remains live before
refunds but has no endpoint yet in the word. This gives at least
`M+1` units at that instant.

**The hidden outcome is forced by the visit history.** Whenever
a new label is triggered, it is shared exactly when the live count
just before the trigger is `M−1`.

* At `M−1` a split would cost too much.
* Suppose a shared purchase instead brought the live count to
  less than `M`. It stays pending until its first endpoint
  retirement. By then the live count must have reached `M` as
  shown above. Only a new trigger can raise this count, by one.
  The step first bringing it to `M` must itself buy a shared
  label. The two pending labels would coexist, a contradiction.

Thus any deterministic policy can succeed on at most one minimal
input. If two minimal inputs produced the same responses so far,
the next visit would coincide, and its response for success would
be the same by the live count. Induct to the last visit, which
has exposed the entire input. This proof allows speculative
visits to arbitrary available interior cells and full use of
earlier results.

## Exact advice and randomization

Let a trusted adviser see the hidden choices and select one of
`K≥1` messages **before** any private random bits are drawn.
Put `g=ceil(N/K)`. For this particular permutation the sharp
randomized ratio is

```text
1 + (1−1/g)/M.
```

For a deterministic policy the sharp ratio is one if `K≥N` and
`1+1/M` otherwise. In particular the exact deterministic threshold
is `ceil(log₂ N)` bits. No advice means `K=1`.

For the upper bound partition `𝒞` into at most `K` groups of
size at most `g`. If any certificate is contained in `H`, send
its group, otherwise send any nonempty group. Choose a uniform
representative word inside the group and expand it to actual visits.
With optimum `M`, success probability is at least `1/g`. On every
input cost is at most `M+1`. The deterministic guarantee follows
by choosing one word per group.

For the lower bound assign each minimal input to a message
maximizing its success probability. At least `g` of them use the
same message. Fix the random bits for that message. At most one
of these inputs can then succeed. Averaging over the random bits
shows that some fixed input succeeds with probability at most
`1/g`. Any failure costs at least `M+1`. With deterministic
choices and `g>1` some input fails for certain.

## Why two units determine the global ratio

A permutation has `M=1` precisely for identity. Any inversion
forces two labels to overlap. In identity one may open and close
each immediately. Every label must be shared to keep peak one,
hence `N=1`.

For `M≤2` cut the permutation into blocks at every common prefix,
meaning the first `i` rows have partners exactly `0,…,i−1`.
Let `b` count blocks of length at least two. We will show that
`N=2^b` whenever `M=2`.

### Which permutations fit

The condition `M≤2` is equivalent to avoiding subsequences of
relative order 321 and 3412. This is the established class of
Boolean permutations by
[Tenner, Theorem 4.3](https://sites.math.washington.edu/~billey/classes/561.fall.2021/past.articles/tenner.pdf).
Here is a direct queue argument.

In either forbidden pattern, when its first label closes, the
union of the two prefixes through that label already contains at
least three pattern labels. Immediately before that closing they
were all open. Conversely suppose both patterns are absent. At
any diagonal cut `i` define

```text
D_i = number of rows < i with column ≥ i
    = number of columns < i with row ≥ i.
```

There can be at most one such crossing in each direction. Two
in each direction give 3412 if both sides are increasing, or
321 if either decreases. At an interior cut of a block `D_i=1`.
There the label of row `i` cannot be `i`, as the two crossings
and that label would give 321. Moreover `π(i)<i` or `π⁻¹(i)<i`,
since otherwise `D_{i+1}` would be two. Thus at least one of
the next two moves, one per axis, closes a label. Take that move
first and the other second. Starting a block either order is
allowed. This maintains at most two open labels and gives a
linear-time construction once the inverse permutation is known.

### The critical sets

Within a nontrivial block the initial two heads are distinct.
The construction above can open either one first, then opens
every other label in the block when one label is already open.
So the block needs all its labels shared except the chosen first
one. Conversely in any word, look just at the two lists restricted
to that block. They cannot simultaneously have no open labels at
any nontrivial interior stage, since that would be an internal
common prefix. Every subsequent opening in the block is therefore
critical when the peak is two. The first one necessarily comes
from one of the two heads. Singleton blocks require no sharing
at this peak.

The choices in different blocks are independent. Their `2^b`
sets have equal cardinality and each occurs by concatenating the
constructions. Every other feasible sharing requirement contains
one of these sets. Thus this is exactly `𝒞`.

### Maximizing over public permutations

For `M=2` the maximum `b=floor(n/2)` is attained by disjoint
adjacent swaps, with a final fixed label for odd `n`. Substituting
`N=2^b` and `K=1` gives both claimed ratios. For `M≥3` the
deterministic ratio is at most `4/3`. This also suffices for the
randomized comparison when `n≥4` because the swaps already give at
least `11/8`. The only smaller side left is `n=3,M=3`. A word
can have three open labels only after exactly three steps. Each
critical set then contains one label, so `N≤3` and the ratio
is at most `11/9<5/4`. At `n=1` the identity argument applies.

These worst-case bounds need no exponential enumeration. For
`M≤2` use the construction above with independent fair choices
at nontrivial block starts. When `n=3,M=3` enumerate the constant
number of words. Otherwise take any word optimal for full sharing
using the [sparse solver](crj-lifetime-shared.md#sparse-sweep-with-conditional-refunds).
It guarantees `1+1/M≤4/3` on those larger peaks.

## Checks

For a particular permutation the
[exact program](../bench/vldb/crj/rectangle_proof/lifetime_pairing.py)
first computes `M` over the prefix grid. At each vertex discard
prefixes exceeding `M`, extend all other critical sets by the
new critical label if present, and remove strict supersets.
This removal is safe since each remaining suffix is available
to either prefix and union preserves inclusion. The implementation
stores bit masks and representative words. Its explicit lists
can be exponential, as the disjoint swaps show.

Reproduce the [finite checks](../bench/results/crj-rectangle-proof/lifetime-pairing.json)
with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_pairing_checks
```

The [verifier](../bench/vldb/crj/rectangle_proof/lifetime_pairing_checks.py)
checks all 873 permutations through side six. It directly replays
697,334 release words, checks 50,362 sharing choices against the
shared allocation solver and verifies the two-unit characterization.
Through side four it also enumerates 576,833 actual partner orders
and 1,369,879 order and minimal input combinations. For all 25,859
successful combinations the response at every trigger agrees with
the live-count rule. Each actual order succeeds on at most one
minimal input.

The result assumes a public permutation, equal unit charges and
exactly one trigger per endpoint. The [hidden permutation
problem](crj-lifetime-matching.md) uses a different information
pattern. Neither result predicts whether runtime objects can be
coalesced in a particular executor.

Adding [startup allocations](crj-lifetime-scenarios.md) can
make adapting to early observations strictly better, even on
a 5×5 ordered product.
