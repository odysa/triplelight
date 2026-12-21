# A tight dependence on slack for the integer sweep

The [bounded controller](../crj-heights.md) can repeatedly buy list ends
while an offline schedule retains the same answers. We give a fixed stream
with an **exact** offline cost. It uses no graph lookahead, adaptively
chosen requests or long searches. This lower bound applies to the
specific update, threshold selection and restart rules of the integer
sweep in the [systems paper](paper.md). Other policies can do better
on this stream.

## Statement

Use the live-proof model. Each root has its own deterministic cursor.
Restoring a discarded event costs one. Every occurrence needs a live
proof. Both sides start empty. The online and offline capacities are
$K$ and $h$ events. Choose even $n\ge4$ and integer $\ell\ge0$, and set

$$
 m=2n+1,\qquad r=1+\ell(m+2),\qquad
 K=r(m+1)-1,\qquad h=r(m-1)+2\ell .
$$

Then $h(m+2)=m(K+1)-2$. In particular
$2h=m(K+1-h)-2$, so the controller chooses exactly $m$
thresholds and a mass bound $M_{\max}=m(K+1)-2$.
For $\epsilon=(K-h)/h$,

$$
 \frac{1}{m-1}\le \epsilon < \frac{2}{m}.
$$

For $\ell=0$, $K=h+1$. Increasing $\ell$ gives arbitrarily large
capacities for each $n$.

**Proposition.** There is a fixed stream with $D_h=r(m+n)$ on which
the integer sweep pays at least

$$
 W_{\rm core} =
 r\binom{m+1}{2}+(r-1)m+
 n^2\big((2r-1)m-1\big)+[r>1].
$$

Consequently

$$
 \frac{W}{D_h}\ \ge\ \frac{n^2(m-1)}{m+n}
 \ =\ \Omega(\epsilon^{-2}).
$$

This matches the order of the sweep's upper bound as the relative
capacity advantage vanishes. It leaves the lower bound against **all**
deterministic policies open beyond the paging argument. All quantities
are logical reloads. A system that reuses verdicts after discarding
their evidence, or answers from a store summary, uses a different model.

## A graph of list ends

A demand between $F_s$ and $R_t$ asks for a nonempty path under one
predicate from a source to a target. Give the two roles disjoint nodes.
Give every source an empty outgoing list for this predicate and every
target an empty incoming list. An unrelated triple can keep the
predicate present. Use other triples to put all endpoints in the active
graph. Under direct or meeting certificates a purchase on either role
returns a list end and proves false. With neither end resident the
pair remains undecided.

First describe a stream of pairs $(s,t)$. Replace each pair, in place,
by $(rs+c,rt+c)$ for $c=0,\ldots,r-1$ in that order. This creates
$r$ disjoint copies, interleaved request by request. The following
construction describes the unreplicated order.

1. **Setup.** For $t=0,\ldots,m-1$, list $(s,t)$ with $s=t,\ldots,m-1$
   in ascending order. There are $\binom{m+1}{2}$ such pairs.
2. **Repeated sweeps.** Fix the anchors $F_0,\ldots,F_{n-1}$ and
   $R_{n+1},\ldots,R_{m-1}$. Generate $n^2$ passes of $m$ pairs each
   by the rotations below. Every pair has an anchor. Setup and these
   passes form the core.
3. **Final matching.** Append $(i,m+i)$ for $i=0,\ldots,n-1$, then
   $(m+i,n+1+i)$ for the same indices. Each uses an anchor and a
   fresh endpoint.

```mermaid
flowchart LR
  subgraph Online["Integer sweep"]
    A["Triangular setup"] --> B["One token group at each height"]
    B --> C["Overload each threshold in turn"]
    C --> D["Lower all heights and reverse"]
    D -->|"Next pass"| B
    D -->|"After all passes"| E["Final matching"]
  end
  subgraph Offline["Explicit schedule"]
    F["One reverse group per setup row"] --> G["Keep the last n groups"]
    G --> H["Buy n forward groups"]
    H --> I["Keep these anchors through the final matching"]
  end
```

