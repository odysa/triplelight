# Selective comparison schedules

How often must a guarded search leave a cheap early boundary
test to protect an interior miss? We answer this for the same
opaque comparison model as [Safe](role-regret.md), then apply
the rules to the [frozen leader frequencies](role-regret-profile.md).

```text
before    three or more live ranks -> always fetch Safe
after     span limits -> Clipped when sufficient
                      -> one root code -> Clipped or a constrained tree
```

## A third pointwise bound

Let $D,F,C$ be the comparison prices of Dynamic, Finger and
Clipped on the same arriving key or gap. As before, $n$ is
the physical span of unseen ranks and $m$ the span after
intersecting with the current list suffix. A span includes
any known keys between its extremes. Define a policy over the
8,001 shapes $3\le m\le n\le128$ with three objectives in order.

1. Require $T\le\min(D,F+2)$ on every possible arrival.
2. Minimize the maximum excess $T-C$ over that shape.
3. Subject to those conditions, minimize the price of its low key.

A tree that never exceeds $C$ must be the Clipped tree itself.
The root price of one forces its first comparison. Restrict to
either subtree, subtract the common comparison, and repeat.
Thus the optimum excess $\kappa$ is nonnegative. Use Clipped
unchanged whenever $C\le F+2$ pointwise, since it already
respects $D$. Otherwise intersect each key's deadline with
$C+\kappa$ and use the [ordered depth criterion](role-regret.md#from-deadlines-to-a-tree)
to find the least feasible allowance. Try low-key depths in
increasing order before constructing the tree. No traffic
frequencies enter this rule.

**Finite theorem.** Selective satisfies
$T\le\min(D,F+2,C+2)$ on every eligible arrival through width 128.
Each of the following four combinations is attained.

| Optimal excess to Clipped | Best low-key depth at that excess | Shapes |
|---:|---:|---:|
| 0 | 1 | 1,688 |
| 1 | 1 | 1,566 |
| 1 | 2 | 4,227 |
| 2 | 3 | 520 |

The first positive excess occurs at $(11,9)$. The first
unavoidable two occurs at $(47,37)$. In particular no single
tree can retain both original ceilings and stay within one
of Clipped in general. There is no extrapolation past width 128.

**Verification.** The [constructor](role_selective.py) and
[independent interval solver](role_selective_oracle.rs) agree
on both optima for every shape. The latter simulates the three
reference prices for exact keys and gaps and enumerates every
possible root in each interval. For a fixed allowance and
low-key deadline, the largest permissible depth before an
interval is the maximum over pivots of the minimum of that
pivot's deadline and the child intervals' permissible depths,
minus one. An empty interval takes its gap's deadline directly.
The root is feasible at nonnegative depth allowance. Searching
allowances and then low-key costs in order proves the table.

As in the two-budget argument, adjacent-key deadlines bound
all gap prices. Before the first live rank with $m<n$, Dynamic
can land at earlier known keys. It must spend at least three
comparisons because this arrival lies strictly between its
extremes with at least three unseen keys. The low-key deadline
is at most three. On the clipped side that same left gap takes
one comparison. This also covers masks with known interior ranks.
At most two live keys always use Finger directly. Lexicographic
optimality concerns trees shared by every state with the given
spans and full opaque rank resolution. Additional direct indices
or mask-specialized schedules could behave differently.

## Exact decoder contract

Use the existing eligibility and ordered roster. Inspect
`live = unseen & suffix`. With fewer than three bits follow
the existing Clipped boundaries, without reading a table.
Otherwise form $h=\max(live)$, $l=\min(live)$,
$n=h-\min(unseen)+1$ and $m=h-l+1$. The finite construction
needs scheduled trees only if $n\ge11$ and $9\le m<n$.
Outside those conditions use Clipped and charge zero table bytes.

The two [encodings](role_selective_table.py) start with the
same 7,139 one-byte root codes. After the shape guard read at

$$i=(n-10)(n-9)/2-1+(m-9).$$

A zero byte also selects Clipped. Otherwise subtract one to get
the root ordinal within width $m$. For the table branch,
initialize $b=l$ and $w=m$. Each pivot offset $p$ represents
rank $j=b+p$. The left and right widths are $p$ and $w-p-1$.
A smaller arrival uses the left subtree and leaves $b$ fixed.
A larger one sets $b=j+1$ and takes the right subtree. Stop
when the chosen width is zero, before consulting its directory
or pointer. On equality issue only if the live bit at $j$ is set
and use $j+1$ as the next cut. On an empty interval issue nothing
and use $b$. Replace any cut exceeding $h$ by the roster length.
All reads are little-endian. All node indices below start at zero.

### Aligned layout

The 63,700-byte stream includes three zero padding bytes after
the root codes. The unsigned 16-bit value at $7142+2w$ is the
base node index for width $w$. Add this base to the initial
ordinal to form the global root index $v$.

Read one 32-bit word $z$ at $7400+4v$. The low seven bits give
$p$. On a nonempty left descent the next global node is
`z >> 16`. On a nonempty right descent use
`(z >> 7) & 511` plus the base for the new width. Defer the
right directory read to this branch. The logical cost is one
byte for each shape passing the guard, two bytes per scheduled
root and per nonempty right descent, and four bytes per node.
Byte offsets are aligned within the stream. Do not assume a
particular address alignment for an embedded byte slice.

### Dense layout

The 49,751-byte stream has no padding. Keep the node ordinal
local at every step. Read a 16-bit width base and one-byte
bias at $7139+3w$. Let $v$ be this base plus the current
ordinal. Read a 24-bit word $z$ at $7526+3v$. Add the low
six bits to the bias and subtract $w$ once if necessary to
obtain $p$. The next local ordinal is `(z >> 6) & 511` on
the left and `z >> 15` on the right. Each reached node costs
six logical bytes, plus the initial one-byte root test.

Both formats deduplicate the same 14,075 nonempty subtrees.
Group nodes by width, registering roots before other nodes
within each width. There are at most 47 roots and 342 nodes
of any one width. To store pivots in six bits, rotate the set
of offsets of each width so the maximum forward circular
distance is minimized. The largest resulting code is 51.
The encoder tests the local bounds and decodes all 8,001
preorders before emitting either stream. A zero local or
global node is legal, so only the width terminates a subtree.
Only the initial root code uses zero as a policy choice.

## Why a rare worst case costs frequent boundary calls

The comparison cap is a safety requirement on every possible
arrival. The best price under that requirement can be higher on
an observed workload, even for an optimizer that knows every
frequency. To measure that effect, give the optimizer a separate
tree for each $(n,m)$ and the complete frozen frequency of
successful and unsuccessful comparisons. Keep Finger for at most
two candidates. Require a valid decision on every physical key
and gap, even those absent from the sample. This is a restricted
static optimum. Mask-specific trees, predictions about the
current arrival, numeric indices and output-only witnesses are
outside the comparator.

For each shape the
[weighted oracle](role_selective_hindsight.py) uses the classical
optimal binary search tree recurrence with a current-depth
argument. See [Knuth's weighted path recurrence](https://www.ime.usp.br/~coelho/mac0323-2019/aulas/aula11/Knuth71.pdf#page=4)
and [Wessner's height-constrained alphabetic searches](https://www.sciencedirect.com/science/article/abs/pii/0020019076900521).
Here the ceiling may differ for every key. For an interval
$[i,j)$ let $M(i,j)$ be the frequency of those keys and their
$j-i+1$ adjacent gaps. At comparison number $h$ return zero
on an empty interval. If some key deadline in a nonempty
interval is below $h$, that state is infeasible. Otherwise take

$$
 B(i,j,h)=M(i,j)+\min_{i\le k<j}
 \{B(i,k,h+1)+B(k+1,j,h+1)\}.
$$

One comparison at $k$ serves every arrival reaching this subtree.
The two subproblems partition all remaining arrivals. Their
charges are disjoint, so induction gives the exact unnormalized
optimum. When $n=m$, the Dynamic ceiling alone forces its
complete incumbent tree by the same root argument. The solver
skips these subproblems. Exhaustive tree enumeration checks
the weighted oracle through eight keys.

### Development forecast

These are counterfactual prices over the same
[previously recorded invocation histogram](role-regret-profile.md).
They are independent of a future worker's measured results.
The comparator can use all frequencies in hindsight. The
Selective policy uses only the two spans.

| Policy or allowed family | Ordinary comparisons | Additional comparisons |
|---|---:|---:|
| Dynamic | 2,732,363,202 | 9,713,520 |
| Finger | 732,254,736 | 6,156,084 |
| Clipped | 726,423,728 | 6,156,084 |
| Safe | 821,626,380 | 6,156,084 |
| Selective | 776,867,810 | 6,156,084 |
| Optimum under $D,F+2$ | 772,499,892 | 6,156,084 |
| Optimum under $D,F+2,C+2$ | 772,499,892 | 6,156,084 |
| Optimum under $D,F+2,C+\kappa$ | 773,949,388 | 6,156,084 |

Thus even the hindsight optimum under the two original
deadlines exceeds Clipped by 46,076,164 comparisons on the
ordinary inputs. Selective exceeds that optimum by 4,367,918.
Against Clipped all 50,603,756 extra comparisons on individual
losing arrivals come from the minimum mandated low-key depth
at the chosen $\kappa$. This includes its left exterior gap.
Only 106,636 arrivals win. At request granularity Selective
uses fewer comparisons on 326 ordinary requests, ties on 116
and uses more on 806. Relative to Safe the counts are 740,
112 and 396. Additional requests all tie.

Of 779,210,832 ordinary invocations, 88,847,632 pass the span
guard and 53,053,910 use scheduled trees. The 111,935,346
scheduled nodes include 2,806,940 nonempty right descents.
The aligned decoder therefore charges 648,310,716 logical
bytes and the dense decoder 760,459,708. No additional case
passes the guard. The smaller table requires more field reads.
These figures exclude setup and address arithmetic. They do not
count cache lines, physical reads, elapsed time or process memory.

## Replay

The [finite certificate](../../bench/results/role-prefix-panels/selective.json)
retains both table hashes, state counts and the hash of the
independent interval answers. The
[profile](../../bench/results/role-prefix-panels/selective-profile.json)
prices both layouts, with explicit ties recoverable by subtraction.
The [hindsight ledger](../../bench/results/role-prefix-panels/selective-hindsight.json)
uses the same leader archive. Run from the repository root.

```sh
python3 -B -m unittest docs.vldb.test_role_selective
d=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_selective_oracle | cmp - "$d/selective.json"
python3 -B -m docs.vldb.role_selective_profile | cmp - "$d/selective-profile.json"
python3 -B -m docs.vldb.role_selective_hindsight | cmp - "$d/selective-hindsight.json"
python3 -B -m docs.vldb.role_selective_table --layout aligned >aligned.bin
python3 -B -m docs.vldb.role_selective_table --layout aligned --check aligned.bin
python3 -B -m docs.vldb.role_selective_table --layout dense >dense.bin
python3 -B -m docs.vldb.role_selective_table --layout dense --check dense.bin
```

The aligned SHA-256 is `e9b2118f77219f3354715d7b143616b6dda5ab7512124a0e7fad11c311751a7e`.
The dense SHA-256 is `2dba54fa2d4c0ddd0e9574ee61a2c7f414a08c527cf5c4f7488266314c8ca670`.
