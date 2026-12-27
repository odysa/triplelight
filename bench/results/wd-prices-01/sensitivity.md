# How much does the native pricing result depend on order?

**No direction survives all splits.** [Ten queries were assigned](report.md). The common comparison retains the
nine that matched on every arm and block. This set depends on the observed
stock timeouts. These post hoc checks start with that set. Within each
block divide the sum of unit-bid meeting clocks by the sum for calibrated
meeting. Values above one favor calibrated bids. Take the geometric mean
across the retained blocks. Each API leads six blocks and trails six.

| Panel | All 12 | Drop one query | Drop one block | API leads | API trails |
|---|---:|---:|---:|---:|---:|
| IDs cold | 0.99032 | 0.98777–0.99442 | 0.98083–0.99478 | 0.97840 | 1.00238 |
| IDs repeat | 1.00668 | 1.00206–1.01594 | 0.99295–1.01582 | 0.98713 | 1.02662 |
| HTTP cold | 0.99193 | 0.98761–0.99715 | 0.98518–1.00404 | 0.99384 | 0.99002 |
| HTTP repeat | 0.99322 | 0.98465–1.00391 | 0.98652–1.00556 | 1.00287 | 0.98367 |

Calibrated bids lead overall only on the repeat IDs panel. Omitting block 3 reverses
it. Omitting blocks 2 and 10 respectively reverses cold and repeated HTTP.
Omitting query 127 reverses repeated HTTP. Indices start at zero for blocks.
Cold HTTP splits 1.00070 versus 0.98323 when unit versus calibrated bids
come first.

## Which stock timeouts came first?

Each of 48 stock sessions timed out once on query 143. Consider the preceding
policy on the **same API** first. In IDs order, stock immediately precedes
unit in block 3 and calibrated in block 5. Removing those blocks leaves
a repeated IDs ratio of 0.98667. For HTTP the corresponding blocks are
6 and 8.

Now consider the **physical order** across both APIs. A different API
intervenes in both IDs cases. Neither IDs arm directly follows stock.
A stock pair directly precedes calibrated HTTP in block 7 and unit HTTP in
block 11. No HTTP block has both primary arms before the first stock timeout.
The data cannot separate stock exposure, schedule and ordinary variation.

## Why balanced slots are insufficient

The preceding pair is the previous policy and API, comprising cold then
repeat. For a repeat measurement the immediately prior session is always
its own cold session. Across all 4,095 nonempty block subsets per API,
only the six API-leading blocks balance both physical positions and
preceding pair identities **as separate margins**. None balance their
joint distribution. When the IDs interface trails, unit always follows paired HTTP
and calibrated always follows endpoint-paired HTTP. When HTTP trails, the
corresponding predecessors are calibrated-paired IDs and forward IDs.

Suppose each preceding identity multiplies a policy’s total by a fixed
factor, with largest divided by smallest at most Γ. For each identity
subtract the calibrated exposure count from the unit count. The positive
differences sum to `k` and the negative differences to `−k`. In the product
of ratios, matching factors cancel. Assigning the largest multiplier to
positive counts and the smallest to negative counts attains the sharp
upper factor Γ^(k/n) on the geometric mean of `n` blocks. Reversing those
assignments gives its reciprocal.

Here `k=6` and `n=12`. A predecessor multiplier spread of just
1.006682389² ≈ **1.01341** can explain the repeated IDs ratio under this
model. This is a sensitivity threshold. No multiplier was estimated. A
single deterministic square supplies no randomization distribution or
independent estimate of carryover. Interactions with position can survive
both marginal checks.

Run `python3 -IB -W error fence.py` here for all 184 rows. The output
retains empty cells, exposure splits, which policy came first, both API
orders and all omissions. `NA` means unavailable. Exposure histories reset
at block boundaries. These checks leave the primary registration unchanged.

[The 96 policy positions](positions.tsv) list the two arms of each
primary comparison separately. Rebuild them with
`python3 -IB -W error fence.py --positions`. The `lead` column refers to
the first API in the block. `position` counts individual sessions within
the block from zero. `predecessor` refers to the previous cold/repeat pair
across APIs. `same_predecessor` uses only the sessions of the current API.
The final four columns identify APIs with stock timeouts in each window.
