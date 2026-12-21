# Can the unused directory code save a payload bit?

The [modal construction](directory-modal.md) encodes 82 one-neighbor
reverse lists over three possible subjects. On every graph at least
28 queries finish after reading at most one payload bit. Its two-bit
directory uses three codes and its fixed payload has 134 bits.
The fourth code could let the decoder try a different rank, change
the probing addresses or guarantee some queries cheap service.

**Theorem.** Even allowing all four directory codes, the payload
requires at least **134 bits**. The 17-byte encoding is optimal
at that fixed directory width. Counting before byte alignment,
this rules out a 135-bit block with a two-bit directory.

We assume the same [independent-column model](directory-rate.md).
All $3^{82}$ words are legal. On each word a deterministic encoder
selects one state and an immutable payload. A query knows the index
and state, and can probe individual bits adaptively. All queries must
return their exact letter. A fast query uses zero or one payload bit,
and a slow one can inspect the entire payload. Public algorithms and
tables can be arbitrarily large. This theorem has no implication for
the latency of a complete RDF index.

```mermaid
flowchart TD
    M[Three states used] --> T[134-bit modal payload]
    D[Four states allowed] --> F{States with an always fast query}
    F -->|Zero| S[Count masks on balanced words]
    F -->|One| E[Fix a letter excluding that state]
    F -->|Two| O[Charge low scores and overlapping high scores]
    F -->|More| X[No feasible assignment]
    S --> K[133 bits fail]
    E --> K
    O --> K
    X --> K
    K --> T
```

## 1. What one probe implies

Pad any shorter payload to $w=133$. Within a used state, call a column
**forced** when it always returns its answer within one bit.
It can then take at most two letters. Every other column is either
inactive, with no fast answers in that state, or **ordinary**.
An ordinary column can finish early on just one of its first bit's
two values. That value forces a particular letter. Call this letter
the prediction. Matching a prediction need not make the answer fast.
Treat unused states as inactive everywhere.

Fix a word. A state is unavailable if any forced column is outside
its support. Otherwise its **score** is the number of forced columns
plus the number of matched ordinary predictions. A state must score
at least 28 to serve the word. We will count slots using actual
fast answers and count words using scores. For a family of $n$
ordinary columns with distinct first addresses the set of fast
columns fixes those $n$ bits. Each exact mask therefore allows at
most $2^{w-n}$ words. A common first address would make two fast
indicators equal or opposite. Exhibiting two equal indicators on
one word and unequal indicators on another forces distinct addresses.

If two different states have forced columns at distinct positions,
choose letters there excluding both states. Keep eliminating a
survivor with a forced column at an unassigned position. At most
four letters get fixed. At every remaining position at most two
ordinary predictions remain. Avoid them both to obtain an uncovered
word. The same contradiction applies if one letter excludes two
states at the same position. Thus when multiple states have a forced
column it must be a single common position $u$, and their sets of
excluded letters are disjoint.

Fix $u$ so that one state disappears. Any forced column in another
state must then be at $u$. On the other 81 columns call a position
**full** if all three surviving states name distinct letters.
Choose an uncovered letter at each nonfull position. Let $k$ be the
number of surviving states scoring on $u$. At the full positions we
can assign letters to any of the three surviving states independently.
If there were at most $81-k$ full columns we could keep each score
at most 27. Hence

$$
 n\ \ge\ 82-k\ \ge\ 79. \tag{1}
$$

In particular $k\ge1$. Three forced states cannot occur. Excluding
each of them in turn leaves three sets of at least 79 full columns
in a universe of 81. A common position would require all four
states to make pairwise distinct predictions. Four forced states
are also impossible by disjointness of exclusions.

Write $N(n;a,b,c)$ for the number of ternary words of length $n$
with letter counts bounded above by $a,b,c$, respectively. These
counts use the elementary trinomial sum. Write $K=2^{133-82}=2^{51}$.

## 2. No state has a forced column

### The possible predictions

Call a column covered if all three letters are predicted. In a
covered column the choices of letter either include a duplicated
pair of states and two singletons, or give three singletons with
one inactive state. A singleton scores just the named state. Assign
an unpredicted letter to every uncovered column.

Consider assigning only singleton letters with capacity 27 per state.
By Hall's theorem, any obstruction must involve one of the following.

* More than 54 columns have the same two singleton choices, say
  $C,D$. These columns duplicate $A,B$.
