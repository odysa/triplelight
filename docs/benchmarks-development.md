# Same-host RDF query comparison (development)

These are development measurements, not final paper numbers. They compare complete SPARQL JSON response drains from TripleLight and QLever on a GCP n2-highmem-4 Linux instance, four CPUs, on the same boot, with zero swap. Each engine ran alone, with serial requests. Results were checked before and after timing. These figures describe the measured configurations and workloads; they are not a general ranking of RDF engines.

## Full sweep

| Workload | Machine | cgroup memory cap | Cache state | TripleLight wins / ties / losses |
| --- | --- | --- | --- | --- |
| 84 comparable distinct queries | GCP n2-highmem-4, four CPUs, same boot | 12 GiB | Warm | 83 / 1 / 0 |
| 84 comparable distinct queries | GCP n2-highmem-4, four CPUs, same boot | 28 GiB | Warm | 84 / 0 / 0 |

One warm server start per engine and suite contributed the median of three complete drains. A slower/faster ratio within 2% counts as a tie. The BSBM BI-100, LUBM-1000 and WatDiv SF100 workload had 94 query IDs. LUBM q6 was empty on the asserted graph under simple entailment and ineligible for timing; after excluding it and deduplicating dataset/query texts, 85 eligible distinct cases remained. LUBM q14 was excluded from these 84 pairs because QLever's typed-check response was incomplete under its default 30-second cutoff. Both engines returned the complete checked answer in a separate run: both clients used a 180-second deadline and QLever’s server deadline was raised from 30 to 180 seconds. Accepted answers include exact comparisons and frozen policy-compatible comparisons allowing specified numeric representation or ordering differences.

## Selected top-ten repeat

A separate repeat used the ten preselected cases and fresh starts in TripleLight, QLever, QLever, TripleLight order, on the same boot. Each start contributed the median of three complete warm drains; the table takes the median of the two start medians. TripleLight had lower pooled medians on all ten at both caps. One adjacent start pair per cap for BI m001_p01_q3 fell within the 2% tie band. LUBM q14 is the UndergraduateStudent query under asserted/simple-entailment semantics; both clients used a 180-second deadline, and QLever’s server deadline was raised from 30 to 180 seconds.

| Case | Machine and boot | cgroup cap | Cache | TripleLight | QLever |
| --- | --- | --- | --- | ---: | ---: |
| LUBM q9 | GCP n2-highmem-4, same boot | 12 GiB | Warm | 651.2 ms | 1,489.1 ms |
| LUBM q14 | GCP n2-highmem-4, same boot | 12 GiB | Warm | 1.782 s | 12.970 s |
| LUBM q9 | GCP n2-highmem-4, same boot | 28 GiB | Warm | 655.0 ms | 1,505.6 ms |
| LUBM q14 | GCP n2-highmem-4, same boot | 28 GiB | Warm | 1.809 s | 12.993 s |

TripleLight used stock commit `2c562053f5c4a5aa80f0564a9934536f0757cbff`, a Linux x86-64 release server build with `--features server`, and its default v4 disk snapshots. QLever used server and indexer commit `18c097c`, image `sha256:d7ecda47b4d0132c190b4a73279761fd1c614f24cba4e894ca1ba8117cef6727`. Both engines used prebuilt read-only indexes; QLever loaded patterns and all six triple orders. The exact indexer command and guest compiler flags were not retained. The indexed asserted triple counts were BSBM BI-100: 98,861,444; LUBM-1000: 133,613,894; and WatDiv SF100: 10,914,314. TripleLight used four workers and 6/24 GiB application cache for the 12/28 GiB tiers. QLever used four simultaneous-request slots and 10/24 GB query-memory limits with `-c 1MB -e 1MB -E 1MB`, within the respective cgroup caps. The engines' internal parallelism and allocation differ; the same cap does not imply identical configuration. QLever's result cache was cleared before each request. Cold-cache behavior, build time, updates, and other machines are not established by these warm measurements.

## Query-level result tables

These checked summaries omit raw data and full run logs; `NA` denotes an unavailable value. The sweep and repeat are separate runs. The LUBM input contains environment-specific identifiers and is not included. The exact indexer command and compiler flags were not retained, so these tables alone cannot exactly reconstruct the run.

- [Full sweep, 12 GiB](development-results/matched-12g.tsv) and [28 GiB](development-results/matched-28g.tsv)
- [Top-ten repeat, 12 GiB](development-results/abba-12g.tsv) and [28 GiB](development-results/abba-28g.tsv)
