# Why the distance check can work

Consider a merge with distinct driver keys and a nondecreasing stream
of subject identifiers. The same subject can have many objects. Each
permutation batch contains its subjects in an array. We do not assume
the arrays contain distinct IDs, a functional predicate or a particular
ID assignment.

## One checked prediction

At cursor $i$ let $s_i$ be the current identifier. For the next driver
key $x$ with $s_i < x$, skip the batch immediately if its last subject
is smaller than $x$. Otherwise the true lower bound $h$ is in this batch.
Use the unsigned difference $d=x-s_i$ only when it is smaller than the
number of remaining rows. Propose $p=i+d$. Accept precisely when

$$s_{p-1}<x \quad\text{and}\quad x\le s_p.$$

Check these conditions before using the candidate. On a failed or
out-of-range proposal, exponential search followed by binary search
finds $h$. The cursor never moves backward. Matching a key emits one
extension per object until the subject changes. Keep the current driver
at a batch boundary. It can still have objects in the next batch.

The ablations hold the batch consumer fixed. Linear scan and
exponential search bypass the prediction. An unmodified merge is an
additional baseline with a different consumer. A gain against that
baseline alone cannot establish a benefit of the prediction.

## A bound in terms of irregular steps

Count adjacent subject pairs inside the *actual input batches*. A pair
is irregular when the right identifier is not the left identifier plus
one. Let $D$ count such pairs, $J$ the number of within-batch searches,
$F$ the number of failed predictions, and $S$ the total number of skipped
rows. All counts are over one execution. Repeated visits by separate
tasks count separately. An omitted interval can introduce a new
irregular step in a filtered batch.

**Claim.** $F\le\min(D,J)$. Each failed prediction costs at most
a logarithmic search in its own skip distance. Search work is

$$O(J+ F\log(1+S/F)),$$

taking the second term to be zero if $F=0$. This excludes whole-batch
tests, input decoding, driver advances, result materialization and
cancellation checks.

**Proof.** If every step from $i$ through $h$ increments by one, the
integer $x$ between $s_{h-1}$ and $s_h$ equals $s_h$. Therefore
$d=h-i$, and the prediction passes. A failed prediction must cross an
irregular step among those $h-i$ pairs. Charge the failure to its
first such step. The next search starts at $h$ or later. The charged
pair cannot be charged again. This also covers a distance past the
batch boundary. It establishes the claim even for repeated subjects
and holes that sometimes offset one another.

If failure $j$ advances $r_j$ positions, exponential search and the
subsequent binary search use $O(1+\log(1+r_j))$ comparisons. The
advances are disjoint, so their sum is at most $S$. Concavity of the
logarithm gives the displayed bound. The unit cost per prediction
accounts for success and failure alike.

The failure count is attainable. Start a batch with subject zero and
repeat the pattern of gaps 2, 1. Request the subject immediately
after each gap of two, giving $2,5,8,\ldots$.
After each match the next stored subject is one larger than that match.
Each remaining request crosses exactly one gap of two. The proposal
is one too far and fails its predecessor check. The last one can
instead be out of range. Translating all identifiers by one produces
nonzero IDs.

The mechanism is a restricted interpolation guess with a local
certificate. Exponential search and compressed integer intersections
are established techniques. See [Lemire, Boytsov and Kurz](https://arxiv.org/abs/1401.6399).
This bound depends on the batch layout. It gives no constant speedup
and establishes no lower bound for other representations.
