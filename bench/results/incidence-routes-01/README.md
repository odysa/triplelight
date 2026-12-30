# SEG routes on WDBench, a controlled Linux comparison

**Only the embedded B worker reached all 2,658 queries.** It delivered 1,245 verified responses. Most of its apparent gain over A comes from reaching more of the fixed query order. On the 596 positions both embedded workers attempted, B gained 13 answers and lost three. On the 107 shared HTTP attempts, B gained two and lost two. The losses and the three halted sweeps rule out a default-on recommendation from this experiment.

## Design

The same 1,253,567,798-triple SEG image, worker binary per interface, query order, references and limits apply to A and B. We compare two launch configurations.

- **A** opens ordinary SEG.
- **B** adds a probe-mode page certificate, domain discovery, a node certificate and merge routing. The registration names this bundle `domain-merge`. The worker receipts record `flags_only`. They identify the assigned bundle without proving which operators ran on individual requests. The separate query-slicing switch stayed off. All 2,658 source patterns lacked a slice limit.

The [Linux collector](../incidence-routes-source-01/README.md) assigned the four sweeps below in serial order. It used the original SELECT patterns, one worker thread, one serial client, no retries, no planned recycling and no statistics. HTTP used loopback POST with a fresh connection. Embedded Rust used the IDs helper through its framed pipe. Different arm order between APIs helps expose order effects. One sequence offers no independent estimate of host drift or worker-history effects.

The prior enrollment fixes the host and boot for the collector. Public replay can confirm its design and receipt links. It cannot independently attest machine isolation or boot identity. This experiment provides neither a multi-client saturation test nor a comparison against current main.

## The 10,632 assignments

[All four statuses per case](status.tsv) are preserved, including the unissued suffixes. Of 5,067 requests attempted, 2,375 delivered a verified result and 2,692 failed to deliver. Another 5,565 were never issued. The [coverage ledger](coverage.tsv) supplies exact intervals and all status categories. Both rates divide by each measured sweep interval including failures, launches, restarts, validation, logging and cleanup.

| Launch order | Issued | Unissued | Verified, V3 + HDT | Query / client timeouts | Starts | Seconds | Issued/s | Verified/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Embedded A | 596 | 2,062 | 281 + 3 | 2 / 24 | 25 | 2,126.16 | 0.280 | 0.134 |
| HTTP B | 1,706 | 952 | 783 + 10 | 6 / 0 | 1 | 1,544.50 | 1.105 | 0.513 |
| Embedded B | 2,658 | 0 | 1,229 + 16 | 14 / 0 | 1 | 2,554.10 | 1.041 | 0.487 |
| HTTP A | 107 | 2,551 | 53 + 0 | 1 / 3 | 4 | 347.34 | 0.308 | 0.153 |

Three rates cover truncated workloads. Comparing them as full-corpus throughput would mix different queries and failure profiles.

## What changed on the same requests?

We orient every [paired comparison](overlap.tsv) from A to B, including HTTP where B ran first. Joint attempts include all failures on either side. A gain requires a verified B response and a failed A attempt. An unissued A request cannot count as a gain.

| Interface | Joint attempts | Both verified | A only | B only | Neither | A → B verified rate on joint attempts | B answers beyond A exposure |
|---|---:|---:|---:|---:|---:|---:|---:|
| Embedded | 596 | 281 | 3 | 13 | 299 | 47.65% → 49.33% | 951 |
| HTTP | 107 | 51 | 2 | 2 | 52 | 49.53% → 49.53% | 740 |

The embedded difference of 961 recorded answers is 951 beyond A's stopping point plus ten net gains. The entire 740-answer HTTP difference comes from additional exposure. To see how much remains unknown, keep each attempt fixed and let each unissued position with a reference contribute zero or one answer. The [possible B minus A differences](censoring.tsv) then span −4 to +961 embedded and −469 to +1,201 HTTP. These are loose accounting bounds. They allow all missing referenced positions to succeed, even where a size cap could prevent that. They do not predict a restarted worker's behavior.

[Status transitions](transitions.tsv) expose where time went. All 13 embedded gains were former client timeouts. Their exchange times fell from a combined 806.00 to 8.72 seconds. Of the other 11 client timeouts, B returned nine memory limits, one byte refusal and one query timeout. Those 11 still delivered no answer. In HTTP, all three A client timeouts became memory limits. The two gains were `single_bgps/277` after a query timeout and `c2rpqs/471` after a transport failure.

### Answers lost

Every [embedded loss](losses.tsv) was a V3 match on A and an engine timeout on B. All three also timed out on HTTP B. The [case ledger](discordant.tsv) keeps the original worker starting positions, row counts and clocks for every delivery disagreement on shared attempts.

