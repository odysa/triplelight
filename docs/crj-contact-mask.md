# Cancelling alternating reachability proofs

[Compressed owner masks](crj-contact-rank.md) can exclude billions of
cells when a row reaches a few promoted witnesses. The remaining
local first-label rule can interact with that index badly. If every
other column has a matching owner and every intervening column has
a local hit, a row can still inspect a linear number of positions
after all the necessary evidence has been purchased.

This experiment records the result of an unsuccessful **whole segment**
search. It reuses that proof across every later row with the same
first forward label. No list of row-column candidate pairs is built.

## Execution

Use `TL_CRJ=meeting` and a supported positive-length scalar count.
Force each ablation with `TL_CRJ_FACTOR`. The `row` and `column`
settings of `TL_CRJ_SWEEP` select the orientation on these squares.

| Factor | Action on a full segment with no surviving position |
| --- | --- |
| `contact-bits` | Separate local and global tests, with no segment certificates. |
| `contact-cache` | Store newly proved classes for every failed internal segment. |
| `contact-branch` | Require both children to have needed exploration. |
| `contact-fold` | Store new classes and clear their copies at the two child roots. |
| `contact-switch` | Start with the separate tests. Use folding after the first rank jump whose landing the local test skips on a nonterminal lookup. |

All controls remain off by default. The packed index is unchanged.
The new module receives its masks, a reverse-membership test and an
allocation budget. The ordered count retains the same commitments,
global retirements and weighted credits.

```mermaid
flowchart TB
  subgraph Before
    L[First-label sparse links] --> G[Global rank mask]
    G -->|jump| L
    G --> R[Direct, group and support tests]
  end
  subgraph After
    M[Current reached mask] --> S[One ordered suffix search]
    O[Global rank tree] --> S
    C[Proofs indexed by first label and interval] --> S
    S -->|visible leaf| H[Retained local membership]
    H -->|no local hit| D[Direct, group and support tests]
    S -->|whole interval failed| C
    C -->|optional transfer| F[Remove redundant child bits]
    D --> V[Same retained decision and credit ledger]
    V --> O
  end
```

## Suppression invariant

Let $f$ be a row's first forward arrival. A local hit at position $j$
means $f\in R_j$. It is permanent. Each active reverse role starts
unassigned, may receive one permanent positive owner rank and can
then retire. A dyadic segment $I$ stores the bitwise OR $G_I$ of
its active leaves' classes. The first 31 classes are exact ranks.
One extra class covers both unassigned roles and all higher ranks.
A row's reached mask $S$ never sets the extra bit.

A bit in $H_{f,I}$ certifies that **every active column of that class**
in $I$ has a local hit. The union $B$ of installed ancestor bits
also applies throughout $I$. On a suffix search compute

$$
 K=G_I\setminus(S\cup B\cup H_{f,I}).
$$

If $K$ is empty, skip the segment. Otherwise descend in order,
testing local membership at surviving leaves. A high rank is first
returned as a candidate. A later exact singleton check may exclude
it. This separation prevents a single high-rank membership from
certifying the entire overflow class.

Install $K$ only after searching all of $I$ without finding a
survivor. Never learn from a partial suffix or a successful search.
Every active leaf of a class in $K$ was locally covered. In addition,
every unassigned leaf was locally covered, since its class cannot
belong to $S$. Thus a later assignment cannot introduce a new
uncovered member of any suppressed class. A retirement or a later
local hit can only remove survivors. The proof holds even after
an arbitrary change of row mask.

Every skipped cell has an already available nonempty meeting.
Removing those cells from the explicit stream changes neither
the order of the remaining visits nor their purchased search events.
The existing two-competitive private-event theorem therefore applies.
The bound excludes storage reads, CPU time and the cost of testing
a pair that still needs an unrestricted meeting lookup.

## Space and work

Write $P$ for distinct local incidences $(f,j)$, bounded by the
number of distinct reverse arrivals. Let $n$ be the number of
initially nonempty columns and $Q$ the number of suffix lookups.
The word width is fixed. The analysis assumes funded tables,
expected constant-time hashing and the retained discovery sets.