**Offline optimum.** Buy each reverse group once during setup. Discard
each of the first $n+1$ groups after its row. Keep the last $n$ groups
and add all $n$ forward anchor groups. These $2nr\le h$ tokens suffice
through the end. The cost is $r(m+n)$. In setup the $n+1$ requests
$(n+i,i)$ for $0\le i\le n$ use distinct nonanchors on both sides.
Together with the $2n$ final requests they form a matching. Replication
gives $r(3n+1)=r(m+n)$ disjoint pairs. Each requires a different
purchase, proving equality.

## Fixed rotations

Start two arrays $A=B=(m-1,m-2,\ldots,0)$ of IDs. Array $A$ names
reverse roots and $B$ names forward roots. All positions are zero-based.
A cycle is an ascending pass followed by a descending pass.

* For interval $[i,j]$, visit positions $p=0,\ldots,m-1$ and issue
  $(B_p,A_p)$, substituting $A_i$ for $A_p$ throughout $[i,j]$.
  Then rotate $A[i..j]$ one position to the left, placing the reused
  $A_i$ at $j$.
* For interval $[q,u]$, visit $p=m-1,\ldots,0$ and issue $(B_p,A_p)$,
  substituting $B_u$ for $B_p$ throughout $[q,u]$.
  Then rotate $B[q..u]$ one position to the right, placing $B_u$ at $q$.

Write `a` when only the $A$ entry is an anchor, `b` for only $B$,
`x` for both and `.` for neither. Initially the word is
$a^n\,.\,b^n$. Ignore an already fixed leading block of `b` positions
when specifying interval coordinates. Still visit those positions in
every pass. Given remaining word $a^n\,.\,b^v$, use these cycles in
order. The middle row repeats for $z=n-1,n-2,\ldots,3$.

| Cycle | Ascending interval | Descending interval | Remaining word after the cycle |
|---|---|---|---|
| First | $[n-1,n+1]$ | $[n-1,n+1]$ | $a^{n-1}b\,.\,a b^{v-1}$ |
| For each $z$ | $[z-1,z+1]$ | $[z-1,z]$ | $a^{z-1}b\,.\,a^{n-z+1}b^{v-1}$ |
| Penultimate | $[1,3]$ | $[0,2]$ | $x\,.\,.\,a^{n-1}b^{v-1}$ |
| Last | $[0,2]$ | $[1,n+2]$ | $bb\,a^n\,.\,b^{v-2}$ |

To check the table, rotating the $A$ anchor in each of the four rows
leaves respectively

$$
\begin{aligned}
 &a^{n-1}\,.\,.\,x b^{v-1},\\
 &a^{z-1}\,.\,b a^{n-z+1}b^{v-1},\\
 &a\,.\,b a^{n-1}b^{v-1},\\
 &b\,.\,a^n b^{v-1}.
\end{aligned}
$$

In each pass the reused entry is an anchor and the indicated interval
covers every dot in the word at the **start** of that pass. Outside it
at least one requested root is already an anchor. Rotating $B$ gives
the last column of the table. Fix the two new leading `b` entries and
repeat with $v$ decreased by two. There are $n/2$ blocks of $n$ cycles,
hence $n^2$ passes. The order depends only on $n$ and $r$.

## Counting online purchases

The controller selects forward heights at least $t$ and reverse
heights at least $m+1-t$. On a failed request it raises the two first
excluded tokens. If the mass exceeds $M_{\max}$ it lowers all positive
heights by one, reverses direction and restarts at that extreme.
Otherwise it scans in the current direction to the first fitting
threshold. It materializes only this final state. These details are
essential to the count.

### Setup

In setup row $t$ the forward cutoff is $t+1$. Each requested forward
token has height $t$ and enters on its increment if the cutoff stays
fixed. Each reverse copy starts the row at zero and reaches its
cutoff $m-t$ on its last request. At the start of this row the
$t$ previous reverse groups are live. After the last increment the
load at this cutoff would be

$$
 rt+r(m-t)+r = r(m+1)=K+1 .
$$

All previous loads in the row fit. If $t<m-1$, the next cutoff fits
and only the last forward increment of the row fails to become live.
The selected reverse token still serves the request. At the very
last increment of setup the mass is $rm(m+1)=M_{\max}+2$.
The lowering leaves the forward cutoff at $m$. Both last tokens are
absent. The mandatory retry starts the first repeated pass. Up to
but excluding this retry the number of purchases is