| Position | Query | A rows | Embedded A → B exchange, s | HTTP A → B exchange, s |
|---|---|---:|---:|---:|
| 45 | `multiple_bgps/17` | 65 | 14.048 → 60.006 | 14.431 → 60.054 |
| 92 | `c2rpqs/130` | 7 | 14.888 → 60.011 | 14.197 → 60.047 |
| 516 | `paths/181` | 13,954 | 14.200 → 60.207 | unissued → 60.149 |

The shared timeout pattern makes these useful diagnostic cases. Operator attribution would require a separate tracing experiment and component ablations.

## Latency with and without failures

The [verified pairs](matched.tsv) are the same successful cases on both sides of each contrast. This selection drops the lost answers above. The collector withholds its primary paired latency comparison unless both sweeps finish. The following **post hoc diagnostics** cover truncated prefixes. No full-sweep A/B latency ratio can be estimated from them.

| Shared answers | n | Exchange p50, ms | p95, ms | p99, ms | Sum, s | B faster / slower |
|---|---:|---:|---:|---:|---:|---:|
| Embedded A → B | 281 | 118.50 → 21.49 | 3,542.37 → 1,481.16 | 9,546.56 → 10,961.15 | 207.10 → 163.67 | 241 / 40 |
| HTTP A → B | 51 | 142.44 → 52.79 | 3,246.11 → 1,456.55 | 3,759.80 → 4,679.96 | 31.76 → 18.57 | 37 / 14 |

Both medians fell and **both p99s rose**. At n=51 the nearest-rank p99 is the slowest case. Embedded `c2rpqs/128` rose from 13.23 to 36.72 seconds and `c2rpqs/129` from 9.55 to 29.76 seconds. The embedded native clock fell much less in aggregate, from 124.66 to 122.09 seconds, and rose on 89 of 281 shared deliveries. The interaction between exchange overhead and worker lifetime is unresolved. Each API has only one A/B matched delivery where the current worker started at the same position on both sides.

The [paired clock table](paired.tsv) also separates V3, HDT, both-issued, both-failed, both-verified, same-start and all-four comparisons. Restricting the embedded comparison to its 278 shared V3 matches gives 195.63 → 156.23 exchange seconds. Three HDT matches account for the rest. All 51 HTTP pairs are V3 matches.

### Keeping failed attempts in the denominator

The [fixed-window controls](windows.tsv) sum complete client calls on shared attempts. They include the failed attempts and exclude time between calls. A second [budget check](budget.tsv) credits one answer only if it is verified and its measured exchange finished by the indicated deadline. It preserves failures as misses. These deadlines are post hoc thresholds on existing observations. They do not simulate cancellation.

| Control, A → B | Embedded, 596 attempts | HTTP, 107 attempts |
|---|---:|---:|
| Exchange seconds on failed attempts | 1,834.46 → 505.63 | 279.29 → 187.92 |
| Exchange seconds on all attempts | 2,084.69 → 678.02 | 339.67 → 214.43 |
| Verified responses per summed client-call second | 0.134 → 0.419 | 0.153 → 0.241 |
| Verified within 100 ms | 131 → 182 | 24 → 28 |
| Verified within one second | 225 → 265 | 40 → 43 |

On the [107 attempts shared across all four sweeps](common.tsv), every arm returned 53 verified answers. Only 50 were common to all four. Between the two B interfaces, all 1,706 joint attempts had identical statuses except the HTTP transport failure at position 1,706, where embedded reported a row refusal. They agreed on 793 verified cases. HTTP exchange time was higher on 637 of those cases despite a smaller total, 418.24 versus 426.23 seconds.

### Clock boundaries

- Embedded `native_ns` is the Rust IDs helper's reported interval through ID visitation, before JSON serialization. HTTP `native_ns` is client POST through response read. The two native fields measure different work.
- `wall_ns` spans the worker exchange, including transfer and excluding later typed validation. `call_ns` also covers start or retirement when required, validation and sampling.
- [Per-arm latency](latency.tsv) uses each arm's own observed cases. All TSV durations labeled ns are nanoseconds. Percentiles use sorted one-based index ceil(p × n / 100). NA denotes absence. Paired clocks require both values, and missing clocks are counted. Ratios divide right by left. Strict 1.5× changes exclude ties at the threshold.

## Resources, cache state and answer checks

The experiment used 1,024 MiB query and cache settings each, a 12 GiB process address-space ceiling, 300 s startup allowance, a 60 s query budget and 2 s client grace. [Linux child peak RSS](resources.tsv) in launch order was 10.40, 7.40, 7.22 and 10.05 GiB. Query memory limits do not bound process RSS. The 100 ms scratch monitor observed zero scratch bytes, with an 8 GiB guard and a 2 GiB free-space floor. Sampling can miss short-lived allocations and files.

Each of the three [halted workers](workers.tsv) had a transport error, an allocation failure record, exit −6 and a monitor open error with errno 13. Their sweeps closed as `monitor_error`. The last available address-space sample precedes the failing request.

