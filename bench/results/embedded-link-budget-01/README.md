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

## Reusing the result of a guarded probe

Query 168 joins population values (P1082) across country membership
(P17) to organizations (P463), with a country type test (P31). If
the country is the probe key, the single free posting is reusable
only together with the guard outcome. For a fixed snapshot and plan,
a matching fixed triple contributes exactly one choice. A failed
guard contributes zero. The cache stores a proved miss or a complete
free list. Replay restores the original list positions and unit
widths for the satisfied guards. The ordinary product retains every
driver multiplicity. Multiple free lists stay ineligible.

Forcing this direction and enabling delayed narrow storage completed
168 on all four attempts (median 1.794 s for 16,893,224 bindings).
Neither forcing the direction alone nor adding short guarded entries
completed it once. Peak tracked memory rose from 50,752 to 391,580
bytes. The relaxed controls took 47.17 s in the original direction,
23.28 s reversed, 23.31 s reversed with short entries and 1.80 s
reversed with the delayed pool. These are individual observations.

**The same forced reversal lost every timed attempt on 167 and 212.**
In a relaxed pass 167 rose from 0.202 s to 76.70 s and 212 from
0.737 s to 3.53 s with the delayed pool. All twelve relaxed
answers match the independent counts and the respective multiset
digests across directions. See [the four-arm report](guard/report.txt).

## Selecting a direction

The [final panel](route/plan.md) considered reversal only for
unordered projected joins with one free list plus fixed guards
on the driver (excluding the bridge), exactly one unconstrained
list opposite, at least 1 MiB available and a smallest fixed
predicate/term prefix count in [2, 512]. That count bounds the
number of possible successful probe keys after reversal. It does
not bound rejected probes, hash collisions, list lengths or
workspace. The cutoffs are heuristics chosen on this workload.

| Final binary | Completed / 81 | Completions/s | Mean peak B | Max peak B | p50 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4,096 ordinary short slots | 58 | 0.83321 | 101,576 | 197,080 | 381.1 |
| Compact short + narrow on repeat | 62 | 0.89954 | 55,207 | 168,408 | 364.5 |
| Add guarded reuse and selective reversal | 63 | 0.92790 | 67,830 | 391,580 | 386.2 |

All attempts on 167 and 212 finished. Query 168 finished only
once in three attempts, after 1.956 s. The other two stopped at
16,526,304 and 16,391,136 bindings. Its 4/4 result on forced
reversal did not carry over. The routed version lost one completion
on 126 versus the original short table, gained six elsewhere and
nearly doubled maximum tracked peak. It also lost a 138 versus
the delayed policy and gained a 137 and a 168. These differences
near the cutoff do not establish a reliable throughput advantage
over the delayed policy. A production rule still needs validation
on unseen workloads and an explicit workspace admission guard.

An [independent HDT join](lexical/oracle.cpp) reconstructed all
16,893,224 rows of 168 from 435,402 distinct contributing subjects.
The [sorted comparison](lexical/matching.log) matched every binding,
including repeated rows, signed decimal lexical forms and blank
nodes. This audit is outside the timings. The results here concern
embedded ID bindings on 27 selected queries from 2,658. They do
not establish HTTP performance, total process memory savings or
storage and ingestion gains.

## Negative follow-up on output cost

We specialized the product loop for a single varying logical axis
with at least five ranks. Multiple logical axes reading the same
list still need independent carry positions. Both arms of this
[11-query pilot](linear/plan.md) used the selective route. The first
four passes had a launch-order bug. The fourth repeated the third
instead of alternating. We kept the [original observations](linear/first-four.txt)
and added two reversed passes to balance first position for each
query. This correction cannot remove temporal drift.

Across [all six passes](linear/report.txt) both loops finished 168
six times. Its median fell from 1.776 to 1.660 s. Yet the specialized
loop lost one completion each on 137 and 138. Overall completions
fell from 35 to 33 of 66 and throughput from 0.33234 to 0.31503/s.
Mean peak was unchanged. This trial does not justify a default.
