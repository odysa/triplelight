# Registered arbitrary-placement and prefix-budget audit

The [lifetime transfer](packed-lifetime-evaluation.md) left a 3,447 B
gap between a guaranteed edge placement and a relaxed arbitrary
placement at the 128 KiB slot ceiling and 219-call budget in corpus
order. The reversed-order gap was 8,742 B. The best known corpus
schedule can temporarily run two calls over the no-resident bound.
Both physical workloads have been seen. This is a proof search
on those same instances.

## Question

Keep the exact 170 complete scans, same order and reverse, one
non-overlapping slot and 176 B metadata. Prepay the actual width
only during the lifetime. Attempt to bound the maximum total
**guaranteed** savings when the first request can retain any nonempty
contiguous interval of complete frames in its compulsory span.
Continue to count each scan on its full posting with the least
affordable cap and credit only overlaps with compulsory demand.

Use two constraints. Both require at most 219 calls at completion.
The second also requires that accumulated call charges never exceed
the no-resident calls through each completed request. Allow offsets
already earned by earlier calls. Enforce the condition inside each
lifetime. Both searches have full knowledge of the future. A prefix
constraint alone confers no online implementability.

## Enumeration and bounds

Reproduce the edge choices first, including maximum cumulative
call excess inside the lifetime. Use them as a lower bound. Search
boxes of legal start and end ranks for arbitrary intervals. A box
may use its least possible charge and its union of potentially
resident frames to lower-bound each scan's call count. Bound
removable bytes separately by the maximum legal payload.

Discard a box when a feasible interval dominates its bounds or
when disjoint relaxed alternatives before and after it cannot
improve the incumbent. Retain a compressed upper frontier for
globally discarded boxes. Independently meet each unresolved
alternative with the prior placement relaxation. Use conservative
upper scores if any uncertainty remains.

Freeze the solver before replay. Compare it with exhaustive small
nonuniform placements, including clipped hits and adverse request
prefixes. Keep reversals, all gaps, all censored endpoints, failure
states and the case in which positive future savings would pay for a
present overrun. Reconstruct the winning claims independently.

## Scope and controls

Use only the previously verified private receipts. Bind to the
prior archive SHA-256
`5d68b89df824c57eb8956ed1840aa72813e15bc558063fa054d6ee5e6d057934`.
Use one low-priority local Python process. Cap search after 500,000
visited boxes per order, in addition to the original edge controls.
Cap the complete transfer at 600 seconds and public output at
32 MiB uncompressed. Preserve unfinished subtrees as unresolved work,
including the previous relaxation for each affected endpoint.
Keep private physical coordinates, keys and corpus ordinals out
of the public certificate. No store reads, production changes or
timing claims.
