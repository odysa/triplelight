# The directory cost of a guaranteed fraction of fast answers

This extends the [finite reverse-list bound](navigation.md) for the
[systems paper](paper.md). Fix a single predicate. A column records
the complete sorted subject list for one target. The question is how
many bits of graph-specific information a decoder needs **before**
probing the payload, given a minimum fraction of columns that must
finish with a bounded read on each graph. The fast columns may vary
with the probe results. A slow query must still answer exactly.

## Assumptions

* There are $m\ge1$ columns. Each has $C$ possible lists, publicly
  numbered from zero. A degree $a$ over $u$ subject IDs gives
  $C=\binom{u}{a}$. All $V=C^m$ combinations are allowed. All IDs,
  list rankings and degrees are public and fixed, including inactive
  subjects. No claim applies to the bit count of a single graph.
* The deterministic decoder starts every query with its directory
  state and no history. Include graph-specific side data available
  without probing, such as a resident copy, selected remapping,
  offsets and lengths. Use a fixed $r$-bit directory, so there are
  at most $2^r$ states. Let $D_{\min}$ be the minimum possible number
  of distinct used states. The minimum fixed width is
  $\lceil\log_2 D_{\min}\rceil$ bits. Allow arbitrary computation and
  random access to the payload. Each probe requests a known bit
  length before seeing its response. All returned bits count.
  Charge any end marker, length or side channel as response bits
  or include the information in the directory. A query is fast if it
  reads at most $b\ge1$ bits in total. If hardware returns a full
  word, a model of that access must charge the full word.
* Require at least $t$ different columns fast on **every** graph,
  $0\le t\le m$. Put $\alpha=t/m$, $B=2^b$ and assume $C>B$.
  When $C\le B$, one fixed-width field per column suffices without
  any directory. A zero-bit payload budget is analyzed separately
  in [Proposition 1](navigation.md).
* The upper bounds permit a payload encoding determined by the
  directory. Together the two must reconstruct every answer.
  An independently decodable forward store is a stronger requirement.
  We discuss that distinction below. The bit model does not include
  building the RDF dictionary or enabling the other five ordered views.

## A finite covering problem

Fix a directory state. For each column whose every compatible graph
finishes fast, the reader can produce at most $B$ different answers.
Call that column **forced**. Every other column admits at most $B-1$
different fast answers. Indeed, depth $b$ of its binary decision tree
has $B$ available strings, and at least one must continue to a slower
answer. A short leaf consumes all its length-$b$ extensions. This
counts adaptive probes too, because the next address is determined
by the query, state and previous probe results.

Put $L=C-B+1$. For a fixed number $f$ of forced columns the largest
possible compatible region has at most

$$
 A_f=B^f\sum_{i=\max(0,t-f)}^{m-f}
 \binom{m-f}{i}(B-1)^iL^{m-f-i}
$$

graphs. For this bound extend each set of fast answers to its maximum
size. Forced columns must be in their support. Among the other columns,
at least $t-f$ must be in their support. The count can include graphs
that a particular decoder could never place in this state.
Let $A=\max_f A_f$. Then $D\ge V/A$ states are necessary.

This bound has a converse using only cyclic permutations. Fix $f$ and
the first $f$ columns. Give each one the support $[0,B)$ and give the
remaining columns $[0,B-1)$. The above region now has exactly $A_f$
words. Translate its support independently in every column, modulo $C$.
These are translates of one set in $(\mathbb Z/C\mathbb Z)^m$. Every
word belongs to exactly $A_f$ of the $V$ translates, counting centers.

