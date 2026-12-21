# When surplus evidence cannot rescue the threshold sweep

The [fixed rotations](sweep.md) force the integer sweep to pay a
factor quadratic in inverse slack. A physical cache need not realize
every change in the controller's logical state. It can delay purchases,
keep discarded suffixes until space is needed and even use these
suffixes to prove later demands. Such a **bypass** can change the
controller's trajectory. A lower bound for eagerly loading every
selected prefix therefore leaves a genuine question about bypass.

Here is a separate, fixed stream for the [integer sweep](../crj-heights.md)
with the [physical adapter](../crj-eviction.md). Even with bypass, the
ratio to the dynamic offline optimum is $\Omega(\epsilon^{-2})$ for
$\epsilon=(K-h)/h$. The construction uses both the tie order for
physical loads and the eviction order for expired suffixes. It does
not extend the general paging lower bound against arbitrary policies.

## Contract

Every requested source has an empty outgoing list and every target has
an empty incoming list for a fixed positive closure. Use disjoint source
and target nodes and give the predicate one unrelated edge. Either
list end suffices for a negative answer. There is one possible event
per role and root. Every occurrence requires current evidence. Neither
side uses a remembered Boolean after discarding its proof.

The controller maintains integer heights. A threshold selects a
**virtual** state, consisting of the prefixes it asks to keep. A
**physical** event is resident after an actual purchase and before its
eviction. Assume the following semantics, which determine the order of
events in the construction.

1. The sweep raises both next heights after an unresolved test. It
   moves to the next fitting threshold, or lowers every positive
   height and reverses direction on mass overflow. It truncates before
   growing and processes forward truncations first. Within a role,
   roots leave in order of entry into the current virtual state.
2. The [adapter](../../bench/vldb/crj/eviction/materialize.py) first
   uses any physical proof, even outside the virtual state. Otherwise
   it materializes a missing virtual endpoint. With unit lengths it
   chooses forward first on a tie. It stops as soon as a proof succeeds.
3. When a virtual token leaves, any physical copy joins the end of a
   queue of surplus tokens. A purchase at full capacity evicts the
   oldest surplus. A virtual token with an existing physical copy ceases
   to be surplus. We will ensure that no such return is needed in the
   repeated passes.

In the construction a failed request usually raises both virtual
tokens. The adapter buys only the forward token. A follow-up request
with the same target and a fixed auxiliary source $f$ then forces
the reverse token. The auxiliary source has no virtual or physical
event. The target already belongs to the virtual state, so the extra
request terminates without a height update. During the repeated passes
the offline policy keeps $f$ resident.

```mermaid
flowchart LR
  subgraph Ordinary["Possible bypass"]
    U["Previously truncated token"] --> S["Resident surplus"]
    S --> H["Later demand can finish before a repair"]
  end
  subgraph Construction["Order used in the lower bound"]
    A["Two absent endpoints"] --> B["Raise both heights"]
    B --> C["Buy forward on a tie"]
    C --> D["Extra request can force reverse"]
    D --> E["Two oldest surplus tokens leave"]
    E --> F["Use a released root in a later demand"]
  end
```

## Parameters and statement

For even $n\ge4$ let

$$
\begin{aligned}
 b&=2n+1, &m&=8b+2, &r&=m+3,\\
 g&=\lceil r/8\rceil=2n+2, &q&=\lfloor(r-g)/2\rfloor=7n+5,\\
 K&=r(m+1)-1, &h&=r(m-1)+2.
\end{aligned}
$$

These are the replicated sweep parameters with $\ell=1$.
The width is $m$, the allowed mass is $m(K+1)-2$, and
$1/(m-1)\le\epsilon<2/m$. We use $q\ge3g+1$.

**Proposition.** Write $a_F$ for the number of forward anchors
defined below, excluding $f$. The [generator](../../bench/vldb/crj/eviction/bypass.py)
has exact optimum $D_h=rm+a_F+1$. Before the final matching, bypass buys

$$
 W_{\rm core}=r\binom{m+1}{2}+(r-1)m
 +n^2\big((2r-1)m-1\big)-\frac{n^2}{2}(r-1).
$$

In particular $D_h\le rm+h$ and
$W_{\rm core}\ge n^2(m-1)(2r-1)$. As $m=16n+10$, the ratio grows
as $\Omega(\epsilon^{-2})$. This is a count of purchased events.
Constructing the stream and maintaining the controller can use
additional work.

