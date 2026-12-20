# Wave 54 · Reuse a one-variable OPTIONAL domain

A single triple pattern with only one variable has a useful property
on an RDF graph. If the variable is already bound, there can be at most
one match. A hit and a miss both preserve the input binding once.
For every row where that variable is unbound, the matching values and
their order are identical. This remains true when the same variable
occupies several positions in the triple.

```mermaid
flowchart TD
  subgraph Before
    L[Left mappings] --> E[Run the right pattern per mapping]
    E --> M[Merge matches or retain the left mapping]
  end
  subgraph After
    A[One unfiltered triple with at most one variable] --> B{Any open positions}
    B -->|No| C[Retain the input]
    B -->|Yes| D[Scan once and enforce equality of repeated slots]
    D -->|No values| C
    D -->|One value| F[Fill open positions in place]
    D -->|Several| G[Charge each extra value for every open row]
    G --> H[Reuse the first complete output group]
  end
```

Two constants allow an exact count before expanding the result. For
a repeated variable, a broad posting list can contain very few matches.
The engine tests equality first and charges only the surviving values.
Rows with their own bindings retain their original multiplicity and
position. A filter on the right keeps the expression-aware path.

## Generated workload and results

The fixture has 256 left rows and 17,031 triples, including 4,096
nonmatching edges per repeated-variable domain. An independent generator
checks the full typed result bag for each of ten requests. The graph
contains zero, one, three and 128 self-matches, variables in predicate
position and all three positions, duplicates and unbound values. These
cases isolate execution costs seen in OPTIONAL patterns. They supply
no estimate of the prevalence of such patterns in a larger workload.

The two versions are `7a6216f5` and `15e96bbe`. On one n2-highmem-4 boot
we ran the same four-order disk base, statistics enabled, a 6,144 MiB
index cache and Rust 1.100.0 release builds. Each ABBA comparison has
two starts per version, with two warmups and seven measured requests
per case per start. The table sums the means of the two start medians,
in milliseconds. The final column counts lower averages in each mode.

| Rayon workers | HTTP to final byte | Rust owned | Rust IDs | Lower out of ten in HTTP, owned, IDs |
|---:|---:|---:|---:|---|
| 1 | 138.633 → 23.910 | 125.497 → 19.390 | 121.036 → 14.202 | 10, 9, 9 |
| 4 | 138.265 → 24.517 | 124.726 → 17.475 | 121.152 → 14.502 | 10, 9, 9 |

At four workers, `all_roles` went from 49.778 to 0.957 ms over HTTP.
The 32,768-row two-constant case changed much less, 6.299 to 6.039 ms.
The filter control took 11.995 → 12.035 ms with owned terms and
11.833 → 12.011 ms as IDs. Small differences between two starts should
be interpreted cautiously.

## Memory and recovery

A separate 1 MiB query-budget test requires a memory refusal on each
32,768-row expansion and a correct follow-up SELECT in the same server.
All 48 fresh servers across both worker counts returned HTTP 503 and
then the expected typed answer. The table shows medians of six starts
per arm and pattern at four workers. Peak resident memory includes
the server and disk cache.

| Expansion | Time to refusal in ms | Peak RSS in MiB |
|---|---:|---:|
| Two constants | 3.511 → 1.095 | 24.54 → 18.94 |
| Repeated subject and object | 13.129 → 2.765 | 24.62 → 26.98 |

The repeated-variable refusal got faster and its median process peak
rose by 2.36 MiB. This case still needs to inspect the postings.

## Reproduce

Build the two revisions with `cargo build --locked --release --features
server --bin triplelight --example embedded_bench`. Use `A` and `B`
for the corresponding release directories and `W` for a new directory.
Run the following from the candidate checkout.

```bash
python3 -B bench/vldb/optional_column.py prepare "$W" --binary "$A/triplelight"
for t in 1 4
do
  export RAYON_NUM_THREADS=$t
  python3 -B bench/vldb/modes.py "$W/queries" "$W/store" "$W/modes-$t.json" \
    --baseline "$A" --release "$B" --runs 7
  python3 -B bench/vldb/path_membership.py verify "$W" "$W/modes-$t.json"
  python3 -B bench/vldb/mode_summary.py "$W/queries" "$W/modes-$t.json"
  python3 -B bench/vldb/optional_column.py pressure "$W/pressure-$t.json" \
    --directory "$W" --baseline "$A/triplelight" --binary "$B/triplelight" --runs 6
done
```

[Oracle, raw ABBA timings and refusal records](../bench/results/vldb-wave54)
