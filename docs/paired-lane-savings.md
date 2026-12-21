# When do independent lane choices pay for themselves?

The gap and local-dictionary encodings saved almost disjoint sets of bytes
on the BSBM-like and LUBM-like fixtures. Sharing POS saved additional space
on all three fixtures. It also made every cold total slower than adaptive
encoding alone on BSBM-like and LUBM-like data. This panel keeps both
comparisons and leaves all controls opt-in.

```mermaid
flowchart LR
  subgraph Before
    A[Repeated V5 baseline] --> B[Adaptive frames and shared POS]
    B --> C[Total change]
  end
  subgraph After
    D[Same executable and input] --> E[V5 grouping off and on]
    D --> F[Gap only]
    D --> G[Local dictionary only]
    D --> H[Minimum encoded bytes]
    H --> I[Add shared POS]
    E & F & G & H --> J[Subtract overlap per order]
    H & I --> K[Isolate the shared payload]
  end
```

## Exact overlap

For one order let `G` and `D` be bytes saved relative to the V5 file by
the single-codec arms. Let `A` be the adaptive saving. The overlap
`G + D − A` equals the sum of the smaller nonnegative saving at each
independently priced lane when candidates compete against the same V5
encoding with equal overheads. This interpretation would break if a global
budget, changed framing or cross-lane dictionaries coupled decisions.
The difference of file lengths remains exact. The replay tests bounds
separately per order and checks equal dictionary and manifest lengths.
The final column compares adaptive and combined. Only POS changes size.

| Generated fixture | Gap B | Local dictionary B | Overlap B | Adaptive B | Extra shared B |
|---|---:|---:|---:|---:|---:|
| WatDiv-like | 10,638,822 | 1,228 | 1,126 | 10,638,924 | 6,110,259 |
| BSBM-like | 22,395,621 | 4,048,788 | 5,633 | 26,438,776 | 7,969,786 |
| LUBM-like | 24,133,732 | 22,230,925 | 80,926 | 46,283,731 | 2,753,336 |

Only 102 bytes of the dictionary saving survive the gap alternative on
WatDiv-like data. Both single-codec policies leave substantial gains on
the table on LUBM-like data. The per-order breakdown is in the
[replayed summary](../bench/results/shared-layout-v5/summary.json).

## Joint outcomes

Storage includes the term dictionary, four order files and manifest.
M/s is millions of input triples divided by median external build seconds.
CPU is median process CPU seconds. RSS and temporary MiB are observed
maxima and short scratch peaks can be missed. Each query column sums
the per-query median milliseconds. Cold means the first request in a
fresh process following verified zero resident store pages before open.
Startup can warm the store. Each process then serves five repeats.
HTTP includes response transfer. IDs use the embedded Rust result path.
The [method](shared-layout-study.md) gives timers and fixture commands.

### WatDiv-like

| Arm | B/triple | M/s | CPU s | RSS MiB | Temp MiB | IDs cold | IDs warm | HTTP cold | HTTP warm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| main | 12.060 | 1.540 | 8.003 | 303.164 | 211.883 | 109.959 | 58.988 | 194.473 | 129.437 |
| packing_control | 12.060 | 1.534 | 8.013 | 289.738 | 211.883 | 108.575 | 57.434 | 199.818 | 127.855 |
| packing | 12.060 | 1.536 | 7.983 | 297.875 | 211.883 | 105.714 | 56.894 | 193.782 | 128.179 |
| gap | 9.581 | 1.560 | 7.961 | 279.785 | 211.883 | 107.240 | 56.984 | 191.221 | 128.099 |
| dictionary | 12.059 | 1.547 | 7.955 | 283.918 | 211.887 | 109.965 | 58.166 | 185.127 | 129.799 |
| adaptive | 9.581 | 1.557 | 7.980 | 279.918 | 211.887 | 104.842 | 57.455 | 191.261 | 134.682 |
| combined | 8.157 | 1.539 | 7.305 | 283.863 | 211.887 | 104.078 | 57.435 | 190.629 | 128.614 |

### BSBM-like

| Arm | B/triple | M/s | CPU s | RSS MiB | Temp MiB | IDs cold | IDs warm | HTTP cold | HTTP warm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| main | 13.353 | 1.567 | 18.008 | 292.512 | 526.836 | 492.466 | 185.226 | 463.704 | 183.252 |
| packing_control | 13.353 | 1.563 | 17.907 | 297.262 | 526.836 | 499.463 | 178.492 | 482.775 | 183.592 |
| packing | 13.353 | 1.566 | 17.785 | 294.316 | 526.836 | 479.525 | 179.606 | 474.981 | 182.155 |
| gap | 10.921 | 1.611 | 17.629 | 290.434 | 526.836 | 340.284 | 179.067 | 338.318 | 183.138 |
| dictionary | 12.914 | 1.585 | 17.692 | 302.133 | 526.836 | 478.851 | 185.022 | 471.123 | 187.460 |
| adaptive | 10.482 | 1.606 | 17.718 | 298.930 | 526.836 | 334.200 | 177.603 | 341.071 | 181.722 |
| combined | 9.616 | 1.583 | 15.673 | 294.199 | 421.469 | 354.833 | 176.403 | 362.467 | 181.661 |

