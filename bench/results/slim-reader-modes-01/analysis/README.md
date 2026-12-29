# Grouped validation recovers most of the compact reader's COUNT overhead

**Only one of sixteen settings clears the stability screen against stock.**
For COUNT over reopened HTTP on the repeat pass, the combined reader takes
3.31% less query time. Even there, it loses 853 of 2,240 paired calls and
62 of 280 query totals. Keep this reader experimental.

![Eight COUNT and eight Mini settings. The combined reader improves on the previous compact reader in all eight COUNT settings. Only one clears the stock screen.](screen.svg)

[All ratios, timing splits, losses, query sensitivity and process measurements](RESULTS.md)

## Which comparison answers the question?

S uses stock V5. O uses the earlier compact offsets reader. D runs the candidate
binary on those same compact files with scalar validation. H requests a nominal
no-op selector that leaves validation scalar. F folds order and domain checks
together. G adds prefix specialization to F. C changes only endpoint checks.
B combines G and C.

* **Deployment.** O costs 6.49–9.57% more than S on COUNT. B uses 5.53–9.92%
  less time than O and clears the B/O and B/D screens in all eight COUNT settings.
  Five still lose to S. Since the block totals are shared, B/S = (B/O) × (O/S).
  For cold Rust on the first pass, 0.94472 × 1.07622 ≈ 1.01673.
  On reopened Rust repeat, B beats O in every block while losing 1,164
  of 2,240 individual calls.
* **Mechanism.** F/D, G/F and B/C are below one throughout COUNT. Adding C to G
  costs time in five settings. D/O varies from 0.9701 to 1.0259 on COUNT,
  so comparing binaries alone would mix reader and build effects. Timings cannot
  identify instruction counts.
* **Stability.** On Mini, B beats stock in seven settings and clears the screen in none.
  Its cold Rust repeat ratio of 0.97582 becomes 1.00544 when B launches earlier.
  On reopened Rust repeat, the two schedule directions give 0.94063 and 1.05853.
  Even H/D reaches 0.97952 on cold HTTP repeat. On reopened HTTP repeat B loses
  to all three controls.

## Why the aggregate and the tail disagree

Public COUNT label 165 consumes 88.11–99.48% of stock query time across settings.
It occupies the slowest eight ranks in every COUNT arm and setting. The nearest-rank
p99 excludes the top 22 observations. Cold HTTP fresh illustrates the consequence.
Its B/S p99 is 0.67592 while its total-time ratio is 1.00357. Removing 165 from
the arithmetic reverses the B/S direction in four settings. B/D remains below
one for the other 279 queries together in every setting. Their combined
contribution to the B/D improvement is at most 0.45 percentage points.

Mini labels 16 and 22 jointly consume 50.95–92.07% of stock query time.
On cold HTTP repeat, omitting 16 gives 1.00635 and omitting 22 gives 0.95146.
The [additive breakdown](RESULTS.md#how-much-of-the-change-came-from-the-focus-queries)
shows why a lower overall ratio can hide a loss. In that pass the two labels add
0.19 percentage points to B/S while the other 34 remove 0.80 points. Earlier costs
motivated the focus sets. Omissions are descriptive checks only.

## Short jobs benefit from faster startup

Median readiness time falls by 740–766 ms for B versus S on cold launches
and by 60–90 ms on reopen. Lifecycle throughput increases by 9.25–12.01%
and 0.42–2.42%, respectively. Peak process RSS changes by −43.14 to +24.39 MiB.
These short jobs include startup. A long-lived server would amortize it.

## Reading and reproducing the evidence

This same-boot Linux run covers 36 original Mini requests and 280 transformed
COUNT requests from WDBench. Range reuse and optimizer statistics were off.
The 161,792 accepted calls span 512 processes. Grading used independent
solution bags for Mini and integer counts for COUNT. Rust times execution
and owned result traversal. HTTP includes connection and full response drain. Cold means no
image pages observed just before launch. Reopen starts a new process with pages
surviving the prior run. Fresh and repeat are consecutive passes within a process.

The screen requires the geometric mean of eight paired ratios of summed
query times to fall below 0.98 overall and below one in both
leading API splits, both launch-order splits, both mirror directions and all
four mirror-pair deletions. It applies to B/S, B/O and B/D. The eight blocks are
dependent. The 242,688 paired rows reuse clocks. This descriptive screen
supports no population or concurrency claim.

Use the uncompressed, public replay exports. The reader checks alignment, clock
reuse, paired sums, screens and tail ranks. Replaying aggregate clocks alone
cannot verify answers or cache state. Replace `--check` with `--output NEW_DIR`
to regenerate both files. Python 3.12 and 3.14 need only the standard library.

```sh
python3 -IBS -Werror tests.py
python3 -IBS -Werror render.py --summary summary.json --pairs pairs.tsv --check
```
