# Strict call limits with contiguous OSP batches

The [earlier strict test](pos-sweep-results.md) found zero
call-neutral references on the 1.25B V5 journal with one donor
read per use. The [priced calculation](pos-coupled-call-results.md)
allowed increases in calls in exchange for read bytes. Test
whether the strict claim survives the already staged
[bounded reader](packed-donor-runs.md) or yields a small upper
bound. This is retrospective proof work on the same journal.

## Model

Use only the authenticated rank journal and row count. It
contains no donor offsets, payload bytes, split lengths or term
IDs. Treat missing facts optimistically for sharing. One
complete sorted sweep visits every predicate-object key. The
predecessor's decoded terminal frame can be retained or reset
independently. Compare with an equally cached inline POS control.
Require total calls to stay at or below the control at both
endpoints. Separately protect requested bytes on every key
and mode. That second condition is stricter than protecting
aggregate read volume.

Hold the primary cap equal for both candidate and control.
Check both 262,144 B and 249,802 B. The former ignores extra
staging space. The latter reserves the same 12,342 B in both
layouts. Compare control-only call totals between caps.
Use independent single-reference delivery or a bounded
successful chain inside one primary read as in the
[prior bounded model](pos-demand-cut.md#1-units-and-permissions).
Complete ranks in a chain each cover 256 rows of a single
key and name two complete constant-key OSP donors. Consecutive
ranks overlap exactly one such donor with the same row skip.
Up to 16 descriptors and 12,342 actual donor bytes may share
one call. Permit carrying the last donor between such calls.
Do not group across keys, overread unrelated gaps, use a memoized
projection or skip the primary descriptor read.

## Upper bound and checks

Apply the [earlier grouped-call argument](pos-demand-cut.md#total-calls-under-bounded-in-group-reads)
before seeking a strict placement. Compute a per-key bound
on donor calls that can be repaid by primary savings. If
every key can repay at most one, enumerate possible consecutive
one-call intervals. Infer the least possible fresh donor union
from exact summed lengths, the V5 width lattice, equal-key
cardinality and the shared-boundary equations. Screen primary
contact in both modes using greedy prefix and suffix lengths.
Require the interval to fit in one primary read. Solve the
relaxation allowing shared-key singletons by the earlier path
matching. For keys with unresolved multiple-call capacity
retain a conservative upper bound and report them separately.
Treat the relaxed result as an upper bound until all physical
requirements are verified. Never infer true overlap from
logical adjacency alone.

Before private replay, check the donor arithmetic against
explicit possible lengths. Compare contacts with exhaustive
small subset and reset choices. Include the public V5 control.
The other five public transfer controls are V6 and outside the
V5 width assumption. Preserve all failures. Use one read-only
low-priority Python worker for the private input. Limit it to
20 minutes, 120 MiB peak RSS checked at phase boundaries and
100 KiB aggregate output. No rank lists, terms, graph or raw
journal leave the private workspace.
