# Changing the selected meeting labels

A fixed number of witness slots can suppress a large fraction
of a product. Selecting the first repeated labels can miss a
later label that covers almost every cell. The
[adaptive join](../bench/vldb/crj/rectangle_proof/hot_join.py)
reclaims such a slot only if the resulting reduction in stored
pairs can also pay for updating both endpoint indexes.

On a weighted 32,768 by 32,768 product, two fixed slots require
at least 1,073,610,752 explicit calls. Two changing slots make
249,085, including interrupted calls. A wider static directory
with six slots makes 183,551. The latter two executions have
the same 417,036 paid BFS events. These figures are counts
in a deterministic experimental model. The billion cells are
potential endpoint pairs.

## Incidence accounting

Use [two moving fronts](crj-two-ends.md) with a fixed, known
predicate, positive-length reachability, weighted axes, paired
advances and complete retained cursors. Only the mechanism for
skipping positive cells changes. Let $E$ be the number of
traversal events, $I\le E$ the distinct positive incidences
of a role and a reached vertex, $N=m+n$ and $r=\min(m,n)$.

For each vertex $v$ keep two append-only lists of the role
ranks that reached it, of current lengths $f_v$ and $r_v$.
Their product certifies positive cells. A first row or first
column is called a border. The union of these borders over
vertices costs at most $I$ insertions, counting repeated
cells from different vertices separately. Remaining cells
are interior, with score

$$
 z_v=(f_v-1)_+(r_v-1)_+.
$$

At any cut let $P_K$ be the sum of all scores except the
largest $K$, padding by zeros if necessary. An ideal static
selection of $K$ vertices minimizes the number of explicit
interior **incidences** by leaving exactly $P_K$. Distinct
vertices may certify the same cell. This measure charges
the incidence from each such vertex and the corresponding
hash insertion attempts, even when they collide on the
same pair. There is no claim of optimality for distinct
keys or for arbitrary data structures.

```mermaid
flowchart LR
  subgraph Fixed
    A[New arrival] --> B{Repeated on both shores?}
    B -->|No| C[Emit sparse pair evidence]
    B -->|Yes| D[Select until full]
    D --> E[Freeze and scan after overflow]
  end
  subgraph Adaptive
    F[New arrival] --> G{Select or keep a slot?}
    G -->|No| H[Emit only missing part of rectangle]
    G -->|Yes| J[Backfill any evicted rectangle]
    J --> K[Change masks of incident roles]
    H --> L[Check sparse set and masks]
    K --> L
  end
```

### Admission and exact transfer

1. Put the first $K$ vertices with positive scores in free
   slots. An already selected vertex keeps its slot on
   growth. With all slots occupied, an arriving unselected
   $v$ replaces a least-score owner only if

   $$
     z_v> \min_{\text{owner }u} z_u + f_v+r_v.
   $$

   Ties for eviction use the first slot. Capacity zero
   emits all pairs.
2. Keep the sizes $(a,b)$ of the last rectangle emitted
   at each vertex, initially $(0,0)$. An unselected vertex
   must have its entire current rectangle in the sparse
   set. On growth without admission or on eviction, insert
   only $[0,a)\times[b,r_v)$ and
   $[a,f_v)\times[0,r_v)$ in incidence order. Set the sizes
   to $(f_v,r_v)$. Emit nothing while selected. This defers
   borders as well as interiors. The two subrectangles are
   disjoint and the earlier ones remain in the set.
3. On reusing a slot remove its bit from the old incident
   roles and set it on the new ones. Ignore closed and
   unactivated roles. Compute a new role's mask from its
   retained tape when it enters. The two updates of a paid
   round are processed in order before the next query.
   Packed successor masks allow both setting and clearing
   a bit. Search resumes **after** the current position,
   even if the newly visible set includes earlier ranks.

All witnesses covered by the old mask are preserved by the
backfill. Every uncovered intersection has a stored pair.
Thus current masks plus the sparse set represent exactly
the same meetings as explicit prefix intersection. Neither
the paid events nor the scalar result change. A witness
obtained before a role's ordinary demand remains valid after
any number of transfers.

