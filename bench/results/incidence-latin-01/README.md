# Shared storage and weighted joins on bounded incoming stars

**Weighted selection reduced total query time within each store. With the same weighted policy, SEG lost every four-call page comparison to V5.** SEG won the repeat total and the startup-inclusive lifetime comparison in all three interfaces. Startup, first use and subsequent reuse charge for different work.

This Linux study fills the V5 weighted cell missing from the [previous study](../factor-pages-cross-01/README.md). One experimental executable per interface served all four arms. See `incidence-latin-tools-01` for sources and acquisition methods.

| Store | Suffix policy | Weighted policy | Logical bytes including dictionary |
|---|---|---|---:|
| V5, four numeric orders | VS | VW | 26,451,598,094 |
| SEG, one shared relation per predicate | SS | SW | 11,090,626,964 |

Both images cover 1,253,567,798 triples. V5 has 23,365,420,672 numeric bytes and a 170-byte manifest. SEG has 8,004,449,712 numeric bytes including metadata. Each includes a 3,086,177,252-byte dictionary. The layout contrast includes implementation, lookup and caching differences.

## What changed

Each cell gives **Rust IDs / Rust owned / loopback HTTP**. Lower favors the numerator. The primary clock sums all four API durations over 52 workers per arm and interface. First-call ratios use 52 calls per side and repeats use the next 156 calls. Bundle ratios divide the sums over all 208 calls per side.

| Contrast | First | Three repeats | First + three | Median page ratio, first + three | Pages won of 13 |
|---|---|---|---|---|---|
| VW/VS | .840 / .866 / .881 | .526 / .548 / .540 | .672 / .701 / .694 | 1.286 / 1.318 / 1.379 | 6 / 6 / 6 |
| SW/SS | .869 / .869 / .861 | .080 / .077 / .096 | .643 / .647 / .638 | .858 / .870 / .863 | 12 / 13 / 13 |
| SS/VS | 3.456 / 3.324 / 3.449 | 1.205 / 1.199 / 1.170 | 2.251 / 2.219 / 2.200 | 3.775 / 3.475 / 3.308 | 0 / 0 / 0 |
| SW/VW | 3.577 / 3.337 / 3.373 | .184 / .169 / .209 | 2.156 / 2.048 / 2.024 | 2.168 / 2.096 / 2.127 | 0 / 0 / 0 |

For example, SW/VW on HTTP gives 21.1811 s / 10.4662 s. A page ratio instead pools four blocks of just that page. The median is the seventh of 13 such ratios. [Effects](effects.tsv) retains ties, losses, worst pages and interactions. For each clock it reports `(SW/SS)/(VW/VS)` and `SW − SS − VW + VS` from the four summed durations. The multiplicative interaction is .958 / .923 / .920 for the bundle and .153 / .141 / .178 for repeats. The repeat benefit of weighted selection was proportionally larger on SEG.

### Where the totals mislead

- VW beat VS on five interior pages and the /155 head. It lost on the /158 head, all four tails and both past-end offsets in all three interfaces. The /158 head was worst with four-call ratios of 9.844 / 6.101 / 5.645. VW won just three pages on repeats. On that head, IDs repeat totals rose from 1.761 to 173.134 ms.
- The /155 interior pages 1 and 10 alone saved 6.073 / 5.962 / 6.261 s on V5, more than the complete panel's 4.607 / 4.280 / 4.616 s savings. **Post hoc sensitivity** on the complementary eleven pages gives VW/VS of 1.249 / 1.270 / 1.252 and SW/SS of .821 / .818 / .808. The primary comparison retains all 13 pages. On all seven /158 pages VW/VS was 1.232 / 1.247 / 1.213.
- SW lost the IDs bundle on the /155 head to SS, ratio 1.066. Against VW it lost every first-call page. SW won 13 / 12 / 12 repeat comparisons. The owned and HTTP repeat exceptions were the /155 head. Even the most favorable block-aggregate SW/VW four-call ratio was 1.964.
- A low pooled median can coexist with a severe tail. HTTP over 208 calls gives **SW vs VW** p50 of 7.403 vs 34.717 ms, p95 of 457.662 vs 139.207 ms and p99 of 485.436 vs 191.095 ms. Serial API rates were 9.82 vs 19.87 calls/s. [Latency](latency.tsv) also separates first and repeat distributions. Quantiles use rank `ceil(n × p)`. First-call p99 is the maximum. Rates divide call count by API seconds and exclude concurrency, startup and idle time.

