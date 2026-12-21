# Recovering exact meetings from discovery records

The [terminal support forecast](role-support.md) preserves
separate sets of discovered classes, direct arrival keys and
literal term IDs. Here we price a further reduction. A cursor can
represent all literal meeting tests using one positive minimum
per live discovery class under a common ID order. The result is
for the exact existence and least witness of a meeting at every
pair of cuts. Other answers, such as the number of shared
literals, may differ.

```mermaid
flowchart LR
  subgraph old["Before · three sets per cursor"]
    A[Arrival] --> D[Visited expansion classes]
    A --> H[Pending direct keys]
    A --> L[All literal IDs]
    L --> T[Intersect literals]
  end
  subgraph new["After · minimum in each discovery entry"]
    B[Arrival] --> P[Pending direct keys]
    B --> M[Update minimum even for revisits]
    M --> Q[Compare ID via opposite class]
    Q --> V[Same least witness]
  end
```

## Fixed forecast

The [comparison grid](../../bench/results/role-prefix-panels/reuse.json)
uses the same original triples, 26 graph and partition pairs,
six projections and five policies as [G10](role-support.md).
Use first-occurrence factors, positions on, retirement on and
deferral off. One-way baselines use Trim, paired baselines use
Either. The new controls change state only.

| Column in each projection arm | What disappears from the logical record charge |
| --- | --- |
| `baseline` | Nothing beyond G10 |
| `leader` | Pending direct keys for Raw or Meeting, retaining all literal IDs in Meeting |
| `minimum` | All separate literal records, retaining the pending direct keys |
| `raw` | As minimum, plus Raw direct records |
| `joint` | As raw, plus live direct records in joint classes |
| `epoch` | As joint, plus remaining direct records in the sole outer cursor |

All prices include transient alias exposure, list-local marks,
two records per factor key and the current cursor record.
They model minima, root flags and epochs as values in existing
records. Those fields can cost bytes and change cache behavior.
The six columns are alternative implementations. In particular,
leader reuses a literal set which minimum removes.

Run from the repository root. The simulator reuses the fixed
G10 traversal through its accounting-module interface. The
compile command copies that driver into a temporary directory
beside the replacement [pricing module](role_reuse.rs) and
does not modify the G10 sources. Rebuilding the original
13-panel grid requires the same verified row snapshots.

```sh
python3 -B -m docs.vldb.role_reuse
python3 -B -m unittest docs.vldb.test_role_reuse
python3 -B -m docs.vldb.role_reuse --compile /tmp/role-reuse
python3 -B -m docs.vldb.role_reuse /tmp/role-reuse "$SNAPSHOTS" \
  | cmp - bench/results/role-prefix-panels/reuse.json
```

## Three sorts of membership

Use the [ordered role tapes](role-prefixes.md) for one predicate.
In a forward cursor write $S(x)$ for the expansion key of $x$ and
$O(x)$ for its terminal key. These are globally equal outgoing
and incoming labeled neighborhoods, respectively, each named by
its least ID. In a reverse cursor exchange the roles. A globally
empty role has no outgoing list in its direction. Raw uses an
identity key. The joint reader refines each live role by both
signatures and still groups all absent roles together.

A discovery, a positive arrival at a terminal key and a literal
arrival have different meanings. Their physical representations
can coincide in the following cases.

**Direct membership.** Let $V$ be the positive IDs delivered
so far and let $H$ be the set of hit terminal keys. Then

$$
             b\in H\quad\Longleftrightarrow\quad b\in V
$$

for each *terminal key* $b$ when every terminal leader is
delivered before any of its aliases. A nonempty terminal role
is represented by its minimum term ID. Every list containing
an alias also contains the leader because all members have
the same incoming neighborhood. All six [projections](role-masks.md)
return the leader in time, including when continuations are
empty. Conversely a positive leader arrival hits that role.
The absent terminal role cannot have a positive arrival.
The test uses the leader, even if none of the requested
endpoint IDs equals it. Raw satisfies the identity trivially.

**Seed exception.** In Raw the positive IDs are exactly the
discovered keys except possibly the seed. A single flag records
whether a positive arrival has returned to that seed. A seed alone
cannot prove `+`. In the joint reader, every arrival with two live
roles has the same key in each direction. The flag argument
applies on those live keys as well. A terminal hit with an
absent continuation still needs its own key. It cannot be recovered
from a common empty discovery key. No positive arrival can hit
a globally absent terminal key.