Use the greedy translate covering of
[Bollobás, Janson and Riordan, §3](https://arxiv.org/pdf/0910.3815#page=4).
Select a center covering the most currently uncovered words with
lexicographic tie breaking. At least a fraction $A_f/V$ of the
remainder is covered by averaging. After $k$ steps the remaining
count is at most $V\exp(-k A_f/V)$. Hence

$$
 \frac{V}{A}\ \le\ D_{\min}\
 \le\left\lceil\frac{V}{A_f}(1+\ln V)\right\rceil
$$

for any $f$, including an optimizer. The cited Corollary 3.2
tightens the logarithmic factor to $1+\ln A_f$.
The centers need no access to a particular graph. Their construction
can be extremely expensive. Store the index of a covering center as
the directory state, using $\lceil\log_2 D\rceil$ bits.

**Exact decoder.** Subtract the center coordinate from each rank,
modulo $C$. For a forced column every translated rank is below $B$.
Store it directly in a $b$-bit field. For each remaining column store
a rank below $B-1$ in the same way. Reserve field value $B-1$ for
a miss and put the residual rank in $[0,L)$ in a separate sequence.
At most $m-t$ fields miss. Pad the sequence with zeros and encode its
$m-t$ base-$L$ digits as one integer. To query, read the single field
at its public position. On a miss, count earlier miss tags among the
flexible fields to identify the residual digit. Undo the rotation.
The payload size is

$$
 mb+\left\lceil(m-t)\log_2 L\right\rceil .
$$

Only the slow path may scan other fields or decode a large integer.
The set of forced positions is public, so a literal $B-1$ there
causes no ambiguity. The selected center plus payload uniquely
determine the graph. The payload alone can be ambiguous.

## An explicit rate

Write $p=(B-1)/C$, $u_*=(B-1)/B$ and
$K_2(x,p)=x\log_2(x/p)+(1-x)\log_2((1-x)/(1-p))$,
with zero terms interpreted by continuity.

**Theorem.** At fixed $C,b$, the minimum directory width is between
$mR(\alpha)$ and $mR(\alpha)+O(\log(m+1))$, where

$$
 R(\alpha)=
 \begin{cases}
 0 & 0\le \alpha\le p,\\
 K_2(\alpha,p) & p<\alpha<u_*,\\
 \log_2(C/B)-(1-\alpha)\log_2 L & u_*\le\alpha\le1 .
 \end{cases}
$$

For $\alpha\ge u_*$ the same directory and the exact decoder above
together take at most $m\log_2 C+O(\log(m+1))$ graph-dependent bits.
The entropy lower bound here is simply the logarithm of the number
of graphs in the family. A fixed-width lossless joint encoding must
distinguish them all. The claim prices graph-specific bytes and makes
no promise about an efficient public table.

**Lower bound.** For any $z\ge1$, weight each word in a state's
enlarged region by $z$ raised to the number of coordinates inside
the enlarged supports. This number dominates the true fast count
on compatible words. Every admitted word therefore has weight at
least $z^t$. Counting every possible number of hits, the generating
function of the enlarged profile is

$$
 (Bz)^f \big(L+(B-1)z\big)^{m-f}.
$$

Consequently

$$
 D\ge\frac{C^m z^t}
 {\max\{Bz,L+(B-1)z\}^{m}}.
$$

For $\alpha\le p$ use $z=1$. For $p<\alpha<u_*$ set
$z=\alpha L/((1-\alpha)(B-1))\in(1,L)$ and substitute.
For $\alpha\ge u_*$ use $z=L$, where the two factors coincide.
Taking base-two logs gives all three branches.

**Upper bound.** Use

$$
 f=\max(0,Bt-(B-1)m),\quad n=m-f.
$$

When $n=0$ the forced support alone gives $A_f=B^m$. Otherwise
the covered fraction equals

$$
 \frac{A_f}{V}=(B/C)^f
 \Pr[\operatorname{Bin}(n,p)\ge t-f].
$$

If $\alpha\le p$, $f=0$ and a binomial mode is in the requested
tail, giving probability at least $1/(m+1)$. Otherwise set
$y=(t-f)/n$. The single term at $ny$ has probability at least
$2^{-nK_2(y,p)}/(n+1)$, since at parameter $y$ that term is a mode
and the change of parameter multiplies it by $2^{-nK_2(y,p)}$.
For the middle branch $f=0$ and $y=\alpha$. For the upper branch,
$n=B(m-t)$, $y=u_*$ and

$$
 K_2(u_*,p)=\log_2(C/B)-B^{-1}\log_2 L .
$$

In all cases $A_f/V\ge 2^{-mR(\alpha)}/(m+1)$. Greedy covering
adds at most $\log_2((m+1)(1+m\ln C))+2$ directory bits above
$mR(\alpha)$ including rounding. In the upper branch, adding
$mb+(m-t)\log_2 L$ cancels the two subtractions in the rate.
This proves the joint bound. $\square$

At lower hit rates the explicit tag payload may waste space.
The theorem minimizes directory width there. It leaves open the
best simultaneous bound on total space and directory width below
$u_*$. At $t=m$ a directory can carry nearly all the information
when $b$ is small. Calling its contents mere navigation would obscure
that fact.

The [joint lower bound](directory-joint.md) shows when this payload
rate is necessary. It also prices the extra directory space required
to attain the graph entropy with one-bit fast queries.

## Construction and public storage

A directory state selects one public center. Public data are free
only in the information argument. Consider blocks of $s$ columns over
the same alphabet with $v=C^s$ possible words. A naive deterministic
greedy implementation makes at most $v$ selections, each testing
$v$ translations on at most $v$ remaining words in $O(s)$ time per
test. This is $O(sv^3)$ operations on small integers. It can stream
these tests using $O(sv)$ bits at fixed $C$ for words, coverage and
the eventual tables. The tiny Python check instead caches one
bitset per center, with up to $v^2$ bits before object overhead.
Even $C=3,s=10$ gives 59,049 words and over 415 MiB of raw bitsets.

The final encoder can map every word directly to a center. The
decoder only needs the centers. With $d_s\le v$ selected centers,
one packed implementation uses

$$
 v\lceil\log_2 d_s\rceil+
 d_s s\lceil\log_2 C\rceil
$$

bits, counting both tables once. The following are the largest block
lengths guaranteed to fit each budget by substituting $d_s=v$ in
this formula. They exclude alignment, table headers, construction
scratch and the encoded graph. They do not predict construction time.

| $C$ | 64 KiB | 1 MiB | 64 MiB |
|---:|---:|---:|---:|
| 3 | 8 | 11 | 14 |
| 5 | 6 | 7 | 10 |
| 8 | 4 | 5 | 7 |
| 16 | 3 | 4 | 5 |
| 256 | 1 | 2 | 2 |

For fixed $C,b$ and sufficiently large $m$, take
$s=\lfloor(\log_C m)/4\rfloor$. Then $v\le m^{1/4}$.
The precomputation above is $o(m)$ work and $o(m)$ bits. Require
$\lceil \alpha s\rceil$ fast answers in each full block and encode
all trailing columns in the directory. Fixed block sizes determine
all offsets. The slope of $R$ lies between zero and $\log_2 L$, so
rounding up the target adds at most $\log_2 L$ bits of rate per
block. The covering overhead is $O(\log(s+1))$ bits per block.
The full directory therefore costs

$$
 mR(\alpha)+O(m\log\log m/\log m)
$$

bits. This expression is an upper bound for the blocked construction.
The same overhead applies to the joint entropy bound for
$\alpha\ge u_*$. The public tables fit within that overhead too.
Building from ranked columns takes $O(m)$ word operations with
$O(\log m)$-bit words, using the public encoding table and packing
each block by a linear pass. It excludes mapping actual lists to
their ranks. Computing a center coordinate takes constant table
accesses. The fast path reads one bit field, whose physical read can
span two machine words. The miss path may scan the block in $O(s)$
word operations. A fixed budget can force very small $s$, as the
table shows. No asymptotic argument resolves that engineering cost.

The [finite storage study](directory-shifts.md) replaces the full
codebook by constant rotations or a bounded set of public centers.
It includes an exact prefix bound and two generations of stronger
controls. A directory advantage survived even when total bytes rose.

## Interpretation and checks

The directory alone induces a covering with two kinds of reproduction
sets per coordinate. Taking a member incurs zero miss cost. A forced
set has $B$ choices and forbids all outside symbols. A flexible set
has $B-1$ choices and charges one miss outside. This is a finite
covering formulation of a rate-distortion question. The use of
binomial tails, type counts and greedy covering is standard.
[Finite-blocklength lossy compression](https://arxiv.org/abs/1102.3944)
and [locally decodable source coding](https://arxiv.org/pdf/1308.5239)
give useful context. Here the stored answer is always exact and the
budget permits slow reads. The point is to charge the distinction
between a promised set and one identified after a probe. We make no
priority claim for the rate formula or the covering method.

Run `python3 -B -m docs.vldb.navigation` from the repository root.
The [audit](directory_rate.py) checks lower and upper inequalities
for 2,432 combinations of alphabet, block length, budget and target
with exact integers and rationals, including the boundary identities.
It then constructs 20 greedy covers and checks every selected
center and payload pair for uniqueness, recovery, width and the
minimum number of fast lists. In total it verifies 7,911 graph
encodings and regenerates the table budgets. It simulates bit fields
and uses arbitrary-precision integers. The check measures neither
hardware traffic nor latency.