### What the clock includes

| Weighted arm | First, s | Repeats, s | Startup, s | Worker, s | Max RSS, decimal MB |
|---|---|---|---|---|---|
| IDs VW | 5.479 | 3.950 | 114.444 | 125.450 | 1,260.4 |
| IDs SW | 19.597 | .727 | 22.452 | 44.109 | 404.7 |
| Owned VW | 5.943 | 4.079 | 115.044 | 126.256 | 1,260.3 |
| Owned SW | 19.832 | .688 | 22.827 | 44.307 | 404.5 |
| HTTP VW | 6.003 | 4.463 | 115.352 | 126.310 | 1,272.4 |
| HTTP SW | 20.250 | .931 | 23.787 | 45.243 | 412.4 |

[Totals](totals.tsv) includes both suffix arms, transport clocks, cache preparation and peak scratch. Each duration sums 52 launches. Startup runs from launch to readiness, including the server count probe. Worker lifetime includes startup, requests, driver gaps, probes and shutdown. Elapsed includes pre-launch cache preparation. Native API clocks cover the query through row visitation before JSON export. HTTP includes a fresh connection and POST through complete bounded response. Driver wall includes transport and framing. In [timed.tsv](timed.tsv), each `step` spans the gap from readiness or the prior exchange end through the next exchange end.

[Observed prefixes](prefix.tsv) give cumulative API time and startup plus cumulative steps through each exchange, excluding teardown. SW/VW never crossed below one on the API clock. It stayed below one from the first exchange on the launch clock. A dash means no sustained observed lead through four. SW/VS changes both factors. There is no fifth observation or extrapolation.

The worker's Linux `read_bytes` counters at readiness summed to about 43.91 GB for VW and 7.25 GB for SW per interface. From readiness to the final sample they grew by 0.756 and 2.552 GB respectively. These process snapshots suggest that more of SEG's I/O occurs after readiness. They cannot isolate graph reads, CPU work or device latency. RSS is the largest reported OS worker peak per cell. Sampled linked scratch was zero throughout, subject to the 50 ms sampling interval and invisible unlinked files. Weighted scratch in the trace is a memory reservation.

## Cases, controls and witnesses

The [roster](cases.csv) matches [historical public commitments](../factor-pages-cross-01/results/cases.csv). Two WDBench incoming stars share an object. `multiple_bgps/155` joins P106 to itself and `/158` joins P106 to P279. Their full cardinalities are 3,798,059,560,441 and 368,869,491. The 13 derivatives use LIMIT 127 and fixed offsets with two heads, five interior pages, four tails and two past-end pages. The physical orientation is 0 for /155 and 1 for /158. Without ORDER BY, another conforming execution can return different slices.

**All 780 assignments passed.** There were 156 one-call traced diagnostics and 624 untraced four-call workers, 2,652/2,652 exact matches including 2,496 timed calls. Timed responses contained 225,984 rows. No refusals, timeouts, retries, unmatched quartets or unissued calls occurred. HTTP workers were shut down by signal after successful exchanges. Numeric HTTP success codes were omitted in the saved successful responses. Historical data are separate. The older ten-arm experiment recorded 2,808 matches, 78 failed diagnostics including 26 HTTP 503s, and 624 unissued calls. This four-arm study has no flag-off control.

