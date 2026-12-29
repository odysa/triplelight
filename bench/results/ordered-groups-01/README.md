# Can a path join keep its groups until the last sort?

A dependency review asks which local packages can reach the supplier of each changed dependency.
One supplier may appear in many changes. The join can decide reachability once per endpoint pair.
The caller still needs **every event in order**. Expanding that pair into many general-purpose
rows before sorting can erase part of the benefit.

We tested two ways to keep those groups. **F** packs each active group once and sorts packed
matches. **M** sorts groups and walks a mask of matching pairs in lexical order. Against **W**,
which packs after expansion, M reduced the time to consume a full pass by **52–54% for Rust IDs**
and **18–19% for HTTP**. F reduced it by **38–39%** and **11–14%**, respectively. These ranges
span first and repeat passes on a fixed set of 160 queries.

**Both candidates cleared all four screens.** The first pass showed sensitivity to individual
blocks, and some requests slowed down substantially. These results support further testing
on this query shape. They provide no basis for a default change or a general SPARQL speedup.

![Per-block total time ratios with geometric means, tail, RSS, form losses and sensitivity. Both F and M beat W overall. HTTP M versus F misses the secondary target on both passes.](ratios.svg)

## What changed

All arms share the same path producer, binaries and disk store. A is an ordinary sort on
that producer. W, F and M are alternative ways to execute the ordered projection.

```mermaid
flowchart LR
    P[Reachability on grouped endpoints] --> C[Matching pairs]
    C --> E[Expand witness rows]
    E --> A[A · ordinary sort]
    E --> W[W · rank and sort packed keys]
    C --> G[Encode successful groups once]
    G --> F[F · combine lanes and sort packed keys]
    G --> M[M · rank groups and scan match mask]
    A --> O[Complete ordered results]
    W --> O
    F --> O
    M --> O
    O --> H[HTTP adds serialization and transport]
```

For example, `review-uv-01-drop` has 10,335 event–local slots and 6,413 distinct endpoint pairs.
2,767 pairs match, producing 5,210 rows. F and M encode 195 active events and 52 active locals.
M can then emit rows in order using the matching pairs. It must still write all 5,210 results.
The [diagnostics](diagnostics.tsv) give these counts for every action. The planner question
is whether it can predict that reuse before choosing the output operator. These counts were
observed after execution, so they do not yet establish a selection rule.

## Reproduce the measurements from receipts

Run in this directory. Python 3.12 and 3.14 use only the standard library. This step is offline
and launches no engine. The optional output directory must be new.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test
run=$(mktemp -d)
python3.14 -IBS -Werror replay.py --output "$run/replay-tables"
```

The replay checks all 25,600 assignments, reconstructs the answer commitments and regenerates
every derived table and the figure byte for byte. `--self-test` also corrupts in-memory copies of
the evidence and tests the exact decision boundaries. `--output` adds the complete schedule and
all 3,840 query-form and 960 action comparisons, including wins.

To reconstruct the queries and answers, follow the [workload instructions](source/README.md).
They include the [24 lockfile pins](source/locks.tsv), an independent Apache Jena ARQ check
and examples for Rust and HTTP. With the generated directory in `review`, run

```sh
python3.12 -IBS -Werror replay.py --source "$review" --self-test
```

This additionally checks all 160 query files and the graph. It propagates supplier bits
through the transposed graph and reconstructs each ordered answer and complete SPARQL JSON
digest directly from triples. It compares those with [the recorded references](answers.tsv).
The [protocol](PROTOCOL.md) documents timing, flags, schedule, validation and field meanings.

## Reading the result

A cell compares eight paired blocks, each containing 160 requests per arm. Lower ratios
are better. Each screen requires the geometric mean of total time ratios below 0.90,
each project below 1.05, and both nearest-rank p99 and worker peak RSS ratios at most 1.05.
Every candidate faces separate Rust IDs and HTTP screens on each pass.

| Interface | Pass | F/W time | M/W time | F/W p99 | M/W p99 | Slower forms F / M out of 160 each |
|---|---|---:|---:|---:|---:|---:|
| Rust IDs | first | 0.619 | 0.478 | 0.533 | 0.408 | 3 / 2 |
| Rust IDs | repeat | 0.614 | 0.458 | 0.550 | 0.360 | 7 / 2 |
| HTTP | first | 0.886 | 0.822 | 1.012 | 0.817 | 26 / 21 |
| HTTP | repeat | 0.859 | 0.810 | 0.873 | 0.796 | 18 / 14 |

[Absolute latencies and rates](latency.tsv) use 1,280 calls per arm, interface and pass.
For Rust IDs on repeat, W, F and M sustained 858, 1,398 and 1,875 queries/s on the request
clocks. HTTP reached 277, 323 and 342. Throughput including worker setup and checks was
lower. For M, it was 332 queries/s for IDs and 219 for HTTP across both passes.
This is a serial caller, with no OS cache flush.

### Where the result is fragile

- The small `rg` project slowed down on the first Rust pass. F/W was 1.036 and M/W
  reached 1.047. Leaving out one block at a time breached the project limit in five
  of eight F/W checks and six of eight M/W checks. Both improved on repeat.
- First-pass HTTP p99 worsened by 1.2% for F/W. Removing one block breached the p99
  limit in three of eight checks. [Every block and deletion](blocks.tsv) is retained.
  Neither repeat pass had a primary deletion failure.
- Peak RSS ratios were 1.019 for both candidates on Rust IDs and 0.928 and 0.933
  on HTTP. W had a particularly low Rust peak in block 2. The [worker records](workers.tsv)
  show why the geometric mean can rise even when median peaks are similar.
- Across the eight primary cells, 93 of 1,280 form comparisons had a slower
  [median paired ratio](losses.tsv). None exceeded 1.5 at the median. But 133 of
  10,240 [individual comparisons](spikes.tsv) exceeded 1.5. In HTTP block 2,
  `t-review-rust-01-add` took 42.98 ms for F and 8.98 ms for W on the first pass.
  [Net action losses](action-losses.tsv) sum the time difference over all four forms.
- The [full comparison](screens.tsv) includes all controls. M/F reached 0.927 and 0.943
  on HTTP, short of the 10% target on both passes. The gains over ordinary A also
  include the substantial effect of W. Only F/W and M/W were co-primary.

All 5,120 diagnostic and 20,480 timed requests matched. There were zero missing, timed-out,
refused or incorrect responses. The 40 constructed actions use adjacent releases of uv,
Deno, Rust and ripgrep. The four path spellings per action are equivalent and correlated.
All projected tuples are unique here. The experiment does not cover repeated identical
tuples, LIMIT, cold OS caches, concurrent service, billion-scale data or cross-engine speed.
