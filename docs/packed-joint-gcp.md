# Separating permutation sharing from compressed execution

## What changed

This is a measurement of two research branches at pinned revisions. Mainline
readers, writers and query selection stay unchanged. One graph with 131,072
centres and 700,997 default-graph triples makes the layout and join factors
independently selectable. Its dense, strided, skewed, tiny and mixed inputs
exercise 19 queries with typed counts, sets and bags. The short, repeated
lists and repeated predicates matter to both factors.

```mermaid
flowchart LR
    subgraph Before
      V5[V5 independent orders] --> D[Decode lists] --> J[Ordinary join]
    end
    subgraph Experiment
      G[Same graph and dictionary] --> P[Physical layout choice]
      P --> V[V5 control]
      P --> S[Share POS spans from OSP]
      P --> F[Adaptive frames]
      P --> B[Sharing and adaptive frames]
      V & S & F & B --> Q[Off, decoded, stream or reuse]
      Q --> R[HTTP, Rust owned and Rust IDs]
      R --> T[Typed bag equality]
    end
```

The control is [main at the freeze](https://github.com/odysa/triplelight/commit/2f8e0620a5963af32b6bc75398c79f109cb85b83).
The first experiment uses [a V5 join prototype](https://github.com/odysa/triplelight/commit/83c21185d1906fbb503e4e3c7595b71dab018b3e).
The joint experiment uses [the integrated prototype](https://github.com/odysa/triplelight/commit/a3355c414d33707af89d88dd52d65820e8cde149).
These historical executables are identifiable by SHA-256 in the
[receipts](../bench/results/vldb-packed-campaigns/). The experiments used
one boot of an N2 high-memory instance with four vCPUs, four Rayon threads,
statistics enabled and a 6,144 MiB engine cache. Layouts ran sequentially.
Each query panel reverses arm order in the second pass. Each pass has two
warmups and seven measured calls per query, with a fresh process per arm
and suite. The five-query V5 isolation panel starts a process per query
and still uses warmups. OS page residency was uncontrolled. These are warm
service measurements. An isolated process alone does not establish cold I/O.

## Physical effects in the joint experiment

| Layout | Total bytes | POS bytes | B/triple | Build s | Triples/s | Peak build KiB |
|---|---:|---:|---:|---:|---:|---:|
| V5 | 5,881,236 | 946,017 | 8.38982 | 0.52 | 1,348,071 | 171,004 |
| Shared | 5,669,531 | 734,312 | 8.08781 | 0.37 | 1,894,586 | 154,476 |
| Adaptive gap | 4,068,984 | 314,296 | 5.80457 | 0.35 | 2,002,849 | 156,432 |
| Both | 2,660,617 | 271,399 | 3.79548 | 0.37 | 1,894,586 | 144,220 |
| Filtered references | 2,660,617 | 271,399 | 3.79548 | 0.37 | 1,894,586 | 145,940 |
| Balanced references | 2,696,355 | 307,137 | 3.84646 | 0.37 | 1,894,586 | 146,160 |

Bytes include all four orders, dictionary and manifest. The combined policy
cuts total bytes by 54.8%. Sharing alone saves 3.6%. The combined policy also
opens additional frame encodings beyond gap coding. Its entire extra saving
over the gap row cannot be credited to POS sharing. Filters did not shrink
the combined layout. The balanced policy spent 35,738 more bytes. All builds
were single trials with a centisecond clock. Even V5 took 0.44 s in the
other experiment. These data do not establish a reproducible load speedup.
GNU time records output blocks. Peak temporary space was unmeasured here.

## Query effects

Each sum is the sum across 19 queries of the median of two pass medians in
milliseconds. Percentiles use the nearest rank across all 266 timed calls
in that row. Serial throughput divides completed calls by their summed
service times. It excludes setup, warmups and gaps between calls. HTTP is
fully drained. Rust returns either owned values or internal IDs. Compare
within an interface.

| Interface and arm | Sum ms | p50 ms | p95 ms | p99 ms | Calls/s |
|---|---:|---:|---:|---:|---:|
| HTTP control | 48.293 | 1.692 | 6.697 | 7.328 | 386.8 |
| HTTP V5 full | 19.196 | 0.465 | 3.583 | 3.897 | 969.2 |
| HTTP both full | 19.976 | 0.497 | 3.709 | 4.009 | 932.8 |
| Owned control | 35.471 | 1.176 | 5.413 | 5.673 | 533.0 |
| Owned V5 full | 9.788 | 0.047 | 2.609 | 3.104 | 1,897.7 |
| Owned both full | 9.711 | 0.056 | 2.498 | 2.899 | 1,924.8 |
| IDs control | 30.259 | 1.157 | 3.800 | 4.101 | 622.7 |
| IDs V5 full | 5.608 | 0.048 | 1.123 | 1.386 | 3,333.4 |
| IDs both full | 5.776 | 0.057 | 1.137 | 1.385 | 3,201.4 |

The joint arm beats the frozen control on 19/19 HTTP query medians and
18/19 per Rust interface. For `15-tiny`, control time divided by joint
time was 0.792 for IDs and 0.989 for owned. The joint arm also lost to V5
with the same full operator in HTTP and IDs. On V5 the HTTP sums for off,
decoded, stream, reuse and full were 47.56, 36.93, 26.16, 19.33 and 19.20.
The first, separately built V5 experiment moved HTTP from 51.99 to 21.32,
owned from 37.74 to 10.09 and IDs from 32.02 to 6.39. Its owned
`15-tiny` ratio was 0.733.

Reading the packed source directly changes the tradeoff. Over the six
source cases on the combined layout, plain to all moved the streaming arm
from 9.85 to 5.95 ms for HTTP and 7.03 to 2.94 ms for IDs. With reuse
enabled in the full arm the same change cost time, 2.79 to 2.82 ms and
0.212 to 0.303 ms respectively. Repeated warm tails can hide the cost of
decoding the first time. A good result here does not imply an improvement
on a general BGP or a billion-triple store.

## Validation and reproduction

All 402 scheduled arm attempts completed, covering 5,430 query visits
and 38,010 timed calls. A separate enumerator reconstructs the graph,
intersects predicate memberships and expands leaf multiplicities. It
checks the typed answer digests and query bytes from the runners. For
each alternative layout the independent frame decoder compared all four
orders with V5, covering 14,019,940 row comparisons. Repeating that check
after retrieval gave the same streams. Store files were hashed separately
from the directory identities carried in the manifest. Replay verifies
the reported comparisons, identities, clocks, schedule and completeness.
Rebuilding the stores is required to rerun the physical decoder.

```sh
p=bench/vldb/packed_study
r=bench/results/vldb-packed-campaigns
python3 -B -m unittest discover -s "$p"
python3 -B "$p/report.py" "$r" | cmp - "$r/report.json"
```

For a new measurement use separate clean Linux checkouts of the three
commits above, Rust 1.100.0, GNU time and Python 3.11 or later. In each
checkout build `cargo build --locked --release --features server --bin triplelight --example embedded_bench`
into its own target directory. Set `BASE`, `V5` and `JOINT` to those
checkout roots. From this checkout use fresh output directories on one boot.

```sh
p=bench/vldb/packed_study
mkdir replay
for t in v5 joint
do
  if test "$t" = v5
  then tree=$V5
  else tree=$JOINT
  fi
  bash "$p/run.sh" "$t" "$BASE/target/release" "$tree/target/release" "$tree" "run-$t"
  python3 -B "$p/capture.py" "run-$t/results" "run-$t/stores" "replay/$t.json.gz"
done
python3 -B "$p/report.py" replay > replay/report.json
```

Preserve a failed run directory before retrying. The checker rejects an
incomplete experiment. Timing, boot and binary identities will differ
between hosts. The frozen measurements cover a synthetic default graph.
Named graphs, concurrency, sustained ingestion and cold storage each
need their own controls.

The [five follow-up campaigns](packed-followups.md) add BGP seeds,
skewed probes, multi-list feedback and mixed encodings, including the
cases where a faster suite hid slower individual joins.
