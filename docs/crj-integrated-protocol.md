# Integrated CRJ protocol v1

This specification freezes the first adaptive candidate before running the
registered held split. It applies to an explicit `TL_CRJ=auto` worker with
all other CRJ controls unset. Existing forced modes remain separate ablations.
The default executable has no CRJ mode selected.

## Decision rule

1. Preserve query shape, scope, ordering, duplicates and the existing identity
   semantics. Leave unsupported operations to the regular evaluator.
2. Use paired unit steps with full visited-set meeting on eligible bound
   rows. Allow a BGP producer to test final demands before owning output rows.
3. For a positive, single-link, same-slot return, use parent chains to
   certify closed walks, gap cuts at exhaustion and pruning of known negatives.
4. For a global non-distinct count of an eligible independent product, plan
   from the two occurrence counts and the remaining working budget. A side
   with at most one occurrence uses exhaustion. For larger products, test
   the matched two-label reservation, then the matched one-label reservation.
   Require either estimate to fit within half the available memory. Otherwise
   try strips in descending powers of two from the smaller size rounded up.
   Prefer two labels over plain exhaustion at the same width. Require the
   same margin. As a last attempt try one column and one streamed row without
   speculative labels. Actual allocation remains subject to the query budget.
   No estimates use query IDs or benchmark family names.

The half-budget margin is a heuristic for growing frontiers. Cursor count
does not bound the number of vertices per cursor. Restarted strips can pay
the same row several times. Automatic selection leaves cross-strip retirement
off for this first evaluation. Claims about fixed-order retention exclude
adaptive pivot changes.

## First evaluation

Compare against main at `2f8e0620a5963af32b6bc75398c79f109cb85b83` and the
candidate with controls unset on the same boot and store. Regenerate all 54
held requests and check the registered manifest hash before execution. Run
embedded Rust and HTTP separately. Each worker starts afresh. Use an untimed
diagnostic pass, then two rotating mirrored blocks with one warm-up and
three measured repetitions per query and start. Record query clocks, total
request time, cumulative worker high-water memory, timeouts and every failure.
Use 256 MiB query memory, 128 MiB cache and an eight-second synthetic limit.
The other arms are forward, reverse, heuristic, independent, paired, meeting,
meeting with demand filtering and diagonal pruning. Analyze all attempts,
including unsupported and unchanged shapes. Separately compare fully completed
cases by paired query medians and show the common denominator.

Run return-certificate and product workloads separately to isolate mechanisms.
They are development and stress workloads. Full WDBench uses the frozen
1,253,567,798-triple graph, larger documented resource limits and a separate
observer pass. Keep the ten independently checked unrestricted answers separate
from the capped corpus score. A performance or correctness failure remains part
of this version even if a later candidate improves on it. A successful run
does not itself authorize enabling any rule by default.
