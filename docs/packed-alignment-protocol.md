# Register exact grouping around one retained interval

The [native probe](packed-acquire-evaluation.md) kept ordinary
greedy group boundaries. Its scalar direct control incurred 59
additional submissions at acquisition. Its positional vector arm
used 113 descriptors. Can another legal partition with the same
minimum call count reduce descriptor traffic? Is vector support
ever necessary after realignment?

## Scope

Use one sorted span of nonempty frames, a fixed cap at least as
large as each frame and a retained interval of complete frames.
The three logical regions left temporary, held and right temporary
use separate destination slices in that order. A call must cover a
contiguous sequence of frames in order. It crosses zero, one or two
boundaries. A scalar submission to one contiguous slice consumes
zero vector descriptors. A vector submission to two or three
slices consumes two or three descriptors. No overlap, overread,
reissue, partial returns, retries, future reuse assumptions or
persistent allocator changes. Count nominal submissions.

1. Verify the proposed six-count formula for the least descriptor
   count under the minimum number of grouped reads. Check one
   additional permitted read too. Keep forward and reverse greedy
   groupings, their best and the exact scalar direct call floor.
2. Compare with explicit partition enumeration on all sequences of
   one through six frames at integer widths one through three, every
   cap from maximum frame width through the sum, and every nonempty
   held interval. If needed share identical subproblems, with no
   sampling. Include adversarial cases for crossing both boundaries,
   separately feasible cuts which conflict, mixed short and long
   frames, and a scalar optimum missed by both greedy orientations.
3. Transfer to all 48 openings in the exact native receipt. Compute
   the alignment alternatives offline, leaving measured rows intact.
4. Use the exact paid-history archive including the no-gate matched
   controls. The 54,870 successful fills reduce to 5,684 distinct
   quotes indexed by order, history size, request, offer bytes, fill
   and reuse prices. Validate these on the frozen sparse geometry.
   Resolve any width tie by the original choice of earlier start.
   Check the same opening at full posting `U` and compulsory envelope
   `E` with the original upper-demand funded group cap. At both
   endpoints use the same call budget `N(U)`, also reporting the
   best grouping at the minimum calls for each endpoint. Determine
   bounds for every intervening contiguous demand containing `E`.
   Retain weighted counts and deduplicated quote totals separately.

Distinguish an absolute minimum number of descriptors from the minimum
number of affected calls and from segmentation at fixed greedy cuts.
An additional call is a sensitivity control only. Do not adjust
policy choices or credits. Keep every negative and state where interval
geometry does not determine actual execution.

## Verification

Use a second solver based on furthest coverage for each descriptor
budget up to four. It cannot invoke the six-count selector. On the
frozen transfer also compute independent reverse counts and validate
every proposed physical partition. Public evidence is anonymous
integer counters without keys, offsets or requests outside the prior
anonymous ordering. Original case geometry remains private.

Inputs are already known and are not held out. Pin solver source
before the geometry transfer. Use one low-priority process, 600
seconds for the immutable transfer and at most 32 MiB before compression.
Keep failures. No store or VM access and no new native build.

* Native archive SHA-256 `f82cf25646bf80ba20dd0ad7973a2d5018ce14db72c3600f963175d58686db32`
* History archive SHA-256 `67ff921ff0ff1185101109645965f86ea8275eddba05986d21d70e7790882f7e`
