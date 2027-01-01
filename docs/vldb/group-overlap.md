# Embedded grouped joins · engineering handoff

The [previous study](group-routing.md) left query 126 close to the two-second
deadline and four more queries consistently late. The [follow-up results](../../bench/results/embedded-star-groups-03/)
separate time spent decoding output from time spent finding candidates.

## Bound the handoff between counting and decoding

```text
Before     group → fill batch → decode → resume grouping
Immediate  group → transfer ownership → fill next batch
                              ↓
                   one ordered decoder → join before return
Delayed    run first batch inline → try a second reservation → transfer or stay inline
```

In the experimental Rust consumer, a zero-capacity channel transfers a full
batch of IDs and counts. The producer allocates its next batch after a
successful handoff. There is one producer and one consumer. Sending blocks
until the reader accepts the batch. The final join keeps decoding inside the
timed interval. The delayed policy only starts a worker on the second full
batch. A denied second reservation leaves the consumer synchronous, so the
producer never replays an emitted group. Each 1024-item batch reserves 16384
bytes of payload. Thread stacks, allocator overhead, graph pages and dictionary
windows have separate costs. The harness treats unexpected dictionary errors
as fatal. A public streaming API would need error propagation and consumer
cancellation tests before rollout.

The 1643 capacity sweep held parallel decoding fixed and varied the number
of cached endpoint degrees. Four trials each of 126, 151 and 168 completed
5/12 with 1024 slots and 4/12 with 4096. The extra 73728 tracked bytes
did not rescue 151. Retain 1024 for the follow-up experiments.

In 1644 the two modes shared 24 successes. Their total time fell from
9167 to 7035 ms with immediate handoff. Cases 210, 216, 280, 286 and 371
regressed. The 1645 cross panel deliberately includes those five cases
alongside 126 and 168. With three trials per query, synchronous, immediate
and delayed completed 18, 20 and 21 out of 21. On 126 the respective counts
were 0, 2 and 3. On 168 delayed took 942 ms at the median versus 762 ms
for immediate. On 371 delayed was 60% slower than synchronous in the full
panel but faster in the repeat panel. The two asynchronous strategies are
too close in full-panel throughput to declare a stable winner.

## When the shorter list costs more

Query 357 produces only 1205 groups. Its driver enumerated 9181487 fixed
neighbors, while decoding the final IRIs took only milliseconds. An
instrumented diagnostic of the generic iterator changed which side drove
the scan. Streaming a predicate support of size 13789505 instead reduced
page-cache hit operations from 251715960 to 30706950. Reads remained close
at 6303 and 6239 pages respectively. The large change was in operations
over cached data. A cost model based solely on list lengths missed this.

```text
Before   fixed adjacency → recover keys → check free support
Pivot    free support → guard role ordinal → compressed target test
                                      ↓
                          expand only the surviving free ranks
```

The 1646 prototype considers exactly two arms over the same side of an
unbound center. One arm fixes an endpoint. The shorter fixed arm has at
least 65536 keys and the free support has at most twice as many. Its guard
must admit a compiled projection in matching physical orientation. These
are experimental thresholds. Every free support key is unique and ordered.
An absent guard rank rejects it. Otherwise the exact target test decides
membership. Accepted keys retain their original free ordinal. The fixed
arm contributes one and the original leaf reader determines the free
multiplicity. No reordering or deduplication of output is required.

Both fused and chunk use the same operator. Fused polls cancellation on
every candidate. Chunk polls every 32 candidates. Both release the graph
reader after at most 128 candidates and check before result delivery.
The local implementation stays opt-in. Evaluate cancellation latency and
generalization beyond the selected cases before expanding eligibility.

## Regression checks and recovery

In the 1646 cross panel, both new variants finished 357 in all three
attempts. The original timed out three times. All three timed out on 151
and 435. A separate eight-case trace recorded a pivot only on 357. The
repeat panel reran 126, 168, 280, 371 and 486 after the primary comparison.
All variants completed 15/15. For 168, chunk and original changed from
1525 and 735 ms in the full panel to medians of 768 and 786 ms. On 280
the chunk median remained slower at 4.86 vs 3.61 ms. Keep these losses
in the record. The selected subset cannot establish overall reliability.

The local prototype is codex/pivot1646 at ef509bf96, derived from
codex/window1642 at 8b3733074. The consumer experiments are in memo1643,
pipe1644, lazy1645 and pivot1646 under the same analysis root as the
[earlier handoff](embedded-groups-handoff.md). Use the local reproduction
instructions and the published binary hashes to identify builds. The
1646 baseline includes the delayed output consumer. No HTTP or full
WDBench run was performed in this comparison.