$$
 r\binom{m+1}{2}+(r-1)m-1 .
$$

The resulting forward height of ID $s$ is $s$ and the reverse height of
ID $t$ is $m-1-t$. This holds for every copy. Thus position $p$ in
the initial arrays has heights $p$ in $A$ and $m-1-p$ in $B$.

### Pass invariant

At the start of every ascending pass the two heights at position $p$
are $p$ and $m-1-p$. The same statement holds at the start of a
descending pass. For the latter exchange $A,B$ and replace $p$ by
$m-1-p$ in the argument. It is enough to treat an ascending pass.

Every cutoff initially selects $r(m-1)$ tokens. At position $p$ the
cutoffs for $A,B$ are $p+1,m-p$. Both requested tokens sit exactly
one below their cutoff. For a reused $A_i$ this follows by induction
since it was raised once at each preceding position of the interval.
Every increment affects the load of just this threshold. The first
$r-1$ copies raise the load to $r(m+1)-2=K-1$. The last would make
it $K+1$.

For $p<m-1$ the scan moves one position. The last raised $A$ token
fails the new cutoff. Its $B$ partner becomes live. No other $B$
tokens enter, since all copies at the old boundary height $m-1-p$
were just raised. The first $r-1$ copies bought both tokens, so
this position buys $2r-1$. At $p=m-1$, the last increment reaches
mass $rm(m+1)$ and triggers a lowering. All groups now have positive
heights. The last copy buys neither token. The complete pass therefore
buys $(2r-1)m-1$ before the boundary retry.

The lowering restores $B$ heights and all unchanged $A$ positions.
The reused $A_i$ gained $j-i+1$ and lost one, ending at height $j$.
Every skipped $A$ in the interval lost one. This is exactly the left
rotation. The symmetric argument gives the right rotation in a
descending pass. Hence the invariant continues across every boundary.

**Boundary retry.** The last pair from the previous pass is the first
pair of the next pass before replication. This holds because rotation
puts the reused entry at the last visited position of its interval.
It also holds at the setup boundary. The failed last copy retries
immediately. It takes the first increment of the next position.
The other $r-1$ copies follow. The explicit repeat of the last copy
then has a live partner and buys nothing. Thus the computation above
counts all increments of the pass, merely permuting the copies in its
first position. After the final pass the mandatory retry is still
required to serve the last demand. It buys one token for $r=1$ and
two otherwise. Summing setup, $n^2$ passes and this retry gives
$W_{\rm core}$. The final matching can only increase the total.

## Reproduction

Run `python3 -B -m docs.vldb.sweep` from the repository root.
The [checker](sweep.py) feeds the complete fixed stream to the
[integer controller](../../bench/vldb/crj/eviction/heights.py).
It records every purchase and truncation independently through the
resize callback. It verifies every live proof, the core formula,
the full cost, the offline schedule and its matching. The table
includes every scheduled request, including consecutive repetitions.
All answers are negative.

| $n$ | $\ell$ | $K$ | $h$ | Requests | Core events | All events | $D_h$ |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 0 | 9 | 8 | 197 | 173 | 177 | 13 |
| 8 | 0 | 17 | 16 | 1,257 | 1,177 | 1,186 | 25 |
| 16 | 0 | 33 | 32 | 9,041 | 8,753 | 8,773 | 49 |
| 32 | 0 | 65 | 64 | 68,769 | 67,681 | 67,824 | 97 |
| 4 | 1 | 119 | 98 | 2,364 | 3,936 | 3,986 | 156 |
| 8 | 1 | 359 | 322 | 25,140 | 45,752 | 45,954 | 500 |
| 12 | 1 | 727 | 674 | 110,572 | 207,632 | 208,082 | 1,036 |
| 8 | 2 | 701 | 628 | 49,023 | 90,326 | 90,718 | 975 |

The isolated list-end workload tests the controller. Its repeated
demands are intentional. A retained verdict cache would change the
problem. The experiment gives no frequency estimate, memory-in-bytes
bound or elapsed-time prediction for a SPARQL workload.
