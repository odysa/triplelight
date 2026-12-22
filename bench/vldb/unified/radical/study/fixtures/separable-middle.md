# Three leading orders by adjacent exchanges

The [selection theorem](separable-roles.md) shows that three
leading orders suffice. For a bounded binary tree, the following
specialized navigation uses one adjacent exchange at each branch.
No weighted-ancestor index, extra orientation field or temporary
permutation is needed. This implements a separate structural
relaxation of the [original worker](separable-wire.md).

```text
Before   require one interval in all six orders
            branch orders are AB or BA

After    require one interval in SPO, PSO and OSP
            identify tied pieces A₁ and B₁ at the join
                     A₀ A₁ | B₁ B₂
                           ↓
                     A₀ B₁   A₁ B₂
```

## A branch rule

Use canonical tie breaking in each stored order. At each
branch the left child A precedes B in SPO. For role X record
whether B precedes A in the X-leading order. A reversal is
equivalent to all X values in A strictly exceeding those in B.
A forward step permits equality, with max X(A) ≤ min X(B).
Tied X values follow canonical priority, so those equivalences
are exact. S cannot reverse. For P and O the same two stored
bits as before suffice.

**Lemma.** For any requested order XYZ, its child traversal is
obtained by at most one exchange of adjacent pieces. Both child
orders are preserved internally.

* If X reverses, put all of B first.
* Otherwise, if Y is forward, put all of A first. For every cross
  pair compare X, then Y. If both are tied then Z must increase
  by canonical order and distinctness.
* Otherwise X is forward and Y reverses. Cross pairs agree unless
  X ties. Every cross tie then uses the same X value, the common
  boundary max X(A)=min X(B). Its rows form a suffix A₁ and
  prefix B₁ in the two XYZ traversals. All of B₁ precedes all
  of A₁ by the Y reversal. Only these pieces exchange places.
  If no boundary tie exists the exchange is empty.

At the top of each packet the target ranks and the X-leading
ranks have identical X runs. This statement holds within every
subtree on its own. For a forward X step the cut lies between
the canonical children in the X lane. The run-start bitmap
locates the crossing group in two word scans, clipping the group
to the current node. The scan also works across a packet edge
or the end of a 64-leaf page. An all-zero command subtree remains
implicit because coordinatewise nondecreasing sequences agree
in every lexicographic order.

Let the two exchanged pieces be [a,c) and [c,b). For input rank
i, its output rank remains unchanged outside [a,b). Inside, add
b−c below c and subtract c−a elsewhere. Invert using the cut
a+(b−c), adding c−a below that cut and subtracting b−c otherwise.
A full reversal uses a=0 and b=node size. An identity uses a=b=c.
The inverse maps any requested rank to its child and that child's
local rank. Repeated application gives the three leaf positions.

For rank-window queries, the count adds over children. Since
the exchange preserves order within each child, the first matching
rank is the smaller of the mapped first hits of nonempty children.
If an ID prefix and next-axis range are supplied, the result remains
one contiguous slice in the output order even though children may
interleave. The implementation reconstructs rows or unpacks final
IDs from that slice. Arbitrary range boxes consume only the count.
Every command fetch is charged as in the original implementation.

The branch lemma extends to any fixed number of roles, each with
canonical ties. For a requested priority, take the first reversed
role. All earlier roles are forward. A cross pair can disagree
only when all these earlier components tie, forcing a single
common tuple of boundary values. Then the reversed role puts
all matching right rows before the matching left rows. The
exchange boundaries are the suffix and prefix lengths of that
tuple, obtainable by rank-box counts. This observation still
requires walking the height of the tree per access.

For a height-independent alternative with fixed arity and role
count, use [multiaxis filtered selection](separable-selection.md)
on one simultaneous tree of the leading orders. Start with the
requested rank k among all leaves, zero-based. In the first
requested role order, select its kth surviving ID and count how
many surviving leaves have a smaller ID. Subtract that count
from k and restrict to the chosen ID. Repeat in priority order,
always using the leading order of the next role to select within
the updated rank box. After the final role, distinctness leaves
exactly one occurrence. The inverse adds those smaller counts
for the actual ID sequence. This yields constant rank translation
for every lexicographic permutation of a fixed number of roles,
using O(n) bits beyond catalogs when the common-tree hypothesis
holds. The direct binary worker uses the branch lemma instead.

## Wire and checks

The `leading`, `leading-anchors` and `leading-optimal` modes
write `TLSG0003`. They use the same framing and commands as the
[masked format](translated-mask.md). The only structural change
is which mixed splits are legal. A nonreversing axis allows
cross-boundary ties even if it is nonconstant. The one-pass
[stack compiler](separable-build.md) now intersects only weak
forward or strict backward bounds. Its proof uses exactly the
three selected total orders and gives a minimum packet count per
page under that condition. A smaller packet count need not give
a smaller image or fewer visited bytes.

Opening still validates role runs, strict canonical rows, command
structure and the stronger sign check when given `TLSG0001` or
`TLSG0002`. All tags use the same branch navigator. On either
older version a crossing in a mixed split is possible only on a
constant axis, so its nonempty exchange spans the whole node.
Thus the full-swap behavior is recovered. The original encoder
and default six-order policy remain selectable.

Twelve Rust tests cover the optimal packing, tied cube and
planes under both tree conditions, accumulating cuts that used
to force separate packets, a single tree with a whole page
of nested partial ties, mixed sparse gaps, damaged images and
all six ordered slices. The largest strict arity example uses
64 leaves. The unflagged harness checks the default on 262
datasets. The strict and relaxed policies can be compared using
the same commands as the [binary worker](separable-wire.md).

```sh
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
    --test study/separable.rs -o /tmp/sep-leading
/tmp/sep-leading --test-threads=1
```
