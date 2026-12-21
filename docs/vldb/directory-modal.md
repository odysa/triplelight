# Exact blocks with three possible reverse answers

A one-bit hit mask can use less space by **hiding a true match**.
For 82 targets with one neighbor apiece chosen among three subjects,
require 28 exact reverse queries to finish after one bit. Allow
exactly three directory states. A true mode mask with optimal tie
handling needs 135 payload bits. Hiding one occurrence on some
inputs reduces this to **134 payload bits**, the finite minimum.
A two-bit directory field brings the
block to 136 bits, or 17 bytes. The fourth directory code is unused.
For this particular block a [separate bound](directory-four.md)
shows that even a fourth state cannot save another bit.

This is a finite counterpart to the [joint-space argument](directory-joint.md).
It prices all graph-specific bits in this simple model, before any
byte alignment, term dictionary, forward access or other RDF views.
The [ternary codec](directory_modal.py) computes the answer without
a table of graphs. The [general calculation](directory_levels.py)
prices arbitrary alphabets and routes ordinals between mask sizes.
Neither program is a throughput experiment.

```mermaid
flowchart LR
    subgraph Before[True mask]
        C[Choose a most frequent rank] --> M[Mark every occurrence]
        M --> B[Store rank among compatible exceptions]
    end
    subgraph After[Bounded mask]
        T[Choose a most frequent rank] --> S[Mark every occurrence]
        S --> F[Price compatible exceptions]
        F -->|Fits| E[Store mask and rank]
        F -->|Overflows| D[Hide one occurrence]
        D --> I[Use spare rank of smaller mask]
        I --> E
    end
```

## Assumptions and exact optimum

Use the same deterministic, exact, adaptive bit model as
[the paper](paper.md), §3.3. There are $m$ queries. Each reads a
column with one of $C$ independently chosen complete answers,
numbered $0,\ldots,C-1$. Every one of the $C^m$ words is permitted.
A state is all graph-specific information available for free before
probing an immutable $w$-bit payload. All other returned bits count.
At least $t$ queries must finish after at most **one** bit on every
word. The other queries can read the whole payload. No other view of
the relation is required. Here

$$
 C\ge3,\qquad t\ge C,\qquad m=C(t-1)+1.
$$

Allow at most $C$ **used states**. The [finite lower bound](navigation.md)
shows this number is necessary. A state naming a most frequent rank
suffices with enough payload. The goal is to minimize $w$ subject
to that state limit. Let $N_h$ count all $C$-ary words of length $m$
whose largest symbol count is at most $h$.

**Theorem.** The minimum payload width in bits is

$$
 w_*=m+\left\lceil\log_2 H\right\rceil,\qquad
 H=\max_{t\le h\le m}
 \frac{N_h}{C\sum_{j=t}^h\binom mj}.
 \tag{1}
$$

**Step 1. Every column names one fast literal per state.** A
column always fast within a state has at most two possible answers.
Suppose one exists. Give it an answer outside those possibilities,
eliminating the state. Continue while any surviving state has such
a column still unassigned. If a state survives, fewer than $C$
columns have been assigned. Each remaining column now has at most
one possible fast literal per surviving state because at least
one of the two bit values leads to a slow answer. Fewer than $C$
states survive, so give every remaining column a rank outside all
those literals. No state can serve this word, since $t\ge C$.
Thus every state has at most one fast literal per column.

If any column has fewer than $C$ distinct fast literals across the states, give that
column and every other deficient column an uncovered rank.
At most $m-1=C(t-1)$ fully covered columns remain. Assign their
ranks so each state matches at most $t-1$ of them. This is possible
because the literals form a permutation there. Again no state
suffices. We can therefore rename each column's ranks separately
so its unique fast literal in state $a$ is $a$.

**Step 2. Every state uses $m$ distinct addresses.** Fix state $a$
and any set $S$ of $t$ columns. Give exactly these columns rank
$a$, assigning $t-1$ occurrences each to all other ranks.
Only state $a$ can suffice, and its fast queries must be exactly
$S$. Every query reads one bit before deciding whether to continue,
since it sometimes finishes fast and sometimes slowly. If two
columns used the same address, their fast indicators would be equal
or complementary. Every $t$-subset is possible, which includes
subsets containing both positions and subsets separating them.
Neither relation holds. Reorder and complement the $m$ distinct
first bits within each state to obtain a literal fast mask.

**Step 3. Count and assign masks.** When the largest symbol count
is $h$, the mask has size between $t$ and $h$. A state and a
specific mask leave room for at most $K=2^{w-m}$ words. This gives
the lower bound in (1).

