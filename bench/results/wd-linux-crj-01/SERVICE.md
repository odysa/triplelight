# WDBench service cost on 1,253,567,798 triples

**The saturated CRJ sweep verified the same 1,236 queries as the stock candidate. It recorded 3.34% more verified queries per driver second in Rust and 4.12% more over HTTP. Verified native p95 latency rose on both interfaces.**

M is the earlier stock baseline at #752. N and S use the candidate binary with default settings and opt-in saturated CRJ respectively. N to S measures the policy change. Isolating saturation requires an ordinary meeting control. M to S includes source drift.

All six full sweeps attempted 2,658 queries each. The same 1,252 completed in each sweep. Of those, 1,236 matched strict references and 16 lacked a registered verdict. [Independent secondary checks](secondary/NOTE.md) agreed on those 16 in all six sweeps. The other 1,406 did not complete. Two of the 1,249 primary references exceed the 100,000-row cap. We used observed times without imputing missing clocks.

## Where the seconds go

Native sums include only the 1,236 common matches. Embedded Rust IDs measure parsing through result visits. Loopback HTTP measures the request through the capped response read. Request wall sums include all 2,658 attempts. Driver time includes the intervals between requests.

| API | Arm | Native sum (s) | Request wall sum (s) | Driver (s) | Attempts/s | Verified/s, driver | Verified/s, outer |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust IDs | M | 398.81 | 2934.25 | 3029.27 | 0.877 | 0.40802 | 0.40800 |
| Rust IDs | N | 392.21 | 2842.45 | 2936.63 | 0.905 | 0.42089 | 0.42088 |
| Rust IDs | S | 350.86 | 2746.67 | 2841.72 | 0.935 | 0.43495 | 0.43493 |
| HTTP | M | 352.21 | 2463.61 | 3266.32 | 0.814 | 0.37841 | 0.37839 |
| HTTP | N | 361.18 | 2492.67 | 3295.40 | 0.807 | 0.37507 | 0.37505 |
| HTTP | S | 319.74 | 2364.48 | 3165.05 | 0.840 | 0.39052 | 0.39050 |

For N to S, ratios of native sums favor S by 1.118× on IDs and 1.130× on HTTP. Against M, S achieved 1.137× and 1.102× on native sums, while verified driver throughput rose 6.60% and 3.20%. The outer interval encloses the driver and changes the rates only slightly.

**More than half the driver-time difference came from incomplete queries.** The following accounting uses N minus S in seconds. Positive values favor S. The residual is driver time outside individual request clocks.

| API | Matched wall | Unverified wall | Incomplete wall | Residual | Total driver |
|---|---:|---:|---:|---:|---:|
| Rust IDs | +42.32 | -0.11 | +53.57 | -0.87 | +94.91 |
| HTTP | +41.44 | -0.18 | +86.93 | +2.16 | +130.35 |

One HTTP timeout became a byte-cap abort. On IDs, a timeout became a row-cap refusal and a memory refusal became a timeout. None produced another verified result.

The [transition table](RESULTS.md#all-transitions-between-outcomes) separates
changed outcomes from differences within one outcome. For N to S, unchanged
outcomes saved 50.38 s in Rust and 70.28 s over HTTP. Changed outcomes saved
45.40 s and 57.92 s respectively. The driver intervals also include overhead
outside the individual clocks. The joint HTTP native-clock comparison excludes
any case that lost its clock on either side.

## Latency and memory

Each percentile is the nearest rank in its own population. The peak is the largest per-process cgroup peak during the sweep, including file pages.

| API | Arm | Matched native p95 (ms) | All-request p95 (s) | All-request p99 (s) | Memory refusals | Timeouts | Peak (GiB) |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust IDs | M | 779.3 | 3.711 | 16.882 | 752 | 6 | 12.00 |
| Rust IDs | N | 758.1 | 3.671 | 16.733 | 753 | 5 | 12.00 |
| Rust IDs | S | 763.6 | 3.621 | 16.828 | 752 | 5 | 12.00 |
| HTTP | M | 610.5 | 3.233 | 13.127 | 754 | 3 | 8.82 |
| HTTP | N | 586.7 | 3.256 | 13.494 | 752 | 5 | 8.78 |
| HTTP | S | 601.5 | 3.199 | 11.974 | 752 | 4 | 8.54 |

From N to S, matched p95 rose 0.72% on IDs and 2.51% on HTTP even as all-attempt wall p95 fell. All-attempt p99 rose on IDs and fell over HTTP. For S, only 18 of the slowest 133 ID attempts and 14 of the slowest 133 HTTP attempts completed. The query budget was 1 GiB. All ID sweeps reached the 12 GiB cgroup limit. No sweep recorded a cgroup out-of-memory kill. Memory refusals alone consumed 29.2–35.4% of request wall time.

## Restarts and cache state

Every HTTP abort at the 32 MiB response cap lacked a native clock and triggered a restart. M and N each had 530 aborts and 2,128 clocks. S had 531 aborts and 2,127 clocks. Aborts consumed 38.7–40.6% of HTTP request wall time. HTTP segments had a median of four attempts and 97 single-attempt segments in every sweep. Each Rust sweep stayed in one process with all native clocks available.

On S, HTTP used 382.19 fewer seconds inside requests than Rust IDs but took 323.32 more seconds for the full sweep. Driver time outside request clocks totaled 801–803 seconds over HTTP versus 94–95 seconds on IDs. This difference includes other driver work, so it cannot isolate restart cost. Different process lifetimes also complicate comparisons of memory peaks.

Each sweep began with zero measured resident pages for the six store files. Startup checks, requests and replacements could warm them. The protocol provides no per-query cold or warm guarantee. One client used four Rayon threads, a 60 s timeout and fixed corpus order. IDs ran M–S–N and HTTP N–S–M. One pass per configuration supports descriptive comparisons only.
