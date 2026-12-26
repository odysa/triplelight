# Comparing same-boot WDBench runs

Run the analyzer from this directory with directories produced by `run.py`.
The output path must be new. Each input can hold one or both interfaces.

```sh
python3 paired_metrics.py summary.json \
  --run base /runs/base-http --run base /runs/base-ids \
  --run next /runs/next-http --run next /runs/next-ids \
  --dispatch next /runs/next-ids-diagnostic
python3 -m unittest test_paired_metrics
```

Omit `--dispatch` when no separate `--dispatch-log` pass exists. Use one
label per arm, with at most one timed campaign per label and interface.
The first appearance of each label sets arm order for both interfaces.
The analyzer pairs every two arms within each interface. It also compares
HTTP with Rust IDs, in that order, within an arm without timing ratios.

For a plain A and configured P, run both with the same suite, store,
limits and reference. Apply the desired `--chain`, `--product`, `--sip`,
`--anchor` or `--crj` flags to P at collection time. Keep all P controls
identical between its two interfaces, even when collected separately.
Use the same command for gate, full or matching timed subsets.

```sh
python3 paired_metrics.py ap.json --run A "$A" --run P "$P"
```

Each pair records `control_changes` in left-to-right order and whether
the worker binaries have equal hashes. A contrast changing both the
binary and a policy cannot identify that policy's effect in isolation.
Within one interface, `right_over_1_5x` retains every case where the
right time strictly exceeds 1.5 times the left time as a triple of case
ID, left nanoseconds and right nanoseconds. It has no absolute-time cutoff.
Public [gap archives](gap_compare.md) use the same estimators with
`gap_compare --timing`.

```text
receipt + samples + coverage  -> validate frozen query order and settings
                              -> count outcomes for every selected case
                              -> join by case for each pair of workers
optional cgroup segments      -> worker peaks and post-request gauges
separate checked CRJ log      -> diagnostic outcomes and counters only
```

The gate and full manifests are pinned. Pairing requires the same Linux
boot UUID, store MANIFEST digest, graph variant, resource controls, result
caps, blank-node protocol and optional reference digest. The report stores
a boot digest and hashes of the actual inputs. Timed subsets must also
match the panel, settings and input hashes in their own summary.
Compare these hashes with
the independently authenticated campaign before interpreting `correct`.
This analyzer counts the runner's reference labels. It cannot authenticate
the reference answers or the graph from cardinality alone.

## Reading the JSON

* `runs[arm/mode].groups.all` and five family groups count complete typed
  answers, reference matches, mismatches, unverified answers and each
  execution failure. Unattempted suffixes remain in the denominator.
  The coarse `unsupported` bucket covers protocol refusals. Use
  `outcomes` and `transitions` to distinguish memory limits, result caps,
  blank nodes and explicit engine refusal. OOM kills are separate.
* `attempted_per_wall_s`, `typed_per_wall_s` and `correct_per_wall_s` all
  divide by the sum of request wall clocks including failures. These
  exclude worker startup, restart gaps and client-side bag checks.
  `typed` and `verified` instead use the native clocks for their own subsets.
  HTTP includes response transfer. Rust IDs stop before serialization.
* `pairs[].groups.all` includes the full transition matrix. `equal_typed`
  requires equal complete row counts, typed digests and isolated blank-node
  counts. `equal_verified`
  additionally requires both reference matches. Check
  `typed_disagreements` even when the intersection is fast. Percentiles
  use nearest ranks. A left-over-right ratio above one favors the right.
* `pairs[].groups.all.matches` gives retained, lost and gained reference
  matches by ID. `lost_to` and `gained_from` count the other outcome,
  including unattempted cases. A change involving an unattempted query
  cannot establish a change in engine behavior. The same breakdown
  appears under each family. Without a reference, these counts are zero.
* `lost_tail` uses the left worker's verified clock distribution and
  `gained_tail` the right worker's. At p95 and p99, `verified` counts all
  cases at or above the native clock cutoff, including ties, and
  `changed` counts how many of them were lost or gained. The
  `changed_clock_ns` distribution includes every changed match on
  that side. Timed intersections alone exclude these changes.
