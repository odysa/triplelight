# Which savings arrive before a positive contribution?

Sorting demanded owner IDs adds a fixed cost before the first
[ordered lookup](role-lineup.md). The [observer](role_startup.rs)
replays the same input at two boundaries. The first boundary ends
at the first true selected pivot with positive weight still owed
after the free star diagonal. The last boundary ends at completion.
A scalar COUNT returns only then. These are logical preparation
and search prices. They do not measure time to a client or imply
a smaller elapsed time.

```text
Before   total setup + total lookups, peak by total open cursors
After    same search -> first due contribution and last event
                     -> comparisons, directional peaks and setup amortization
```

## Comparator and boundaries

Apply [minimum-only registration](role-leaders.md) to every
admitted cursor. For each arriving minimum compare it with the
still unseen, nonmissing demanded owner IDs in their original
encounter order. Stop on equality or scan the remaining list.
Call this control **Linear**. A miss costs the population of
the still unseen set. For a hit at owner $i$ its price is
the population in that set up to and including $i$. The observer
takes this intersection by popcount while simulating the ordered
[Finger](role-threshold.md) register in parallel. All variants
register an owner precisely on its first minimum, also when
the first selected literal is an alias.

One comparison is one three-way ID comparison. The price excludes
rank arithmetic, masks, table probes, allocator work, direct
threshold tests, materialization and the cost of advancing a cursor.
Account for ordinal writes separately. The ordinary comparator
prepares both axes by binary insertion at the start of every
request. The underlying map has no support for sharing preparations
between jobs. Repeating the same sequence with its immutable map
available is an explicit counterfactual.

Run the original selected control. Reverse scans a column class,
then each selected source, then that class's selected targets in
their original order. Other policies use row order. One-way cursors
retire at their last outer occurrence. Unfolding the suffix of an
exhausted forward row adds no delivery or reverse acquisition.
Consequently the price at its first still-owed contribution and
the final price are unchanged by folding. Initial diagonal mass
is recorded separately. Plus can reach identical endpoints on a
positive cycle. Those pivots still count. An absent nonidentity
contribution on star incurs no invented early cost.

The [ledger](../../bench/results/role-prefix-panels/startup.json)
stores first payment availability as `positive` and its forward and
reverse event depths as `first_f` and `first_r`. A `first_` cost field
is a prefix before returning from that pivot. A zero availability
flag leaves those fields zero, even after expensive failed probes.
`break_code` and `stable_code` store the first minimum ordinal at
which cumulative Linear work covers setup and cumulative Finger
comparisons, and the first ordinal from which it stays covered
through termination. Encode the number of delivered minima plus
one, reserving zero for no such point. A zero-work setup can
therefore first break even at code one.

The [checker](role_startup.py) compares every mass, direction and
event total to the original ordered selection, every first
registration and search comparison to the threshold observer,
and both setup fields to the ordinal ledger. The observer also
checks the equivalence of [two-mask lookup](role-finger-state.md)
to the explicit position at every minimum. Registers above 128
retain the earlier map. The 16 such attempts are separate from
the comparison tables below.

## Setup dominates many early decisions

| Group and boundary | Attempts | Linear comparisons | Finger including binary setup | Fewer / tied / more |
|---|---:|---:|---:|---:|
| Ordinary first | 1,248 | 92,863,914 | 12,743,976 | 288 / 0 / 960 |
| Ordinary final | 1,248 | 4,418,651,440 | 732,348,112 | 1,176 / 0 / 72 |
| Supplemental first | 800 | 623,107,734 | 5,035,158 | 326 / 336 / 138 |
| Supplemental final | 944 | 777,093,058 | 6,281,652 | 414 / 480 / 50 |

Every ordinary request makes an owed positive contribution.
Forty-eight also have initial diagonal mass. Among admitted
supplemental requests, 136 have initial diagonal mass and 144
lack an owed positive contribution. The first boundary sums to
9,640,297 paid events on ordinary and 6,548,460 on supplemental
inputs. These totals deliberately mix policies. In particular,
one costly graph or traversal can outweigh many short requests.