### LUBM-like

| Arm | B/triple | M/s | CPU s | RSS MiB | Temp MiB | IDs cold | IDs warm | HTTP cold | HTTP warm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| main | 14.714 | 1.228 | 22.275 | 425.719 | 556.207 | 398.555 | 223.196 | 878.205 | 630.472 |
| packing_control | 14.714 | 1.231 | 22.135 | 425.816 | 556.207 | 386.856 | 223.544 | 851.431 | 625.763 |
| packing | 14.714 | 1.236 | 22.055 | 448.844 | 556.207 | 378.287 | 219.797 | 881.416 | 640.272 |
| gap | 12.231 | 1.248 | 21.981 | 461.348 | 556.207 | 370.272 | 219.929 | 858.008 | 635.053 |
| dictionary | 12.427 | 1.248 | 21.960 | 458.602 | 556.207 | 383.279 | 221.713 | 868.228 | 643.457 |
| adaptive | 9.953 | 1.256 | 22.079 | 467.895 | 556.207 | 397.467 | 217.810 | 852.669 | 612.887 |
| combined | 9.669 | 1.229 | 19.985 | 446.098 | 527.855 | 430.074 | 222.030 | 890.466 | 629.987 |

The only improvement over the historical control in every matched pair
of the six primary measures was gap on WatDiv-like data. Peak RSS and
temporary space are additional constraints. The combined arm took at
least 4.5 times the final store in sampled temporary bytes on every
fixture. On LUBM-like data, removing another 2.75 MB by sharing POS
increased the cold ID total by 8.2% and the cold HTTP total by 4.4%
relative to adaptive alone. On BSBM-like data cold ID read traffic rose
from 70.32 to 84.12 MiB. A picker that minimizes encoded bytes alone can
miss the cost of an extra read. The timing data do not establish a
causal decomposition between CPU and device costs.

## Scope and replay

The [capture](../bench/results/shared-layout-v5/capture.json) pins
`main` to `26731d2a` (#464). This is a historical control. All other
arms use [the same binary revision](https://github.com/odysa/triplelight/tree/0ae8df757b6139ea2d0a796e111a3fbcccf15ca7).
The grouping contrast compares `packing_control` and `packing` with
`TL_FAST_V5` set to 0 and 1 respectively. Both reproduce all six V5
files byte for byte. All adaptive and shared arms set this switch to 0.
The local dictionary compresses frame lanes. The global RDF dictionary
stays fixed. The [driver](https://github.com/odysa/triplelight/blob/78b1bc5662972eae2d7c03f34cedefa10b7abb51/bench/vldb/layout_trials.py)
ran on one GCP n2-highmem-4 boot with four starts per build arm and two
opposite launch orders per query and interface. Each synthetic graph
used its own reference. The seven queries returned 543,206,832 rows over
1,176 checked calls. No response was excluded. There were 84 verified
builds and 37,748,736 ordered window comparisons. These short panels
cannot establish tail latency, sustained throughput or official suite coverage.

```sh
python3 -B bench/vldb/layout_study.py shared-layout-v5 > /tmp/paired-lanes.json
cmp /tmp/paired-lanes.json bench/results/shared-layout-v5/summary.json
python3 -B -m unittest discover -s bench/vldb -p 'test_layout_report.py'
```

To reproduce a fresh panel use the pinned driver with the fixture inputs
and release directories containing `triplelight` and `wdbench-ids`.
The source hashes and individual commands are checked against the archive
during replay where recorded. Timings vary between captures.

```sh
for suite in watdiv bsbm lubm; do
  case "$suite" in
    watdiv) rows=4291667 ;;
    bsbm) rows=9207080 ;;
    lubm) rows=9720000 ;;
  esac
  python3 -B bench/vldb/layout_trials.py "fixtures/$suite.nt" "synthetic:$suite" "$rows" "result-$suite" \
    --main "$bin/26731d2a" --fast "$bin/0ae8df75" --adaptive "$bin/0ae8df75" \
    --arms main packing_control packing gap dictionary adaptive combined \
    --frame-windows 1024 --blocks 2 --query-blocks 1 --runs 5
done
```
