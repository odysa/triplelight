# Integer state and the cost of an unfinished draw

## Scope and prior work

For one fixed batch and proof model, index the distinct supported cost histograms in their archived order. Each maps to a single plan commitment in that game. Write the probabilities as positive integer weights $w_i$ over their least common denominator $D$. Let $m$ count outcomes and $C_i$ be the cumulative weights with $C_0=0$ and $C_m=D$. Intervals are half-open. Outcome $i$ occupies $[C_i,C_{i+1})$.

We use the successive partition idea of Han and Hoshi, [Interval algorithm for random number generation](https://doi.org/10.1109/18.556116), and the Knuth–Yao discrete distribution generating tree. Saad, Freer, Rinard and Mansinghka review the latter in [The Fast Loaded Dice Roller, Section 2](https://proceedings.mlr.press/v108/saad20a/saad20a.pdf). The implementation computes probability digits on demand. The argument below concerns a single fresh draw starting without carried entropy. It does not optimize joint coding across many independent draws.

The premise throughout is an unlimited sequence of independent fair bits. Deterministic strings exercise paths in the algorithms. They supply no evidence about a physical source. The code [sample.py](sample.py) implements three policies.

## Uniform integer proposal

Take $k=\lceil\log_2 D\rceil$. For $D=1$ return the only index immediately. Otherwise read a $k$-bit unsigned integer. Accept values below $D$, locate the interval by binary search and restart the proposal only after rejecting the entire word. Every slot has probability $2^{-k}$ per attempt. With rejection probability $a=(2^k-D)/2^k$, summing the geometric series assigns probability $1/D$ to each slot. The expected bit count is $k2^k/D$. The chance of needing more than $B$ bits is $a^{\lfloor B/k\rfloor}$, taking the zeroth power as 1.

## Interval refinement with remainders

After $t$ bits with numeric prefix $x$, the input interval is $[x/2^t,(x+1)/2^t)$. Its conditional position is uniform. An interior endpoint $C$ matters only if its remainder $r=2^t C-xD$ lies strictly between 0 and $D$. Initially $r=C$. For next bit $b$, update

$$
r' = 2r-bD.
$$

For $r'\le0$ advance the first possible label by one. For $r'\ge D$ drop the boundary above the interval. Keep only strict interior remainders, in order. The label is final when none remain. This follows by comparing the new prefix interval with $C/D$. A threshold at the new left endpoint is already passed. One at the right endpoint lies outside. These conventions handle exact dyadic ties. The two expansions of a dyadic real and any path forever on a rational boundary have probability zero.

Let $A_t$ count distinct bins $\lfloor 2^t C/D\rfloor$ of interior boundaries with nonzero remainder modulo $D$. Distinct boundaries in one bin count once. Exactly $A_t$ of the $2^t$ prefixes remain undecided, so $\Pr(T>t)=A_t/2^t\le(m-1)/2^t$. This tends to zero. The resolved intervals partition the unit interval up to a null set. Their total length for outcome $i$ is $w_i/D$.

At depth $k$, all surviving boundaries are in different bins because their separation is at least $1/D$. All dyadic boundaries have aligned by then. Thereafter $A_t=A_k$. Summing the tail probabilities gives the exact mean

$$
\mathbb E[T] = \sum_{t=0}^{k-1} A_t 2^{-t} + 2 A_k 2^{-k}.
$$

For three non-dyadic outcomes with two non-dyadic cumulative boundaries, let $v$ be the first depth distinguishing those boundaries. Then $A_t$ rises from one to two at $v$ and the expected cost is $2+2^{1-v}$. The paired order 0, 1, 2 has $v=2$. The permutation 1, 0, 2 has $v=3$. Every meeting probability is below one half, so any ordering has a boundary on each side of one half and $v=1$.

Each non-dyadic boundary is active on one prefix per depth, contributing $\sum_{t\ge0}2^{-t}=2$ expected remainder updates. A dyadic boundary with reduced denominator $2^s$ contributes $2-2^{1-s}$. This counts boundary visits, independent of whether two reside in one bin. Enumerating all orders here takes at most six permutations.

## Optimal unfinished mass at a fixed depth

Let $N=2^t$. Any exact decision tree may assign at most $\lfloor Nw_i/D\rfloor$ of the depth-$t$ prefixes to an outcome by then. Earlier leaves are counted with all possible suffixes. Exceeding this bound would already allocate too much mass. Every valid policy therefore leaves at least

$$
F_t = N-\sum_i \lfloor Nw_i/D\rfloor
$$

unfinished prefixes. For $m>1$, start with one active prefix of rank zero and remainders $w_i$. Each step doubles every remainder. If it reaches $D$, subtract $D$ and assign one child to outcome $i$. For an active rank $j$, the fresh child number is $2j+b$. Process the assignments in index order. Return the outcome when the child number is zero, otherwise subtract one for each assignment. Unassigned children retain the resulting dense rank.

The digit for outcome $i$ at the next step is $\lfloor 2Nw_i/D\rfloor-2\lfloor Nw_i/D\rfloor$, exactly zero or one. Induction shows that every bound above is attained simultaneously. Hence $F_t$ prefixes remain, and $0\le F_t\le m-1$ by summing fractional parts. The probability returned for each label converges to $w_i/D$. This also minimizes the expected bit count among these trees. It gives no instruction-count optimality.

For the two three-plan games the report sums $F_t/2^t$ for $0\le t<96$. The remaining tail lies between $2/2^{96}$ and $2(m-1)/2^{96}$ because an odd factor in the reduced denominator leaves at least one undecided prefix forever. For all sixteen non-dyadic two-plan laws and both deterministic laws the bounds coincide.

## Space, operations and budgets

For the largest denominator, $D<2^{36}$. Every live remainder is below $D$. A doubled remainder is below $2^{37}$. A signed interval update can also be negative, greater than $-D$. All these values fit signed 64-bit arithmetic. A rejection word fits in 36 bits. Tree ranks are below $m-1$ on unfinished draws. None of the three step functions retains the input prefix or grows a counter with the number of bits supplied.

A concrete word layout for these finite laws uses three immutable cumulative endpoints and a known support size. An interval stepper can keep six 64-bit words for $D$, two live remainders, their count, the first possible index and a completion field. A tree stepper can keep seven for $D$, three remainders, support size, rank and result. Rejection can use the immutable table and four more words for the width, countdown, accumulator and result. Three raw 32-byte commitment identifiers would add 96 bytes. Labels identify the selected records in the model-specific support. These are illustrative payload counts before scratch registers, alignment, plan storage, the entropy source and any runtime overhead. Python objects and the analysis scripts use more space. The CLI validates a finite string and reports consumption separately.

The interval method visits at most $m-1$ boundaries per bit. The tree inspects at most $m$ remainders per bit and can stop its final column early. Each such visit uses doubling, comparisons and bounded additions or subtractions. Rejection performs a shift and insert per bit, one threshold test per proposal and at most two final comparisons for three outcomes. All methods can need unbounded bits in the worst case on a non-dyadic law. A finite exact interface must let the caller resume or return an unfinished result.

A restart after a budget cutoff deserves care. After eight bits the meeting probability tree has resolved counts 110, 22 and 123 with one unfinished prefix. Discarding the latter and retrying independently produces probabilities proportional to 110, 22 and 123, with denominator 255. Resuming preserves the residual probability instead. Rejecting an out-of-range whole proposal in the rejection method is valid because all individual slots already have equal accepted mass.

## Testing the effect of rounding on the game

For an unconditional answer from exactly $B$ bits, every probability must be a multiple of $1/N$ for $N=2^B$. The same holds for a procedure using at most $B$ bits by padding its early leaves. Exact unconditional answers are impossible when $D$ has an odd factor. The [budget table](budgets.tsv) reports two explicit forced alternatives. For each rule take successive differences of these cumulative counts and divide by $N$.

* **Floor** replaces each cumulative threshold $C$ by $\lfloor NC/D\rfloor$.
* **Mod** uses the word modulo $D$. Writing $N=qD+r$, the first $C$ slots receive $qC+\min(C,r)$ words.

Total variation is half the sum of absolute probability differences. For a plan histogram $(a,n_a)$, work at cap $t$ is $\sum_a n_a\min(a,t)$. The expected work of every exact sampler therefore equals that of the archived rational ideal at every cap, by linearity. We also compute expected work for both forced alternatives.

Use the archived exact single-cap optima as the comparison denominator at known caps. Their ratio maximum gives a lower bound on the worst expected ratio. Between known points take the straight chord through consecutive optima. The true minimum over plans is concave since each plan has concave cost and the hypograph of their minimum is the intersection of their hypographs. The chord is a lower bound, so division by it bounds the ratio above. Between consecutive known points or support multiplicities both numerator and chord are affine with positive denominator. Their ratio is monotone or constant, so only those endpoints are needed. The two bounds agree for the exact law and both forced rules in every reported row. Excess subtracts the exact game value in ratio units. A witness column reports a cap attaining the lower bound.

A common nondecreasing concave price with zero intercept is a nonnegative combination of caps. A minimum of sums dominates a sum of minima, and each cap is itself allowed. Thus the worst cap ratio equals the worst ratio over those prices chosen before a draw. This uses the [archived game model](../../crj-price-game-01/GAME.md). Verifying this sampling calculation does not rerun the underlying graph searches, prove a new lattice obstruction or establish a bound against an adversary that sees the selected plan.