On the 1,248 ordinary schedules, removing setup leaves fewer
comparisons at completion on all of them. Seventy-two therefore
lose solely because of this preparation charge. For these,
sharing one setup across two identical complete replays suffices
to break even. Let $S$ denote setup and $g$ the Linear minus
Finger comparisons excluding setup at the chosen boundary.
For $g>0$ the first break-even repetition count is
$\max(1,\lceil S/g\rceil)$. If $g=0$ and $S>0$ no finite number
suffices. A negative $g$ cannot repay a nonnegative setup. At
the first contribution 624 ordinary requests **tie** before
setup, so any positive charge remains unrecouped there. On the
observed whole searches the first and permanent break-even
ordinals coincide whenever defined. No such monotonicity is
assumed in general.

## Two different widths at the same time

The [small-register forecast](role-small.md) assigned all live
guards a common size. For $a$ forward and $b$ reverse cursors,
let $T_{a,b}$ be the largest simultaneous table charge at that
pair. With respective header widths $u,v$ and selection prices
$A,C$, the peak is

$$
P(u,v)=\max\left(A,\ C+\max_{a+b>0}(T_{a,b}+au+bv)\right).
$$

The setup convention is unchanged. Reconstruct the old prices by
taking maxima over $a+b=k$ and checking every occupied and capacity
field. The ledger uses zero-based pairs $a,b$ followed by those
two table prices in eight-byte units. The maximum payment sizes
include classes with no owner. Forward probes the right factor,
so its direct width comes from the right. Reverse uses the left.

The fused position allows 16, 24 and 40 bytes at up to 32, 64 and
128 owners respectively. All ordinary requests already fit the
16-byte header. The supplemental width-128 cohort has 192
mixed schedules, with two or three source classes and 128 target
classes. Replacing the 48-byte uniform register by a 40-byte one
lowers both payload peaks on all 192, by 99,840 bytes summed over
requests. Using 40 bytes for Forward and 16 for Reverse lowers
each price on 144 more schedules, saving another 296,064 bytes
in total. The 48 Forward requests tie this second change because
they open no Reverse cursor. The same input also demonstrates
the first-payment issue. All 48 Reverse requests lose to Linear
at that boundary and win at completion. Those requests eagerly
prepare the 128-owner axis they never probe.

These are field-width counterfactuals assuming independent
per-direction code paths, static width selection and no hidden
enum padding or extra references. The measured payload excludes
enclosing cursors, queues, hash control bytes and external memory.
It excludes switching code, instruction-cache pressure and extra
dispatch work. Separate physical builds are needed to establish
effects on the complete process.


## A bounded price for testing append first

These are additional rules evaluated **after** inspecting the
registered schedules. Each prepares only the directions used.
Preparation may be delayed until that orientation's first event.
An unopened or still-empty direct register cannot supply any hit
or any folded positive credit. Thus no earlier decision needs an
ordered rank map. On these inputs paired work pays both directions
or neither. There is no scheduling feedback from the counter.

