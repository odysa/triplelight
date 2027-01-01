# Embedded grouped joins · follow-up to #832

The [original handoff](embedded-groups-handoff.md) identified an early memory
failure for 168 and slow enumeration for 253. The [new evidence](../../bench/results/embedded-star-groups-02/)
isolates two changes to the local experimental engine. Both remain disabled by default.

```text
Before    scan grouped centers or fall back → emit counts → cache dictionary blocks
1641      check bridge volume and eligibility
          ├─ small reverse expansion → sort bounded keys → count runs × local degrees
          └─ scan grouped centers → memoize constrained degree when eligible
1642      ordered result IDs → up to 64 block runs → ordered IRI callbacks
```

## Why the reverse route works

Let x be the grouping key and y its neighbor across one bridge. If all other
patterns at y are fixed adjacency tests, each passing y contributes one copy
of x for each matching bridge edge. Independent local arms at x contribute
a product L(x). The answer for x is the length of its sorted run times L(x).
Preserve duplicates across different y. Skip zero counts. This argument relies
on the recognized tree shape, set-valued edges and independent variables.

The prototype restricts this route to x without fixed constraints and a
candidate upper bound of 131072 at y. It sums compressed bridge degrees
before collecting keys. The buffer gets at most half the remaining workspace
and at most 65536 IDs. A rejected route can fall back before emitting results.
Sorting costs O(m log m) for m buffered keys and does not check cancellation
at each comparison. A separate optimization caches the full fixed conjunction
and one free degree at y, including zeroes. Its scope is one plan execution.

## Reading the ablations

On seven selected cases with three trials each, original, reverse only,
memoization policy only and combined completed 15, 18, 18 and 21 of 21.
The memoization policy also changes fallback, so its effect cannot be
attributed to cache hits alone. For 168 it took 543 ms at the median versus
728 ms combined. For 253, reverse counting used 46833 keys from 2515
centers to emit 17133 groups. The original timed out in all three trials.
The combined median was 388 ms.

## Dictionary admission and parallel reads

The window accepts nondecreasing IRI batches of at least 64 IDs in a tagged
unified dictionary. Both variants reuse hits and bypass admission on supported
compact RAW misses of at most 4096 encoded bytes. Other blocks fall back and
can be read twice. Serial visits one block at a time. Parallel schedules
windows of up to 64 runs, using workers from eight runs onward. Callbacks
and errors retire in input order. Encoded lookahead is bounded at 256 KiB.
Workers, resident objects and buffers are outside tracked query workspace.

For the 24 common successes the decode consumer took 3163, 2835 and
2157 ms combined for normal, serial and parallel. Total times were 9531,
8994 and 8935 ms. Parallel regressed on 212, 216, 23, 280, 371 and 638.

[Fixed-output diagnostics](../../bench/results/embedded-star-groups-02/fixed126.tsv)
use a 60 s deadline, counters and file output for all 326891 groups in 126.
A fresh process per mode ran three consecutive trials in serial, normal,
parallel order. Median elapsed times were 2068, 2387 and 1983 ms. Parallel
took 3043 ms on its first trial. It read 181.9 MB logically every time,
whereas normal reused blocks and read 147.7 and 151.0 MB on repeat trials.
All three final files matched the audited output. Test partial admission
on repeated working sets before adopting a bypass policy. Charge lookahead
against workspace before making a memory guarantee.

## Local recovery

The local branches codex/route1641 (3f7375bcc) and codex/window1642
(8b3733074) extend codex/stream1640. Each has a sibling evidence directory
under the original analysis root named after the experiment. Its reproduce.md
describes the offline build, independent oracle and timed panels. The local
harness supplies the same graph and guarded-star settings as the prior study,
with TL_GROUP_ROUTE=adaptive. Use TL_IRI_WINDOW=normal, serial or parallel
and GROUP_BATCH=1024 for the dictionary comparison. The public results
change leaves the engine and its defaults untouched.
