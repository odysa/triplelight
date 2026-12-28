# Limiting speculative work in paid-pivot chains

A query can spend time on an alternative join, abandon it and then pay for the regular plan. This WDBench follow-up asks how early that first attempt can stop while preserving verified answers.

**Cutting the work limit from 67,108,864 (G) to 65,536 (C) retained every verified G answer in this panel.** For three deliberately selected regressions on each interface, all six paired median G/C time ratios exceeded 3. The same six median C/stock ratios remained above 1. The shorter attempt still cost time relative to stock on these cases.

This is a targeted, single-boot experiment. Selection used earlier results. The measured build and controls stayed experimental. The [earlier full-corpus study](../wdbench-guard-coverage-01/README.md) has a separate denominator. The figures here cannot estimate gains across all WDBench queries or establish a safe default.

## Four policies

Both executables came from one test build based on #766 (`9591f5626`) with a second paid-pivot preset and collection support. Each interface reused its executable for every policy.

| Arm | Requested policy | Paid work ceiling |
|---|---|---:|
| N | Stock | Disabled |
| H | Combined controls with paid-pivot selection disabled | Disabled |
| G | Combined controls with the original paid-pivot preset | 67,108,864 |
| C | Combined controls with the shorter preset | 65,536 |

[Controls](controls.json) gives the requested environment. C changes both paid-pivot selectors together. G, H and C retain path reducers and the other combined controls. At the work limit the attempted chain emits no staged rows. The executor can still obtain a final answer through fallback. The shorter preset cuts the maximum speculative work by a factor of 1,024. This is an internal work count, with no direct conversion to time or edge visits.

## Coverage and failures

The guard checks, traced diagnostic, untraced screen and four repeat blocks recorded 240, 664, 664 and 1,056 assignments respectively, for **2,624 across 56 sessions**. The same 83 requests ran in the diagnostic and screen. They include prior paid attempts, matched controls and previous gains. The repeats used the 33 prespecified reference obligations. Smaller panels reuse requests. Only the repeats contribute to paired timing estimates.

[Outcomes](outcomes.tsv) gives each API separately. The following counts agree across embedded Rust IDs and loopback HTTP. Each line represents one interface.

| Arm | Screen match | Unverified | Memory refusal | Output limit | Repeated matches | Repeated refusals |
|---|---:|---:|---:|---:|---:|---:|
| N | 22 | 14 | 19 | 28 | 88 | 44 |
| H | 31 | 14 | 8 | 30 | 124 | 8 |
| G | 33 | 14 | 6 | 30 | 132 | 0 |
| C | 33 | 14 | 6 | 30 | 132 | 0 |

Each screen row covers 83 assignments. Each repeat row covers 132 calls, including all reference failures. The output limit combines row and byte caps. All repeated refusals were query memory limits. There were no timeouts, other errors or observed reference mismatches. The holder checked membership within each API. C and G shared 33 screen matches and 132 repeat matches. The fourteen unverified responses earned no credit.

A match requires a complete response and equality of the frozen V3 count and canonical typed multiset digest, including multiplicities and isolated blank-node handling. V3 combines Jena and other sources. No fresh Jena run took place. Exact saturation exposes success to anyone who knows an eligible obligation. The tables omit request identifiers, source partitions, detailed transitions and links to prior outcomes. They provide no anonymity guarantee.

## Registered comparison

For each selected request and API, divide the original policy's request clock by the shorter policy's clock within each block. Sort the four exact ratios and average the middle two. The primary statistic was the minimum of these six medians. Any incomplete target pairing would withhold that result. The holder verified all 24 G/C pairs and retained the exact minimum privately.

[Checks](checks.tsv) publishes a coarse lower bound. Three of three medians exceeded 3 on each API. The reporting threshold of 3 was chosen after collection. The registered decision boundary was 1. All six corresponding C/N medians and all six C/H medians exceeded 1. H saved time on these selected requests but failed to match all repeat obligations.

## Additional descriptive comparisons

[Blocks](blocks.tsv) gives four separate blocks per API. The first four measures are geometric means of within-block clock ratios. The target group contains three requests. The other group contains the remaining thirty. The final measure is the ratio of summed G and C clocks on all 33. The ID worker clock and the HTTP request clock remain separate. Every ratio is stored as an integer in units of 0.0001, rounded to nearest with ties upward.

The table shows medians over the four **rounded block aggregates**. These summaries answer a different question from the registered minimum across individual medians.

| API | Target G/C | Target C/N | Target C/H | Other G/C | All 33, sum G/C |
|---|---:|---:|---:|---:|---:|
| IDs | 19.72215 | 1.26985 | 1.19395 | 1.13915 | 1.52605 |
| HTTP | 7.17005 | 1.14230 | 1.13815 | 1.09920 | 1.49305 |

The concentration of savings matters. For each API in each block, the three selected requests contributed **over 80%** of the reduction in summed G minus C clocks. Removing any one request from the full 33 still left a positive saving in every block. Both checks are retrospective and use exact times held privately.

The other thirty requests include regressions. By the same four-pair median rule, C was slower on **14 of 30 IDs** and **9 of 30 HTTP** requests. A restricted check found that one omission could reverse the summed advantage within this smaller group in at least one block on each API. Individual blocks also differed. For example, the third target C/N geometric mean fell below 1 on both interfaces even though all six individual C/N medians exceeded 1. Four blocks on one boot do not establish steady-state behavior.

## Mechanism and conditions

Only the diagnostic used plan tracing. G, H and C also wrote a temporary dispatch log then. The holder checked all worker starts, including restarts, and compared admitted chains, work prefixes, cutoff and rollback with historical observations. The diagnostic work counters are aggregate floors in units of 100,000. Under each API, G charged at least 1,237,400,000 units and C charged fewer than 2,300,000. The ratio exceeds 538. These figures exclude fallback work. The untraced requests have no measured speculative-work counter.

The Linux x86-64 host ran one client with eight CPUs in its affinity set and four Rayon threads. The snapshot held 1,253,567,798 triples. Every session started with zero observed resident pages across six files. Requests could warm later requests in the session. The budgets were 6 GiB cache, 1 GiB query memory, a 12 GiB worker cgroup, a 13 GiB parent and zero swap. The worker limit was reached in eight ID sessions. No worker reported a cgroup OOM event or kill. Charged memory includes file pages. The startup allowance was 300 seconds. Requests had 60 seconds plus two seconds of grace and limits of 100,000 rows and 32 MiB.

Repeat policy order was NGCH, GHNC, HCGN, CNHG on IDs and HCGN, CNHG, NGCH, GHNC on HTTP. Each policy occupied each position once on each interface. Every policy received the same request order within a block. The clock ratios describe this particular load and order.

## Replay

Use Python 3.12 and its standard library. Compare the manifest digest with an independently retained copy before checking the files.

```sh
shasum -a 256 SHA256SUMS
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror replay.py --emit | cmp - summary.json
python3.12 -IBS -Werror test_replay.py -v
```

Public replay verifies the controls, denominators, aggregate consistency, work bound and descriptive medians. [The summary](summary.json) is regenerated from the four inputs. The counts in [checks.tsv](checks.tsv) are holder attestations. Reproducing membership, answer grading, intervention checks, exact target medians and omission tests requires restricted records. A synthetic test shows how identical pooled aggregates can have different individual minima.
