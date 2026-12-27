# Embedded Rust JSON

Every recorded attempt is separate. TL denotes TripleLight and OX denotes Oxigraph.
Only complete attempts qualify for timing. Each ledger count includes all assignments.

## Attempt 1

Starts finished 8, failed 0, blocked 0.

| Population | Exact | Different | Ungraded |
|---|---|---|---|
| Graph gates | 8 | 0 | 0 |
| SELECTs | 240 | 0 | 0 |

| Sweep | Arm | Calls | p50 µs | p95 µs | p99 µs | Sum ms | Calls per service second |
|---|---|---|---|---|---|---|---|
| first | TL | 60 | 147.500 | 431.375 | 636.917 | 10.498 | 5,715.42 |
| first | OX | 60 | 4376.333 | 6127.667 | 8956.375 | 281.099 | 213.45 |
| repeat | TL | 60 | 57.584 | 167.542 | 250.292 | 5.054 | 11,872.17 |
| repeat | OX | 60 | 4217.500 | 5236.209 | 5381.083 | 257.822 | 232.72 |

| Sweep | Median geo | Median sum ratio | TL lower | OX lower | Ties | 0 TL first forward | 1 OX first forward | 2 OX first reverse | 3 TL first reverse |
|---|---|---|---|---|---|---|---|---|---|
| first | 36.265 | 34.340 | 60 | 0 | 0 | 17.553 | 34.374 | 38.238 | 38.155 |
| repeat | 74.146 | 71.013 | 60 | 0 | 0 | 27.697 | 69.801 | 80.460 | 78.490 |

Ratios divide OX duration by TL duration. Each block contributes one geometric mean of 15 matched ratios. The last four columns preserve chronological block order.
The empirical p99 is the largest of 60 durations. The rate excludes gaps and setup.
