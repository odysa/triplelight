# Standalone POS journal forecasts

Use the same [anonymous eight-byte frame journal](pos-buffer-audit.md).
First run its existing 73-line independent verification. The
`--writers` extension takes just the row count and the same bytes
on standard input. It never reads a TripleLight database or requires
storage code. The default verification transcript is unchanged.

## Scenarios

Inspect inline and all six original sharing proposals. Preserve the
pre-veto counterfactual for each. An unprofitable proposal still has
a schedule, but its work does not describe an emitted file.

For each scenario reconstruct the earlier equal-slot winner and its
logical copy counts. Predict the [shared pool](pos-pool-results.md)
schedule, in-place movements, all [positional vector
modes](pos-vector-results.md), and the [aligned
policies](pos-dyadic-results.md). Count requests assuming full
ordinary writes, with vector splitting at 64 views. No measurements
of device traffic, process throughput or latency follow from a
forecast. Compare against Python replays on all six smaller
controls and against actual writer counters where measured.

## Bounds

Compute an occupancy-relaxed lower bound on forward paired writes
by packing each increasing chain independently. Also compute the
strongest integer price shared by all time cuts, in units of
`1 / 2^32` paired writes per byte. Use exact integer arithmetic with
a fixed-size envelope and at most 16 passes per scenario. Return
both bounds, using the larger as the certificate. This is a
restricted version of the [different prices per
cut](pos-pool-bound.md). Check the chosen price and both neighbors
with the earlier arbitrary-precision evaluator on the controls.
No bound applies to an output policy that spills, reorders an
already accumulated prefix or combines nonconsecutive ranks.

## Resource probe

Exercise exactly 4,896,750 anonymous frames with 96 ascending
chains interleaved round-robin, no donors, one overlapping key
per frame and 512-byte bodies. The last frame has 54 rows. The
shape has the same number of records as the billion-row WDBench
snapshot. This is an artificial geometry, not an observation on
that snapshot. It includes a very long increasing-chain stress
test and deliberately lacks a favorable sharing proposal. Compare
wall time including trace generation, child process CPU time and
peak RSS on a shared Darwin machine. No physical output files or
external graph data are involved.

The WDBench trace, when available, must keep the original journal
and receipt digests and be reported separately. No additional
snapshot acquisition is necessary for this follow-up.
