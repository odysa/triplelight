# Which parts of a single-copy relation actually compose?

**The smallest image can make useful queries much more expensive.**
On the larger graph a plain single-order control has a smaller index
than D, E or F. Its 106 kernels took about 996 ms in total per start.
The corresponding six-copy control took about 0.83 ms. Both numbers
come from a shared developer host. They identify a gap worth investigating
in controlled trials. Neither is a service-level measurement.

The study uses [two biased YAGO 4.5.0.2 subsets](../system-yago-v1/).
That record credits the YAGO team at Télécom Paris and gives the source
digests, selection and CC BY-SA 3.0 terms. The [independent panel](../../vldb/unified/panels/)
freezes the compressed-ID requests and complete expected sequences.
The [process contract](../../vldb/unified/trial/) explains every reader
and measurement boundary. All alternative formats stay opt-in.

## Storage and construction

| Arm | Compact index B | Compact B/triple | Expanded index B | Expanded B/triple | Expanded build ms | Expanded peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Native V5 | 5,189,615 | 30.934 | 16,089,522 | 26.473 | — | — |
| Rewritten four orders A | 5,189,711 | 30.934 | 16,089,618 | 26.473 | 536.9 | 52.4 |
| Six independent B | 8,162,467 | 40.854 | 24,947,280 | 35.315 | 818.7 | 52.8 |
| Shared POS C | 5,108,867 | 30.665 | 15,210,115 | 25.595 | 433.4 | 52.8 |
| Succinct D | 1,866,384 | 19.845 | 7,833,832 | 18.232 | 317.2 | 58.6 |
| Priced slices D-rows | 1,830,512 | 19.726 | 7,802,216 | 18.201 | 308.2 | 56.7 |
| Adaptive E | 2,377,449 | 21.551 | 7,726,644 | 18.125 | 174.5 | 93.8 |
| Anchors with direct fold | 1,983,392 | 20.236 | 7,181,980 | 17.581 | 265.5 | 94.6 |
| Grammar F | 4,450,539 | 28.468 | 18,184,347 | 28.564 | 260.4 | 152.6 |
| Plain single order | 3,898,505 | 26.626 | 5,954,162 | 16.356 | 39.5 | 57.5 |
| Plain six orders | 21,570,288 | 85.592 | 69,956,168 | 80.243 | 462.9 | 121.9 |

Index bytes include all framing, navigation and redundant payload in the
image. Only the native store lacks the 96-byte adapter envelope for the
A–C format. Bytes per distinct triple include the unchanged native term
dictionary and manifest. There are 299,694 and 1,001,790 triples. The
external bytes alone on expanded YAGO are 10,430,967, leaving 1,590,513
bytes for the entire index under a 12-byte target. None fits.

Build milliseconds are the average of two starts for load plus
construction plus file sync from identical, already sorted SPO triples.
Peak RSS is the larger build process reading. Building the native graph
also entails parsing, dictionary assignment and external sorting, so we
omit its rate here. The [complete report](report.json) retains the
individual process measurements including CPU, sampled temporary space,
open time and the disjoint byte classes for all 25 arms. A word of
caution about Pareto frontiers is important here. The reported four
dimensions are persisted bytes, construction time, maximum build RSS
and total timed kernel work. Separate frontiers for each order show
sensitivity to the run. The native arm lacks a corresponding build,
so only rebuilt arms are eligible. These frontiers are exploratory.

## Why two packets

The first pilot asked 755 mixed questions per arm. All six sequences
were checked in full. Only 18 intersection probes returned any rows
on either graph, including 15 self comparisons per graph. The other
three were predicate intersections. Just one of the 34 combined join
probes was nonempty. We kept those outcomes and added a separate
packet of nonempty requests. On each graph this adds 36 intersections,
17 joins, and the 53 corresponding scalar checks. The 17 joins
produced 59 and 65 witness rows respectively. A repeated
second component still contributes once per distinct witness pair.

All ten original arms passed both packets on both graphs, giving 17,220
ordered pilot proofs. The later process matrix used 25 arms in mirrored
order on two graphs for 100 starts. Every start passed its 106 ordered
proofs and its 106 timed checks. Both runs produced the same bytes for
all 24 rebuilt arms. The nine comparable pilot images also agree. The
timing fold alone cannot verify correctness. Each proof additionally
checks the complete SHA-256, row count, slot and scalar as applicable.
These ID experiments do not establish term conversion, SPARQL bag
semantics or HTTP performance.

## What helps and what does not

* On both graphs the four D policies from pricing through certificates
  have identical image digests. Expanded kernel totals were 3.56 and
  3.51 ms for pricing and 3.11 and 3.10 ms for certificates. Both charged
  214 decoded triples and 18 sorted positions. A faster clock alone
  cannot establish that an optimization fired.
* E's direct anchor fold used the same image and halved decoded triples
  from 208 to 104 on compact and 152 to 76 on expanded. Its compact
  total went from 1.82 to 4.26 ms in one order and 1.05 to 0.95 ms
  in the other. Expanded totals fell in both orders. Keep the mixed sign.
* F runs with reverse routing used 16,421,757 bytes on expanded versus
  18,205,243 with mirrored routing. Kernel totals rose from 1.14 and
  1.04 ms to 15.34 and 12.65 ms. In the default F recipe the index
  alone already exceeded the native index on the larger subset.
* Unknown file residency, concurrent development work and two starts
  make this unsuitable for causal latency claims. The median of the
  two kernel sums is a descriptive statistic. The nearest-rank p50,
  p95 and p99 values in the report are over heterogeneous requests.
  A high percentile over a handful of queries is often the maximum.

## Reproduce and audit

Use the native builder at [6970eab1](https://github.com/odysa/triplelight/commit/6970eab1b94a4c56be38da709698a2d6f0930c3f),
the pilot at [930ae6ff](https://github.com/odysa/triplelight/commit/930ae6ff4f5b991a385c387f9a55a5103b3aa1c9)
and the matrix at [d4b8841f](https://github.com/odysa/triplelight/commit/d4b8841fb4c8267d4cfd4550e5da0cd4aed5dbd9).
The positive run used one Rayon thread, Darwin arm64, Rust 1.100.0
release and Python 3.14.5. Use the commands in the process contract
with the corresponding working directory and a new output directory
per graph. For the first mixed pilot set `--draws 17 --seed 1976`.
Run `proof` with the mixed packet and then the independent positive
packet against the same image. For the measured matrix use the
positive packet, `--starts 2 --timeout 150` and all recipes at that
revision. Do not enable eviction or priming for this replication.

The compressed JSON files retain pilot and matrix outputs, including all
operation logs. The pilot's host-specific temporary paths and process
names in scratch warnings are redacted. [capture.py](../../vldb/unified/trial/study/capture.py)
encodes the original directories. The verifier checks archive and binary
identity, dump and packet digests, setup, order, serialized sizes,
process outcomes and the actual ordered results. No archive member
is executed. Replay from the repository root with the standard library.

```sh
cd bench/vldb/unified/trial
python3 -B -m unittest study.test_audit
python3 -B -m study.report | cmp - ../../../results/unified-yago/report.json
```
