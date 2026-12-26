# WDBench CRJ thermal panel

**432 of 480 scheduled slots matched V3.** The 462 attempts include 24 IDs row refusals and 6 HTTP byte refusals. The latter blocked 18 repeats. There were 0 request timeouts. All 120 launches had zero observed resident store pages before startup.

All missing answers belong to c2rpqs/143. Each IDs arm made four attempts, with 709,993 rows reported each time. Each HTTP arm stopped on its first request. Only the other nine cases enter the matched timings.

## Matched request wall time

Times are nearest-rank p50 / p95 / p99 in ms. Each arm has nine first requests and 27 warm repeats. Rates divide verified calls by their summed request seconds for that window. All-wall/s uses 36 verified answers over all attempted request seconds, including refusals. Startup is separate. Peak is the largest worker cgroup peak across all ten cases, including refusals.

| Arm | Startup p50 ms | First ms | First/s | Warm ms | Warm/s | All-wall/s | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Pi-forward | 2185.43 | 817.34 / 1720.49 / 1720.49 | 1.12 | 655.69 / 990.02 / 1017.01 | 1.58 | 1.09 | 3794.0 |
| Pi-reverse | 2148.02 | 927.31 / 2069.48 / 2069.48 | 0.91 | 772.06 / 1936.25 / 1949.70 | 1.21 | 0.82 | 3697.4 |
| Pi-heuristic | 2169.89 | 757.08 / 1638.79 / 1638.79 | 1.20 | 676.49 / 913.07 / 956.12 | 1.68 | 1.14 | 3657.1 |
| Pi-independent | 2170.87 | 871.67 / 1815.93 / 1815.93 | 1.07 | 710.04 / 1017.58 / 1034.38 | 1.55 | 0.77 | 3725.2 |
| Pi-paired | 2169.20 | 828.27 / 1809.12 / 1809.12 | 1.13 | 664.67 / 941.72 / 1077.24 | 1.61 | 1.11 | 3535.0 |
| Pi-meeting | 2163.49 | 806.27 / 1756.07 / 1756.07 | 1.13 | 694.84 / 984.81 / 998.10 | 1.58 | 1.10 | 3819.3 |
| Ph-meeting | 2171.56 | 762.84 / 1833.89 / 1833.89 | 1.13 | 639.65 / 1018.68 / 1084.17 | 1.60 | 1.32 | 3386.1 |
| Ph-paired | 2221.07 | 766.80 / 1625.11 / 1625.11 | 1.16 | 655.97 / 951.55 / 963.55 | 1.66 | 1.35 | 3375.5 |
| Ph-independent | 2172.13 | 782.77 / 1752.67 / 1752.67 | 1.14 | 643.32 / 1016.17 / 1043.99 | 1.65 | 1.20 | 3362.0 |
| Ph-heuristic | 2220.27 | 770.39 / 1778.41 / 1778.41 | 1.16 | 612.31 / 999.01 / 1015.13 | 1.69 | 1.37 | 3388.4 |
| Ph-reverse | 2219.98 | 955.94 / 1957.89 / 1957.89 | 0.93 | 691.67 / 1980.45 / 2044.16 | 1.20 | 1.01 | 3397.2 |
| Ph-forward | 2171.46 | 707.15 / 1781.73 / 1781.73 | 1.16 | 599.28 / 1001.30 / 1147.53 | 1.67 | 1.36 | 3395.1 |

## Warm differences against forward within the same interface

Signed mean request wall differences in ms. Positive means more elapsed time. Shorter counts cases with a smaller sum over three repeats. The ranges show sensitivity to omitting one case, using one repeat ordinal, or resampling nine paired cases. They describe this fixed panel only.

| Arm | Mean | Shorter / 9 | Omit one | By repeat | Case resampling 2.5% to 97.5% |
|---|---:|---:|---:|---:|---:|
| Pi-reverse | +197.03 | 4 | -17.58 to +237.00 | +189.64 to +207.48 | -40.32 to +636.45 |
| Pi-heuristic | -35.99 | 8 | -40.79 to -29.76 | -40.82 to -31.69 | -57.36 to -15.57 |
| Pi-independent | +13.19 | 4 | +6.72 to +20.48 | -0.57 to +30.41 | -10.98 to +36.86 |
| Pi-paired | -10.97 | 4 | -17.91 to +0.59 | -28.67 to +6.76 | -38.86 to +12.18 |
| Pi-meeting | +0.29 | 3 | -3.14 to +6.70 | -4.35 to +4.16 | -18.82 to +16.86 |
| Ph-meeting | +23.25 | 1 | +15.47 to +38.67 | +18.44 to +26.97 | -14.15 to +53.96 |
| Ph-paired | +0.51 | 3 | -6.69 to +16.53 | -22.92 to +21.40 | -36.64 to +28.93 |
| Ph-independent | +4.41 | 4 | -4.11 to +13.23 | -14.67 to +17.17 | -28.05 to +35.54 |
| Ph-heuristic | -9.13 | 4 | -20.55 to +4.82 | -17.34 to +4.31 | -51.04 to +31.32 |
| Ph-reverse | +230.04 | 4 | +11.36 to +269.07 | +201.64 to +267.94 | -13.45 to +677.93 |

## Warm differences by case

Mean ms per request against forward. Columns use the C2RPQ case numbers in panel order.

| Arm | 234 | 129 | 133 | 125 | 126 | 124 | 132 | 127 | 123 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pi-reverse | +1913.906 | -22.737 | -9.992 | +6.547 | -25.878 | +14.319 | -122.748 | +9.356 | +10.499 |
| Pi-heuristic | -0.018 | -10.409 | -24.278 | -77.666 | -58.529 | -85.844 | +2.387 | -57.304 | -12.263 |
| Pi-independent | +33.837 | -45.151 | -28.762 | +64.924 | +57.931 | +18.949 | +37.991 | -1.854 | -19.156 |
| Pi-paired | +0.228 | -30.429 | -20.031 | -23.212 | +44.550 | +17.989 | +8.836 | -103.424 | +6.778 |
| Pi-meeting | +0.072 | -50.932 | +8.083 | -43.268 | +26.921 | -2.074 | +27.744 | +8.889 | +27.195 |
| Ph-meeting | +0.515 | +58.700 | +63.211 | +85.448 | -100.190 | +5.211 | +24.220 | +6.890 | +65.203 |
| Ph-paired | +0.215 | +28.059 | +50.838 | -0.791 | -127.680 | +0.317 | +8.340 | -12.855 | +58.132 |
| Ph-independent | +33.530 | -59.029 | -50.350 | +33.157 | -66.158 | -4.888 | +72.544 | +23.046 | +57.798 |
| Ph-heuristic | +0.229 | -59.277 | +43.925 | +4.241 | -120.733 | -73.170 | -23.571 | +82.200 | +63.950 |
| Ph-reverse | +1979.481 | -18.978 | +51.386 | +79.335 | -82.234 | -5.572 | +52.878 | -22.624 | +36.678 |