* **Every failure.** Each new bit has at least one active local
  incidence as a witness. A leaf has at most two lifetime classes,
  the overflow sentinel followed by one low owner. Each class can
  contribute a bit only once per ancestor. With
  $D=\lceil\log_2(2+n)\rceil$, there are $O(PD)$ installations.
  Each lookup has at most two boundary paths, to the starting
  position and to the first surviving position. Every fully explored
  internal node outside those paths either prunes immediately or
  installs at least one bit. Work is $O((P+Q)D)$ with $O(PD)$
  additional entries.
* **Branching failures.** Require nontrivial exploration in both
  children. Each stored key is then a branching ancestor in the
  trie of local hits for this label. There are fewer than $P$
  such ancestors across nonempty labels. At most a word of bits
  can be installed at any key. Unrecorded unary chains have length
  at most $D$ and can occur at each of $O(D)$ boundary siblings.
  The bound becomes $O(PD+QD^2)$ work and $O(P)$ entries.
* **Folding.** Install every failed full segment's new bits and
  immediately remove those same bits from its child roots. The
  effective inherited mask can only grow. There are still $O(PD)$
  installations. An active leaf of a newly installed class must
  have carried the class proof at the immediate child root if
  that child is internal. Otherwise searching the child would
  either have installed the bit or returned a survivor. Clearing
  that child bit transfers its witness upward without duplication.
  A deeper stale bit can survive only when the old leaf retired
  or left its original class. Associate each resident bit with a
  separate historical $(f,j,\text{class})$. This bounds resident
  keys by $2P$ with work $O((P+Q)D)$.

The bound $2P$ is attainable. Four columns initially have ranks
unassigned, one, three and three. Each first label marks only leaf
zero. With reached rank one, a search stores the sentinel on the
left child before returning leaf two. Assign rank two to leaf zero.
A search reaching ranks one and three now folds the rank-two proof
into the root. The obsolete sentinel at the child is still present.
Repeating for distinct labels gives two keys per marked incidence.

Online updates affect only the global tree. The memo has no
assignment or retirement update loop. Empty child masks leave
tombstones. Before a subsequent installation, a table of at least
16 records is rebuilt if at most half its records remain live.
The removed records pay for the scan. Both arrays count against the
budget during the transfer. On denied growth, stop installing bits
and keep the previous proofs. This loses the work bound without
changing any answer. Before a paid visit the optional rank index,
including the memo, can relinquish its entire charge. Ordinary
search capacity failure exposes no partial count.

The switch control delays any memo lookup until observing a
nonterminal alternation. Up to that first alternation, each low-rank
jump ends a row or lands on an explicit, direct, support, group or
overflow test. The cost of the initial sparse successor is accounted
for separately. Sparse first labels and datasets with no interacting
proofs can therefore avoid all memo probes.

## Controlled graphs

Use $n$ sources and targets, a common first vertex $A$, another
vertex $H$ and private $y_j$. Every source points to $A$. Give
$A$ the first successor $H$. Give $H$ exactly $2n+1$ additional
private predecessors ordered before $A$ to delay a reverse hit at
$A$. For each $j$, add $y_j\to t_j$ and exactly one incoming edge
to $y_j$. Its source is $A$ for a local position and $H$ otherwise.
The first column is always of type $H$.

An all-positive count of $n^2$ follows. The exact retained meeting
price is $6n$ for $n\ge3$. Depth three on both shores suffices.
If a reverse role stops short of three, every forward role must
reach its private $y_j$ beyond its third event. Those $n$ distinct
arrivals pay that reverse deficit. Otherwise every reverse uses at
least three events. If any forward is short, reverse zero must
also reach $A$ past the distractor list, paying two missing events
for each forward role. Every completely unopened source requires
its own additional direct reverse arrival.

The alternating case makes odd positions local. On even $n\ge4$,
the row sweep spends $10n-4$ events in $5n/2-1$ explicit decisions.
The separate packed and local tests inspect $(n^2+3n-2)/2$ positions.
Coalescing needs $4n-5$ lookups. Sparse and Rare instead make one
in eight or one in sixty-four positions local.

The dyadic case makes exactly the positive powers of two local.
After the first column of a later row, the suffix starting at one
splits into $\log_2 n$ canonical segments for power-of-two $n$.
Each has a single local hit and otherwise owner hits. No segment
has two children needing exploration. The branching rule can spend
quadratic work in the tree height per suffix. The full and folded
rules can certify each entire segment.

## Diagnostic results

