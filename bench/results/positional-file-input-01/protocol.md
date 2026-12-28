# Positional file input on macOS

We observed an earlier redirected-input failure. This test measures the cost of resolving it. Keep the original 72-case diagnosis separate.

The panel fixes one source, a verified six-file snapshot from the independent path build and two release executables. Stock and candidate share the #768 source revision and compiler flags. The reader patch is byte-for-byte the patch staged on #769. The workload is 9,207,080 triples, four orders, external parse and a 1,024 MiB advisory limit on one Mac boot. Read and hash the input immediately before each attempt. It is a pre-read workload. File residency is not established.

Use 1, 2 and 4 workers. At each count, balance all positions and adjacent transitions over four orders of the full factorial. A and B are path builds on stock and candidate. C and D are redirected regular files on candidate and stock respectively. Measure from worker launch to process exit. Exclude input hashing and verification. Include sampling overhead. Time out at 180 seconds. Preserve the exact reason for any skipped job and retain the 48-job denominator, including failed builds.

Require both structural verification and exact equality to all six files in the verified path build. Report successful, structurally verified yet different, rejected, interrupted and unissued outcomes separately. Keep failed data. Dispose only of explicitly identical re-creations. A successful build of different content is not a timing win.

The primary comparison is B/A at two workers on paired wall time. Also report B/A and C/B per worker count, all four individual ratios, the geometric mean, maximum, every omission, regressions and the result of comparing C/D only where both full cells match. Withhold paired ratios on incomplete four-block cells. For complete cells report median wall time, pooled verified triples/s, maximum resident bytes, sampled workspace peaks and storage bytes per distinct triple. No significance inference from these fixed rows. Keep separately named cells and clocks independent.

The sampling thread polls at approximately 25 ms, with any walk time added. Count regular-file sizes and allocated blocks under the fresh build directory, excluding controller logs. Also report the peak with final basenames excluded as a separate proxy for scratch. This can count staging copies with other names and misses unlinked files and brief peaks. The resource monitor stops below 8 GiB free, and the next job requires an extra 950 MiB above that floor.