Adaptive sorting and variation of the binary insertion tree have
long precedents. Examples include [Splitsort](https://www.sciencedirect.com/science/article/pii/002001909190181G),
[decision trees for binary insertion](https://doi.org/10.1007/s00224-020-09987-4)
and [run detection and insertion for database rows, §§3.1–3.3](https://www.wild-inter.net/publications/kuhrt-seeger-wild-graefe-2025.pdf).
Here the comparator is the exact per-request price of the existing
midpoint loop, including all failed tests of an apparent ascending
run. No general sorting priority is claimed.

**Insertion.** Before placing a new key into $j>0$ sorted keys,
optionally compare it against the maximum. On success, append
immediately. On failure, start the *original* lower-bound loop with
$[0,j)$. Whenever its midpoint is $j-1$, take the known smaller
branch without reading or comparing the maximum again. Using
$[0,j-1)$ instead can change every subsequent midpoint, defeating
this exact accounting. One example is a new insertion at rank
five into ten keys. The old loop uses three comparisons, skips
the maximum and the prescribed rule uses four. Restarting with
nine keys would use four **after** the initial failure.

A successful append saves $\lfloor\log_2(j+1)\rfloor-1$
comparisons because the old rightmost gap has that depth.
A failed test costs exactly one extra comparison if the old
path omitted the maximum, zero otherwise. Every case leaves
the same permutation, shifts and inverse assignments. Testing only
until the first inversion costs at most one extra comparison per
factor. Always testing admits $n-3$ extra comparisons on a
strictly decreasing $n$-key factor, $n\ge3$.

**Budget.** Start with one comparison of credit. Test append
only with positive credit. Add the savings above or subtract
the extra comparison after each insertion. A failed test costs
at most one, hence credit never becomes negative. At the end
of every insertion the realized comparison count is at most
the old count plus one. Either initialize one credit separately
for each active factor or carry a single credit across both.
The latter gives a single additive comparison per request.
The former allows an independent second attempt after one
factor loses. On increasing inputs both obtain $n-1$ comparisons
per nonempty factor.

**Tightness.** Require the permutation after every insertion,
distinct opaque keys, no previous order advice, and $n-1$ comparisons
on every increasing nonempty prefix. Insert 1 into the already
ordered prefix 0, 2, 3. An increasing extension must finish with
one comparison, necessarily with 3. This same first test fails
on 1. Both comparisons with 0 and 2 are then necessary to
certify the interior gap. The old midpoint loop used only two
for the insertion. The lower bound holds even for randomized
exact comparisons attaining the increasing-prefix minimum in
expectation, since that minimum is a pointwise lower bound too.
It does not concern known-sorted keys or algorithms that use
integer arithmetic to determine their order.

More generally the binary insertion baseline for fixed length
forms a full comparison tree. Every gap is possible at every
insertion and every permutation has exactly one leaf. The leaf
weights $2^{-\text{depth}}$ sum to one. A deterministic comparison
tree returning the exact ordering and saving even one comparison
on any permutation cannot weakly improve all others, by the
prefix-code inequality. The [owner construction](role-lineup.md)
explains why sorted term input does not imply ordered grouped
owner keys. A promised sorted raw stream can of course bypass
the general comparison problem.

### Repricing both setup maps

| Setup rule | Ordinary comparisons | Ordinary final fewer / tied / more vs Linear | Supplemental comparisons | Supplemental final fewer / tied / more |
|---|---:|---:|---:|---:|
| Both binary, eager | 93,376 | 1,176 / 0 / 72 | 125,568 | 414 / 480 / 50 |
| Active binary | 70,032 | 1,240 / 0 / 8 | 94,176 | 424 / 480 / 40 |
| Active until first inversion | 36,252 | 1,248 / 0 / 0 | 19,038 | 424 / 480 / 40 |
| Active always append-test | 34,572 | 1,240 / 8 / 0 | 19,068 | 424 / 480 / 40 |
| One credit per active factor | 34,212 | 1,248 / 0 / 0 | 19,068 | 424 / 480 / 40 |
| One shared credit | 35,132 | 1,240 / 0 / 8 | 19,048 | 424 / 480 / 40 |

For every append-testing rule, the first-contribution result
against Linear is 312 lower and 936 higher on ordinary requests.
The supplemental split is 374 lower, 336 tied and 90 higher.
On 20 supplemental requests the per-factor credit rule costs
more setup comparisons than the original eager loop. The shared
rule costs more on 40 ordinary and 20 supplemental requests.

Ordinal moves are independent of the insertion search. Eager
and active binary pay 97,584 and 73,188 on ordinary requests,
54,264 and 40,554 on supplemental ones. A strictly increasing
factor with no missing class can leave both maps implicit.
Remember its identity mode in a per-factor flag, or derive it
from an otherwise unused sentinel. If an inversion forces
materialization, first emit the implicit prefix once and then
write the inverse map as usual. Restricting this shortcut to
complete factors leaves 27,900 and 870 moves respectively at
completion. The counts exclude initializing the common slots,
determining presence, testing the flag on accesses and managing
credit. They do not establish a CPU advantage.

## Replay

[Setup prices](role_prepare.py) use the original permutations.
[Tests](test_role_startup.py) independently insert and move
ordinals on every permutation through seven keys, check all
pairs of four-key factors, verify tight cases and reject
altered first-contribution prices. The last two commands need
the original [registered SPO inputs](role-guard-forecast.md).

```sh
python3 -B -m unittest docs.vldb.test_role_startup
python3 -B -m docs.vldb.role_startup
python3 -B -m docs.vldb.role_prepare
python3 -B -m docs.vldb.role_startup "$ROW_ROOT" > startup.json
cmp startup.json bench/results/role-prefix-panels/startup.json
```
