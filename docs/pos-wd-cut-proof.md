# One suffix threshold suffices for two POS scan modes

This is an exact offline score algorithm for the [terminal-frame
reuse model](pos-wd-carry.md). Its output is a choice of independent
or shared representation at each eligible POS rank. Its objective
includes stored bytes, primary and donor bytes, and capped primary
and independent donor requests. It needs no RDF term identifiers.

The [earlier dynamic program](pos-order-bound.md#exact-offline-check)
tracks one unfinished request. Solving both endpoint modes directly
would track two free capacities. The reduction below uses **one
integer threshold** because a suffix sees the same first key in
both cases. A separate arithmetic bound controls the number of
thresholds by the call price, independently of the batch size and
the primary request cap. The [protocol](pos-wd-cut-protocol.md)
distinguishes the price computation, witness reconstruction and
the independent forward verifier.

```mermaid
flowchart LR
  subgraph Direct
    A[Prefix plan] --> B[Cold and retained group capacities]
    B --> C[Try both rank encodings]
    C --> D[Remove dominated pairs]
  end
  subgraph Reverse
    E[Over-cap key components] --> F[Suffix price with empty groups]
    F --> G[Room needed for one call saving]
    G --> H[Prepend local or shared frame]
    H --> I[Keep decreasing prices within one-call band]
    I --> J[Recover and reprice witness]
  end
  D --> J
```

## Inputs and objective

Let `C` be the integer cap on each ordered primary request. A
rank has `m ≥ 1` physical key occurrences, an inline payload
`L > 22`, and at most one eligible descriptor of size 22 and
donor length `d`. A Boolean flag says whether its first key
continues the preceding rank's final key. Write `s` for the
chosen size and `x` for its descriptor indicator. Every size is
positive and fits `C`. Directory costs are fixed. A borrowed
rank costs one donor request every time its primary representation
is used. Different ranks cannot reuse donors. Primary requests may
pack whole, physically adjacent frames of the same key, without
overread. Packing a maximal prefix at each step minimizes request
count by deleting that prefix from any competing partition.

Use nonnegative integers `q` and `c` to price sweeps per thousand
stored copies and bytes per request. Independent scans and scans
with an unbroken retained frame have weights `a` and `b`. For a
randomly phased batch of size `H` these are `1` and `H−1`. For
full retention use `0` and `1`. Write `h=a+b>0`, `K=qc` and
`u=am+b`. The [endpoint identity](pos-wd-carry.md#exact-expectation)
turns the expected objective times `1000h` into the sum of

```text
F = 1000 h s + q u (s + x(d+c))
```

over ranks, plus `K(a A₁ + b A∞)` for primary calls. At either
endpoint shortening a frame preserves every feasible primary
partition. Thus every strict improving choice for `F` belongs to
every optimum. On a tie this proof only concerns minimum cost.

## Skip ranks outside over-cap keys

A key whose original inline interval fits `C` costs exactly one
cold primary call under every encoding. Its clipped suffix costs
one call if nonempty and zero otherwise. Only keys with original
intervals over `C` can have encoding-dependent call counts.
Mark these keys active and merge intersecting active intervals.
Outside their union choose the best local `F` term. Active keys
cannot couple distinct components.

It is safe to solve each marked component with a reset at its
beginning and end. An active interval is wholly contained in one
component, including any shared first rank. Its internal key
multiplicities still tell the reader when to skip that rank in
the retained mode. An inactive key split at a boundary may
contribute a different number of compulsory reads. Their
difference is constant across all choices because every fragment
fits. Compare **deltas against the same local choice** inside each
component. Reprice the final concatenated witness on the unsplit
input.

If the all-inline separate scan has `N` primary requests in
excess of the number of keys, there are at most `N` active keys.
A key making `k ≥ 2` calls contributes at most `kC ≤ 2(k−1)C`
bytes. The sum of active key widths therefore cannot exceed `2NC`.
It counts a common boundary frame twice if both neighbors are
active. This is a bound on original active bytes, independent of
solver quality.

## Reverse transition

Free room in the current key is an integer in `[0,C−1]`. Zero
also represents an unopened group. For any **fixed** choice of the
encoded suffix, let `P` be its cost when entered with zero room
in both modes. There is a threshold `T ∈ [1,C]` such that entry
with free room `r` for independent scans and `z` for retained
scans has cost

```text
P − K(a [r ≥ T] + b [z ≥ T]).
```

For the empty suffix take `P=0,T=C`. Assume the next suffix has
label `(T,P)` and prepend one encoded rank of width `s`.
Set `P′=P+F+Ku` and `T′=s` initially. The rank starts with `m`
independent calls and one retained call when no room is supplied.

* When `m=1`, both outgoing groups have `C−s` free bytes on
  empty entry. If `s+T ≤ C`, subtract `Kh` from `P′` and set
  `T′=s+T`. The incoming room must fit both the rank and a
  continuation worth one saved call. Fitting only the rank would
  lose that continuation discount. If `s+T>C` the outgoing group
  cannot obtain the discount, so fitting `s` is sufficient.
* When `m>1`, only the first key can spend incoming room. The
  final key begins with `C−s` free in the independent mode. The
  retained mode has already served this rank and has no open
  request for the final key. Subtract `Ka` exactly when
  `s+T ≤ C`. The incoming threshold remains `s`.
* If the first key does not continue a previous rank, or this is
  the first rank in a reset component, set `T′=C`. No incoming
  room can earn the discount.

These transitions prove the representation by induction. They
also cover a terminal key wholly served from the retained frame.
The two input rooms are used only when the first key continues.
Rows after the first key in a mixed frame are independent of both
rooms. No half-cap assumption is needed for this algorithm.

## Price-dependent frontier

At a fixed threshold keep the cheapest candidate. A smaller
threshold at the same or lower cost is at least as good for
every possible input room. Sort by increasing threshold and keep strictly decreasing
prices. The minimum price at a suffix is `P₀`. A price of at least
`P₀+Kh` cannot improve any completion, since even both discounts
together save at most `Kh`. If `K=0` retain one minimum. Tie
removal preserves an optimal score and one witness. It does not
enumerate every optimum or minimize a secondary criterion.

Let `g=gcd(1000,q)`. For `K>0` the number of retained labels is at
most

```text
min(C, 2 K / g).
```

**Proof.** A discontinuity collapses all thresholds to `C`. At
a mixed rank the only thresholds before a possible reset are its
one or two encoded widths, independent of the succeeding label.
So after either event the prices occupy at most two residue classes
modulo `hg`. Until the next such event every rank has `m=1`.
All additions to `P`, including the optional `Kh` discount, are
multiples of `hg` since `u=h`. There are at most two residue
classes throughout. The half-open price band of length `Kh` holds
at most `K/g` prices from each class. Each surviving price has
one threshold and there are at most `C` thresholds. ∎

For `q=1000,c=64` the bound is 128 labels, even with a
262,144 B cap. For both other positive-call settings in this
study it is 512. With a single eligible representation the
corresponding reset contributes only one residue class.

For `n` active ranks and frontier bound `B`, the
[implementation](../bench/vldb/packed_study/carry_cuts.py)
sorts at most `2B` proposals per rank. The reverse **price**
calculation takes `O(nB log(1+B))` time and `O(B)` live labels.
A sorted merge can avoid the sort. For each width the surviving
thresholds `s+T` are already ordered, while all larger continuation
thresholds map to the single value `s`. Mixed frames have at most
two surviving thresholds before the dominance test. This last
observation is a possible implementation reduction.

## Witness cost and verification

The test worker stores one 16-bit child index and choice token per
surviving label and one 16-bit count per rank of a single component.
An index and its bit share one token. Reuse the tape after replay.
The implementation limits it to 24 MiB and limits either frontier
to 1,024 labels. These checks can cause explicit refusals. The
label-space bound does not include the witness tape, input arrays,
candidate flags, Python objects, validation scratch or process RSS.

The second algorithm proceeds forward with both free-room
coordinates. One choice dominates a more expensive choice with
no more space in either coordinate. At most the leading unfinished
group per mode can save a call on any remaining sequence, so a
one-call band is also safe in the forward direction. The forward
algorithm uses no suffix threshold or residue bound. Independent
small exhaustive tests enumerate all phase offsets, encodings and
capped partitions. The final check prices complete unsplit choices
and verifies both algorithms' component scores against recovered
witnesses. All of these checks concern the stated request model.
They do not establish build or query speed.