For sufficiency, group words by largest symbol count $h$. Supply
$CK\binom mj$ slots at each size $j\ge t$. Starting at $h=t$,
allocate the group arbitrarily to remaining slots of sizes $t$ to
$h$. Inequality (1) guarantees enough capacity at each step.
This first allocation only determines the volume routed between
sizes. For each group use the resulting fractions on **every**
word. Choose uniformly among its most frequent symbols and, given
the assigned size $j$, uniformly among all $j$-subsets of that
symbol's positions. Symmetry under permutations of symbols and
columns gives identical fractional loads at each state-mask pair
of size $j$. Each such load is at most $K$.

An integral assignment exists. Split each pair into $K$ unit slots
and split its incoming fractions equally. For any subset of words
their fractional mass fits in their neighborhood, so that
neighborhood has at least as many slots as words. Hall's theorem
gives a matching. A hit returns the state's rank. A miss can consult
the matched word using the entire mask and slot. This decoder can
use an enormous public table. Construction costs are addressed next.

## An explicit assignment within one slot of the minimum

### Rank the true masks

Choose a most frequent symbol by taking the lexicographically largest
cyclic rotation of the histogram, using its first symbol. There are
no ties between rotations. A proper period would force a nontrivial
divisor of $C$ to divide the histogram sum $m$, yet $\gcd(C,m)=1$.
Cyclic symbol rotations and arbitrary position permutations thus
balance the number of words at every true mask of each size.
With $N_{t-1}=0$, the number per state and size-$j$ mask is

$$
 B_j=\frac{N_j-N_{j-1}}{C\binom mj}.
$$

This is also the lowest possible *maximum* load at that size
when the state names a mode and every mode occurrence must be
reported by the mask. The average is a lower bound on the maximum,
and the cyclic convention attains it.

