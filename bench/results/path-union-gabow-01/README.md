# When does a smaller cycle search pay off?

For a positive path with equal endpoints, a vertex qualifies if it can return to itself after at least one step. Earlier DFS calls can finish while their vertices still await a component decision. **G** uses two bit stacks and paged active slots to recognize when probing those vertices cannot change the decision. **K** keeps lowlink frames and a 16-bit active index. Both restore the same answer order.

This local synthetic crossover found a trade-off. With a **1 MiB** query allowance, G answered all ten pressure requests across embedded Rust and HTTP. K answered eight. On the largest fan graph, G reduced predicate successor probes from **1,048,578 to 5,114** with p first. On ordinary inputs, the directly matched traversals made identical numbers of successor probes. G was slower in **23 of 44** ordinary comparisons and **1 of 32** fan comparisons. The only fan loss was the first HTTP pass with 32 vertices and q first. Each comparison covers a single query, interface and pass over eight paired blocks.

![Change in native request time across both interfaces and passes](overview.svg)

[Full results](RESULTS.md) include the reversed predicate order, disabled controls and [all 18 memory-limit failures](failures.tsv). All 2,208 scheduled requests were attempted, and 2,190 returned verified answers. A failed attempt supplies no speed ratio. The experimental path search remains **off by default**. These workloads cannot establish an improvement on production graphs.

## What the crossover measures

* **Two builds.** K and G use `TL_PATH_UNION=sparse` in [different source trees](../path-union-gabow-source-01/README.md). U and W leave it unset in K and G respectively. The fan challenge omits U and W. Stress has diagnostics only. For each successful diagnostic call the verifier checks the typed unary answer bag, blank-node equivalence and any required order. Timed calls repeat the answer checks without trace logging.
* **One local macOS boot.** The operator checked that the boot matched at launch. Uptime samples before and after were consistent. The portable runner has no macOS boot identifier. The planned quiet session had background activity. The two samples put `fseventsd` near one core and `WindowServer` around 0.74 cores. Treat latency as exploratory.
* **Serial workers.** A fresh process ran each interface, arm and block. First means a query's first occurrence in that process. Repeat means its second pass in the same order. OS caches were never flushed. Snapshot creation, verification, readiness checks and earlier requests could warm data. Each profile shared a snapshot, with a 32 MiB configured cache and one Rayon thread.
* **Different clocks.** Embedded Rust measures execution and consumption of ID rows before typed serialization. HTTP includes a new loopback connection through body receipt. Wall time covers the enclosing client exchange. Compare arms within each interface. Prespecified order and [resource settings](kit/README.md) are archived with the producer.

## Offline verification

Run from this directory with CPython 3.12 or 3.14 and the standard library.

```sh
PYTHON=python3.12 sh verify.sh
```

For a staged copy, append `--source DIR` pointing to the sibling [source identity](../path-union-gabow-source-01/identity.json) directory. Append `--emit NEW_DIRECTORY` to export the decompressed readings, exact report and regenerated tables. Replay uses no engine, sockets, external datasets or Git history.

The verifier rebuilds graph and case hashes, worker assignments and reference answers. It rechecks all calls against 24 distinct synthetic response bodies and one HTTP error body, verifies 128 diagnostic markers and recomputes the [registered report](record.json). The archived report bytes have a fixed digest. For platform logarithm differences only, recomputed geometric means allow relative error up to `4e−15`. Independent tables take three square roots of the product of eight integer timing ratios. Strict losses compare products before rounding.

| Files | Interpretation |
|---|---|
| [Cases](cases.tsv) and [contrasts](contrasts.tsv) | All native comparisons, including losses. Positive change means the tested arm took longer than its reference. |
| [Blocks](blocks.tsv) and [clocks](clocks.tsv) | Native and wall totals, nearest-rank p50/p95/p99 and serial requests per summed service second. Short tails are descriptive. |
| [Diagnostics](diagnostics.tsv) and [probes](probes.tsv) | Decisions, component charges, active and DFS peaks and conditional physical seek predictions. A missing trace gives no direct credit. |
| [Workers](workers.tsv) | Launch through readiness, process lifetime and peak RSS. HTTP exit −15 records the expected teardown. |

[The compressed capture](readings.json.xz) uses relative clocks, synthetic responses keyed by digest, and selected receipt fields. It excludes private command paths, host identifiers and unrelated logs. The registration and acquisition digests bind the retained originals. Public replay cannot independently attest the host or the mapping from source to executable. A custodian with the originals can run `python3.12 -IBS -Werror extract.py --work "$WORK" --before "$BEFORE" --after "$AFTER"` with the two operator snapshots to repeat extraction. The [original acquisition kit](kit/README.md) is preserved verbatim for separate fresh experiments.
