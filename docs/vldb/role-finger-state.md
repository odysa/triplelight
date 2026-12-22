# A list position without a separate field

This is a specialization of the [ordered Finger](role-threshold.md)
rule. It is independent of the [small-layout forecast](role-small.md).
It retains the current 64-bit literal cut. The new representation uses
otherwise unused positions of the recent-owner mask to record which
unreached owners the current list has already passed.

```text
Before    previous mask + recent mask + explicit position -> ordered candidate set
After     reached mask + shared flags                    -> same candidate set
          reached mask AND shared flags                  -> recent owners
          reached mask AND NOT shared flags              -> earlier owners
```

## Two masks

Let $A$ contain ranks $0,\ldots,m-1$ of the nonempty demanded
owners in minimum ID order. A missing class counts toward the
physical width limit and has no bit in $A$. Let $S$ be the reached
set and $R\subseteq S$ the owners first received in the current
list. Write $L(p)$ for all ranks strictly below the saved position
$p$. Keep two words

$$
S,\qquad Q=R\cup(L(p)\setminus S).
$$

Several positions can yield the same suffix after reached ranks
are removed. The next probe uses exactly
$A\setminus(S\cup Q)$. A direct check uses $S\setminus Q$ as
earlier owners and $S\cap Q$ as recent owners. Only the latter
requires a comparison with the last delivered ID. The fold
consumer reads $S$. In particular the number of charged direct
records is the population of $S$, excluding skipped ranks.

Initialize both words to zero. Advance the saved literal on **every**
positive return. Skip the lookup on a nonleader. For a leader,
perform the original Finger comparisons with the candidate mask
above, using the same extrema, gap and original-array interior.
It returns a new position $p'$ and optionally one newly registered
rank $i$. Construct

$$
Q'=(Q\cap S)\cup(L(p')\setminus S)
$$

from the **old** $S$. Then set bit $i$ of $S$ if it was issued.
On list end clear $Q$ alone. Use a full word for $L(m)$ at full
width without ever shifting one by the word width.

**Proof.** The two membership formulas follow by distributing over
the disjoint parts of $Q$. They give precisely the old ordered probe
input. The same probe therefore takes the same comparisons, including
possible interior equality with an already registered owner. Every
newly issued $i$ lies strictly below $p'$. It was unseen, so it
enters $Q'$ as well as $S'$. All earlier recent bits stay set and
all prior bits stay clear in $Q'$. Among the still-unseen ranks,
$Q'$ marks exactly those below $p'$. No such rank can be newly
issued in the same increasing list. This proves the invariant by
induction over probes, alias returns, pauses and list ends. If a
retry is allowed, stage the words in temporaries until the ordinary
new-owner charge succeeds. No uncommitted state may survive a failed
operation.

Changing the cut on an alias does not advance the search position.
For example, take demand minima 100, 200, 300 and 400. Receive 100
and then its alias 350. The latter completes direct evidence for
350, but the next leader 375 still probes 200, 400 and 300. Moving
the position to the first minimum above 350 would compare only 400.
The answers agree and the comparison forecast changes.

A worker with a dedicated policy can omit the runtime optional
position entirely. Two fixed words of 32 bits and one 64-bit
literal require 16 bytes at eight-byte alignment. This extends
the [pointwise header bound](role-small.md) through 32 owners.
At 64 owners they require 24 bytes. At 128 owners, storing each
mask as two u64 lanes permits 40 bytes. Padding two u128 fields
requires 48 bytes. No measured change is claimed. These
are field sizes and omit enclosing cursor layout and instruction
cost. Reintroducing a separate policy discriminant can change
the rounded size.

## Exact number of exposed set views

Here the observable objects are $S$, $R$ and the next candidate
set. The literal cut is separate. The number of possible triples
of these sets over increasing lists is exactly

$$
V_m = 2\cdot 3^m - 2^m.
$$

**Upper bound.** Every recent rank is strictly below the current
position, by the preceding update and nondecreasing positions within
a list. If no candidate remains, each rank can be prior, recent or
skipped unseen. If the first candidate has zero-based rank $t$,
each lower rank has the same three possibilities, and each higher
rank can only be prior or still eligible. The sum is

$$
3^m+\sum_{t=0}^{m-1}3^t2^{m-t-1}=2\cdot3^m-2^m.
$$

**Attainment.** Place minimum IDs at $2i+1$. In a first list
deliver precisely the prior ranks and its end. In a second list
deliver the recent ranks in order and one additional minimum outside
the demand at $2t$, taking $t=m$ for an empty suffix. This final
probe excludes precisely the remaining unseen ranks below $t$.
The construction also works as a Raw graph prefix. Shift the
displayed IDs upward, give the root an initial low-ID edge to a
connector and the first list's prior neighbors, and make the
connector supply the second list. Distinct private tags on another
predicate keep the demands active. The exposed register admits
probes after every event. A particular stopping rule need not visit
every prefix.

The [reference encoder](role_finger.py) assigns the no-candidate
block the first $3^m$ codes. The block for rank $t$ starts at
$3^m+3^t2^{m-t}-2^m$. Encode the lower statuses as ternary digits
and the higher prior bits as a binary suffix. The result occupies
27, 52, 103 or 204 bits for $m=16,32,64,128$. A dense view code
fits one 64-bit word through 39 ranks but fails at 40. Decoding
need not have the cost of two ordinary mask instructions. This
count gives an exact information requirement only for exposing
the three sets independently of the literal cut. It is not a
lower bound on a direct-answer-only service.

## Verification

The [tests](test_role_finger.py) check all four statuses per rank
through seven ranks, reject impossible words, and produce increasing
witness lists for all 6,305 reachable views across those widths.
They compare the full ordered comparison sequence at every prefix
against the explicit position. Additional deterministic trials
include the 32, 64 and 128 boundaries, upper sentinels and suspended
lists.

```sh
python3 -B -m unittest docs.vldb.test_role_finger
```
