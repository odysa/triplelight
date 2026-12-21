# Replaying departure prices on sealed POS journals

The [writer forecast](pos-forecast-results.md) supplied a uniform
time-price bound for 42 placements and a [separate
stress case](pos-forecast-protocol.md#resource-probe). Keep its
input digests, all vetoes, the old source binary pin and the two
feasible request forecasts. The new standalone worker reuses the
same validated journal decoder. The mathematical model and
its caveats are in [the proof](pos-departure-proof.md).

```mermaid
flowchart TB
    subgraph Before
      J[Frame journal] --> U[Uniform cut prices]
      J --> R[Feasible writer forecasts]
    end
    subgraph After
      A[Same journal digest] --> H[Verify existing transcript]
      H --> W[Widths and completion order]
      W --> D[Three scalar prices with per-run caps]
      D --> Q[Exact minima with expiry checks]
      P[Prior feasible schedules] --> T[Compare certified bounds]
      Q --> T
      C[Original per-frame measurements] --> I[Independent Python replay]
      I --> T
    end
```

## Scope

This is exploratory development on previously measured inputs.
Early Python pilots examined all controls. Their results informed
the choice of prices. The new capture runs all three capped scalar
variants in Rust for each placement, including counterfactuals
that would have been vetoed at plan admission. Every observation
uses one process on a shared host. The synthetic stress stream is
the same 4,896,750-frame round-robin forecast workload. No physical
source database is touched.

The reference implementation independently reconstructs widths and
completion times from the source measurements. Reprice every chosen
integer multiplier and its neighbors in Python. For the 21 admitted
physical cases, recompute capped and uncapped maxima and compare
fixed and joint searches. Keep all outcomes even if earlier bounds
are better.

## Scalar price domain

D is `2^46`. Let A be the number of pairs from independent greedy
packing at capacity and H the charged arrival mass, excluding only
mandatory final arrivals in terminal mode. At zero price the capped
objective is AD. The all-singleton schedule has zero retention
charge, giving upper bound `nD−2λBH`. Thus one need only search
integers from one to `floor((n−A)D/(2BH))`. If H = 0 then every
chain is a singleton. The same search works without a run cap by
replacing A with the number of chains. The [earlier concavity
argument](pos-forecast-proof.md#searching-the-price) gives the
search direction and a precision loss of less than `2BH/D` pairs
from rounding a continuous optimum upward when H is positive.

The largest journal contains `2^23` ranks. Its widths lie between
58 and 6,207 bytes. Hence total W is below `2^36`. After rounding
to the common width divisor, `255937 < B ≤ 262144`. In all modes
`H ≥ 58(n−A)` so the price stays below `2^22`. The search takes
at most 22 passes. The chain prefix W, price and scaled query
argument bound the magnitude of each intercept by `2^97` including
the singleton upper bound `2^69` on the minimized cost. Two
simultaneously valid lines have a difference in weight at most
`2^18`. Products testing crossings have magnitude below `2^116`.
The Rust worker uses i128 with a deque of at most 4,519 candidates.
Its cumulative volume array adds eight bytes per rank to the
journal, completion order and active widths. It keeps no parent
array. A certificate is the scalar price, minimized value, debit
inputs and immutable journal.

## Joint search

The small-graph [reference](../bench/vldb/packed_study/departure_bound.py)
keeps parent vectors for independent checks. For joint search take
the best terminal scalar price at `2^48` precision, start fixed
prices at zero and try 40 projected supergradient steps. For the
fixed-only control start at the earlier uniform initialization and
hold the departure multiplier at zero. Gradients are the selected
partition's capacity excesses at each cut and in the departure
identity. Divide the update coordinate for the multiplier by
`max(1,4 Σ h_t²)` to balance the units in the step and squared norm.
Use the gap to the measured feasible count to scale steps, starting
with factor 3/2 and multiplying by 23/25 after each update. Retain
the best certified iterate. The fixed-price digest covers unsigned
little-endian 64-bit prices in pre-arrival order. A different optimum
may exist beyond these finite searches.

## Checks

Enumerate every permutation on five items, both possible widths
1 and 3 on each item, three variants and both choices of run
limit. Explicitly price every forward partition, including those
with overfull pending bytes in the relaxation. Independently
compute the best feasible count. Also test 810 seeded cases
against a backward walk over all valid final runs and solve each
two-chain instance with m = 1 through 8 by exact state search.
The tests include expiry, tie, zero-price, malformed-price and
empty-input cases. The resource probe and full 40-step search
are explicit commands outside ordinary CI.
