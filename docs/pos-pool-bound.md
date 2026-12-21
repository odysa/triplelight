# A lower bound for shared POS output memory

The [equal-slot bound](pos-buffer-protocol.md) assumes each retained
run has a private capacity limit. It cannot bound a writer that
assigns pages dynamically. The following certificate permits arbitrary
sharing of a byte budget across runs.

## Forward schedules

Fix a physical placement, its completion order and the exact lengths.
Record i has completion ordinal `t_i` and byte weight `w_i`, including
its 36-byte directory entry. A paired output run contains consecutive
ranks in increasing completion order. Split the ranks at every descent
of completion time into maximal increasing chains. Runs cannot cross
those cuts. Assume each run occupies at most B bytes, and the sum of
the sizes of all pending records immediately after each completion
is at most B. Records cannot be recomputed or spilled. Page alignment,
private slot limits, and memory needed for control structures are
relaxed. All writers in [the measurement](pos-pool-results.md) satisfy
these assumptions with B = 262,144 bytes.

A run ending at rank r must retain each earlier member i over cuts t
with `t_i ≤ t < t_r`. Charge the schedule a nonnegative integer
price `p_t` per byte over that cut. Write `x_i = Σ_{t < t_i} p_t`.
In units of `D = 2^48` per paired write, the minimum price of serving
a single run from l through r, ignoring the capacity limit, is

```text
D + Σ_{i=l..r} w_i (x_r − x_i).
```

Let `F_C(p)` be the minimum cost of splitting chain C into such runs.
Then the minimum number of legal writes in pairs obeys

```text
OPT ≥ ceil((Σ_C F_C(p) − B Σ_t p_t) / D).
```

Indeed, every feasible schedule partitions the same chains. Its
compulsory retention charge cannot exceed the price of B bytes on
every cut. The independent minimum over each chain cannot exceed
that schedule's priced cost. Subtracting the budget price and
rounding up proves the claim. A separate lower bound greedily packs
each chain into maximal prefixes of width at most B while ignoring
all overlap. Take the larger bound for each case.

## Evaluation in linear time

Within a chain let W and Y be exclusive prefix sums of `w_i` and
`w_i x_i` respectively, with `d_0=0`. The shortest path recurrence is

```text
d_{r+1} = D + W_{r+1} x_r − Y_{r+1}
          + min_{0≤l≤r} (d_l + Y_l − W_l x_r).
```

The lower envelope receives lines of strictly decreasing slope
`−W_l`. Queries `x_r` are nondecreasing. At the back remove a line
whose intersection with its predecessor is no earlier than its
intersection with the incoming line. At the front discard a line
when its successor is no more expensive. Each line enters and leaves
at most once. Exact integer cross-products handle ties. Parent pointers
recover a minimizer and the minimum required live bytes after every
completion under that split. One evaluation takes linear time and
space in the number of frames.

The [implementation](../bench/vldb/packed_study/pool_bound.py)
starts with a uniform price. It tries at most 40 projected
supergradient steps toward the observed feasible cost, with the
initial step factor 3/2 decaying by 23/25 per iteration. It retains
the strongest verified result. No convergence assumption is needed.
The [certificate](../bench/results/vldb-pos-pool-v1/certificate.json)
retains the integer numerator, scale, chosen iteration and SHA-256
of the prices as little-endian u64 values. The validator recomputes
the full search from the physical controls. On small inputs it
[enumerates legal cuts](../bench/vldb/packed_study/test_pool_bound.py)
and directly sums the retention objective for every partition, with
11,520 checks testing the value and bound independently.

## Relation to earlier work

This is Lagrangian relaxation of shared capacity. Reversing time
turns each priced chain into a
[Wagner–Whitin lot-sizing problem](https://ideas.repec.org/a/inm/ormnsc/v5y1958i1p89-96.html)
with a constant setup charge and variable storage charges.
[Wagelmans, van Hoesel and Kolen](https://research.tue.nl/en/publications/economic-lot-sizing-an-on-logn-algorithm-that-runs-in-linear-time/)
give a linear algorithm in the Wagner–Whitin case. Neither the
relaxation nor the envelope technique is claimed as a new algorithm.
The application exploits completion ordinals, paired payload and
directory weights, and independently replayable frame evidence.

Summing separate per-case bounds across the 21 admitted controls
raises the lower count from 388 to 472 pairs. Mixed service emits
520. Its total is within 10.17% of the aggregate forward optimum
on this fixed set of cases. This ratio does not apply to an arbitrary
input, any individual case in isolation, alternative encodings,
writers that can prepend or reorder within a run, or wall time.
