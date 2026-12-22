# Registered one-slot lifetime comparison

The [static placement study](packed-core-evaluation.md) could meet
both resource objectives only over a limited range of permanently
reserved credit. At 32 KiB the best Enclosing and First placements
with positive byte savings required 221 calls against 220. This
follow-up asks whether paying only during a fragment's useful lifetime
can avoid that reversal. It uses known physical evidence, including
the static outcome, and has no held-out corpus or timing claim.

## Fixed workload and accounting

Use the 170 complete forced source scans in the existing corpus order
and its reverse. Keep all 30 repeated keys and all 268 possible pairs
of endpoints from the same key. A lifetime starts at one occurrence
and ends at a later occurrence, both included. A selected lifetime
pays for one immutable compressed V5 interval before the first scan.
That scan copies only frames it already reads. The interval may serve
every later occurrence of that key through the end, then its charge
is released. Charge affects **all** requests during that lifetime,
including unrelated scans. Overlapping or touching lifetimes are
illegal. A released key may be selected again.

Keep the existing local one-frame source policy, target and decoder
credit, no borrowing and no decoded boundary reuse. Pay 176 B modeled
metadata plus the exact compressed payload. Let `E` denote the
compulsory enclosing frames and `U` the original posting. Candidate
fragments are contiguous whole frames inside the first `E`. Charge
the complete selected width even on partial reuse. On each hit
separately group the remaining left and right intervals. Use `U`
and the lower affordable cap for the call ceiling, and only overlap
with each later `E` for guaranteed byte savings. No changes to
runtime code, disk files, term assignments or existing evidence.

## Controls

Use slot ceilings of 0, 4, 8, 16, 24, 32, 64, 128 and 192 KiB plus
234,717 B, the largest previously certified universal reservation.
For each order and ceiling compare six treatments.

* `whole` holds the exact entry charge while active. Only an entire
  first compulsory span is legal.
* `next` allows any nonempty frame-aligned prefix or suffix of that
  span but must end at the next occurrence of the same key.
* `actual` allows those same fragments and every lifetime.
  It pays the entry's exact charge during its lifetime.
* `epoch` allows the same choices as Actual. It pays the whole
  ceiling during each selected lifetime.
* `prepaid` holds that whole ceiling throughout the workload,
  including periods with no resident fragment. It has the same
  choices and one-slot constraint as Actual.
* `outer` is an optimistic relaxation of Actual permitting arbitrary
  subintervals. Partition charges into bins of at most 1,024 B. For
  each bin take the cheaper endpoint for call capacity and the larger
  endpoint for removable payload. Use mandatory residuals outside the
  first `E` and remaining mandatory volume to lower-bound hit calls.
  Allow saving up to the bin's payload limit or each later overlap
  with `U`, whichever is smaller. No realizability claim.

For each cell maximize saved payload subject to at most 220, and
separately at most 219, total grouped source reads. Compare the
result with a fixed-pressure empty slot. Keep infeasible cases,
unresolved gaps and failures. Report bytes and calls separately.
The objective ignores memory-copy overhead, elapsed time and target
reads. It assumes exact future key order and successful completed
scans. A proof concerns the registered choices and resource bounds.

## Verification and budget

Use a time-ordered dynamic program with an integer call budget.
Compare against exhaustive placement on tiny nonuniform generated
cases. Independently check aggregate schedule scores from anonymous
alternatives. Record interval endpoints only as relative order among
participating occurrences. Do not publish keys, corpus ordinals,
physical offsets or per-frame traces.

Use one low-priority offline process. Only the previously frozen
rank and geometry capture may supply private inputs. Bind it to
`cache.json.gz` SHA-256
`c63f48f67e044854e48e3bfbb5abd8e1ddaad771822032d4c5a53739e2888b61`.
Cap generation at two million directly enumerated fragments per
order, 600 seconds for both orders and 32 MiB of uncompressed public
evidence. Preserve any aborted or censored run. Make no tuning
changes based on transfer results.