An optional budget $B$ bounds the number of hash insertion
attempts. Reserve the entire missing batch before writing.
If it does not fit, freeze the current masks and switch to
explicit intersection tests. An eviction that could not be
backfilled is cancelled. The fallback uses the same paired
continuation and never recomputes a prefix. The bound $B$
is in pairs. Retained graph cursors, role lists and the
index still require storage, and no byte bound follows
without a representation choice.

## Deterministic bound

**Theorem.** Fix $K$, implemented for $0\le K\le6$.
At every completed cut without refusal the number of
interior emissions $D$ satisfies
$$
 P_K\le D\le (K+1)P_K+I.
$$
For all emissions $T$, including borders, role-list entries
scanned during transfers $S$, and explicit calls $V$,

$$
 T\le (K+1)P_K+2I,\qquad S\le6I+2D,\qquad
 V\le r+3E/2+T.
$$

With a constant-time adjacency event and constant expected
dictionary operations the full expected cost is
$O((N+E+(K+1)P_K)\log(2+N))$ and space is
$O(N+E+(K+1)P_K)$. A pair budget $B\ge (K+1)P_K+2I$
suffices for the uncapped trajectory. After a smaller
budget is refused the time and call bounds no longer apply.
Storage stays $O(N+E+B)$.

*Proof.* The minimum selected score never decreases once
all slots are full. Let $z_*$ denote the $(K+1)$-st
largest final score. Every unselected label has score at
most $z_*+f_v+r_v$ using its **final** lengths. For a
declined label the $K$ owners have score at least its
score minus its current list lengths. For an evicted
label all new owners have at least its score. At a vacant
cut all positive scores are selected. The bound follows
by monotone growth of the underlying scores. The case
$K=0$ gives $D=P_0$ directly.

A vertex emits a growing sequence of rectangles, each
interior cell exactly once up to its last emission. Every
vertex outside the final top $K$ can contribute at most
its final score, together $P_K$. For each of the top $K$
use the unselected bound at its last emission. Their
total contribution is at most $Kz_*+I$. Since
$z_*\le P_K$, this gives the upper bound. All unselected
final rectangles are explicit, giving the lower bound.
The border charge adds at most $I$ to $D$.

For transfers, first count list lengths at the instant
of the incidence. Charge the first and last admission
per vertex at most $2I$ together, counting a sole admission
once. Each other admission occurs after a previous eviction
and is followed by another eviction. The minimum score
has not fallen below the score at the preceding eviction.
The admission test therefore ensures that the interior
growth since then exceeds both current list lengths
combined. That entire growth has been emitted by the
following eviction. The charged intervals are disjoint
per vertex, so all admission scans together cost at most
$2I+D$. The associated eviction scans add at most the
same lengths plus $I$ for growth during selected periods.
An implementation that batches both updates until the
end of the round can see one extra incidence on the
first change's lists. The second update can have added
that incidence to at most one of the two distinct labels.
This costs at most another $I$, proving $S\le6I+2D$.

As in the fixed-width proof, each interrupted or paid
call consumes at least one round. There are at most $r$
completed free corners and at most $E$ distinct interior
direct proofs. Every other explicit zero-event call
is a positive strip cell certified by a sparse entry.
Selected common labels would have suppressed that call.
A strip cell has only one ordinary occurrence, so these
calls charge at most $T$. Interval successors and affected
role updates cost logarithmic work. Sparse insertions,
score maintenance for fixed $K$, incidence storage and the
optional mixed suffix check are linear in the charged
counts. The final tail score is computed from the observed
lists with a bounded heap. ∎

### Why the transfer allowance matters

A stricter choice replaces a slot on any strictly larger
score. It achieves $D\le(K+1)P_K$ but may spend quadratic
work updating the masks in this implementation. With one
slot start two labels with two incidences on each side.
Keep reverse support at two. Increase the nonowner's forward
support by one on the first turn, then alternate labels,
adding two forward incidences each turn. The lead changes by
one and a replacement occurs at every turn. After $t$ turns,
$I=2t+7$, $P_1=t$ and the strict policy has scanned
$4+t(t+8)$ list entries, including the initial admission.
With the list-length allowance the first label stays selected,
scanning only four entries. This is a separation for these
updates, independent of any graph realization.