- The 39 page/interface combinations each have a quartet in each of four timed blocks. Blocks two and four reverse one and three respectively. The verifier regenerates the entire schedule and checks that every arm occupied every within-quartet position once and each ordered pair of distinct adjacent arms occurred once per combination. [Strata](strata.tsv) gives complete clocks and ratios by page, source, depth, block and position. Position and source-by-depth splits are sensitivity checks. SW/VW four-call ratios range from 1.968 to 2.237 across the 12 interface-by-position groups.
- Every timed worker observed zero resident pages on all eight store files after one eviction pass before startup. Readiness can repopulate the cache. CPU and device caches were uncontrolled. The three repeats reuse the same worker without a discarded warmup. Diagnostics used natural cache. This is one boot, serial launches, one Rayon thread, 1 GiB query and cache settings, 12 GiB address-space cap, 140 s startup, 30 s query plus four seconds of controller grace, 128 rows and 65,536 bytes per result. Correlated calls over two templates cannot establish broad workload performance.
- [Diagnostics](diag.tsv) report 24 actual suffix shortcuts on tail pages, 54 other suffix-policy runs, 30 weighted window uses and 48 other weighted successes. A missing optional numeric counter is represented by zero. `first` is page orientation and `rows` is per call. On each interface, VW and SW agree on 177,183 outer visits, 377,841 slots and 91 windows summed across 13 pages. Their group counts differ at 1,432,513 and 321,920. Peak reserved scratch is 289,632 vs 144,816 bytes, consistent with 32 vs 16 bytes per active window. Neither weighted arm reported rectangle runs or rank reads. A diagnostic establishes the route on that execution only. A no-window success alone cannot identify an allocation refusal.

## Reproduction and evidence boundary

Run in this directory. The verifier uses only the Python standard library. It does not run a database.

~~~sh
shasum -a 256 -c SHA256SUMS
for py in python3.12 python3.14
do
    "$py" -IBS -Werror verify.py
    "$py" -IBS -Werror tests.py
done
~~~

Public replay pins the roster and the two compact worker tables, checks schedule, counts, cache gates, routes and clock bounds, then recomputes five derived tables byte for byte. Tests include semantic mutations after digest checks and a synthetic ordered URI bag. No original requests, result terms, logs, host identifiers, timestamps, raw process IDs or machine paths are exported. Public readers can verify arithmetic and admission consistency. Regrading original answers requires the private captures.

For a holder of the enrolled captures, `--source` takes the directory containing `round`, `review` and `deployment.json`. Optional `--export` writes only seven sanitized tables in a fresh directory. No installed collector or original binary is imported.

~~~sh
python3.12 -IBS -Werror verify.py --source "$CAPTURE"
python3.14 -IBS -Werror verify.py --source "$CAPTURE" --export "$FRESH"
~~~

[Holder replay](source.py) checks the review manifest, closure, deployment, inventory commitment, batch, plan, both reference orientations, request hashes, ledger chain and every worker receipt, review and log digest. It verifies launch switches, count readiness, timing boundaries and response framing. It decompresses each worker's shared body, checks every call's digest link, and compares URI bindings, duplicate multiplicities, exact row order, orientation and serialization to the pinned oracle and historical commitments. It also reconciles the six timing sums and eight observed prefixes for every page, arm and interface against the original review. This checks the supplied oracle without reconstructing its graph or proving the provenance of the host counters.

| Input | SHA-256 |
|---|---|
| Review manifest | `d1edc3007818b5ce42a0de15200df6e49007106ae3f9280763a3bc203d539fab` |
| Run closure | `b924be763a0abceb8ad98f310a386b7eb97af4216bc34cd68411f4e43ca63016` |
| Page oracle | `52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00` |
| Collector manifest | `ee917606f470e060452a6dee128022b05a2a3c74c9e451f4f9d36aac60924b2c` |
| Deployment | `7f99aebb4ad2fb57e8e6a7f3e5b2f3efb3886f58a16c05e701364791986ff8d7` |