Order the compatible residual words, for example by remaining symbol
counts followed by a fixed order within counts. This is standard
[enumerative coding](https://isl.stanford.edu/~cover/papers/transIT/0073cove.pdf#page=2).
For fixed $C$ one can enumerate $O_C(m^{C-2})$ histograms after
fixing the mode and its count, reject any violating the rotation
test and price each by its multinomial coefficient. Within a
histogram, rank the positions of each successive symbol among
the remaining positions. Reversing these choices decodes each
ordinal in $[0,B_j)$. This is a construction in polynomial time
at fixed $C$, potentially impractical with many symbols. The
implementation includes a full tuple codec for $C=3$ and accepts
an ordinal for larger $C$.

For counting alone use the deficit $d=Ch-m$ to write

$$
 N_h=\frac{m!}{(h!)^C}
 [x^d]\left(\sum_{i=0}^h\frac{h!}{(h-i)!}x^i\right)^C.
$$

Expanding assigns $h-i$ copies of each symbol and adds their
multinomial weights. The calculation needs $O(C(d+1)^2)$ integer
operations by truncating the product at degree $d$. If the current
average in (1) reaches $(C-1)^{m-h-1}$, all later loads are no higher
because each remaining position has just $C-1$ options. This permits
stopping early.

### Distribute excess words from a mask to its immediate subsets

Let each mask $S$ of $p$ positions have $D>0$ excess ordinals.
There are $q=m-p+1$ ways to add a position to a mask of size
$p-1$. We distribute the excess with at most
$\lceil qD/p\rceil$ arrivals at each smaller mask, using no
stored routing table.

Positions and ranks start at zero. For $y\in S$ put $T=S\setminus\{y\}$.
With $\operatorname{rank}_S(y)=|\{i\in S:i<y\}|$ define

$$
 \ell=\left(\operatorname{rank}_S(y)-\sum_{i\in S} i\right)\bmod p
 =\left(-\operatorname{rank}_{\overline T}(y)-\sum_{i\in T}i\right)\bmod p.
$$

The equality follows by counting positions smaller than $y$. This
label expression occurs, up to sign and indexing, in
[modular matchings](https://www.math.emory.edu/~dwight/papers/5-DKS-Factors.pdf#page=2)
and [Diwan's coloring, §2](https://www.cse.iitb.ac.in/~aad/postscript/levels.pdf#page=3).
We use the outgoing degree $p$ as the modulus even where the incoming
degree is larger. Labels may then repeat at $T$. Our objective is
to allocate integer intervals.

Write $P(i)=\lfloor iD/p\rfloor$. Use label $\ell$ for the
zero-based excess ordinals in $[P(\ell),P(\ell+1))$. Each $S$
uses all $p$ labels once, so this partitions its excess.
For each fixed $T$, visit absent positions $y$ in descending order.
Their labels form $q$ consecutive residues starting at
$u=(1-q-\sum_{i\in T}i)\bmod p$. The incoming length telescopes to
$P(u+q)-P(u)\le\lceil qD/p\rceil$. Here we use
$P(i+p)=P(i)+D$.

For $y$ at descending rank $v$, put the incoming interval at offset
$P(u+v)-P(u)$, preserving the within-interval rank. In either
direction the interval containing an ordinal $x$ can be located
by $\lfloor((x+1)p-1)/D\rfloor$, including when some intervals
are empty. In the reverse direction first add $P(u)$, then recover
$v$, $y$, the larger mask and the original ordinal. The omitted
occurrence simply takes the slow path. Exactness is preserved.

### Cascade between sizes

Use $K$ slots per state-mask pair. A size-$j$ mask first takes
its $B_j$ original words, then the arrivals from larger masks.
Keep its first $K$ ordinals. Route any excess to size $j-1$.
Reserve even the unused ordinals up to the maximum incoming length.
This lets every mask of a given size use the same allocation rule.
Starting at $E_m=0$ since $B_m=1$, reserve outgoing lengths

$$
 E_j=\max\left(0,B_j+
     \left\lceil\frac{m-j}{j+1}E_{j+1}\right\rceil-K\right).
$$

The allocation succeeds when $E_t=0$. The reader undoes the
last omission whenever the recovered ordinal is at least $B_j$.
Repeat until the true mask and original residual ordinal are known.
At most $m-t$ transitions occur, taking $O(m)$ position work each
without bit-parallel support. All arithmetic here can involve large
integers. Only the one-bit fast path avoids decoding the exceptions.

Remove the inner ceiling and multiply the real recurrence by
$\binom mj$. Expanding at $t$ gives the maximum of zero and

$$
 \sum_{j=t}^h \binom mj(B_j-K)
$$

over all $h\ge t$. Thus the real recurrence has no final excess at
$K=H$ by (1). The integer recurrence with $K=\lceil H\rceil+1$
is no larger at any level by downward induction. The extra slot
absorbs the rounding in each incoming length. This proves the
one-slot bound. A fixed-width binary implementation may need one
extra bit if $\lceil H\rceil$ is a power of two.

## An exact construction for three ranks

Set $C=3$. A chosen mode with $j=t+d$ occurrences may tie its
cyclic successor and must beat its cyclic predecessor. Outside a
given mask let $n=m-j$, $a=t-1-2d$ and $b=t+d$. The successor count
ranges from $a$ to $b$, truncating to $[0,n]$. Thus, with out-of-range
binomials defined as zero,

$$
 B_{t+d}=\sum_{\ell=a}^b \binom n\ell,\qquad n=a+b-1.
$$

Only $B_{t+1}$ can exceed $B_t$. To see this, for $d\ge1$ and $n>0$
expand by Pascal's identity,

$$
 B_{t+d}-B_{t+d+1}=
 \sum_{\ell=a}^{b-1}\binom{n-1}\ell
 -\binom{n-1}{a-2}-\binom{n-1}{b+1}.
$$

The two endpoints of the sum are distinct and dominate the two
subtracted terms by unimodality about $(n-1)/2$. For the comparison
with $d=2$, abbreviate $U_i=\binom{2t-4}{t-2+i}$. Another expansion
gives $B_t-B_{t+2}=2U_0+2U_1-U_2-2U_3-U_4\ge0$.

Consequently the bottleneck in (1) is

$$
 H=\max\left(B_t,\frac{pB_t+qB_{t+1}}{p+q}\right),
 \qquad p=t+1,\quad q=m-t.
$$

Indeed all later terms in the running weighted average are at most
$B_t$. For any integer capacity $K\ge H$ write
$D=\max(0,B_{t+1}-K)$. Then $\lceil qD/p\rceil\le K-B_t$,
exactly the space available in the lower mask. A single omission
step therefore suffices at the **minimum** binary width.

The codec packs the directory above the residual rank and the mask.
It groups the remaining binary words by successor count and stores the
colexicographic rank within each group. For positions
$i_1<\cdots<i_k$ that rank is $\sum_{a=1}^k\binom{i_a}{a}$.
Descending greedy subtraction inverts it. On trusted inputs encoding
and full decoding use $O(m)$ position and binomial operations. Public
parameters need a constant number of binomials from $B_t,B_{t+1}$.
The implementation uses arbitrary-precision Python integers. Access
to a field in the abstract bit model can entail multiple machine
operations, even copying a large integer.

### Fixed-width results

All widths below are in bits except the last column. Each payload
has a mask of $m$ bits. **Raw** reserves $m-t$ binary exception
values, **all** uses the best possible maximum residual width when
selecting a mode and marking every occurrence, and **routed** uses
the optimum in (1). Total adds the public-size two-bit directory
field. The last column aligns each complete block separately.

| $t$ | $m$ | Raw suffix | All suffix | Routed suffix | Total | Bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 3 | 7 | 4 | 4 | 4 | 13 | 2 |
| 5 | 13 | 8 | 7 | 7 | 22 | 3 |
| 7 | 19 | 12 | 11 | 11 | 32 | 4 |
| 26 | 76 | 50 | 49 | 48 | 126 | 16 |
| 27 | 79 | 52 | 51 | 50 | 131 | 17 |
| 28 | 82 | 54 | 53 | 52 | 136 | 17 |
| 29 | 85 | 56 | 54 | 54 | 141 | 18 |
| 32 | 94 | 62 | 60 | 60 | 156 | 20 |
| 64 | 190 | 126 | 124 | 124 | 316 | 40 |
| 128 | 382 | 254 | 251 | 251 | 635 | 80 |

At $t=28$ there are 3,824,345,300,380,220 original ordinals per
size-28 mask and 4,534,067,061,453,916 per size-29 mask. A 52-bit
suffix leaves room for 4,503,599,627,370,496 ordinals. Each upper
mask must reassign 30,467,434,083,420, about 0.67% of that mask's
words. At $t=26$ and 27 the gain also amounts to one bit over the
all-hit construction and disappears when a block is rounded to bytes.

### Second-order term at fixed alphabet

For fixed $C$ and growing $t$ with $m=C(t-1)+1$,

$$
 w_*=m+(m-t)\log_2(C-1)-\frac{C-2}{2}\log_2 m+O_C(1).
$$

For a lower bound on $H$, use $h=t$ and only words with a unique
mode. Each state and size-$t$ mask must accommodate all assignments
of exactly $t-1$ occurrences to every remaining symbol. Their count
is $(m-t)!/((t-1)!)^{C-1}$. Stirling's estimate yields the stated
order for $2^{w_*-m}$.

For an upper bound, use the true mode construction. If $j=t+d$
then the other $C-1$ counts sum to $m-j$ and are at most $j$.
Their deficits from $j$ sum to $Cj-m=C-1+Cd$. There are at most
$O_C((1+d)^{C-2})$ such vectors. For each the multinomial coefficient
is bounded by its balanced maximum, at most a constant depending
on $C$ times
$(C-1)^{m-j}/(m-j+1)^{(C-2)/2}$.
Use $(m-t)/(m-j+1)\le d+1$. The remaining polynomial in $d$ times
$(C-1)^{-d}$ is bounded. This proves the upper bound uniformly in
$j$ and recovers the first-order rate of the [one-bit case](directory-joint.md).

## Independent checks and limitations

Run `python3 -B -m docs.vldb.directory_modal_check` at the repository
root. The [check](directory_modal_check.py) runs from the main
navigation audit too.

* Direct histogram enumeration reconciles 1,152 ternary levels across
  $3\le t\le34$ with both the exact two-level formula and the general
  polynomial count. It also checks $(C,t)=(4,4),(4,5),(5,5)$.
* The assignment and inverse agree on all 37,688 tested transfers
  with $2\le p\le5$, $1\le q\le6$ and $1\le D\le2p$, including
  empty intervals. For larger alphabets, 1,408 sampled ordinal
  transfers include 173 single omissions and 53 double omissions.
  At $(C,t)=(10,25),(11,24),(13,16)$, rounding the incoming quotas
  separately leaves 6, 3 and 7 reserved slots above the limit at the
  lowest level when using $\lceil H\rceil$. Adding one slot per mask
  suffices for this routing. In all three cases it fits in the
  optimal binary width. The excess counts measure reservation holes.
  The matching in (1) still exists at $\lceil H\rceil$.
* At $t=3$ all 2,187 ternary words round-trip with every lookup
  checked. A fixed random sample of 1,152 additional words needed
  no omissions. To exercise the rare branch, the checker probes
  704 interval endpoints for $t=26,27,28,500$. It decodes and
  re-encodes 48 of these and verifies that a suppressed occurrence
  returns the correct mode via the slow path.

The random sample gives no rate estimate for a particular RDF graph.
Images assume trusted fixed public dimensions and contain no error
protection or per-block header. We have neither measured hardware
probe latency nor built a forward index using this code.
