# Which cursors can safely share a narrow decoder?

A [stable affine code](role-embedding.md) admits all terms until
a fresh difference needs a new direction beyond the width. Accepting
every earlier term can be costly if it commits scarce directions to
a few unusual cursors. We study the decision to accept a term when
future cursors are unknown.

```text
Before    representable -> return stable code
          new direction -> take a free coordinate or widen

After     representable -> return stable code
          other literal -> test a weighted basis of earlier refusals
                            -> proved necessary -> accept permanently
                            -> otherwise        -> widen this cursor once
```

## Model and sharp result

Consider one request with a common decoder for $w$ bits and 64-bit
literal IDs, $0\le w<64$. An arbitrary stream interleaves named cursors.
Cursor $i$ incurs a fixed positive cost $c_i$ the first time it goes
wide. The cost is known at that decision and independent of the
decision time. Each observation is a positive literal. On a still
narrow cursor either admit that literal permanently, with an exact
stable code, or widen the cursor. A wide cursor needs no further
registration. Every admitted literal must keep its code until the
request ends, even when the original cursor goes wide or retires.
The image of the decoder must lie in an affine subspace of dimension
at most $w$. Different cursors can see the same literal.

The offline comparator picks **one affine subspace** of dimension
at most $w$. It pays $c_i$ for each cursor with at least one literal
outside the subspace. Let $B$ be the least such cost. The online
policy may learn the decoder incrementally but has no horizon or
lookahead. Neither party can delete a prior admission.

**Theorem.** Given any valid upper bound $b\ge B$ the deterministic
policy below pays at most

$$
 (w+1)b+B \le (w+2)b.
$$

For any positive $b$ the worst-case cost $(w+2)b$ is sharp even
for randomized policies in expectation against fixed streams.
The lower bound uses arbitrary positive weights or unit weights
with integer $b$. If the bound is unknown, no policy has a finite
expected competitive ratio even with a fixed additive allowance.

The guarantee concerns the *weight of widened cursors*. It is not
a bound on bytes, lookup work, movement costs that depend on the
time of migration, or latency. The observation model includes
arbitrary fresh singleton cursors. The lower bounds do not require
those streams to arise from a particular BFS schedule. No worker
result is claimed.

## A nested family of paid spans

Lift literal $x$ to the binary vector $y=(1,x)$. An affine comparator
of dimension at most $w$ becomes a linear subspace $U$ of dimension
at most $w+1$ on the lifted vectors. Conversely the slice with leading
coordinate one of such a linear space, if nonempty, describes an
admissible affine set.

Use a continuum of initially zero linear spaces $V_t$ for
$0<t\le b$, decreasing by inclusion as $t$ increases. They record
only previous **widening** decisions. Each observation on a still
narrow cursor is processed as follows.

1. If already representable, keep the literal and the same code.
2. Otherwise let $s$ be the length of the initial segment where
   $y\in V_t$. If $s+c_i>b$, admit the literal permanently by
   extending the stable decoder.
3. If $s+c_i\le b$, widen the cursor and charge $c_i$. Add $y$ to
   every span with $s<t\le s+c_i$. Ignore all later observations on
   that cursor.

Each update adds one dimension on exactly the indicated interval.
Every earlier space already contains $y$. Every later space remains
a subspace of the updated spaces. Thus the family stays nested,
including when the price exactly equals the budget. The interval
description also covers $b=0$, when every new direction is forced.

### Why permanent extensions are safe

Fix any feasible comparator and call a cursor good when all its
observations lie in the comparator. Otherwise call it bad.
At each point where $V_t$ contains a vector outside $U$, at least
one previously charged bad cursor contributed there. Thus the total
length of these points is at most the sum of costs of previously
charged bad cursors.

If an uncovered $y$ were outside $U$, this exceptional length would
be at least $s$. The current cursor would also be bad and has never
been charged. The comparator would pay at least $s+c_i$. Hence
every forced literal is in **every** feasible comparator.
Starting from an empty decoder, their affine hull remains feasible.
The incremental code creates exactly that hull. It can therefore
admit every forced literal while retaining previous codes.

### Charging the remaining wide cursors

Fix an optimum comparator. Its bad cursors can cost the online
algorithm at most $B$ in total. Every time the policy widens a good
cursor, its vector belongs to $U$ but lies outside each affected
$V_t$. Consequently

$$
 \Phi=\int_0^b \dim(V_t\cap U)\,dt
$$

increases by $c_i$. Adding a vector never decreases this quantity.
Its final value is at most $(w+1)b$. This proves the upper bound,
including arbitrary interleaving, repeated literals and exact positive
real weights. An implementation should compare exact weights or
scaled integers when deciding the strict inequality.

