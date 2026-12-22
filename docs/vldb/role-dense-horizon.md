# Why the pointer-free array still pays at a growing prefix

The dense register removes an occupied key and a box pointer.
Reallocating a growing array can cost more than keeping those
pointers. This note prices that tradeoff exactly for one
specific online policy class on realizable positive products.

```text
Before   allocated map slots + one box per active root
After    one contiguous source slot + one growing target array
Cost     include both target arrays during replacement
```

## A hidden stopping point

Use $1\le L\le N\le128$, one source $s=3N+3$, targets
$1,\ldots,N$, a bridge $w=3N+2$ and delay vertices
$U=\{N+1,\ldots,3N+1\}$. Give every term a loop on a
different predicate to distinguish its roles. The chosen
predicate contains exactly

$$ s\to(\{1,\ldots,N\}\setminus\{L\})\cup\{w\},
   \qquad w\to L,\qquad U\to L.$$

The [generator](role_dense_horizon.py) orders IDs increasingly,
uses unit weights and asks for a positive path. Every target
is reachable. On the Raw paired schedule each of the first
$L-1$ pivots opens the next reverse cursor and pays one round.
The forward side sees the target and the reverse side sees $s$.
At $L$ the target list has a long predecessor prefix. The forward
search consumes the rest of its first list, the end, $N-1$ empty
lists and finally $w\to L$. Its paid depth is $2N+1$. The
new reverse search pays at most $2N+1$ events, all in $U$.
Every later target has already arrived in the forward prefix.
No cursor closes before the row ends. This also works for
literal meeting because the intervening positive arrivals
are disjoint.

An allocator sees the width, earlier activation requests and
the history of visited records. It has no graph, index, degree
or lookahead advice. At the $j$-th activation the histories for
all $L\ge j$ coincide up to the allocation decision. It learns
whether the current target is the exceptional one only afterward.
Examining the input relation in advance would change the problem.
The context fixes all activation counts independently of the
allocation decision. Assume a budget large enough for both
policies to finish.

## Overlap comparator

Charge only the cursor payloads, including unused slots and
simultaneous old and new reservations. Include the one source
slot. Exclude table children, selection, control bytes, fixed
directory headers, allocation metadata and scratch. One dense
slot costs $B=336+H$ bytes with $H$ equal to 8, 16 or 32 for
widths through 32, 64 or 128 respectively. Allocate one source
slot at the first pivot and keep it. The reverse side uses a
single contiguous array. On growth the full old and new arrays
coexist. Grow when the next request would exceed capacity, to
any larger integer capacity through $N$. No in-place extension
or segmented storage is permitted. A growth from $a$ to $b$
at activation $j=a+1$ therefore peaks at $B(j+b)$ and copies
$a$ previous records.

The comparator uses a 336-byte box per active root and a
$24+H$ byte map slot. Let $C(j)$ be the smallest of 3, 7,
14 and subsequent doublings at least $j$, with $C(0)=0$.
Use the capacity convention in the exhaustion forecast.
Write $D_j=C(j)+[C(j)>C(j-1)]C(j-1)$. The comparator peak
after $p$ activations is

$$Q(p)=336+3(24+H)
       +\max_{1\le j\le p}\{336j+(24+H)D_j\}.$$

This is a fixed, nondecreasing comparison policy. For instance
$N=128$ and $L=65$ costs 71,024 bytes under doubling, compared
with $Q(65)=29,064$ bytes. The worst prefix ratio for doubling
is $8878/3633$. Keeping all 128 roots would allow the boxed
control to catch up to 57,288 bytes at its maximum.

## Exact stopping bound

For any positive nondecreasing comparator $Q(1),\ldots,Q(N)$
known to the allocator, the best worst-case ratio of a deterministic
growth schedule in this model is

$$\rho=\max_{1\le t\le N}\min_{1\le j\le t}
\frac{B(j+t)}{Q(j)}.$$

**Lower bound.** Run the policy on the full activation sequence.
For each target capacity $t$, let $a\to b$ be the first growth
with $a<t\le b$. It occurs at $j=a+1\le t$. Stop on the
instance $L=j$. All earlier activations and the choice of this
growth are identical. Its price is at least $B(j+t)$, against
$Q(j)$. This holds separately for every $t$.

**Construction.** Fix the displayed ratio. For every $t$ there
is a $j\le t$ for which growing from $j-1$ to $t$ is affordable
at activation $j$. By induction from zero every capacity
through $N$ is reachable. Take one path to $N$ and perform
its successive growths on demand. At every stopping point,
each earlier replacement still fits the ratio by monotonicity
of $Q$. This proves the upper bound.

