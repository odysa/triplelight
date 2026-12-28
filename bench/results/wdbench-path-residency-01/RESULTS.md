# Grouped replay

All duration inputs are rounded group means. Fractional digits in derived means reflect arithmetic on the rounded inputs. The holder checked block predicates on unrounded records.

| Interface | Calibration calls | Test calls | Jena tags | Supplement tags | Failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| Embedded Rust IDs | 15 | 80 | 76 | 19 | 0 |
| HTTP | 15 | 80 | 76 | 19 | 0 |

## Prespecified first-path test

| Interface | Mean N−B, ms | Rounding lower bound, ms | Threshold, ms | Geometric B/N¹ | Omissions positive¹ | Both orders positive¹ | Pass |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| Embedded Rust IDs | 4.87 | 4.86 | 2.369725 | 0.447 | yes | yes | yes |
| HTTP | 3.71 | 3.70 | 2.007742 | 0.765 | yes | yes | yes |

¹ The retained private pairs supply these observations. The pass rule compares the arithmetic mean and requires all three-block means to be positive. Execution-order checks are descriptive.

## Same physical reads within each pair of labels

| Interface | Pooled gain, ms | Drift bound¹, ms | Ratio of means | Empty-component contrast, ms | Interaction, ms | Every block positive¹ | Primer N−B sign uniform¹ |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Embedded Rust IDs | 4.495 | 4.485 | 2.082 | 0.375 | 0.11 | yes | yes |
| HTTP | 3.900 | 3.890 | 1.316 | -0.190 | 0.18 | yes | no |

¹ The drift bound is a sensitivity calculation explained in README.md. The holder supplied the order and sign checks.

Eight sessions per column and interface. Positive differences mean lower cost with active reads. The primer precedes the treatment. Startup and the enclosing clocks are rounded to whole milliseconds before subtraction.

| Metric | Rust placebo | Rust active | Difference | HTTP placebo | HTTP active | Difference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Primer, ms | 1706.025 | 1673.755 | 32.27 | 1974.2 | 1998.015 | -23.815 |
| First path, ms | 8.65 | 4.155 | 4.495 | 16.25 | 12.35 | 3.9 |
| First path wall, ms | 16.04 | 11.44 | 4.6 | 16.49 | 12.61 | 3.88 |
| First pattern, ms | 7.27 | 7.49 | -0.22 | 25.12 | 25.22 | -0.1 |
| Repeat path, ms | 0.32 | 0.3 | 0.02 | 1.02 | 1.23 | -0.21 |
| Repeat pattern, ms | 2.29 | 2.02 | 0.27 | 3.36 | 2.92 | 0.44 |
| Four probes, ms | 18.53 | 13.965 | 4.565 | 45.75 | 41.72 | 4.03 |
| Five native timers, ms | 1724.555 | 1687.72 | 36.835 | 2019.95 | 2039.735 | -19.785 |
| Delay beyond two seconds, ms | 0.61 | 0.55 | 0.06 | 0.59 | 0.58 | 0.01 |
| Helper read phase, ms | 6.83 | 7.33 | -0.5 | 6.67 | 6.98 | -0.31 |
| Full helper, ms | 22.26 | 23.46 | -1.2 | 22.56 | 22.06 | 0.5 |
| First path worker CPU, ms | 6.28 | 5.49 | 0.79 | 6.47 | 5.65 | 0.82 |
| Helper CPU, ms | 5.41 | 5.49 | -0.08 | 5.25 | 5.17 | 0.08 |
| Worker CPU through last exchange, ms | 2536.49 | 2496.78 | 39.71 | 2504.8 | 2520.81 | -16.01 |
| Host CPU pressure, ms | 58.31 | 62.15 | -3.84 | 50.59 | 51.37 | -0.78 |
| Host I/O pressure, ms | 1033.13 | 1153.66 | -120.53 | 955.18 | 1006.67 | -51.49 |
| Host memory pressure, ms | 0 | 0 | 0 | 0 | 0 | 0 |
| Startup, ms | 2191 | 2188 | 3 | 2218 | 2225 | -7 |
| Worker bracket, ms | 7676 | 7601 | 75 | 7630 | 7666 | -36 |
| Service, ms | 8850 | 8763 | 87 | 8800 | 8839 | -39 |
| Cold-check envelope, ms | 13246 | 13053 | 193 | 13132 | 13105 | 27 |
| New SPO pages | 60 | 15 | 45 | 60 | 15 | 45 |
| New dictionary pages | 57.875 | 61 | -3.125 | 52.5 | 63 | -10.5 |
| Worker read pages | 117.875 | 76 | 41.875 | 112.5 | 78 | 34.5 |
| Worker and helper read pages | 162.875 | 121 | 41.875 | 157.5 | 123 | 34.5 |
| Primer read pages | 56904.625 | 56932.125 | -27.5 | 56951.125 | 56995.75 | -44.625 |
| First pattern read pages | 425.75 | 430.5 | -4.75 | 423.625 | 438.125 | -14.5 |
| Repeats read pages | 0 | 0 | 0 | 0 | 0 | 0 |
| Five exchanges plus helper read pages | 57493.25 | 57483.625 | 9.625 | 57532.25 | 57556.875 | -24.625 |
| Worker peak, MiB | 2489 | 2491 | -2 | 2509 | 2509 | 0 |
| Helper peak, KiB | 1055 | 1052 | 3 | 1062 | 1063 | -1 |

## Cost tests against the placebo worker alone

These are hypothetical budgets. Every measured treatment used a helper. The trial already includes the complete helper inside the fixed pause.

| Interface | Extra read pages | Serial shortfall, ms | Required overlap | Two-lane residual budget, ms |
| --- | ---: | ---: | ---: | ---: |
| Embedded Rust IDs | 3.125 | 2.835 | 38.7% | 0.712 |
| HTTP | 10.500 | 3.080 | 44.1% | 0.297 |

The two-lane thought experiment assigns (single runs, double runs) (7, 8) and (10, 6). Its worst normalized load is 16/31. This calculation assumes ideal overlap, no dependencies and no contention. It does not predict a speedup.
