# Independent checks for ordered reachability joins

A compressed adjacency list can serve many logical traversals. Earlier
negative answers can even **increase** the work of delivering events to
those traversals when they leave a shared cursor behind. The distinction
matters for comparing orders on a factorized demand. We state precisely
which costs and invariants survive this kind of reuse.

```mermaid
flowchart LR
  subgraph Before
    P[Private cursor event] --> I[One ordered index request]
    I --> T[Recheck current pair]
  end
  subgraph After
    K[Ordered demand] --> A{Proof already available}
    A -->|yes| O[Boolean answer]
    A -->|no| C{Cached next postings}
    C -->|yes| R[Deliver all hits]
    C -->|neither| B[Buy both in order]
    R --> A
    B --> A
    G[Closed set guard] --> A
  end
```

These are [independent finite checks](../bench/vldb/crj/rectangle_proof/).
The checker builds complete immutable walk tables from graph edges. It
uses a separate transitive closure by repeated relational composition
for answer signs. Table construction is outside the simulated algorithm.
No production path or default changes here.

## Cached posting bound

Fix one finite snapshot, direction, predicate, sorted adjacency order
and ordered demand stream. A cursor is scoped by role and root. It
consumes a deterministic BFS tape with one event per edge and one
marker per finished adjacency list. There is one shared, initially empty
posting cache. The key of a posting is the orientation, current vertex,
and either start or the previous neighbor. A lookup at a given key
always returns the same next neighbor or end marker. All purchased
postings and cursor positions persist. A **purchase** is the first
request for a shared posting. A **delivery** is any advance of a
particular cursor, including the first use of a purchased posting.

Use the `union` rule of [the posting experiments](crj-posting-oracle.md).
Check a fixed monotone proof family on the current request. If undecided,
deliver **all** next events already in the cache. If neither event is
cached, purchase and deliver both, forward then reverse, even if the
first would suffice. Check the verdict only after this step. Use direct
discovery and exhaustion, optionally with interior meetings, identically
in the two variants. Free identities and absent predicates are resolved
before traversal.

`seal` may also finish when a cursor with a sole pending vertex can
continue only inside a known closed set excluding its goal. Check direct
answers first. Our replay remembers the largest nonempty arrival set of
an exhausted root in each role, including the root itself for membership.
A check occurs on entry and after either side delivers an end marker.
Every remaining expansion on the sealed side must be inside that set.
Each such list was fully consumed by its exhausted witness in the same
orientation. Thus the ordinary negative proof by exhaustion is attainable
using only currently cached postings. This **attainability** is the
essential hypothesis for allowing other shortcuts.

**Theorem.** The two variants buy exactly the same ordered posting keys,
including at each completed demand boundary. At every such boundary let
$B$ be cumulative purchases, $D$ ordinary deliveries and $E$ deliveries
with shortcuts. Then

$$
                 B \le E \le 2D-B .
$$

**Proof of purchase invariance.** For cache $P$ define $c_v(P)$ as the
largest initial segment of root-role $v$'s entire tape whose keys all
belong to $P$. No current position can exceed it. At a fixed cache, if
the current pair has an ordinary proof at these two maximal lengths, a
purchase cannot occur. Some proof must be found by the time both lengths
are reached. If there is no ordinary proof at these lengths, monotonicity
and attainability exclude every earlier proof, including the shortcut.
Both policies must therefore advance to these same lengths and purchase
the same two missing keys. Induct over purchases and demand boundaries.
This does not require the private positions to agree at the start or end
of a demand.

**Proof of the delivery bound.** Label a private event by role, root
and position. Every paid step delivers two private events common to both
runs. Before the last purchase of the current request, every shortcut
replay advance is also an ordinary event by the next shared purchase
boundary. Consider a replay step in the final drain, including a request
that needed no purchases. The ordinary run has a proof at its final
positions for this request. The shortcut run has no ordinary proof yet.
It must therefore lag at least one of those two positions. The next
event of that lagging side is cached, by purchase invariance. The replay
rule must deliver it. This assigns each shortcut replay step a distinct
ordinary private event. An event paid on the ordinary run has already
been paid at exactly that private position on the shortcut run, so this
injection uses only ordinary replay events. Each step delivers at most
two events. Hence $E-B\le2(D-B)$. Retention of the whole history as a
proof device does not require an executor to materialize that history.

### A tight construction with a shared tail

For odd $m>0$ and $r>0$, make $m$ branches from $a$ to $s_i$. Every $s_i$
enters the same directed chain $v_1,\ldots,v_r$, ending at $v_r$. Another
chain $a,w_r,\ldots,w_1$ branches to all $t_i$, each with the sole edge
$t_i\to q$. All named vertices are distinct. Use two disjoint auxiliary
chains. The first starts at $b$ and has $(3m+2r-1)/2$ edges. The second
has $3m+2r+1$ edges and ends at $z$. The extra case $m=1,r=0$ uses
just $a\to s$, $a\to t\to q$ and the two auxiliary chains.

Process $(a,z),(b,q)$, then $(s_i,z),(s_i,t_i)$ for each $i$. The first
request fully scans the component from $a$, using $f=6m+4r+1$ events
per direction. The reverse cursor from $z$ has two events left. The
second uses $g=3m+2r$ events per direction, reaching $a$ in the reverse
scan from $q$ but leaving its last two markers unread. The guard rooted
at $a$ stays largest. These requests cost $B=2(f+g)$ purchases.

The ordinary policy now consumes the $2r+1$ cached events from each
$s_i$ on its first request. Its second request is already settled by
exhaustion. The shortcut skips the first request because $z$ is outside
the set closed by $a$. On the second request the same set contains $t_i$.
Now **both** private next events are cached throughout the $2r+1$ steps
to forward exhaustion. There is no meeting. This yields
$D=B+m(2r+1)$ and $E=B+2m(2r+1)$. Taking $m=r$ to infinity through odd
values approaches a ratio of two. Conversely, keeping only $(a,z)$ and
the $(s_i,z)$ requests gives the shortcut just $2f$ deliveries and leaves
the ordinary policy $m(2r+1)$ extra. The possible savings ratio has
no constant upper bound.

### Checks and scope

[The ledger](../bench/results/crj-rectangle-proof/postings.json) includes
all 512 three-vertex directed relations, four frozen request orders,
plus and star, paired and meeting. In these 8,192 comparisons the shortcut
made 397 exclusions, reduced deliveries in 326 cases and tied in 7,866.
No tiny case exposed a regression. In contrast, the smallest construction
above has 20 purchases, 21 ordinary deliveries and 22 with the shortcut.
At $m=r=101$ both policies buy 3,032 postings while deliveries increase
from 23,535 to 44,038. On the reduced demand sequence they fall from
22,525 to 2,022. Both certificate families produce these figures.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/rectangle_proof -t .
python3 -B -m bench.vldb.crj.rectangle_proof.postings \
  | cmp - bench/results/crj-rectangle-proof/postings.json
```

The proof is independent of the bit representation of each posting.
It gives no bound on bytes decoded, cache evictions, seeks per physical
block, time or RSS. Changing the demand order or silently discarding
cursor positions can invalidate the coupling. The shortcut must have an
ordinary proof inside the same purchased closure. A separately indexed
reachability fact need not have one.
