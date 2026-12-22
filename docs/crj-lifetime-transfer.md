# Signed cost transfer across a block

Let `X[0..n]` and `Y[0..m]` be arbitrary signed sequences. A
vertex `(i,j)` is allowed if `X[i]+Y[j]≤B`. Steps increase one
index by one. From an arbitrary subset of the top edge `j=0`
and left edge `i=0`, find all reachable bottom and right vertices.
Disallow forbidden starts. The [lifetime oracle](crj-lifetime-activation.md)
uses even-indexed ports, retaining the intervening odd vertices to
bill each purchase before its refund.

The following direct implementation uses `O(N log N)` comparisons
and `O(N)` words for `N=m+n+2`. Repeated values are allowed. The
bound is independent of charge magnitudes in the arithmetic model.

## Relation to existing results

This is a separated one-dimensional Fréchet problem. Subtract both
minima, adjust the threshold by their sum, and reflect one sequence.
The distance is now the sum of the two nonnegative components. A
diagonal step between allowed vertices can be split through the
cheaper of its two intervening vertices, since their sum equals
that of the endpoints. If the adjusted threshold is negative no
vertex is allowed.

[Bringmann and Künnemann, Problem 4.1 and Lemma 4.2](https://people.mpi-inf.mpg.de/~kbringma/paper/2015ISAAC.pdf#page=7)
give the discrete boundary problem and a bound for quantized
inputs. [Van der Horst, van Kreveld, Ophelders and Speckmann,
Theorem 32](https://arxiv.org/pdf/2501.03834#page=26) give a
near-linear algorithm for arbitrary linear-size sets of ports on
continuous separated curves. At vertex ports, continuous
reachability implies discrete reachability by rounding any strict
interior position of a segment to its cheaper endpoint, keeping
exact vertices. This rounding is monotone **in index**, only
decreases charges and changes by at most one index at each jump.
Split simultaneous jumps as above. Conversely interpolate any
allowed axis step. If distinct nonnegative coordinates are needed
for integer input, perturb each shifted component by a distinct
amount in `(0,1/4)` and increase the threshold by `1/2`. This
preserves every vertex comparison.

The purpose here is a short, directly checkable transfer for the
specific billing convention. We make no priority claim for the
boundary problem or its asymptotic running time.

## Reachable projections from one edge

For each allowed `(e,0)` compute the largest reachable indices
`(R_X(e),R_Y(e))` separately. They need not be attained by one
path. The bounding rectangle `[e,R_X] × [0,R_Y]` will also be
**closed**. Every vertex immediately beyond its right or bottom
face, aligned with that face and still on the grid, is forbidden.

From `(e,0)` descend as far as possible with `X[e]` fixed, to
index `t`. Pick `d` minimizing `Y` in `[0,t]`. From `(e,d)` move
right as far as possible, to index `r`.

1. If `X` never falls strictly below `X[e]` in `[e,r]`, the two
   moves witness the individual maxima `(r,t)`. Indeed, the first
   blocked column beyond `r` fails even with `Y[d]`. The first
   blocked row beyond `t` fails even with `X[e]`. This proves
   closure.
2. Otherwise let `e′≤r` be the next index with `X[e′]<X[e]`.
   Reuse the maxima from `(e′,0)`. Induct backwards on `e`.
   The later start is allowed, and its closed rectangle extends
   left to `e` while remaining closed. Every newly added position
   on the lower boundary has `X` at least `X[e′]`. Thus the
   earlier start cannot reach farther. Conversely, reach `(e′,d)`
   as above. Simulate any path from `(e′,0)` with its vertical
   index clamped from below at `d`. While clamped this only
   decreases the charge, because `Y[d]` is minimal through `d`.
   Repeated positions may be removed. This proves both maxima
   are attained individually from `e` as well.

In [the implementation](../bench/vldb/crj/rectangle_proof/lifetime_separable.py),
`_envelope` uses a monotone stack for the next strictly smaller
value, binary search on prefix maxima of `Y` for `t`, prefix
minima for `Y[d]` and a range-maximum tree to find the first
blocked column. All entries together cost `O(N log N)`.

## When two boundary points connect

For source `(e,0)` and destination `(f,g)` with `e≤f` define
`I=[e,f]` and `J=[0,g]`. The following conditions suffice and are
necessary.

* Both endpoints are allowed. The destination is inside the
  source's closed rectangle and the source is inside the
  destination's analogous rectangle under reversal of both axes.
* Every intermediate coordinate can pair with some opposite
  coordinate inside the requested ranges, equivalently

```text
max X[I] + min Y[J] ≤ B
min X[I] + max Y[J] ≤ B.
```

Necessity follows by following and reversing any path.

For sufficiency move from the source to the first occurrences of
the two minima. Maintain a pair of prefix record lows. Attempt to
move either axis to its next strictly lower value, keeping the
other fixed throughout that move. If one coordinate is already a
global minimum in its range, the two inequalities let us finish.
If both moves are blocked, take the first bad index on each axis.
Everything before those indices in the requested ranges has value
at least its current record low. Thus both first bad indices form
forbidden faces of a closed rectangle from the **original** source.
The destination is outside it, contradicting the forward projection
test. This reaches the first minima. Reverse the procedure from the
destination to reach the last minima. Move between first and last
minima one axis at a time. The two inequalities justify both moves.

## All ports together

For an exit `(f,g)` on the bottom or right, let `l` be the
smallest horizontal index reached backwards. Reject if the exit is
forbidden or the backward vertical minimum is positive. These two
bounds come from `_envelope` on the reversed axes, transposed for
right-side starts of the reverse search.

Among candidate horizontal sources `0≤e≤f`, the backward bounds
and the two inequalities impose one interval. Take

```text
s = min Y[0..g]
b = max Y[0..g]
lo = max(l, 1 + last i≤f with X[i] > B−s)
hi = last i≤f with X[i] ≤ B−b
```

with `−1` for an absent last index. The interval may be empty.

* At the bottom `g=m`, `s,b` are fixed. Scan `f` forward to
  maintain both last indices. Query a range maximum of `R_X(e)`
  over enabled entries whose `R_Y(e)=m`. Accept if at least `f`.
* On the right `f=n`, scan `g` forward to maintain `s,b` and
  binary search the extrema of reversed prefixes of `X` for both
  last indices. Query a range maximum of `R_Y(e)` over enabled
  entries whose `R_X(e)=n`. Accept if at least `g`.

A missing entry has sentinel `−1`. Transpose for left entries and
take the union. There are a constant number of linear-size trees
and searches per individual port take logarithmic time.

The [finite comparison](../bench/vldb/crj/rectangle_proof/lifetime_activation_checks.py)
uses a direct vertex recurrence with no projection data. It includes
the first indexing failure found when reversing a transposed exit,
with `X=(0,0,1,0)`, `Y=(2,0,0,0)`, `B=2` and sole entry `(3,0)`.
It also sweeps all ternary inputs of lengths `(4,4),(3,5),(2,6)`
with each individual top entry at budget two, and 30,000 seeded
signed cases through lengths thirty with arbitrary port subsets.
