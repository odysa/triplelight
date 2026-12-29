# Can validation recover the query cost of smaller directories?

Loading less metadata helped short jobs on a billion-triple Wikidata image. In the [earlier study](../slim-wd-queries-01/), the compact directory also made queries slower in 15 of 16 settings. Here the image stays fixed between reader variants. Grouping the checks by common key prefix recovered most of the COUNT overhead. **Only one setting cleared the stability screen against stock V5.**

![Per-setting query time for the combined reader against three controls](analysis/screen.svg)

## Experiment

On one Linux boot, eight balanced blocks per suite crossed two APIs, two launch states, two passes and eight treatments. The Rust API consumed owned terms. HTTP included response drain. The cold check established zero image residency before launch. Each reopen retained surviving pages. Fresh and repeat ran within one process. These observations share state.

| Quantity | Result |
|---|---|
| Graph | 1,253,567,798 mapped Wikidata triples |
| Workload | 280 rewritten COUNT requests and 36 original SELECT requests |
| Accepted calls | 161,792 of 161,792 across 512 workers, with no timeout |
| Combined vs previous compact reader | Lower total query time in 15/16 settings, including all eight COUNT settings |
| Combined vs stock | Lower total query time in 10/16 settings, with a stable reduction only on reopened HTTP COUNT repeat |
| Median time to readiness vs stock | 740–766 ms shorter on cold launch and 60–90 ms shorter on reopen |
| Throughput including startup vs stock | Up 9.25–12.01% cold and 0.42–2.42% on reopen |

The primary time ratio uses the geometric mean of eight paired block ratios. One COUNT label accounts for 88–99% of stock time yet falls outside p99. The one stable win still includes 853 slower calls out of 2,240. Both launch direction and a nominal no-op affected some estimates. These short jobs do not measure saturated throughput, long-lived services or coverage of the complete WDBench corpus.

## What was measured?

The [acquisition record](acquisition/) reconstructs all service assignments, result commitments, cache observations and clocks. The [analysis](analysis/RESULTS.md) reports each contrast, including losses, the sham selector, launch order, tails and sensitivity to individual queries. It reuses observations across 242,688 pairs.

The [source record](source/) distinguishes the historical experimental reader from the later guarded version described in [the persistence guide](../../../docs/persistence.md#experimental-compact-v5-directories). The latter restricts direct packed reads to frames where both fences prove a common key pair and ID domain. This study provides **no latency estimate for that revision**. The writer and the additional reader strategies remain opt-in. Archived qualification includes a known W3C decimal failure.

## Verify the release

Run from this directory in a checkout that includes the two earlier packets [slim-directories-01](../slim-directories-01/) and [slim-wd-queries-01](../slim-wd-queries-01/).

```sh
shasum -a 256 -c SHA256SUMS
PYTHON=python3.12 bash verify.sh
```

The script needs the standard library and temporary space for the reconstructed summary and paired table. It checks those exports against both report files, verifies source inventories and runs the mutation tests. Python 3.14 works too. Public replay checks the released evidence. Independent reproduction of the original answers, launches and cache observations requires the restricted inputs described in the component guides.