**Computing the ratio.** Insert a line
$f_j(x)=B(j+x)/Q(j)$ at each successive $j$ and query the
minimum at $x=j$. Slopes do not increase. For a tied slope
keep the earlier, cheaper line. Maintain active lines from
largest slope to smallest in a deque. When adding a line,
remove the last line if its intersection with the new one
lies no farther right than its intersection with the preceding
line. It can never be strictly best again. Pop the front when
the second line has caught it at the current query. Each line
enters and leaves at most once, giving linear arithmetic work
and space. The [implementation](role_dense_horizon.py) uses
exact rational comparisons.

### Minimizing moved slots

For any fixed ratio budget $r$ and first activation $j$ of a
new block, the allowed destinations are precisely the integers
from $j$ through
$\min(N,\lfloor rQ(j)/B\rfloor-j)$. The interval may be empty.
Reachable capacities form a prefix. A path to a larger capacity
can be truncated at the first crossing of any smaller one by
lowering that destination, without adding any copies. Therefore
the minimum total copies to reach a capacity are nondecreasing.

Scan source capacities $j-1$ in increasing order. For each
previously unreached destination within the current interval,
record this predecessor. A later predecessor cannot reduce
copies, since reaching that predecessor would cost at least as
many copies and departing it would copy strictly more slots.
If no reachable predecessor remains, fail. Intervals extend
only the right edge of the reachable prefix, so this second
scan also takes linear work. Backtracking from $N$ yields a
minimum-copy strategy among those satisfying the bound.

For a fixed integer copy allowance the ratio can instead be
minimized by bisection with the preceding feasibility test.
Start at zero and the feasible price of immediately reserving
$N$ slots. Ratios are maxima of edge costs with denominators
no larger than $Q(N)$ in integer bytes. Once the bracket is
shorter than $1/Q(N)^2$, its feasible endpoint's path attains
the exact minimum. This takes $O(N\log(2+BNQ(N)^2))$
arithmetic operations and $O(N)$ words.

## Controls

Each ratio maximizes over stopping positions. Capped holds the
doubling policy's total copy allowance at the largest horizon.
Copies count previously filled slots and exclude insertions.

| Targets | Doubling ratio | Copies | Best capped ratio | Copies | Best unrestricted ratio | Copies |
|---:|---:|---:|---:|---:|---:|---:|
| 7 | 129/73 | 7 | 129/73 | 5 | 301/188 | 14 |
| 16 | 1075/488 | 15 | 559/265 | 13 | 602/349 | 65 |
| 32 | 2107/880 | 31 | 2193/964 | 30 | 1204/671 | 219 |
| 64 | 4268/1723 | 63 | 198/83 | 63 | 4928/2689 | 574 |
| 128 | 8878/3633 | 127 | 8510/3633 | 107 | 1472/793 | 1,237 |

At 128 targets, $t=112$ is the binding capacity for the
unrestricted ratio. Limiting copies to 127 yields the sequence
2, 7, 14, 28, 56, 128. This copies 39,376 bytes over the
complete sequence, compared with 46,736 for doubling and
455,216 for the minimum unrestricted ratio. The
[ledger](../../bench/results/role-prefix-panels/dense-horizon.json)
retains all schedules and tight stopping points.

[Chrobak et al., §1](https://www.cs.ucr.edu/~neal/Chrobak08Online.pdf#page=3)
already use increasing bids until an unknown threshold.
Their charge is the sum of bids. We charge peak simultaneous
capacity against a specified schedule and separately limit total
copied slots. [Tarjan and Zwick](https://doi.org/10.1137/23M1575792)
distinguish resident and temporary space for general resizable
arrays. They explicitly allow several storage blocks.
Our lower bound does not extend to those representations,
advised schedules, in-place reallocation or randomized policies.
No originality is claimed for the monotone line envelope,
array doubling or unknown-threshold bidding.

## Replay

The [tests](test_role_dense_horizon.py) compare the envelope with
all direct minima at every width, check arbitrary stepped
denominators and enumerate every policy and transfer budget
through width eleven. Direct FIFO traversal exercises every
stopping horizon through width sixteen and at 32, 64 and 128.
These are model results without worker or time measurements.

```sh
python3 -B -m unittest docs.vldb.test_role_dense_horizon
python3 -B -m docs.vldb.role_dense_horizon > dense-horizon.json
cmp dense-horizon.json bench/results/role-prefix-panels/dense-horizon.json
```
