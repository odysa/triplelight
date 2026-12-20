# Replaying the physical index operations of the shared guard

The [Rust recorder](../crates/triplelight-exec/src/bgp/product/shared/capture.rs)
runs the [scoped guard](crj-disjoint-shared.md) directly on the 962
requests of the [independent comparator](crj-guard-oracle.md).
It receives only integer inputs. The recorder has no expected answers
or hints about proof order. Scans, counts and dictionary operations
cause a test failure. Every actual snapshot seek records its permutation,
prefix, lower bound and returned ID.

```mermaid
flowchart LR
  subgraph Before
    Q["Synthetic case"] --> H["Modeled support lookups"]
    H --> B["Independent bag and proof oracle"]
  end
  subgraph After
    Q --> G["Group seeds by active graph"]
    G --> R["Rust BGP guard with a recording snapshot"]
    R --> P["Physical seek transcript"]
    G --> V["Recompute each successor from graph triples"]
    P --> V
    V --> B
    B --> C["Check whole-group decision and OPTIONAL survivors"]
  end
```

## Scope of the experiment

The [verifier](../bench/vldb/crj/guard_oracle/bridge.py) constructs
the effective active views and mandatory inputs independently. Within
one request each distinct view forms one invocation with its own limit
of 32 seeks. In particular, a variable GRAPH can use two calls. This
differs from a single budget across a whole query in the earlier
simulation. The Rust guard stops on the first undecided input and
retains every input if that occurs. The independent interpreter checks
the final projected bag under this decision, including duplicates and
OPTIONAL survivors. This is a test of the index guard boundary.
The separate graph tests cover the outer SPARQL dispatch and the
merged graph implementation.

The raw [transcript](../bench/results/crj-guard-shared/seeks.txt.gz)
has one line per invocation. The first three integers are the invocation
number, the empty decision and the seek count. Every seek then uses five
integers for order (1 for SPO, 2 for POS, 3 for PSO), two prefix IDs,
the lower bound and the successor. Zero in the second prefix position
means a one-ID prefix. Zero as the answer means exhaustion. All actual
synthetic term IDs are positive.

The verifier independently computes the first physical key at or
above the target in the requested order. For ground triples it requires
equality with the bound object. An isolated factor needs only an
existence test. The verifier reconstructs its logical count from
the graph after checking whether the observed seek proves absence.
The logical proof replayer then rejects unsupported changes of the lower
bound or reuse across different graph and binding keys.

## Results and retained misses

The [summary](../bench/results/crj-guard-shared/summary.json) records
5,351 physical seeks across 1,058 invocations. The p50, p95 and p99
counts were 4, 14 and 27. The maximum was 32. There were 1,974 input
bindings paired with active views, including 1,208 with no extension.
The guard could skip 1,002 of them in complete groups. It found 76 more
individual proofs that it discarded on an inconclusive group. The rest
of the empty frames had no retained individual proof. All projected
bags agreed with the independent interpreter.

An invocation can be skipped only if every distinct relevant binding
admits a proof. Under exact binding reuse and no other sharing, the
offline optimum for this goal is the sum of the shortest support
certificates over those bindings. Each class requires a separate proof
and their concatenation attains the bound. A single infinite cost makes
the whole certificate impossible. The offline calculation is separate
from the actual probes.

| Measure | Count |
| --- | ---: |
| Empty groups | 612 |
| Groups with a certificate within 32 seeks under this rule | 610 |
| Groups completely disproved by Rust | 602 |
| Paid seeks on the successful groups | 2,717 |
| Offline minimum for these same groups | 1,344 |
| Empty requests across all their views | 516 |
| Requests completely disproved | 506 |

The aggregate cost ratio on successful groups is 2.022. The largest
individual ratio was 4. Neither statistic gives a competitive bound.
This experiment is independent of the CRJ reachability guarantee.
All eight budget misses are mixed inputs in the alternating-hole
family. They repeat a fixed center, include a bound leaf and later
include a seed unbound on every relevant variable. The two remaining
empty groups are cyclic counterexamples with overlapping projections.
The report retains all ten by case and graph. This finite workload
does not estimate how often a real BGP benefits or how many bytes a
probe reads from a storage device.

## Reproduction

The first command checks the committed transcript. The second generates
the fixtures again in a temporary directory, runs the Rust recorder and
requires a byte-for-byte match. The project dependencies must already
be available for the offline Cargo test.

```sh
b=bench/results/crj-guard-shared
python3 -B -m bench.vldb.crj.guard_oracle.bridge "$b"
python3 -B -m bench.vldb.crj.guard_oracle.bridge "$b" --rebuild
python3 -B -m unittest discover -s bench/vldb/crj/guard_oracle -t .
```

To capture an independent result use `--capture` with a new directory.
The recorder refuses to replace an existing transcript.
