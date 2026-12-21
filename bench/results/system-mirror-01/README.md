# A mirrored test of shared storage, compressed access and reachability

Across eleven small generated graphs, the compact build stored 39.9–57.9%
of the bytes of the pinned control, including dictionary and manifest.
Construction throughput was **lower on every graph** by the geometric mean
of paired build rates. Its ratio ranged from 0.798 to 0.956. Peak build
RSS also increased on this measure. These runs support a storage and
execution tradeoff. They offer no evidence for a general ingestion win.

We froze [the schedule and estimands](registration.json) in
[2ee162a85](https://github.com/odysa/triplelight/commit/2ee162a85bd0b8148c735e86361a37e41cf1792e)
before generating the held-out input. Both held-out scales use the same
[revealed salt](salt). The two training scales have seven and two shapes
respectively. These synthetic graphs exercise specific operators. A salt
changes the graph instance within a known generator family. Transfer to a
different distribution is an open question.

```mermaid
flowchart LR
 subgraph Before
 U[Policy and input generator] --> D[Separate store and execution tests]
 end
 subgraph After
 R[Pinned binaries and estimands] --> P[Mirrored processes on one boot]
 S[Released seed] --> P
 P --> A[Cold open then resident requests]
 P --> B[Warm concurrent bursts]
 P --> C[Separate instrumented process]
 A --> V[Graph oracle and journal replay]
 B --> V
 C --> V
 V --> T[Complete contrasts including losses]
 end
```

## Denominators

On one Linux GCP boot, 4,118 launches completed. We checked every
one of the **41,022 timed responses**, 1,373 diagnostic responses and
13,320 further priming responses. All matched. The registered driver
was `7767067d33546a523f2e6785d7655f90532c7a7d`.
The released control was `b8eba3b6cc6548995546b2e63aed8fdb8034e5a7` and
the candidate was `b936ea84ab187a3485b9511a9ea9c31664bff52d`.
These historical pins differ from the separate current-main corpus trial.

Each process half contributes its median for the given query. We divide
the control by the compact `packed-product` latency within the half,
then take the geometric mean of the two ratios. We give equal weight to
all nine warm queries per interface. The cold-open case uses weighted
COUNT alone. Verified cold file pages precede store open, which may itself
warm data. Open time is recorded separately. The clocks cover different
amounts of work for typed IDs, owned Rust results and HTTP responses.

| Held-out graph | Interface | Warm nine | Cold-open COUNT | Warm slower |
|---|---|---:|---:|---:|
| braid 257 | Rust IDs | 7.51× | 85.79× | 1 |
| braid 257 | Rust owned | 7.63× | 85.43× | 0 |
| braid 257 | HTTP | 6.38× | 67.37× | 0 |
| braid 1025 | Rust IDs | 12.07× | 600.44× | 0 |
| braid 1025 | Rust owned | 11.24× | 589.36× | 1 |
| braid 1025 | HTTP | 10.34× | 531.99× | 1 |

Across all 297 primary warm contrasts, 31 slowed down. The worst was
0.762× on owned intersection SELECT for clustered 257. In the larger
holdout HTTP intersection SELECT reached 0.98× and weighted COUNT
719.65×. At four HTTP clients, weighted COUNT throughput was 0.471
versus 406.366 successful queries/s and maximum worker high-water
memory was 717,529,088 versus 75,784,192 bytes. These are repeated
requests for one expensive template. The two starts yield just four
warm serial observations per query on this input. Nearest-rank p95 and
p99 there are both the maximum. They cannot support a stable tail claim.

## Which part helps

The crossed design uses two layouts (control and compact), two access
paths (cursor and packed) and two traversal policies (explicit cells
and implicit product). For each axis, take the geometric mean of the
four within-setting speedups, keeping both other settings fixed.
These are conditional contrasts on a candidate already using the
experimental engine. The last column compares the opposite corners.

| Large held-out HTTP warm query | Storage | Access | Product | Opposite corners |
|---|---:|---:|---:|---:|
| Intersection COUNT | 0.975× | 1.176× | 1.086× | 1.255× |
| Star COUNT | 1.030× | 1.164× | 1.084× | 1.337× |
| Path COUNT | 1.076× | 1.045× | 8.349× | 9.487× |
| Weighted COUNT | 1.039× | 1.046× | 8.272× | 8.836× |

For weighted COUNT the cursor/cells control already gives 81.45×
against main. Most of the additional improvement in the crossed panel
comes from avoiding explicit endpoint pairs. The compact default alone
gives 0.996× against main. Paired search, meeting and independent
bidirectional variants give 85.27×, 83.41× and 2.89× respectively
in the separate explicit-cell path panel. The 719.65× primary result
cannot be attributed to a storage change or to a competitive bound.
This table measures a joint policy including grouping and traversal.
Interactions can make the product of the marginal ratios differ from
the diagonal.

The 18,105-triple holdout shrank from 154,980 to 89,779 bytes. The two
build rates fell from 581,596 and 535,584 to 567,291 and 499,941
triples/s. Peak temporary disk was 561,152 bytes for both layouts.
The input is small enough for startup and write granularity to dominate.

## Reproduction

From the repository root, run the following with Python 3.11 or later.

```sh
python3 -B bench/vldb/system/mirror.py
python3 -B bench/vldb/system/mirror_tables.py
```

The first command checks the hashes of the [training](train.tar.gz) and
[held-out](held.tar.gz) archives, reconstructs every input, validates both
halves, and compares regenerated reports to the Linux reports inside the
archives. Each archive includes the full request journal, outcome files,
inputs, launch schedule, logs and clock distributions. The second command
also recomputes and checks every published table. Use `--write` to
regenerate those tables. The [original launcher](sys-campaign-vm) records
the deployment-specific inputs. See the [experimental protocol](../../vldb/system/experiment.md)
for compiling release pairs and reconstructing the campaign on Linux.

* [Builds](builds.tsv) give 178 observations with file sizes, CPU, rates, RSS and temporary disk.
* [Primary contrasts](primary.tsv) retain all 66 paired headline assignments.
* [All query contrasts](queries.tsv) retain the other policies and every regression.
* [Warm factorial contrasts](factorial.tsv) cover 132 query, graph and interface combinations.
* [Bursts](bursts.tsv) give geometric mean QPS over halves and maximum process memory in bytes.
* [Distributions](tails.tsv) give request counts and successful nearest-rank quantiles in nanoseconds. `NA` clients denotes a serial trial.
