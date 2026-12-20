# Wave 26 · Reuse the structural check on shared IRI prefixes

First use of LUBM100 Q14 in a new process fell from 242.08 to 191.96 ms.
After five additional requests the median was effectively unchanged.
WatDiv SF100 C3 was slower in two of three blocks. The file cache was
primed before the experiment, so these results concern process state.

## Which checks can be shared

```mermaid
flowchart LR
  subgraph Before
    A[Prefix and suffix] --> B[Reconstruct term and check UTF-8]
    B --> C[Check every IRI byte]
    C --> D[Inline entry or parser]
  end
  subgraph After
    E[Prefix and suffix] --> F[Reconstruct term and check UTF-8]
    F --> G{Previous entry an inline IRI}
    G -->|Yes| H[Check from the end of the proven prefix]
    G -->|No| I[Check every byte]
    H --> J[Inline entry or parser]
    I --> J
  end
```

The front-coded dictionary reuses bytes within a block. After an inline
IRI has passed structural checks, the following entry can reuse only
the bytes copied from that IRI's interior. The previous closing delimiter
is excluded. A prefix may end inside a multibyte code point, so UTF-8
validation still covers the complete term. Escapes keep the general
parser and reset the reusable range. The canonical verification path
is unchanged. Regression fixtures include malformed UTF-8 at a splice,
an escape crossing the splice and a copied closing delimiter.

## Paired HTTP results

The [raw starts](../bench/results/vldb-wave26/prefix.json) compare
`79bb3553` with `6871d024`. Each phase has three ABBA blocks with
fresh servers. Within a block, take the mean of the two start values for
each build. Tables show the medians of those three block means and the
three within-block wall time changes. A negative percentage means less
time. The small block count limits inference.

| Query | Phase | HTTP ms | Change by block | CPU ms/request | Peak RSS MiB |
|---|---|---:|---|---:|---:|
| LUBM Q14 | First | 242.08 → 191.96 | −20.8%, −19.2%, −20.8% | 618.01 → 457.12 | 265.90 → 262.82 |
| LUBM Q14 | Warm | 109.40 → 109.05 | −0.6%, +0.7%, −1.9% | 184.90 → 158.75 | 334.69 → 330.54 |
| WatDiv C3 | First | 66.10 → 68.34 | +7.3%, −3.8%, +6.0% | 155.35 → 150.28 | 124.77 → 122.61 |
| WatDiv C3 | Warm | 49.12 → 50.34 | −3.9%, +7.9%, +2.5% | 57.19 → 56.22 | 157.76 → 157.73 |

First-use servers received one request. Each warm server received one
initial request and five more. The warm HTTP observation is the median
of the five later requests. CPU includes the whole process lifetime,
including startup and the initial request, divided by one or six.
Memory uses Linux `VmHWM`. Wall time is the complete loopback request
through the last JSON byte.

Q14 has 795,970 rows and 75,718,524 response bytes. C3 has 400,734
rows and 31,205,790 bytes. Both typed prime answers agree with
[Wave 22](perf-vldb-wave22.md) on identical snapshot and query hashes.
All 168 timed responses were byte-identical to their respective primes.

A [separate trial](../bench/results/vldb-wave26/quick.json) compared
`6871d024` to `9570a55b` with the same checks. Expanding runs from
previously formatted JSON increased Q14 first-use latency from 194.30
to 197.22 ms and warm latency from 107.64 to 109.22 ms. C3 warm CPU
fell from 56.99 to 54.39 ms per request while warm latency rose from
49.62 to 51.03 ms. This variant was left out.

## Reproduction

Both trials used the same GCP `n2-highmem-4` boot, four vCPUs on
two cores, 31 GiB RAM, 50 GB SSD, Ubuntu 24.04, Rust 1.100.0 release,
four Rayon threads and a 6,144 MiB cache with statistics disabled.
Follow the [driver instructions](../bench/vldb/cold_http.md) with
the generated [LUBM](../bench/results/vldb-wave22/receipt-lubm100.json)
and [WatDiv](../bench/results/vldb-wave22/receipt-watdiv-sf100.json) inputs.

```sh
RAYON_NUM_THREADS=4 python3 bench/vldb/cold_http.py "$A" "$B" prefix.json \
    --lubm "$lubm" --watdiv "$watdiv" --blocks 3 --warm 5
```