* `censoring` retains engine and client deadline counts and observed
  wall costs. For sensitivity only, combine typed wall times with each
  deadline represented by an interval from the smaller of elapsed time
  and the nominal cutoff to infinity. The client cutoff includes grace.
  Quantiles of both endpoints give `lower_wall_ns` and `upper_wall_ns`.
  An upper null with observations means unbounded. All quantiles are null
  on an empty subset. Other failures remain outside this calculation.
* `capped_verified_sensitivity` covers **every selected case**. The
  common horizon is timeout plus grace. Verified requests contribute
  their observed wall cost clipped to that horizon. Deadline cases range
  from the censoring cutoff to the horizon. Every other case, including
  an unexpected error, missing reference or unattempted suffix, ranges
  from zero to the horizon and appears in `unknown`. The two endpoint
  distributions show sensitivity to missing completions. Neither is an
  estimate of uncapped latency.
* `memory` reports the maximum worker-lifetime cgroup peak, snapshots
  after requests and final worker counters. Missing cgroup data is null.
  `diagnostic` requires a separate pass with the same worker digest and
  protocol and identical CRJ, anchor and physical settings. A diagnostic
  observer has no timed counterpart. Inspect the diagnostic transitions
  before attributing work. Edge visits, seeks, counts and
  probe nanoseconds retain their native units. Optional counters expose
  their coverage. No probe count is inferred from seeks or elapsed time.

## Optional reverse-star policy

On a build supporting the handoff, pass `--anchor early`, `--anchor resume`
or `--anchor frontier` to `run.py`. Omit it for the baseline. Apply the
same setting to each mode and diagnostic pass under an arm label. The
runner records the requested policy as `crj_anchor`, independent of
`--crj`. The analyzer preserves this in `inputs.strategy`. No anchor field
is added when the flag is absent.

The receipt proves which policy was requested. A CRJ dispatch log covers
ordinary CRJ batches. Identifying an actual anchor handoff requires
`strategy=anchor-reuse` in a separate plan trace. See the
[synthetic route check](../crj/anchor_reuse.md). Keep plan tracing off
for timing. Supply the same optional `--reference` and `--isolated-bnodes`
settings to all compared runs.


## Physical policies

Both `run.py` and [the subset runner](paired_subset.md) accept the same
optional axes. Omit all three to preserve the previous receipt schema.

| Flag | Accepted values |
|---|---|
| `--chain` | `off`, `replay`, `weighted`, `masked`, `layered`, `closed-fifo`, `closed-layered`, `paid-fifo`, `paid-heads`, `paid-returns`, `paid-pivots`, `paid-terminal` |
| `--product` | `anchors`, `off` |
| `--sip` | `auto`, `stream`, `bitmap`, `off` |

Workers clear inherited `TL_*` and `TRIPLELIGHT_*` variables. They set `TL_PHYSICAL` from explicit axes
only, preserving independent `--anchor` and `--crj` controls.
The receipt stores these selections in `physical`. The paired report
retains them in `inputs.strategy.physical` and checks consistency within
an arm and its diagnostic pass. Use different arm labels for different
settings, including explicit off versus omission. Check the diagnostic
markers before attributing work to a requested policy.

### Terminal fanout guard

Compare explicit `off`, `paid-pivots` and `paid-terminal` on the same
worker revision that supports all three. The W1 runner did not expose
`off` and its workers predate `paid-terminal`. Use fresh workers for
every setting. Select the same product,
SIP, anchor and CRJ settings across the three labels. The post-selected
`ids-tail` cases are a diagnosis of the first IDs sweep. Keep their
latencies separate from full-suite comparisons.

A metered chain can run `paid-terminal` without arming the guard. Only an
event with both `terminal_rows` and `prefix_work` proves admission to the
guard. The first counts rows of the final predicate. The second measures
the work debited after pricing and before the terminal edge. It is part
of `work`. Do not add it again. `TerminalLimit` means the attempt stopped
before staging any output. Ordinary evaluation can still succeed.
An earlier ordinary work or memory refusal is a separate outcome.