## One weighted basis implements all levels

Keep independent vectors $v_j$ with positive weights $p_j$ so that

$$
 V_t=\operatorname{span}\{v_j:p_j\ge t\}.
$$

The empty basis suffices initially. If $y$ is independent of it,
$s=0$. On widening insert $y$ with weight $c_i$. Otherwise express
$y$ uniquely over the basis. The minimum weight in its support
equals $s$. On widening replace one attaining support vector by
$y$, assigning it weight $s+c_i$. On forced admission leave the
basis untouched.

For $t\le s$ all vectors in the exchange are present. The removed
one is recoverable from $y$ and the rest of its support, so the span
is unchanged. Above $s$ the removed vector was absent. The only
new term is $y$ exactly up to $s+c_i$, as required. At the full
basis level this is an independent exchange. The sum of the stored
weights increases by the amount charged and is an exact cumulative
cost meter.

At most 65 vectors and weights are needed regardless of $b$. The
[reference implementation](role_admission.py) recovers the support
by temporary elimination in $O(D^2)$ word operations per exceptional
term for $D=65$-bit lifted vectors and masks. The bit complexity of
exact costs is additional. The stable decoder and each cursor's
existing narrow or wide indicator are separate. If the bound is
incorrect and a forced extension cannot fit, the reference marks
the promise broken and widens future unrepresentable cursors.
Correctness of decoding does not depend on the promised cost.
The absence of a failed extension alone cannot verify that promise.

Repeated independent certificates have precedents. For example,
[Nagamochi and Ibaraki](https://gi.cebitec.uni-bielefeld.de/_media/teaching/2013summer/936nagamochi-ibaraki-1992-sparse-k-connected-subgraph.pdf#page=2)
use residual spanning forests in sparse graph certificates.
[Fault-tolerant bases](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESA.2025.83)
seek a small spanning set resilient to deletions. Minimum-weight
exchange on a circuit is standard in
[dynamic matroids](https://drops.dagstuhl.de/storage/00lipics/lipics-vol388-esa2026/html/LIPIcs.ESA.2026.57/LIPIcs.ESA.2026.57.html).
Our specific accounting concerns irreversible decoder admissions,
one charge per bad cursor, and increasing the minimum support price
by that cursor's weight.

## Matching lower bounds

Choose $w+2$ affinely independent labels. The reference zero and
$w+1$ distinct unit vectors suffice. Any $w+1$ fit. All $w+2$ do
not. Every arrival below opens a new singleton cursor.

**Known bound.** Present the labels in order, total weight $b$
on each. Suppose a policy permanently admits one of them with
positive probability during this prefix. Choose such a label $x$
and extend the stream by an arbitrarily large number of cycles of
all the *other* labels. The extension is fixed from the policy's
distribution before any random choices. An offline decoder containing
those others pays only $b$ for $x$. Whenever $x$ was admitted,
each cycle must widen at least one cursor, as all labels cannot fit
together. Even an arbitrarily small positive probability contradicts
a uniform finite expected guarantee for this budget. Thus any such
policy must pay for every arrival in the original prefix. The cost
is $(w+2)b$. The argument allows preselecting coordinates, since
only successful permanent admissions matter.

**Unknown bound.** Suppose an expected upper bound $K B+A$ holds
for all fixed streams. Present only the first $w+1$ labels, each
on $n>2A$ unit cursors. The optimum is zero. With probability at
least $1-A/n$ every label has been admitted at least once, since
missing any one completely costs at least $n$. Extend the same
prefix with $m$ unit cursors carrying the last label. When all
earlier labels were admitted, this costs $m$ more. The comparator
can include the last label and drop one earlier label at cost $n$.
Taking $m$ large contradicts $Kn+A$.

A finite request horizon, a willingness to rewrite earlier codes or
separate decoders per cursor can change the problem. The promise
is an input to this theorem. No estimate of $b$ from an RDF workload
is assumed.

## Replay

```sh
python3 -B -m unittest docs.vldb.test_role_admission
python3 -B -c 'from docs.vldb.test_role_admission import exhaustive; print(exhaustive())'
```

The [checks](test_role_admission.py) enumerate 12,288 combinations
of literals, cursor costs, widths and interleavings. An independent
oracle enumerates the comparator images and an explicit layer per
integer budget unit. They agree on the decisions and every layer
span. The upper bound with $b=B>0$ is attained in 1,680 cases.
Additional checks cover 256 shuffled streams and each width from
zero through 63 with fractional unit thirds, including promise
failure after the sharp prefix.
