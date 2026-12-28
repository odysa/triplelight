# Schedule only reads that the current query already needs

**Proposal for testing.** A cheaper primer may expose latency that expensive earlier work happened to hide. The current query could recover some of that latency by overlapping its own compulsory reads. The measurement identifies a useful stress case. It says nothing about when the engine can prove addresses, how much overlap exists, or whether an extra queue is worthwhile.

## Admission before execution

At an immutable, fully bound frontier, consider a bounded batch of exact posting requests. For each, require an already available directory entry proving the request cannot complete without its first compressed block. A negative key, optional branch, speculative traversal, unresolved filter, early exit, mutable snapshot, potential short circuit or unknown address cannot enter. Leave an ineligible batch on the original path. **Never use a prior run's selected pages or any future query to admit work.** The first experiment should count admissible simultaneous requests without issuing any.

Reserve memory for the complete batch before submission, including descriptors, maps from logical requests to shared physical ranges, completion state, retained blocks, scratch space and cancellation cleanup. Count existing cache hits first. Reuse identical physical work without coalescing logical SPARQL occurrences. Release only full requested ranges. Merge adjacent ranges within the same file and snapshot only when the union contains no extra bytes. A page describes geometry here and never authorizes an over-read. Bypass on partial pages, runs longer than two pages, fewer than two ready runs, memory pressure or unavailable queue credits.

Give each read one owner, retain checked compressed bytes until all consumers finish and drain results in original logical order. The original consumer remains responsible for decoding, visibility, multiplicity, path deduplication, errors and cancellation. Stage the first error by logical order, and prevent speculative side effects. Join outstanding work before releasing the snapshot. Test allocation failures and cancellations at each boundary. Reject a version that changes answers, error precedence, resources on cancellation or progress under a tight cap.

## A small exact scheduler with unknown prices

Assume independent ready requests, R coalesced runs, P pages, each run of length one or two. Assign each run unsplit to one of k lanes. Unknown nonnegative prices a and b, at least one positive, charge a per run and b per page. The total serial price is aR + bP. A lane with r runs and p pages has normalized load

    (ar + bp)/(aR + bP).

This is a convex combination of r/R and p/P. Both endpoints can be attained by setting one price to zero. The worst busiest-lane share over all prices is therefore the larger of the peak run share and peak page share. The empty batch has share zero.

For nonempty batches let k be capped at R and H = ceil(R/k). Balanced run counts take floor(R/k) and H, minimizing the peak run count. They also allow the smallest possible peak page count. To see this, consider an integer candidate page limit V ≥ H. A lane with r runs can hold any integer page count from r through min(2r,V). The latter function has nonincreasing discrete increments in r. Moving one run from a larger lane to a lane at least two runs smaller never decreases total page capacity and preserves the limit. Balancing all lanes is thus sufficient to test feasibility. Any feasible count vector has peak at least H, so limits below H can be ignored.

Search V between H and 2H for the first limit with summed capacity at least P. Assign P−R double runs greedily up to each lane's surplus over r. Integer intervals have no gaps. This achieves both minima simultaneously. [runs.py](runs.py) computes the counts in O(k + log R) arithmetic operations using two distinct run counts, then places already ordered requests in O(R + k) space and time. Sorting and proving addresses are additional costs. [tests.py](tests.py) independently enumerates all labelled allocations for 196 small shapes.

* With 17 singles and 14 doubles, two lanes can take (7 singles, 8 doubles) and (10 singles, 6 doubles). They receive 15 and 16 runs, 23 and 22 pages. The worst normalized share is 16/31.
* With one single and seven doubles on three lanes, rounding each average independently predicts a share of 3/8. Two, three and three runs with at most five pages each can hold only 14 of 15 pages. The optimum is 6/15.

This is a narrow scheduling calculation. We make no priority claim for balancing or batching. Its usefulness depends on how often strict request proofs and overlap coexist in compressed graph access. Shared-device contention, cache hits, service variance, issue latency and dependencies lie outside the model.

## Headroom and rejection tests

Let D be the pooled path gain, C the active helper's inner read duration, and h the scheduler share. Against the hypothetical placebo worker alone, serial shortfall is C − D and the necessary hidden fraction for that charge is 1 − D/C. Extra reads compare active worker plus helper against placebo worker alone. The measured placebo **also** had a helper. The untreated baseline remains unmeasured.

The [cost table](RESULTS.md) takes D − hC as a deliberately optimistic stress calculation. It scales a phase containing 45 individual reads, setup and accounting as if it were perfectly partitionable into 31 coalesced runs. The actual workload may contain fewer, larger or serially dependent required ranges. The resulting sub-millisecond margins leave little allowance for overhead. No bound on elapsed time follows.

Before any timed comparison, run a separate instrumented admission audit on fresh workloads. Report eligible queries, opportunities per query, ready single and double runs, earliest proof point, compulsory bytes, logical requests, independent width and refusals by reason. A zero-admission result directly rejects this version for that workload.

If admission exists, freeze the policy and compare the original path, proof bookkeeping alone, exact deduplication alone, adjacent coalescing alone, serial execution of both, fixed two-lane round robin and the same two-lane budget with the scheduler. Hold query order, engine build, memory, cores, queue depth and graph fixed. Include cold and warm single queries, mixed sequences and concurrent requests on embedded Rust and HTTP. Omit the helper and artificial delay. Keep traced work separate from timing. Retain every assignment, answer, failure, timeout, latency tail, memory peak, temporary byte, physical read, contention counter and throughput result. Test unseen queries and a new boot. Reject gains dependent on history labels, extra speculative traffic, changed results, hidden setup, narrower completion or unacceptable warm and tail regressions.