The [paired report](../bench/results/crj-contact/mask/report.md)
contains 1,040 requests across 26 synthetic graphs. Each plan used
the same compiled workers with 128 MiB query memory, a 32 MiB cache,
one Rayon thread and a two-second deadline. The store uses adaptive
frames and shared POS when eligible. Every shape used both sweep
directions, both embedded IDs and HTTP, and two successive requests
in one worker. First and repeated requests do not imply cold and
warm operating-system caches. Other jobs ran on the same host.

The separate packed and local tests returned 196 correct counts
from 208 requests. All twelve remaining calls timed out. Each new
plan returned 208 correct counts. All successful plans for a given
shape and direction agreed on the ordered explicit decisions, paid
events, visited edges and factorized count. Each timeout was on
a 32,768² row sweep with one local position in two, eight or 64.
Switching finished those twelve requests in at most 156 ms wall
time each. These are **billion-cell implicit products** over small
synthetic RDF graphs. They do not measure billion-triple ingestion.

On the alternating 32,768² row sweep the folded and full tables both
visited 2,654,054 tree nodes in 131,067 suffix searches, with
327,676 paid events and 81,919 explicit decisions. The final folded
memo occupied 640 bytes against 786,432 for caching every failure.
Total peak charge fell only from 35,262,400 to 34,476,608 bytes.
The switching plan inspected 1,572,677 tree nodes after activation
but paid for an earlier sparse index too. On the dyadic graph,
branching visited 9,436,767 nodes, folding 2,556,493.

The new controls also regress. On the 196 calls completed by both
plans, immediate folding was slower than separate tests 114 times,
with a median ratio of 1.050. Delaying activation was slower 88
times with a median ratio of 0.987. Its largest observed slowdown
was 4.58× on the repeated small Rare row sweep in embedded mode
(0.93 to 4.27 ms). On common first calls, embedded p99 rose from
387.5 to 403.1 ms and HTTP p99 fell from 470.3 to 423.7 ms. These
tail estimates use only 49 matched observations per surface and
call position. Completion gains arise on a constructed obstruction.
The evidence supports retaining the opt-in study and does not
establish a general speedup.

## Allocation pressure

The [native receipts](../bench/results/crj-contact/mask/units.json.gz)
retain 84 budget probes in the same four new policies. A charge is
the operator's counted reservation in bytes. It excludes unrelated
query memory, allocator overhead and operating-system buffers.

* The alternating 128-by-128 case made 44 attempts with limits at
  or below the uncapped peak. All returned 16,384 at 1,276 events.
  In four cases, preserving the next search pages forced a full
  release of the secondary index at event 770 and visit 191.
  Total visits jumped from 319 to 8,196. Correctness survives
  this transition even though the cost of enumeration can increase
  sharply.
* In the second graph all 80 sources first reach one hub, which
  connects to 79 targets. An unrelated vertex reaches the final
  target. Of 40 attempts, 32 returned 6,320 at 164 events. Twelve
  retained an incomplete local table after a growth denial with
  32 or 64 fills. Seven declined the optional index before use
  and inspected all 6,400 cells.
* The remaining eight attempts refused the fast path without a
  partial answer. Four spent 16 events with a 45,568-byte limit.
  Four spent zero at 43,519 bytes, one byte below admission.
  At that early boundary the dispatch record lacks a policy name.
  The fixture's fixed loop order supplies the requested plan.

## Reproduction

Use the [frozen binary recipe](crj-contact.md#reproduction) at
revision `67eead45adb5a4482c6566ae59696064952eee7d`. From the evidence checkout run the following.

```sh
d=bench/vldb/crj
p=bench/results/crj-contact/mask
python3 -B "$d/contact_mask.py" capture "$B" "$W/mask"
python3 -B "$d/contact_mask.py" pack "$W/mask" "$W/mask.json.gz"
python3 -B "$d/contact_mask.py" verify "$W/mask.json.gz"
python3 -B "$d/contact_mask_report.py" "$p/ledger.json.gz" | cmp - "$p/report.md"
cargo +1.100.0 test --locked -p triplelight-exec --lib \
  path::crj::rectangle::tests::contact::masks:: -- --nocapture >"$W/masks.log" 2>&1
python3 -B "$d/contact_mask_units.py" "$p/units.json.gz" --replay "$W/masks.log"
python3 -B -m unittest discover -s "$d" -p 'test_contact*.py'
```