## Setup and the first reversal

There are $rm$ ordinary roots per role. In setup row $t=0,\ldots,m-1$,
take an ordered list of $N=r(m-t)$ distinct forward roots, initially
all $rm$ in increasing ID order. Pair these in succession with a new
group of $r$ reverse roots, cycling through that group in order. If
$a_1,\ldots,a_N$ is the current list, use

$$
 a_N,\ a_1,\ldots,a_{N-r-1}
$$

in the next row. This discards exactly $r$ roots at each step.
Their last row gives the forward heights after setup.

The forward cutoff is $t+1$. A forward root used in this row has
height $t$ on entry. Its first increment makes it eligible. Each
reverse root reaches its cutoff $m-t$ in the final $r$ pairs of
the row. Use $f$ to materialize each such reverse event when needed.
The last pair of a nonfinal row switches the threshold and already
buys its reverse event. After each reverse root's first purchase add
one request with a distinct fresh source and that target. These
matching requests all hit and leave the controller unchanged.

**FIFO order in setup.** The first row starts empty. Before the
last pair of a nonfinal row the $N-1$ forward roots already visited
are resident along with all earlier reverse groups and $r-1$ members
of the new group. The last increment would select $K+1$ tokens.
The new cutoff keeps just the reverse groups. The last purchase
fills the remaining space with the last reverse event, leaving
$a_1,\ldots,a_{N-1}$ as the entire surplus queue in that order.
The last forward root $a_N$ was never loaded in this row. Thus the
first root of the next row is absent. Its purchase evicts $a_1$.
Before the $j$th subsequent request, at least the first $j$ surplus
tokens have been evicted. Every next forward root in the prescribed
order is absent. Any extra purchase of a reverse token only helps.
This proves the row invariant by induction. From the second row
onward, when the row ends in a switch, the one remaining old
surplus token at load $K-1$ leaves on the new reverse purchase.

At the last setup increment the total mass reaches $m(K+1)$.
The lowering leaves the last pair unresolved and starts the first
pass below. The immediate retry buys forward. We force the reverse
purchase and add its matching request at this point. Thus setup has
bought $r\binom{m+1}{2}+(r-1)m+1$ events, counting these first two
purchases of the next pass.

## Positions and anchor counts

At each reversal there are $r$ tokens of every height
$0,\ldots,m-1$ per role, counting the chosen zero-height IDs.
Call the role with increasing cutoff $A$ and the other $B$.
The first pass increases the reverse cutoff. At position
$p=0,\ldots,m-1$ the cutoffs are $p+1,m-p$. The **raw** $A$
group has height $p$ at the start of the pass. Its partners are the
$B$ group with initial height $m-1-p$. We will raise $r$ distinct
tokens on each side at each position. All sit one below their
respective cutoffs when raised.

The endpoints of the position range are special. At $p=0$ all
$B$ tokens are anchors and no $A$ token is. At $p=m-1$ all $A$
tokens are anchors and no $B$ token is. The remaining $8b$ positions
are eight consecutive blocks of $b$ positions.

* At each interior position allocate $q$ fixed reverse anchors and
  $r-g-q$ fixed forward anchors. These counts stay constant.