* All 82 columns are covered and a state never appears as a singleton.

Indeed at least two singletons are available at every covered column.
Three states have capacity 81 and four have capacity 108.

If at most 81 columns are covered and the first obstruction occurs,
let $r$ be the number of covered columns outside the dominant pair.
Give each exception a singleton $A$ or $B$. This is possible since
its singleton set differs from $\{C,D\}$ and has size at least two.
Use the duplicate $A,B$ on enough of the dominant columns to leave 54
for $C,D$. At most $27-r$ duplicates suffice. Every score is at
most 27. Consequently all 82 columns must be covered.

Now suppose all are covered and every state occurs as a singleton.
If a dominant pair exists then $r\le27$. If $r\ge2$ we can assign
its exceptions singletons $A$ or $B$ using both at least once,
because both occur among these choices. Give $28-r$ dominant
columns their duplicate and split the remaining 54 equally between
$C,D$. Again all scores are at most 27. Thus, barring an uncovered
word, either one state never occurs as a singleton or there are
81 copies of one duplicated pair and one exceptional column where
$A$ and $B$ are both singletons.

### The exceptional column

At each of the 81 regular positions the three predictions are
$AB,C,D$. Grant the exceptional column choices $A,B,CD$ even if
one of $C,D$ is inactive there. State $C$ must use 81 distinct
first addresses on the regular positions. Take any 28 of them for
$C$, give 27 to $D$, 26 to $AB$ and choose $A$ at the exception.
Only $C$ can serve, with exactly that fast mask. Symmetry also
forces 81 addresses for $D$.

Restrict the regular counts of $C,D$ to at most 29. Allow the $AB$
count to reach 26 when the exceptional letter is $A$ or $B$, and
27 otherwise. Only $C,D$ can serve. Each needs 27 to 29 regular hits.
There are too many words for these slots, since

$$
 2N(81;26,29,29)+N(81;27,29,29)
 > 2(2K)\sum_{j=27}^{29}\binom{81}j.
$$

### One state never appears alone

Call this state $D$. Each column has distinct actual predictions
from the other three states. Rename these letters $A,B,C$ separately
at each position. Grant $D$ an arbitrary prediction wherever it was
inactive, and let $(a,b,c)$ be its prediction histogram.

**Distinct addresses.** If $a\le80$, state $A$ needs 82 distinct
first addresses. Choose a set $S$ of 28 positions for $A$. Say $u$
of these positions predict $A$ in state $D$. Outside $S$ let $v,w$
count predictions of $B,C$ in $D$. Assign 27 of each letter $B,C$
to the remaining 54 positions, avoiding $D$ where possible. The
minimum resulting score granted to $D$ is

$$
 u+\max(0,v-27)+\max(0,w-27).
$$

Indeed the $v$ positions prefer $C$ and the $w$ prefer $B$.
Since $v+w\le54-a+u$, the bound $u\le\min(27,a/2)$ makes the
score at most 27. State $A$ alone suffices, so its exact fast
set must be $S$.

For any pair of positions one such $S$ separates them. Include a
position that does not predict $A$ in $D$ whenever possible, exclude
the other, then minimize $u$. For $a\le1$ this gives zero. Otherwise
$u\le\max(1,a-53)$, within the bound. To get equal indicators,
exclude both when $a\le79$, obtaining $u\le\max(0,a-52)$, or
include both when $a=80$, obtaining $u\le26$ by choosing the
other positions appropriately. This proves distinctness. It applies
to $B,C$ with the corresponding histogram counts.

If $a\ge81$, only $B,C$ need this argument. Restrict the scores
of $A,D$ to at most 27 and $B,C$ to at most 29. The number of
words in this set is either $N(82;27,29,29)$ or

$$
 N(81;26,29,29)+N(81;26,28,29)+N(81;27,29,28),
$$

depending on whether $D$ differs from $A$ at zero or one position.
The second expression splits on the exceptional letter where $D$
predicts $B$. Both exceed the capacity
$2K(\binom{82}{28}+\binom{82}{29})$.

**Clipping a nearly full mask.** Now let $a,b,c\le80$. Take all
words $U$ where $A,B,C$ each score at most 29 and $D$ at most 27.
For $i=A,B,C$ count all 28-hit masks at their full capacity. A
29-hit mask must be the *exact* set of occurrences of letter $i$.
Let $L_i(S)$ count words in $U$ with this exact set. Necessarily

