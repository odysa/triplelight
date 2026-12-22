# Constant-probability exposure and endpoint clipping

## Follow-up registration

This is a second experiment on the exact same [V20 cursor interface](runtime-flow.md).
The earlier observations motivated these refinements. They remain in
the earlier receipt, including the three losses. Rechecking the
previous stream is an in-sample analysis. The new families below
are adversaries constructed to test a proof, not held-out workload
predictions. No engine, default, cache or graph changes are involved.

The [registration](../bench/results/runtime-accounting/flow/minimax-plan.json)
pins all implementation digests, the earlier raw stream by uncompressed
SHA-256 and the deterministic new input order. It precedes the revised
sweep.

The candidate minimax values apply to one narrow family. Draw an
independent constant-probability coin at each eligible decision of
the previous winning-posting policy, with p depending only on n and k.
The loss is expected unit requests divided by the clipped optimum on
an obliviously chosen negative instance.

| Setting | Revised p | Predicted minimax ratio |
|---|---:|---:|
| n = 1 or k = 1 | 0 | (k+1)/2 |
| n = 2 and k ≥ 2 | 1/2 | (2k+3)/4 |
| n ≥ 3 and k = 2 | 1/3 | 2−2/[3(n+2)] |
| n ≥ 3 and k ≥ 3 | k/(2k+3) | (k+2−p)/2 |

Also test that the whole optimum is at most `2−2/(n+2)` times the
clipped optimum, with equality of the two optima for n = 1 or k = 1.
Recompute both optima in forward rank order using the earliest
admissible start per endpoint and a lazy minimum tree. For every
one of the previous 48,312 inputs require the same first-support
classification and the archived optimum costs. For all negative
inputs compare the revised expectation to full exposure, the old
calibration and the proposed bound. Check explicit unmerged coin
trees again on the 47,424 small instances. Preserve ties and losses.

## New adversaries

Choose n in `{2,3,4,5,8}`, k in `{2,3,4,6,9}` and even repetition
count L in `{2,4,16,64,256}`. Evaluate p in
`[0, 1/3, 1/2, 1, earlier, revised]`, retaining duplicate settings.
Verify the following exact finite expected costs, the clipped price
upper bounds and equality of the intended limiting lower ratios
with the proposed upper bound. The [generators](../bench/vldb/component_flow/minimax.py)
also specify every off-primary sentinel. Extra primary lists start
empty and still cost one.

| Family | Cases | Expected online requests | Upper bound on clipped cost |
|---|---:|---|---|
| Owners, d = n | 125 | n + L(k−p) + p + d(L−1) + ceil(d/2) | n + L(1+d/2) |
| Single, d = 2, n ≥ 3 | 100 | Same formula with d = 2 | n + 2L |
| Sponsor, n ≥ 3 | 100 | n + L(2k+2q+1+(k−1)p) + p−q | n + L(q+3) |
| Repeat, n = 2 | 25 | n + k+2 + (L−1)(k+2+(k+1)p−p²) | n + 3L |

Owners and Single alternate the unique absent posting and two groups
of primary owners. The whole certificate must cost
`n+L+d(L−1)+ceil(d/2)`. Sponsor alternates a crossing into q owners
with a noncrossing action on a solitary owner. Use q = n−1 for k = 2
and q = 2 otherwise. Repeat puts two distinct heads before a possible
short gap, then two distinct heads after it in the same block.

For fixed n and k send L to infinity. Owners when k = 2, or the
two-owner version otherwise, tests the decreasing side of the
constant-p envelope. Sponsor or Repeat tests its increasing side.
An exact minimax claim requires a proof on all admissible inputs,
apart from checking the finite instances. No such claim extends
to adaptive p, arbitrary ordering or randomized online policies
generally.

## Replay protocol

```sh
a=bench/results/runtime-accounting/flow
m=bench.vldb.component_flow.refine
python3 -B -m "$m" plan /tmp/refine-plan.json
cmp "$a/minimax-plan.json" /tmp/refine-plan.json
python3 -B -m "$m" run "$a/minimax-plan.json" "$a/raw.jsonl.gz" /tmp/refine.jsonl.gz > /tmp/refine.json
python3 -B -m "$m" replay "$a/minimax-plan.json" "$a/raw.jsonl.gz" /tmp/refine.jsonl.gz > /tmp/refine-checked.json
cmp /tmp/refine.json /tmp/refine-checked.json
```

The new gzip stream has one JSON line for each old input followed by
one per new input in generator order. Positive inputs have a null
line. Negative inputs retain both optimum costs and exact expected
request strings. The new adversaries additionally retain all six
limiting witness ratios as rational strings. Preserve the prefix,
name and first error index whenever the verifier stops.
