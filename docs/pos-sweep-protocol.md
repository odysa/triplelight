# Can POS storage fall without a read penalty?

The [exact mixed objective](pos-wd-cut-results.md) favored extra
references at a cost in read traffic. This follow-up is retrospective.
The seven original layouts, endpoint counts including 555 and 556
saved primary calls, active geometry and ten prior optima are known.
Freeze this protocol and worker before another read of the immutable
compressed journal. Reuse only the charged logical-order model, 256 KiB
primary cap, single decoded frame between sorted keys, and one complete
donor call per descriptor occurrence. The measurement concerns forecasts.
No source builds, write rates or query timings are in scope.

## Strict admission

First require no increase in calls for any nonempty key, either
queried separately or clipped by retaining the last frame at a
boundary. Then require no increase in requested bytes per key
under both conditions as well. Seek the maximum stored bytes
saved under each requirement. Each shortened rank can save at
most one primary call per occurrence. Use single-rank contact
tests and the all-inline slack of each key to try to prove that at
most one eligible substitution can appear per key. If this holds,
solve a weighted path matching over single-key candidates and
mixed boundary ranks. If it fails, keep that restricted solution
as a feasible lower result, mark unresolved interactions and report
the remaining upper bound. Include an empty result if necessary.

## Relaxed requests

For `c ∈ {0,64,256}` value each request at `c` byte equivalents.
For a rank with multiplicity `m`, storage saving `s` and donor
length `d` write `v = d+c−s`. Evaluate two relaxations.

1. The local control may borrow exactly those eligible ranks with
   `v ≤ 0`. This is sufficient to avoid a higher charge on any
   key and either endpoint.
2. Maximize storage savings under a budget for **every reset pattern
   in one complete sorted sweep**. Require the sum over selected
   ranks of `max(v,mv)` to be nonpositive. This control can move
   cost between keys. Retain individual regressions. Compare with
   an upper bound permitting all attainable primary call savings,
   then compute the actual worst pattern including primary calls.

Compute the fractional packing threshold with three 15-bit radix
passes. Order ties by logical rank. Keep a feasible integral prefix
and optionally consume residual capacity in rank order. Preserve
both the integer floor of the fractional bound at zero debit and
the more permissive bound. Exact savings are only claimed where
the bounds close. Compare strict and relaxed projections to the
full independent baseline with identical retention. Record endpoint
charges, worst phases, eligibility and all adverse key totals.

## Checks

Run on the six public small journals and compare both algorithms
with exhaustive subsets and all reset patterns on small generated
inputs. Confirm the half-cap assumption and include a failure case
without it. Use the same 120 MiB peak RSS target with explicit
post-stage checks, 20-minute deadline, single low-priority process
and 100 KiB maximum aggregate output per attempt. Retain every
aborted run. The private journal and choice vectors must remain
private. Commit only aggregate counters and hashes.
