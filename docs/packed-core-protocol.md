# Registered static compressed-frame cache test

The [native control](packed-budget-native-evaluation.md) exposed a
read-volume penalty when streaming bypasses decoded blocks. The
[rank screen](packed-source-fences.md) rules out the current dense
source cache on every eligible mandatory WDBench subset. We will
test retaining **compressed source frames** under the same local
credit limit. This is an offline planning experiment. It introduces
no production change and uses no timing data.

## Prior exposure and population

The existing rank capture and budget report are fixed. Across the
184 possible source occurrences including alternative subplans,
31 keys repeated and five had different certified interior spans.
We have seen aggregate byte counts for this superset. We have also
seen the whole-group fixed-grant totals. The resident interval choices,
charge bounds and two-resource test below are new.

Use each of the 170 complete skewed mandatory groups once, in
the existing deterministic corpus order. Each input has at least
512 rows. No alternative subsets count as independent requests.
This is a conditional physical workload. Runtime restrictions,
OPTIONAL execution, pruning and query timeouts might change it.
Bind the input to `budget.json` SHA-256
`9251cb0f49f695153a41772fd59a892ca5f37a85e26f4bc1fc14fc4da6912d29`.
Read only existing frozen receipts. Keep all private ranks, labels
and traces out of published results.

## Resource model

* Compare to the local one-frame minimum at zero held credit. Use
  the [same reservation model](packed-budget-evaluation.md).
  Prepay `R` bytes throughout, including before the first use.
  The cache cannot displace a target, change the lowered source cap
  or borrow. Charge one 176 B metadata allowance per entry, at most
  32 entries, one entry per repeated key. This allowance is a model
  parameter. Native layout, copy CPU and cache coherence are future
  work. Entries fit within the existing half-owner limit.
* Each entry is a contiguous, positive number of complete immutable
  V5 frames. Charge the exact compressed width, including bytes outside
  the logical tail on boundary frames. Copy during the key's first
  normal scan, with no speculative extra read. Never reuse bytes before
  this scan succeeds. Later requests may intersect only part of the
  retained interval. Reapply full validation, prefix and row clipping
  on every use. Ignore cross-key sharing. No evictions or refill.
* Demand includes the compulsory enclosing span `E` and stays inside
  the original posting `U`. Let `I` remove the two endpoint frames of
  `E`. Use four cases. In `interior`, retain any subinterval of the
  intersection of all `I` spans. In `enclosing` use the intersection
  of all `E` spans. In `first` use the first `E` alone, allowing
  different later clips. All three have boundary replay off.
  In `edges` use the interior intersection and allow demand from
  `I` through `U`, modeling hits on either boundary. Hold the same
  hints in both arms and exclude retries.
* A hit can split a single grouped read into two. Count greedy reads
  on both residual intervals separately, with no read across retained
  bytes. Measure payload and read count separately. Exclude target,
  discovery, allocator, device and wall-time effects.

## Test and failure conditions

For each model test whether any legal set strictly saves bytes and
weakly lowers the call count. Separately test strict gains in both.
Use true frame lengths. Compare the full common span as a control
against arbitrary frame-aligned **partial** choices. Use the exact
minimum charge for each call benefit and an additional bit indicating
at least one byte-saving hit. Combine distinct keys by dynamic
programming. Report witness charge and savings for selected feasible
configurations. No byte-optimality claim follows from a call frontier.

Calculate both guaranteed and optimistic envelopes from demand and
credit intervals. Over-optimism in a relaxation must never be reported
as a working witness. Preserve ambiguity, negative outcomes, floor
refusals and unsupported regimes. Verify on deterministic tiny
nonuniform spans against exhaustive interval and subset enumeration.

Use the previously reported 0, 32, 64, 128, 192 and 256 KiB pressures.
Also bound all integer grants from zero through the largest universally
admitted balance using monotonicity of the minimum required charge.
At most 512 distinct cap evaluations per model. Preserve any unresolved
intervals when a limit is hit. Ceiling 600 s for a complete local run,
one low-priority process, no reads from active stores or cloud machines.
Publish separate receipts and tests with digests after the freeze.