| Worker | Position and case | Failed allocation, bytes | Gap below address ceiling at preceding sample, bytes |
|---|---|---:|---:|
| Embedded A | 596 · `paths/557` | 1,038,444,064 | 2,056,597,504 |
| HTTP B | 1,706 · `paths/575` | 912,979,600 | 807,776,256 |
| HTTP A | 107 · `c2rpqs/471` | 297,992,672 | 740,339,712 |

Only the HTTP B request exceeded the preceding gap. These snapshots cannot establish live headroom during the request or the cause of allocation failure.

Before each sweep the collector requested file-cache eviction for SEG, the unified dictionary and both certificates. [Residency checks](residency.tsv) observed zero resident pages for all four files at each start. Later requests shared the evolving file cache. Restarts created new process lifetimes. There was no matched warm pass or guaranteed cold state per query.

The bounded SELECT cap was 100,000 rows and 33,554,432 bytes. Across all arms, 1,601 row refusals, two byte refusals and six unsupported blank-node responses earned no delivery credit. Of the row refusals, 519 reported counts and 1,082 supplied a lower bound. A [threshold witness](refusals.tsv) establishes the worker's reported refusal condition, without establishing how early it was detected.

The [reference inventory](authority.tsv) covers 1,249 primary V3 cases, 16 supplementary HDT cases, one HDT refusal and 1,392 cases without an answer reference. All 2,375 delivered observations carried a reference match, including 2,346 primary and 29 supplementary matches. They represent [1,248 distinct queries](union.tsv). No reported digest disagreement, unverified completion or unknown delivery appears. Unknown **delivery** is a collector state distinct from an unissued request.

The public `answer` field denotes a typed-bag equality class within one case and campaign. Zero is a class label, independent of the result cardinality. The public replay checks labels, cardinality, blank counts, cohort membership and reference grades. It cannot reconstruct bindings, independently reassess withheld digests or prove the cardinality of every refused answer.

## Historical storage and execution context

The [earlier bounded package](historical.tsv) used different binaries with the same SEG image, references, limits and roster. The historical V5 arm stored four named orders, SPO, OSP, POS and PSO. No six-permutation engine ran here. These are [registered file lengths](layouts.tsv), including the unified dictionary and any manifest. The B side files add 15,893,788 bytes. A includes no side files in its logical footprint even though both were subject to the common cache intervention. These figures omit workspace, ingestion and operating-system overhead.

| Configuration | Registered bytes | Bytes/triple |
|---|---:|---:|
| Historical V5 | 26,451,598,094 | 21.1011 |
| SEG A | 11,090,626,964 | 8.8472 |
| SEG B | 11,106,520,752 | 8.8599 |

SEG B used 58.01% fewer registered bytes than historical V5. Both embedded sweeps reached all 2,658 positions. V5 delivered 1,251 and B delivered 1,245. They shared 1,244 verified cases, with total exchange time **520.39 → 573.92 seconds**. B [lost seven answers to timeouts and gained one](historical_changes.tsv). This cross-build result does not isolate storage or a routing change. There is no controlled competitor or ingestion comparison in this package.

## Replay

The five unchanged declassified files are under [evidence](evidence/index.json). Their public index SHA-256 is `161f9becaf9c109693ab295397c01f81848d7d3616d2fb8be38b780a14c1b557`. The following checks use only Python's standard library. Run them from this directory.

~~~sh
PYTHON=python3.12 ./verify.sh
python3.14 -IBS -Werror tests.py
~~~

[The independent reader](records.py) verifies the externally recorded index and ordered request identities. [The audit](audit.py) recomputes every published summary field from the observations and sweep records, including shutdown causes, clocks and child accounting. The default command regenerates the 19 trial tables in memory, compares their exact bytes, checks the package inventory, and rejects 52 malformed variants. Three historical tables are checksum-only until the prior **public** package is supplied. Set `BASELINE` to the directory containing that package's SHA256SUMS with digest `59f03aa8d471355ffabb18e75e6d7f4cc2b02e4cd69b2df569c975b9b20c41be`.

~~~sh
PYTHON=python3.14 ./verify.sh --baseline "$BASELINE"
~~~

Add `--rebuild FRESH_DIRECTORY` to write the recomputed TSVs outside this package. The historical check uses only the public prior, verifies its plan, design, SEG and row identities and never compares answer labels across campaigns.

For the original collector's separate checks, restore the [source companion](../incidence-routes-source-01/README.md) and set `KIT` to the restored directory. Use a physical path to this release.

~~~sh
INDEX=161f9becaf9c109693ab295397c01f81848d7d3616d2fb8be38b780a14c1b557
PUBLIC="$(cd evidence && pwd -P)"
python3.12 -IBS -Werror "$KIT/public.py" replay "$PUBLIC" --index "$INDEX"
python3.14 -IBS -Werror "$KIT/audit.py" "$PUBLIC" --index "$INDEX"
~~~

The trial replays require no graph, query text, private logs, sealed side files, binaries or running services. A fresh execution requires the separately enrolled inputs and controls described in the source companion.