* The remaining $g$ slots in each role follow the words of the
  [rotation table](sweep.md#fixed-rotations) in parallel in each block.
  In the initial direction the word is $a^n\,.\,b^n$, where `a` is
  a reverse anchor, `b` a forward anchor, and `.` neither. Apply the
  same rotations to each block. On a descending pass visit the
  positions in reverse order and interchange the two roles.

The word determines only counts. Identities within a height and
anchor class can be reassigned. Initially choose the required
number in each group of the given height, using the first IDs in
the generator's order. The online policy never sees these designations.
The two anchor counts are

$$
 a_F=r+(m-2)(r-g-q)+8gn,\qquad
 a_R=r+(m-2)q+8gn .
$$

Together they use $rm-8g\le r(m-1)$ slots. In every interior group,
each role has at least $q$ anchors and at least $q$ nonanchors.
At each ordinary position the number of selected $A$ anchors plus
the number of $B$ anchors must reach $r$. This suffices to pair
them, by matching every nonanchor to an anchor on the opposite side.

### Why exchanging identities preserves the counts

A rotation of length $d$ selects an anchor once and reuses it for
the next $d-1$ positions. Each of those substitutions replaces a
**nonanchor**, as is seen directly from the four rows of the table.
At each interior position let $x=g$ if the table calls for a
substitution and $x=0$ otherwise. At the first interior position
$x=0$. A substitution can use any $x$ of the previous selected
anchors. It can leave any $x$ raw nonanchors unselected. Continuing
a rotation need not reuse the identical root again.

To see why, raising a preceding token again sends it one position
farther after the lowering. Each skipped raw token falls back one
position. The rest stay in the same position. Thus the change to
the preceding position's anchor count depends only on the two
exchanged counts. At $x=0$ we may still substitute a nonanchor
for another nonanchor. At the terminal position we substitute one
anchor for another. Neither exchange changes the anchor profile.
The $B$ groups are raised once each and return to their old heights.
This proves by induction that each pass has the same counts as
the parallel word rotations. Every pair can be covered by the
anchors, and the next pass again has the required counts.

## Realizing a pass in FIFO order

At each position a virtual load of $r(m-1)$ grows by two per repair.
The first $r-1$ pairs fit. The last would raise the load to $K+1$.
For a nonterminal position this switches the cutoff by one. Of this
last pair only the $B$ token becomes virtual. No additional $B$ token
enters, since the full group just advanced past its old boundary.
At the terminal position total mass instead forces a lowering.
These are the same threshold calculations as in the
[pass invariant](sweep.md#pass-invariant).

We now show that the requests actually produce all those failures
despite bypass. Pair the $B$ tokens with the selected $A$ tokens
by assigning a $B$ nonanchor to an $A$ anchor whenever possible.
In particular every $A$ nonanchor gets a $B$ anchor.

### Interior positions

Immediately after a nonterminal switch, the surplus queue has
$2r-1$ tokens. Its first $r$ are the raw $A$ group at the next
position. Its remaining $r-1$ are the first $r-1$ selected $A$
tokens at the position just completed. The last selected $A$
token there was absent before its increment and did not become
virtual. It is still absent. Every upcoming $B$ partner is absent.

Here is the queue invariant in detail. At the last pair before a
switch, all previously selected virtual tokens are physical. There
is just one older surplus token because the virtual load is $K-1$.
Upon switching, the raw group expires before the newly promoted
group. The former entered the virtual state in the previous pass.
The latter entered one token at a time at this position. The new
$B$ purchase evicts that one older surplus token. Within the raw
group, expiration follows order of virtual entry. This is precisely
the order in which these partners were raised in the preceding
pass, or their order during setup for the first pass. This order
is determined without reading the running policy's state.
The low boundary below establishes the invariant at position one.

For an interior position use $u=\max(1,x)$. Substitute $u$ of the
previous selected $A$ tokens for $u$ raw nonanchors. If $x>0$ all
substituted tokens are anchors. Otherwise use a single nonanchor.
Issue the following $r$ pairs in order.

1. **First.** Use the absent last token of the preceding position.
   Its anchor status was chosen for this purpose.
2. **Raw group.** Skip the last $u$ raw nonanchors. Reserve one
   additional, latest available raw token with the status needed to
   start the following position. It must be an anchor if the next
   position substitutes anchors or is terminal, and a nonanchor
   otherwise. Use the other $r-u-1$ raw tokens in FIFO order.
3. **Other substitutions.** For $x>0$, take $u-1$ anchors among the
   first $r-2u$ tokens in the preceding position's selection order.
4. **Last.** Use the reserved raw token.

After each of the first $r-1$ pairs, force the reverse event using
$f$. This buys two events per pair, evicting two old surplus tokens.
To justify the order, at least $q\ge3g+1\ge3u+1$ raw tokens of
either status exist. Hence all $u+1$ skipped and reserved entries
can come strictly after raw position $2u$ in one-based order.
The $j$th raw token used in step 2 has FIFO rank at most $2j$.
For $j\le u$ none have been skipped, and for $j>u$ at most $u+1$
have been skipped. At least $j$ pairs have already been served,
so that token is absent.

After the first two steps $2(r-u)$ evictions have released all raw
tokens and the first $r-2u$ positions of the preceding group.
If $x>0$ the preceding position is interior. Of its at least $q$
anchors at least $q-2u\ge u-1$ are now available there. The reserved
raw token has also been released. The last pair triggers the next
switch, leaving its $A$ token absent. This proves the queue invariant
and justifies every repair at an interior position.

### Terminal position and next start

The last position has only $A$ anchors. Start with the preceding
position's omitted anchor and then use the first $r-1$ raw tokens
in FIFO order. The remaining raw anchor takes the place vacated
by the substitution. Even one eviction per pair releases the next
required raw token. On a pass increasing the reverse cutoff
($A$ reverse), omit the forcing probes at this position. On the
other pass retain them for the first $r-1$ pairs. In both directions
the final increment causes a lowering. Neither token of that pair
is resident. Its mandatory retry performs the first repair of the
new pass.

At position zero the high $B$ group consists of the previous
terminal $A$ selection. Take the last pair from that position
first via the retry. For each remaining pair use a distinct fresh
zero-height $A$ nonanchor. The low group it replaces contains only
zero-height nonanchors. This changes no positive counter. Use the
high partners in their previous selection order, omitting the
already served last member. The two directions have different
boundary behavior.

* **New $A$ forward.** The preceding terminal pairs bought only
  forward tokens. Thus every high reverse partner is absent, including
  those logically raised without a physical load. The new forward
  roots are absent by construction.
* **New $A$ reverse.** The final lowering starts with one old surplus
  token. The $r-1$ expiring forward roots follow, in selection order.
  Then come the $r-1$ expiring reverse roots. Forward-first truncation
  matters here. The retry plus its forcing probe evicts the old token
  and the first needed forward partner. By the $j$th subsequent pair,
  $2j$ evictions have released at least the first $j$ such partners.
  This case includes the setup boundary.

At this low position materialize both tokens for the first $r-1$
pairs, including the mandatory retry. The last pair again buys only
$B$. The only old surplus token still resident before the switch
leaves with that purchase. This gives exactly the queue required
at the first interior position.

All IDs and partner orders can therefore be computed before the
first request. In particular, none of the choices requires actually
probing the controller to see which token it discarded.

## Charges and matching

Counting the mandatory retry with the **next** pass, setup costs
$r\binom{m+1}{2}+(r-1)m-1$. Each nonterminal position costs
$2r-1$. A terminal position costs $2(r-1)$ when $A$ is forward,
$r-1$ otherwise. Exactly half the $n^2$ passes have each orientation.
The final failed pair still needs its retry. It buys one forward
token. There is no further forcing probe. The resulting sum is
$W_{\rm core}$.

For an offline schedule, serve setup by loading each reverse group
once. Keep its anchor roots. At most $a_R+r\le h$ tokens are needed.
Then add the forward anchors and $f$. Each remaining pair has a
retained endpoint, including the final matching described below.
There are $a_F+a_R+1\le h$ live tokens. Total cost is $rm+a_F+1$.

Append one request per forward anchor and one for $f$, each with
its own fresh target. Together with the fresh-source requests
from setup, these form a matching of size $rm+a_F+1$.
Every matching edge needs a distinct purchase. This proves the
offline cost exactly. Nothing about the online behavior during
these final requests is needed for the lower bound.

## Reproduction

The [audit](../../bench/vldb/crj/eviction/bypass_checks.py) calls the
actual sweep and physical adapter. It independently tracks each
resident token, the offline schedule and the matching. It requires
all answers to be negative, the prescribed counts in both initial
phases and no bypass from surplus until the final matching.
The [receipts](../../bench/results/crj-eviction/bypass.jsonl) report
phase lengths and digests. Regenerate them from the repository root.

```sh
python3 -B -m bench.vldb.crj.eviction.bypass_checks | cmp - bench/results/crj-eviction/bypass.jsonl
```

| $n$ | $K$ | $h$ | All requests | Core purchases | All purchases | $D_h$ | Bypasses in final matching |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 5,774 | 5,623 | 408,371 | 399,827 | 402,668 | 8,544 | 4 |
| 6 | 11,662 | 11,447 | 1,473,007 | 1,455,679 | 1,461,447 | 17,328 | 5 |
| 8 | 19,598 | 19,319 | 3,878,083 | 3,848,899 | 3,858,617 | 29,184 | 7 |

The [earlier streams](sweep.md) and this one serve different purposes.
The former price the virtual controller. The latter also control
the physical eviction order, so the queue itself cannot expose a
surplus answer during the core. This construction gives no estimate
of the size of either effect on a representative graph.
