# A bounded uniform-price certificate for forward output

The [general retention certificate](pos-pool-bound.md) prices
each time cut separately. That evaluator retains predecessor and
price vectors and optimizes over many coordinates. A uniform price
allows a small envelope and an exact discrete search. This is a
specialization of Lagrangian relaxation and the monotone
[lot-sizing recurrence](pos-pool-bound.md#relation-to-earlier-work).

## Legal comparisons

Freeze a choice of payload widths and its physical completion order.
Write B = 262,144. Rank i has width `w_i` including its directory
entry and completion ordinal `t_i`. Every run consists of contiguous
logical ranks with strictly increasing `t_i`. A pending member must
remain resident until the run's last completion. Each run has width at
most B. Pending occupancy is at most B at every cut. Allow arbitrary
memory sharing and ignore page rounding and metadata. These relaxations
cover the original, fixed-slot and pooled writers. A budget spent on
spilling, recomputation, nonconsecutive output or prepending records
would need a different comparison.

Let n be the number of frames, D = 2^32 and p ≥ 0 the price of
a retained byte per time cut in units of 1/D paired writes.
For a partition into K runs define

```text
H = sum over runs [l,r] of sum over i in [l,r] of w_i (t_r − t_i)
f(p) = min over forward partitions of D K + p H − p B (n−1).
```

Here n ≥ 1. The empty input is assigned zero. Every legal schedule
satisfies `H ≤ B(n−1)`, by summing compulsory occupied bytes over
the cuts. Therefore `ceil(f(p)/D)` is a lower bound for every p.
The minimization is easier because it ignores memory. Independently
pack each ascending chain into maximal contiguous prefixes of width
at most B. That count is also a lower bound since removing the
longest fitting prefix leaves a suffix no harder than a shorter
first run would. Take the larger of the two bounds.

## Searching the price

A minimum of affine functions is concave. At any p, the line for
a minimizing partition is an upper bound on f at every other
price and touches f at p. Its slope is `H − B(n−1)`. A positive
slope permits dropping all smaller prices, and a negative one
permits dropping all larger ones. A zero slope certifies optimality.
Any minimizing partition works at a tie. The evaluator propagates
its run count K. For positive p the sign is the sign of `f(p)−D K`.
Record the current best before discarding half the search interval.

For n ≥ 2 the all-singleton partition implies
`f(p) ≤ D n − p B(n−1)`. At `p ≥ 2D/B` this is nonpositive.
At p = 0 the answer is D times the number of chains. Thus
searching integers 1 through 32,768 needs at most 16 evaluations.
Small inputs with at most one frame need no search.

If the continuous maximizing price lies between integers, round
it **up**. The term `min(D K + p H)` cannot decrease since H is
nonnegative. The loss after dividing by D is less than
`B(n−1)/D` for n ≥ 2. At 4,896,750 frames this is less than
299 paired writes. This precision statement applies to the
continuous uniform-price relaxation only. Multiple prices per
input or physical scheduling can have larger gaps.

## Envelope and age cutoff

Within an ascending chain use exclusive prefix sums W of bytes
and Y of bytes times `p t_i`. With `x = p t_r` and `d_0=0`,

```text
d_{r+1} = D + W_{r+1} x − Y_{r+1}
        + min_l (d_l + Y_l − W_l x).
```

The lower envelope accepts lines in strictly decreasing slope order
and x never decreases. Remove a middle line when its intersection
with its predecessor is no earlier than its intersection with its
successor. During the query remove a front line when the next has
no greater cost. Each candidate enters and leaves at most once.

A candidate that would form a run with at least 18,000 frames
cannot minimize any positive integer price. Split it after its
first 9,000 frames. Every one of those was charged for at least
9,000 additional cuts, since later times are distinct and increasing.
Every frame is at least 22 + 36 = 58 bytes. The saving is at least
`58 × 9,000²`, which exceeds D and pays for the added write.
This argument applies at every later end as well. The removed
line cannot become optimal later. The envelope therefore needs
at most 18,000 lines even on one arbitrarily long chain. Keeping
the line's run count avoids a traceback. Each evaluation takes
linear time.

Journal ranks are bounded by 23 bits and widths by 6,207 bytes.
Consequently `W < 2^36`, `x < 2^38` and `Y < 2^74`.
Each minimized cost is bounded by the all-singleton cost `2^55`.
Intercept differences have magnitude below `2^75`. The products
for comparing intersections have magnitude below `2^111`.
The [Rust implementation](../bench/vldb/packed_study/writer_forecast/price.rs)
uses signed i128 arithmetic. The
[tests](../bench/vldb/packed_study/test_writer_replay.py)
recompute each chosen certificate and its neighbors with unbounded
Python integers and an untruncated hull. One additional chain has
20,000 frames.