**Single active outer cursor.** The opposite factor can remember
the last outer rank reaching each key. The current outer rank
then tests for a positive arrival without a cursor-local direct
set. Initialize with a distinct unseen value and do not wrap
the rank. This works for an entire one-way scan and the forward
cursor in paired scans after [row retirement](role-retirement.md).
The argument fails for interleaved reverse cursors. A single
slot cannot name several live columns.

For an implementation count only successful first insertions
of [pending terminal keys](role-support.md) and remove the current
position from this count once on expiration, including a pivot
already covered by another cursor. Before a release, enumerate
the relevant remaining keys by filtering literal leaders or
live discovery keys and including stored empty-continuation hits.
Alternatively, enumerate the remaining factor suffix and ask
for direct membership. Use the same prepayment rule as G10.
The accounting model charges the relevant fields inside each
existing entry. Enumeration, hash probes and value bytes remain
costs of these implementations.

All three observations use the same positive traversal under
inverse paths after exchanging directions. For a star path on
two bound bags retain the [original identity calculation](role-support.md#star-inverse-and-exceptional-outcomes).
It pays only active equal IDs for free and removes all equal
original IDs from the weighted positive product. A positive
cycle remains relevant under `+` even when the endpoint IDs
coincide. Expire served keys on zero-weight residuals too.
A predicate absent from the graph has no positive arrivals.
No role coincidence implies equality of original terms.

## A minimum for the entire cursor

On a forward cursor retain

$$
  F[a]=\min\{x\in V_F:S(x)=a\}.
$$

Leave it absent until the first positive arrival of that class.
Use the analogous reverse table $R[b]$ with $O$ and $V_R$.
Drop globally absent continuation classes. In particular, a
removed forward ID cannot be a reverse witness because that
would require an outgoing edge.

**Theorem.** At every pair of cuts under a common increasing
order, the intersection of the two tables' values is empty
exactly when the two full positive ID sets are disjoint.
When nonempty, it contains the least common ID.

*Proof.* Any retained value was delivered. For the converse,
take the corresponding pair of unfiltered prefixes from the
[ordered mask lemma](role-masks.md#exact-equivalence-at-every-cut).
The least shared raw ID $z$ is retained in both filtered
prefixes. Indeed any smaller forward neighbor with its
continuation role would be a smaller reverse predecessor in
the list observing $z$. The same argument in reverse shows
that $z$ is first in its continuation class in both lists.
This also applies after merging equivalent expansions.

Now consider *all previously delivered lists* in the forward
cursor. If any supplied $x<z$ with $S(x)=S(z)$, it has the
same edge as $z$ to the relevant reverse origin. So it too
lies before $z$ in that reverse list, a contradiction. Thus
$F[S(z)]=z$. Symmetrically $R[O(z)]=z$. This proves the
claim including the least witness. ∎

In a discovery entry store the current minimum and its opposite
key. Update these fields whenever a smaller ID appears, even
if the class has already been expanded. At the start of a pivot
iterate the smaller map and look up each value by its opposite
key. For example, a forward entry with minimum $x$ probes the
reverse entry for $O(x)$ and compares the literal value. After
an undecided round only a changed entry can produce a new match.
Update both entries before testing the changed values. This
needs at most two map lookups. Time to scan hash maps can
depend on capacity. These comparisons require no new graph
lookup if the delivery already reports both keys.

The minimum can change. Take $a\to b,x$, $b\to y$ and
$x,y\to u$ with $b<y<x$ and all five IDs distinct. Just after
expanding $b$ far enough to see $y$, the forward cursor has
already delivered $x$ from the root list. The reverse cursor
from $u$ has seen just $y$. Keeping the **first** arrival of
the common expansion class misses the meeting. Allowing the
reverse list to run in decreasing order instead yields a
different obstruction. Its first arrival $x$ meets the full
forward set but is absent from the forward minima. Arbitrary
orders require a separate argument. The theorem also assumes
unrestricted literal meetings, with no witness clipping or
endpoint exclusion.

## A strict record separation

Take a single demand $(s,t)$ with unit weights and a two-edge
path $s\to z\to t$. Add $k\ge2$ decoys on each side with
$s\to a_i\to d$ and $w\to b_i\to t$. All terms are distinct.
Order the decoys before $z$. Give each $i$ a private marker
$c_i$ and add $c_i\to a_i$ and $b_i\to c_i$ under a second
predicate. Thus $a_i$ have different incoming and identical
outgoing neighborhoods. The $b_i$ have the reverse property.

In separate-role Meeting every projection delivers all $k$
decoys before the shared $z$. The marks cannot discard a new
terminal leader. The schedules pay $k+1$ events in each
direction under both representations. No direct key matches.
For Group, Coalesced and Cells the peak falls from $2k+20$ to
18 records. Marks and Stream fall from $2k+24$ to 22.

*Proof.* At the hit there are four fixed records. Each cursor
has one cursor record, three discovered classes, two pending
classes, one open list and $k+1$ literals. Marks and Stream
also have two list-local marks. No terminal key has aliases
in either first list. All these counts increase monotonically
up to the meeting. Replacing literal sets by minima deletes
$2(k+1)$ records. Joint refinement can split the decoys and
restore a linear discovery cost. ∎

[Registered stress digests](../../bench/results/role-prefix-panels/reuse-stress.json)
cover $k=128$, including both partitions and all 60 policy and
projection controls. The script compares both simulators.

```sh
rustc --edition=2021 -O -Dwarnings -C overflow-checks=yes \
  docs/vldb/role_support.rs -o /tmp/role-support
python3 -B -m docs.vldb.role_reuse_family /tmp/role-support /tmp/role-reuse "$NEW_DIR" \
  | cmp - bench/results/role-prefix-panels/reuse-stress.json
```

## A limit on the value fields

Eliminating literal records can still require extra information
in each discovery entry. Fix $d$ expansion classes with $q\ge2$
ordered IDs $v_{ij}$ in class $i$. Put $v_{ij}\to u_i$ for
all $i,j$. Give every $v_{ij}$ a private predecessor under a
different predicate, keeping all incoming roles distinct.
Select one $j_i$ independently per class. Connect a source $s$
to those $d$ chosen IDs and a spare source to all the unchosen
IDs. Every directed degree is fixed.

Consider the interruption after the first list of $s$ ends.
In separate roles, the discovered classes and their queue
order are fixed when IDs are ordered first by class then by
$j$. There is no direct arrival at any $u_i$. The first $q$
reverse events at $u_i$ are exactly its $q$ IDs in order.
The first intersection with the forward prefix occurs at
$j_i$. This is a literal test before further forward work.

All $q^d$ choices therefore need distinct descriptions to
answer every such interruption from the stored state and
the requested reverse prefix alone. They require at least
$d\log_2 q$ graph-dependent bits, counting side information,
with the [same interface restrictions](role-support.md#a-checkpoint-lower-bound).
One ordinal per class suffices for these tests on this family.
The result concerns every interruption. It gives no comparable
bound for computing the final positive answer alone, which
is constant here.

[Modular decomposition of DAGs](https://link.springer.com/article/10.1007/s41019-019-00099-9)
already compresses reachability using classes and shared
neighborhoods. [Automorphic equivalence for shortest-path
queries](https://wentaowu.github.io/papers/edbt09-shortest-path.pdf#page=3)
also reuses equivalent vertices. Our question concerns an
interrupted pair of ordered searches. It requires the least
literal witness to survive across all visited lists under two
different role partitions. We make no general novelty claim
for retaining representatives or computing grouped minima.

## Internal checks

The [enumeration](role_reuse_checks.py) covers all 512 directed
graphs on three IDs plus an absent-predicate input. It exercises
both orientations and both partitions under four distinct
projected list rules. A term occurs only outside the predicate
when its path degree vanishes, and a fourth ID is absent entirely.
Among 3,898,632 pairs of prefix cuts, 2,283,592 have an overlap.
The least witness agrees at every cut. First arrival in place of
minimum misses 1,296 meetings. All 16,416 weighted checks agree
with independent positive closure and active diagonal accounting,
including duplicate bindings, zero weights and 24,752 zero
residuals. The lower-bound family yields 625 distinct signatures
at $d=4,q=5$ under one discovery order and degree vector.

The full graph simulator checks its events and original peaks
against the frozen support run. It records 2,830 decreases to
previously stored minima across the sampled policy grid. Of
780 comparisons, leader lowers 252 peaks relative to G10.
Minimum lowers all 156 Meeting peaks, strictly beating leader
on these same 156. The minimum rule alone has no effect on the
other 624. Adding Raw reuse, then joint live reuse, then the
outer epoch raises the number of strict reductions over G10
to 256, 435 and 756 respectively. For instance, separate-role
Marks Meeting on the citations graph predicts 72,539 records
in G10, 72,528 for leader and 38,644 for minimum. These remain
record forecasts. No timing, byte reduction or application
dispatch follows from them.