$$
 |U|\le 3K\binom{82}{28}+
   \sum_{i=A,B,C}\ \sum_{|S|=29}\min(K,L_i(S)). \tag{2}
$$

The minimum matters. A mask that cannot occur often cannot lend its
surplus slots to another 29-hit mask. Counting all such masks at
full capacity would miss some contradictions.

Here is the integer calculation. For $A$ split a $j$-set across the
three blocks of $D$ with counts $p,q,r$. There are
$\binom ap\binom bq\binom cr$ choices. Let $a',b',c'$ denote the
remaining sizes. Choose $x,y$ occurrences of $B$ in the first two
remaining blocks and $z$ occurrences of $C$ in the third.
The contribution to $L_A(S)$ is
$\binom{a'}x\binom{b'}y\binom{c'}z$ whenever

$$
 p+y+z\le27,\qquad
 82-j-29\le x+y+c'-z\le29.
$$

Sum without clipping over $24\le j\le29$ to obtain $|U|$.
For the right side of (2) clip at $K$ **before** multiplying by
the number of choices of $S$. Rotate the histogram for the other
states. All 600 unordered histograms in this range violate (2).
The minimum shortage is over $0.0116\cdot3^{82}$ words.

## 3. Only one state has forced columns

Call that state $A$. Pick one of its forced columns $u$ and an
excluded letter there. States $B,C,D$ have at least 79 full columns
among the remaining 81 by (1).

### Full predictions at the selected position

If $B,C,D$ all predict distinct letters at $u$, precisely one
matches there, say $B$. Then (1) gives 81 other full positions.
Give $B$ 27, $C,D$ 27 apiece on those positions to force $B$.
Instead give $B$ 26, $C$ 28 and $D$ 27 to force $C$, or switch
$C,D$. Each state's fast set on the 81 positions can be any set
of the prescribed size. Its first addresses are distinct. The bit
at $u$ must be fixed on the corresponding assignments and hence
distinct from all 81 varying addresses. Consider all words with
this fixed excluded letter and each surviving score at most 28.
Serving one requires an exact 28-hit mask. The inequality

$$
 N(81;27,28,28)>K\left(\binom{81}{27}+2\binom{81}{28}\right)
$$

rules this out.

### An uncovered letter at the selected position

There are $n$ full columns for $B,C,D$ and $L=82-n\in\{1,2,3\}$
special columns, including $u$. On each special column call an
uncovered letter 0. Assign 0 on all of them. The remaining columns
have three letters named by the state that predicts them. On any
assignment of these $n$ letters with each count at most 27, $A$
alone must serve the word.

No full column can be forced in $A$, since any one letter there can
be extended to a balanced assignment. Let $d$ be the largest count
of a single prediction in $A$ on the full columns. We can keep all
three letter counts at most 27 while matching $A$ only
$\max(0,d-54)$ times. To see this, try avoiding its predictions
in three bins of capacity 27. A group of columns avoiding the same
letter has two available bins. A mixed group has all three, as
does any group including an inactive position. Hall's theorem
therefore gives the claim when $d\le54$. Otherwise fill the other
two bins with 54 of the dominant group and put all remaining
columns into the dominant letter's bin.

State $A$ needs at least $28-L=n-54$ matches here. Thus $d=n$.
Rename the common prediction $B$. State $A$ must also score on
every special 0. At each forced column grant $A$ support $\{0,1\}$
after renaming the other letters. This can only make the bounds
more generous. At each ordinary special column $A$ predicts 0.

**Profiles on the special columns.** Each of $B,C,D$ predicts
one of $1,2$ or is inactive at each such column. On every forced
column at least $L$ of them must predict 2. Otherwise set just
this position to 2 and all other special letters to 0. State $A$
is excluded and the remaining capacities suffice for all $n$ full
positions. At an ordinary special column $C,D$ must predict
different nonzero letters. Indeed $L\ge2$ in this case. If some
nonzero letter scores for neither $C$ nor $D$, set just that letter
and keep the other special letters 0. State $A$ scores $L-1$
on special columns, $B$ at most one. Give the common full-column
letter $B$ exactly $28-L$ positions and $C,D$ 27 apiece.
No state qualifies. Rename the ordinary special predictions of
$C,D$ to 1 and 2. Up to reordering special columns of the same
kind, there are now 19, 49 and 10 profiles for $L=1,2,3$.

**Slots.** The all-zero special assignment forces $A$ on every
full-column mask of size $28-L$, with the other two letters each
appearing 27 times. Similarly $C$ needs every 28-mask when $B$
appears $27-L$ times and $D$ 27. State $D$ is symmetric.
Thus $A,C,D$ each have $n$ distinct first addresses on full
columns. Each ordinary special column has a fixed fast indicator
on these assignments. For $A$ the indicator is one, and for
$C,D$ zero. Its address therefore lies outside those $n$.
Within one of these states, ordinary special columns sharing an
address have equal triggers. Their indicators agree on these words.

Restrict to words with scores at most 29 for $A,C,D$ and at
most 27 for $B$, counting an unavailable state as having score
$-\infty$. For each special word let its scores alone be $a,b,c,d$.
The full-column choices contribute

$$
 N(n;\min(27-b,29-a),29-c,29-d).
$$

For each possible serving state let $f$ be its number of forced
columns and partition its active ordinary special columns into
address groups of sizes $g_1,\ldots,g_s$. Grant the forced answers
without any payload charge. A choice of triggering groups gives
$r=f+\sum_{i\ \text{triggered}}g_i$ fast special columns and
fixes all $s$ bits. Its number of slots is at most

$$
 2^{133-n-s}\sum_{j=28-r}^{\min(H,29-r)}\binom nj,
 \qquad H=27\text{ for } A,\quad H=29\text{ for }C,D.
 \tag{3}
$$

The stricter bound for $A$ follows from its agreement with $B$
on the full columns. Sum over trigger patterns and take the maximum
over partitions separately for each state. Adding the three bounds
falls short of the number of words on all 78 profiles.

## 4. Two states have a forced column

Call them $A,B$. Let $u$ be their common forced column. Choose a
letter excluding $B$ and one excluding $A$. These letters are
distinct. At the third letter, grant both states availability
even if one would actually be excluded. Let $x_A$ be the number
of $C,D$ matching at the letter excluding $B$, and $x_B$ the
corresponding number at the letter excluding $A$. Each of $C,D$
predicts at most one letter there, so $x_A+x_B\le2$.

### Few addresses can be shared

Fix the letter excluding $B$. Among the other 81 columns,
$A,C,D$ have $n=81-d$ full positions with $d\le x_A$.
Assign their nonfull positions uncovered letters. Keeping all three
scores at most 27 allows $80-x_A$ full positions, leaving a deficit
of $e+1$ where $e=x_A-d$.

Fix one of the surviving states. Its ordinary first addresses
outside $u$ cannot carry opposite triggers. Give their positions
letters that match neither prediction. This is automatic at
nonfull positions. Full positions can receive letters of either
other state. Keep the other two scores at most 27 by assigning
all remaining full positions to the chosen state. It alone could
serve the word, but one opposite trigger must fire on a wrong
letter.

Group this state's $n$ full positions by first address. If the
sum of group sizes minus the number of groups exceeded $e$, we
could choose $e+1$ positions and leave a blocker in each of their
groups. Give the selected positions the chosen state's letter.
Give each blocker a different letter from that prediction.
At most three blockers are needed. Fill the other positions,
including the blockers, up to the three capacities totaling
$80-x_A$. The blockers can all fit even in one other state,
whose capacity is at least 26. No selected position can fire
because its group's blocker would also have to fire. Thus no
state can serve this word.

Consequently at least $n-e=81-x_A$ distinct full-position
addresses are necessary in each survivor. Repeat after excluding
$A$. For each of $A,B$ the number of inactive columns outside
$u$ plus the number of addresses lost to duplicates there is
at most $x_A,x_B$ respectively. States $C,D$ each use at least
80 distinct ordinary addresses since $\min(x_A,x_B)\le1$.
Also $A,B$ predict the same letter in at least 79 positions.
The two full sets intersect in at least $81-x_A-x_B$ places
and both states must predict the letter left over by $C,D$.

### Bound a state with at least 80 addresses

For $C$ or $D$ take its actual hits 28 through 30 from a bit
count. Take higher scores from a word count. There are $a$ inactive
positions, $n$ independent singleton addresses and $s$ other
addresses. Each other address has $p_i,q_i$ triggers on its two
branches, $0\le p_i\le q_i$ and $p_i+q_i\ge2$. This allows
opposite triggers involving $u$. The profiles satisfy

$$
 a+n+\sum_i(p_i+q_i)=82,\qquad
 a+\sum_i(p_i+q_i-1)\le2.
$$

Bound the slots through 30 hits by the sum of coefficients of
degrees 28 through 30 in

$$
 2^{133-n-s}(1+z)^n\prod_i(z^{p_i}+z^{q_i}).
$$

For the word count use the sum of coefficients above degree 30 in

$$
 3^a(2+z)^n\prod_i
 \begin{cases}
   3^{q_i}-1+z^{q_i} & p_i=0,\\
   3^{q_i}z^{p_i}+3^{p_i}z^{q_i} & p_i>0.
 \end{cases}
$$

For a group with a zero branch, reaching the other branch
requires all its predictions. Count each group assignment at
its largest possible number of hits. With two nonzero branches,
count every assignment once for each compatible branch. In either
case the high tail dominates the number of words with more than
30 actual hits. The sum of these two bounds over a single state's
profile is largest with no inactive or repeated positions and equals

$$
 P=\sum_{j=28}^{82}\binom{82}{j}\min(K,2^{82-j}).
$$

This calculation bounds each of $C,D$ separately.

### Two overlapping high scores

It remains to charge $A,B$. Use the same low-hit slot count,
with one guaranteed hit at $u$ and no charge for that column's
address. The other active columns have no opposite triggers. For
each state, count subsets of its ordinary address groups whose
sizes sum to 27, 28 or 29 and multiply by $2^{133-g}$, where
$g$ is the number of such groups including singletons.

Write $a,b$ for the inactive counts in the remaining 81 positions
of $A,B$. At the letter excluding $B$, a high score for $A$ needs
30 matches among $81-a$ predictions. Similarly at the letter
excluding $A$. Define
$P_n(j)=3^{81-n}\binom nj 2^{n-j}$
and $T_n=\sum_{j\ge30}P_n(j)$. The two slices contribute at
most $T_{81-a}+T_{81-b}$ high-scoring words.

At the third letter use 79 positions with identical predictions.
With 30 matches there, charge all possibilities. With 29,
either state needs one more. Of the nine assignments on the
remaining two positions at least one avoids both states. With
28 matches one state needs both residual positions, possible
only if that state has zero inactive columns. Thus the union at
this letter costs at most

$$
 T_{79}+\tfrac89 P_{79}(29)
 +\frac{[a=0]+[b=0]}9 P_{79}(28).
$$

The total of $2P$, both low-hit slot counts and these high-score
bounds falls below $3^{82}$ in all 17 ordered profile pairs.

## 5. Verification and scope

[The arithmetic](directory_four.py) uses integers for every
comparison. The following fractions are strict lower bounds on
the number of missing words divided by $3^{82}$, rounded down.
Each branch has its own restricted set of words.

| Branch | Cases checked | Shortage fraction |
|---|---:|---:|
| Exceptional column | 1 | 0.001338 |
| Concentrated predictions | 2 | 0.012327 |
| Other prediction histograms | 600 | 0.011645 |
| One forced state, full at $u$ | 1 | 0.000455 |
| One forced state, special columns | 78 | 0.002161 |
| Two forced states | 17 | 0.003428 |

These contradictions prove the lower bound. The upper bound is the
[three-state encoder](directory_modal.py), leaving the last code
unused. The calculation proves equality only at these parameters.
Larger state budgets, larger alphabets and other probe limits can
change the answer.

A state with one prediction per column resembles a center of a
[covering code](https://arxiv.org/pdf/2504.01932#page=2).
Classical coverage only asks for a sufficiently close center.
Here payload capacity also bounds the words that can use a
particular state and mask. [Local source coding](https://people.eecs.berkeley.edu/~courtade/pdfs/PananjadyCourtade_LocalDecodableTIT2018.pdf)
already studies adaptive bit probes, including for sparse binary
sequences. Our restriction is a fixed minimum number of one-bit
answers on every ternary input, with a separately priced two-bit
directory. We make no priority claim for the counting techniques.

[Independent checks](directory_four_check.py) enumerate 19,448
multisets of up to seven covered columns and propagate all attainable
scores capped at two. They compare 252 small mask counts with direct
word enumeration, check both kinds of pair constraints in 240 cases,
propagate 13 low-score profile counts one address at a time and
enumerate all 256 pairs of prediction vectors on the last two
positions, including inactivity. Run both sets of checks with

```sh
python3 -B -m docs.vldb.directory_four_check
```