### Sharp coefficient for explicit unselected pairs

Consider abstract, one-at-a-time incidence streams and
deterministic online algorithms required to keep every
unselected interior pair explicit at every prefix. Allow
free transfers and unrestricted bookkeeping. No uniform
bound $D\le cP_K+O_K(I)$ is possible with $c<K+1$.

Use $K+1$ labels with disjoint endpoint sets, initially
one incidence per shore each. At each step grow the
shorter shore of some currently unselected label. Just
before a label's last growth all its previous interior
pairs must have been explicit. Its final increase is at
most the sum of its final list lengths. Thus
$D\ge Z-I$, where $Z=\sum_v z_v$. Because each rectangle
is balanced to within one, after $M$ additions
$Z\ge M^2/(4(K+1))-(K+1)/4$ by the sum-of-squares
inequality. Here $I=M+2(K+1)$ and $P_K\le Z/(K+1)$.
For every smaller $c$ the excess $D-cP_K$ grows faster
than $I$. Starting instead with two incidences on each
side costs an additive constant per vertex and gives the
same asymptotic argument.

The adversarial choice of a missing label and the
$K+1$ coefficient have a close precedent in paging with
bypassing, summarized by
[Epstein, van Stee and Tamir, Section 4](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf#page=11).
Frequency bounds relative to a tail after the largest
items also predate this experiment, for example
[Berinde et al.](https://www.cs.ox.ac.uk/people/graham.cormode/pubs/html/BerindeCormodeIndykStrauss10.html).
Here one new arrival can expose an entire row of cells.
The operation charged on eviction is a missing subrectangle
and the admission margin pays for changing both role indexes.
The lower bound applies only to the stipulated explicit
incidence representation. It leaves open oblivious-input
randomization, succinct implicit representations and the
subclass of streams generated by the two-ended BFS.

## A graph where a useful slot arrives late

The [bookends construction](../bench/vldb/crj/rectangle_proof/hot_shapes.py)
has $n\ge30$ private paths per shore and three ordered hubs
$h_0,h_1,h_2$. Every source $s_i$ goes to $x_i$, which reaches
all three hubs. Exactly one hub goes to $y_j$, which leads to
$t_j$. In zero-based column order assign $h_0$ to $0,n-1$,
$h_1$ to $n-3,n-2$ and $h_2$ to the middle $n-4$ positions.
The weighted test uses $1+(i\bmod 5)$ and $1+(j\bmod 7)$.
All answers are positive. Disable mixed suffix probing to
isolate repeated-label selection.

The first diagonal pays four more events after the opening,
giving $A=2n+4$. The last three diagonals then need $4,6,6$
events. They fit the quarter allowance for $n\ge30$.
The only repeated labels so far are $h_0$ then $h_1$.
With two frozen slots no mask can suppress a column owned
by $h_2$ because its reverse role never reaches $h_0$ or
$h_1$. No tape can exhaust while still proving a positive
pair. Thus the frozen policy requires at least $n(n-4)$
explicit calls, counting a diagonal verdict at its first
settlement. By contrast only the three hubs can repeat on
both shores, and each small hub has reverse support at
most two. Consequently $P_2\le n-1$.

The exact meeting optimum is $8n$. Forward depth five and
reverse depth three suffice. If some forward roles are
short, no such role has reached a $y_j$, so every reverse
role must reach depth three. A forward deficit $d$ misses
$\min(d,3)$ hubs. For each missed hub, each of its two or
more reverse roles must discover that row's private $x_i$
beyond depth three, or go farther for its source. These
charges are distinct and pay $2\min(d,3)\ge d$ for
$1\le d\le5$. If all forward roles reach depth five,
every reverse role of length below three requires its
own $y_j$ or target to be reached by all forward roles
after depth five. Those distinct charges more than repay
its deficit. Thus $E\le16n$ by paired competitiveness,
and the adaptive theorem gives $O(n)$ explicit calls.

| Width | Frozen two | Adaptive two | Adaptive six | Paid events | $P_2$ |
|---:|---:|---:|---:|---:|---:|
| 32 | 936 | 221 | 155 | 396 | 31 |
| 64 | 3,918 | 461 | 334 | 804 | 63 |
| 128 | 16,026 | 947 | 693 | 1,620 | 127 |
| 256 | 64,819 | 1,919 | 1,409 | 3,248 | 255 |
| 512 | 260,709 | 3,866 | 2,844 | 6,506 | 511 |

At width 32,768, [the wide receipt](../bench/results/crj-rectangle-proof/hot-wide.jsonl)
uses the proved frozen-two lower bound. The adaptive run
made one replacement with 28 role-list inspections, 210,020
insertion attempts and 210,007 distinct stored cells.
Of the attempts, 32,783 were interior. The exact tail is
32,767. Capping attempts at $8N=524{,}288$ yields the
identical result. Both these runs and six frozen slots agree
on every paid event and return **12,884,213,769**. No
billion-call baseline was run.

## Independent checks and regressions

On the [same 51 weighted shapes](../bench/results/crj-rectangle-proof/hot-panel.jsonl)
as the two-ended reference, all methods agree on the
chronological purchases and weighted answers. The 85,436
events do not include accounting operations.

| Policy | Calls | Ordinary membership tests | Mask tests | Replacements | List entries scanned on transfer | Fallback cases |
|---|---:|---:|---:|---:|---:|---:|
| Frozen two | 22,685 | 89,117 | 103,314 | — | — | 3 |
| Strict two | 21,666 | 79,826 | 100,750 | 26 | 5,889 | 0 |
| Adaptive two | 21,564 | 79,622 | 100,350 | 4 | 2,318 | 0 |
| Adaptive two, $8N$ attempts | 22,753 | 98,307 | 102,420 | 1 | 1,494 | 5 |
| Adaptive two plus mixed suffixes | 16,067 | 68,628 | 76,363 | 4 | 2,318 | 0 |
| Frozen six | 16,073 | 68,640 | 81,408 | — | — | 0 |
| Adaptive six | 16,073 | 68,640 | 81,104 | 0 | 1,660 | 0 |

Frozen fallback means too many repeated labels. Adaptive
fallback means denial of the next emission batch. The
unrestricted adaptive two-slot run emits 51,890 pairs
and makes 20,155 sparse lookups and 160,286 word reads.
The capped arm is worse than frozen two on Shared at width
48, with 565 calls against 497. Without a cap the two-slot
policy regresses on balanced 3, 6 and 7 hub inputs at
width 127, with 6,302, 11,213 and 11,950 calls against
5,821, 11,152 and 11,920. Six adaptive slots still spend
3,450 versus 3,331 on the last input. These are adverse
work comparisons at unchanged traversal prices. No default
change or wall-time conclusion follows from these counts.

The [independent checker](../bench/vldb/crj/rectangle_proof/hot_checks.py)
compares to full prefix staircases, relational closure
and the retained optimum. Its [receipt](../bench/results/crj-rectangle-proof/hot-checks.json)
covers 10,240 three-term runs, 5,120 randomized graph runs,
504,000 prefixes of abstract incidence orders and 2,099,520
individual pair assertions under randomized slot changes.
All 95,040 tested suffixes of packed rosters returned the
explicitly enumerated ranks. At width 32 each of 212
insertion budgets either completed without refusal or
used the exact fallback. The 211 denied budgets include
151 prior replacements in aggregate. The 397 separate
event caps gave 396 explicit refusals, each with its exact
paid prefix, and one complete scalar. The abstract alternating
and rising-square families are included as separate records.

```bash
set -euo pipefail
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
nice -n19 python3 -B -m "$proof.hot_checks" | cmp - "$out/hot-checks.json"
nice -n19 python3 -B -m "$proof.hot_panel" | cmp - "$out/hot-panel.jsonl"
nice -n19 python3 -B -m "$proof.hot_panel" --wide | cmp - "$out/hot-wide.jsonl"
```

The [live-pair extension](crj-future-witnesses.md)
uses the ordinary rank front to avoid backfilling expired
keys. It also tests when expired products would misprice
a transfer and gives a separate bound on simultaneous keys.
