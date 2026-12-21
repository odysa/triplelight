# Completion under selected memory limits

The [case design](../../../study/fixtures/head_pairs/completion.md)
at `5ed8ecd2ef0ca100de3d7c90b5daa9b35b5a6aa7` uses earlier measured
capacity profiles. These examples are selected to discriminate the
rules. They provide no estimate of their frequency on unseen workloads.

```text
Closed-form edge bag → expected mass and each one-edge witness
Fixed cap + one order → fresh Rust replay → complete answer or budget error
Separate row run → charged profile → offline solve → reference replay
```

All figures are nominal bytes in the [reservation model](../../../study/fixtures/head_pairs/clock-tests.md).
This model charges replaced allocation capacities, page directories
and retained witnesses. It does not predict a process memory peak.
The [full table](completion.tsv) records all 30 calls. The below
order columns show the charged peak of the corresponding complete
call measured separately under 16 MiB. A cross marks refusal of a
fresh replay at the smaller allowance. The last column covers both
the supplied and independently recomputed best word. They agreed in
all four profiles.

| n | Output | Cap | Rows | Columns | Online | External | Supplied or optimal strips |
|---:|---|---:|---:|---:|---:|---:|---:|
| 32 | scalar | 393,216 | 435,758 × | 435,758 × | 338,318 | 338,318 | 336,126 |
| 32 | scalar | 338,317 | 435,758 × | 435,758 × | 338,318 × | 338,318 × | 336,126 |
| 32 | proof | 655,360 | 731,798 × | 731,798 × | 635,382 | 635,382 | 635,382 |
| 4 | scalar | 112,640 | 109,174 | 103,734 | 116,806 × | 109,174 | 103,734 |
| 8 | scalar | 131,072 | 142,206 × | 142,206 × | 132,382 × | 124,750 | 120,526 |

## Cases and checks

The two online rules consult only executed requests.
[External](../../../study/fixtures/head_pairs/clock-bounds.md)
leaves the two frontier clocks' own sizes out of the comparison.

- The 32×32 matching complement has 992 positive pairs and weighted
  count 5,674. Both online orders complete at 384 KiB scalar and
  640 KiB proof. The two straight orders refuse. Reducing the
  scalar cap to 338,317 forces both online orders to stop on the
  first failing bound 338,318 after 876,288 logical read bytes.
- The 4×4 omission pattern has 12 positives and weighted count 52.
  External succeeds at 110 KiB. Both straight sweeps also succeed.
  Online refuses at the first bound 113,478.
- The 8×8 omission pattern has 56 positives and weighted count 275.
  Of the four schedules with no advance profile, only External
  completes at 128 KiB. Online first fails at 131,254. Both
  straight sweeps first fail at 131,326.

The [Rust test](../../../reach/ordered/paired/tests/lifetimes/completion.rs)
uses the funded grammar reader, positive-length semantics and an
independent raw-edge scan. It checks the product of marginal weight
sums minus omitted weight, then checks the same mass from raw rows.
In proof mode it consumes the full path iterator in source-major
order. Each output must be a singleton rectangle with the exact
two IDs of the corresponding raw triple. The disjoint source and
target intervals rule out any longer walk. A budget error exposes
no count, partial proof or iterator. All successful calls agree with
the baseline's complete read and work counters.

## Cost of advance information

| n | Output | Fixed | Profile peak | Retained at end | Planner workspace | Prior combined peak | Profile reads |
|---:|---|---:|---:|---:|---:|---:|---:|
| 32 | scalar | 189,342 | 435,758 | 189,342 | 85,966 | 435,758 | 886,272 |
| 32 | proof | 282,774 | 731,798 | 488,598 | 85,966 | 731,798 | 886,272 |
| 4 | scalar | 71,014 | 109,174 | 71,014 | 66,534 | 137,548 | 3,992 |
| 8 | scalar | 78,958 | 142,206 | 78,958 | 67,678 | 146,636 | 23,624 |

For the computed optimum, profile once with the row schedule under
the larger ceiling, hold its final replay and solve the bottleneck
recurrence. The prior combined peak is the larger of the profile
peak and retained plus workspace. The solver reads no further
image words. Release the prior replay before executing the chosen
word. That execution incurs the full packed read cost again.
The reference pipeline as a whole exceeds each smaller cap. The
separate supplied words rely on prior information. Their ability
to fit says nothing about obtaining those words from a cold start.

## Reproduction and independent reconstruction

The [Python comparison](../../../study/fixtures/head_pairs/completion.py)
reconstructs the aggregate peaks for the measured platform using
the scalar profile assumption in the case design. Add 3,216 bytes
per live or retired proof clock for the retained trace, inferred
from the earlier identity case. It checks the optimum word, all
cutoffs, mass, refusal bounds and the prior peak. The observed
aggregate numbers agree. This is a check of the selected examples,
without asserting a uniform clock cost for other graphs or platforms.

The filtered and full 141-test invocations both reproduced the same
30 records on arm64 Darwin. The measured executable SHA-256 was
`afad41e8d72dace55bc95b339ce5a15d88e3f77f1da3e688f7f7a2f733010f23`.
From the radical directory, with an empty output directory, use

```sh
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
    --cfg 'feature="footprint"' --cfg 'feature="clock-profile"' \
    --test study/paired.rs -o "$OUT/test"
"$OUT/test" funded_completion_at --test-threads=1 --show-output >"$OUT/cuts"
python3 -B study/fixtures/head_pairs/completion.py "$OUT/cuts" \
    --match results/spans/heads/completion.tsv
```
