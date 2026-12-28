# BSBM Explore with owned Rust results

**TripleLight with saved statistics beat Oxigraph on every warm median, yet the shorter workload split three blocks apiece.** On all 20 captured SELECTs, the median ratio of Oxigraph to TripleLight worker time was **4.542**. On a new run without q010 and q013 it was **0.994**, ranging from 0.775 to 1.276. Each ratio pairs fresh processes within the same block. TripleLight reopens with saved statistics in this comparison.

![Six paired worker ratios per workload and the first-call cost on the 18-label rerun](mix.svg)

## Why test these two labels?

Together q010 and q013 took 92.1% of Oxigraph’s native query time and 47.7% of TripleLight’s. We subtracted the recorded query times for every possible pair, leaving all other worker costs in place. **Only this pair among 190** moved the median below one. The calculated ratio was 0.897. We then fixed the pair and the below-one criterion before rebuilding both stores and running the shorter workload. The new median met that criterion by less than 1%. This selected follow-up gives little basis for predicting a winner on another mix.

Across the 18-label rerun, TripleLight spent 573.6 ms more on the first calls and saved 437.0 ms on calls 2–6. Other process costs saved another 122.9 ms. Oxigraph finished 13.7 ms sooner in total. These sums cover six workers per engine. The primary estimate uses the median of paired ratios.

## Where time and memory went

F and P use the same TripleLight build. F scans statistics and saves them. P opens with a copy of the statistics saved by the F count check. O uses Oxigraph 0.5.14 read-only. Native call times include parsing and owned row consumption. Worker clocks also include startup, export, destruction and exit.

| Labels | Worker | Matched | Median open ms | p50 ms | p95 ms | p99 ms | Calls per worker-second | Peak RSS MiB |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 20 | F | 720/720 | 637.82 | 0.187 | 10.902 | 35.014 | 129.3 | 154.3 |
| 20 | P | 720/720 | 15.90 | 0.229 | 11.996 | 46.932 | 350.1 | 148.2 |
| 20 | O | 720/720 | 18.91 | 0.817 | 111.946 | 161.976 | 76.6 | 66.7 |
| 18 | F | 648/648 | 651.61 | 0.183 | 8.192 | 12.667 | 135.7 | 115.9 |
| 18 | P | 648/648 | 16.04 | 0.177 | 10.054 | 13.713 | 571.0 | 95.6 |
| 18 | O | 648/648 | 19.68 | 0.772 | 3.077 | 5.211 | 578.0 | 36.1 |

Percentiles include every native call. P had lower worker time than F in all 12 blocks, even though its total native query time exceeded F’s in both trials. O used less peak RSS in both trials and had a lower p99 on the shorter mix.

| P faster than O | All 20 labels | Rerun with 18 |
|---|---:|---:|
| First call per label and block | 39/120 | 30/108 |
| Warm median of calls 3–6 | 120/120 | 108/108 |
| Sum of all six calls | 53/120 | 49/108 |
| Whole worker | 6/6 | 3/6 |

All 4,104 SELECT results matched the saved Apache Jena ARQ 5.4.0 references under strict term checks. All 12 count checks matched 10,102,032 triples. Both trials ran on one Linux boot with four selected cores, a 12 GiB memory limit per process tree and different native cache settings. The OS cache carried across calls. These are serial results for one captured mix. The [earlier Rust and HTTP comparison](../bsbm-peer-01/README.md) used different procedures.

## Replay

Run from this directory with Python 3.12 and its standard library.

```sh
python3.12 -IBS -Werror replay.py --oracle ../../vldb/value_study/oracle.tsv
python3.12 -IBS -Werror test_replay.py
```

The [methods](METHODS.md) explain the controls and limits. Replay checks every recorded grade and rebuilds the [block table](blocks.tsv), [omission table](omissions.tsv), [results](results.json) and figure. A new grading of the original response bodies requires the private records.
