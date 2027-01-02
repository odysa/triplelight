# Paying for posting storage only after observing reuse

The [previous experiment](../embedded-link-pages-01/) recovered two
WDBench queries by caching longer postings, but mean tracked peak
grew by 64% over a short-only control. On the same 27 connected
trees, a smaller short cache and delayed allocation together improved
completion and throughput while reducing tracked memory. The median
latency and two individual deadline outcomes regressed. Keep this
research path opt-in.

## Five rotations of one build

| Policy | Completed / 135 | Completions/s | Mean peak B | Max peak B | p50 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4,096 ordinary short slots | 95 | 0.81664 | 101,568 | 197,080 | 393.5 |
| 1,024 compact short slots | 95 | 0.81439 | 41,046 | 111,064 | 396.8 |
| Compact short + wide postings | 105 | 0.93081 | 105,876 | 201,176 | 356.3 |
| Compact short + narrow postings | 105 | 0.92501 | 82,817 | 168,408 | 394.5 |
| Compact short + narrow on repeat | 104 | 0.92524 | 55,207 | 168,408 | 403.3 |

Each policy ran on the embedded ID reader over 1,253,567,798 edges,
with 1,024-row batches, a two-second cooperative deadline and 16 MiB
tracked budget per request. Timeouts count against throughput. Peak
means query reservations, excluding reader state, fixed stack storage,
allocator overhead and process memory. See [the ledger](report.txt)
for process RSS, individual results and paired outcomes. No spill
was reported. File caches were uncontrolled.

**Where the gains came from.** The smaller short-only configuration
reduced mean peak without changing the total number of completions.
Adding wide postings to it recovered ten attempts, all five passes
each of 137 and 138. Narrowing then saved 32,768 bytes on each of
95 requests with identical completion states. Delaying allocation
saved a further 57,344 bytes on 65 requests. It lost one completion
on 357 compared with eager narrow allocation.

Against the original short table, the delayed policy gained 11
completions and lost two (126 and 357). Throughput rose 13.3% and
mean peak fell 45.6%. The median time ratio among 93 common successes
was 0.99947. Among common timeouts the median delivered-row ratio
was 0.94312. The overall p50 rose 2.5% and p95/p99 stayed at the
deadline. These are selected queries with repeated measurements.
The results give no estimate of corpus-wide speedup.

## What changes in the reader

The short table and long pool are query-local. The delayed policy
tracks eight hashed samples of keys with completed point walks and
one list of length 5–256. A full-key repeat in a sample slot prompts
one attempt to reserve a 512-entry directory and an 8,192-ID pool.
A collision can delay admission. It cannot supply an answer. Failure
to reserve disables long caching for the rest of that query.

The triggering walk has already emitted its results. A later walk
can publish a list only after consuming all ranks and completing the
point search. A 32-bit cell stores two tag bits and 30 payload bits.
The reader requires an exact round trip to the original ID before
advancing its contiguous prefix. Unrepresentable IDs leave a gap,
so the list cannot be published. Replay requires a reservation for
the original workspace. Keys and capacities expire together before
a pool wrap.

## Earlier static split

Before changing the code we used the prior executable to replace
3,840 of its 4,096 short slots with a wide 88 KiB pool. Completions
rose from 57 to 63 of 81 and throughput from 0.81211 to 0.91582/s.
Mean peak barely changed (101,576 to 101,552 bytes). Six requests
used 17,088 more bytes each, 51 saved 2,048 and 24 were unchanged.
Median common-success time rose 2.46%. Median delivered rows on
common timeouts fell 12.75%. Keeping all short slots and adding the
same pool finished 63 at 0.91429/s and 166,405 bytes mean peak.
See the [static plan](share/plan.md), [five-arm plan](demand/plan.md)
and [replay guide](reproduce.md).
