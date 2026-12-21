# One image from two orders

The [protocol](protocol.json) fixes two different questions before data
collection. Both use the 1,253,567,798-row immutable four-index store from
the [projection study](../unified-scale-01/protocol.json). No worker opens
a database for writing. All experimental code is outside production.

```mermaid
flowchart TB
  subgraph previous[In-memory construction]
    I[100M SPO records] --> R[Load and rearrange]
    R --> A[Unsigned D image]
  end
  subgraph proposed[Ordered construction]
    I --> S[Charged POS sort and file]
    I --> W[Stream writer]
    S --> W
    N[Full snapshot] --> U[Native POS feed]
    N --> V[Native SPO feed]
    U --> X[Stream writer]
    V --> X
    W --> B[Projected D image]
    X --> C[Full D image]
  end
  A --> D[Whole-file equality and 697 probes]
  B --> D
  B --> E[Six strict ordered comparisons]
  I --> J[Six separate reference sorts] --> E
  C --> F[Independent reopen and two strict scans]
  N --> G[New SPO and POS readers] --> F
```

## What is measured

* **Projection.** Four fresh builders in batch, stream, stream, batch order.
  Each stream launch starts with a distinct sort of the same 100M rows.
  Report both builder-only throughput and throughput including that sort.
  Account for 2.4 GB of POS temporary data per streamed launch even when no
  other scratch is written. Existing source and final output are separate.
  All builds must have identical section sums, lengths and SHA-256 digests.
  The full result check precedes a cold-input run and a warm-input run of
  the same 697 logical operations from the primary packet. Cold and warm
  refer to kernel residency of specified files at launch. Neither implies
  cold CPU caches or a fresh physical device. Record per-operation latency
  and worker wall time separately.
* **Enumeration.** Select the first streamed launch in advance. Make a
  separate strict comparison in each of SPO, SOP, PSO, POS, OSP and OPS.
  Each oracle reads, permutes and sorts all source rows independently.
  Charge its CPU, memory and backpressure. Comparison tests every field,
  strict increase, cardinality and exact end of file. Reader scan time
  includes pipe waits. These are correctness runs, unsuitable for ranking
  raw scan bandwidth. A failed designated launch has no substitute.
* **Full snapshot.** Run the builder once with concurrent new POS and SPO
  readers, each hashing and checking its own order. Reopen with a second
  reader revision and make two additional ordered checks against fresh
  native feeds. Total migration time includes both producers and the pipe.
  This measures migration of already indexed integer IDs. It excludes text
  parsing and fresh dictionary construction. Report the original dictionary
  and manifest explicitly when estimating a combined footprint. The new
  image alone is an index. Full-data SOP, PSO, OSP and OPS have no coverage
  in this protocol. The derived projection and this full run share data,
  so they are not independent test sets.
* **Limits.** Use a 24 GiB address-space limit per process, an additional
  sampled 24 GiB sum of RSS for pipe workers, a 22,528 MiB internal grant
  and a 4 GiB disk reserve. Sampled peaks can miss spikes. Per-process
  high-water marks can double count pages and peak at different times.
  The memory grant bounds explicit arrays and excludes allocator overhead,
  file buffers and feed processes. The deadline is 360 seconds per
  projected phase and 2,700 seconds per full phase. Keep every refusal,
  cache-preparation failure, timeout and disagreement in the denominator.
  Skip dependent work only when its own preconditions cannot be met.

The image supports a numeric set of unsigned triples. Reusing a dictionary
does not validate SPARQL term identity, named graphs, updates, HTTP or
bag semantics. These costs and semantics belong in separate experiments.

## Reproduction

Fetch the measured pins before building. The adapter snapshot contains
the cross-package binding, and each standalone writer supplies its own
implementation. The script explicitly overlays the adapter conformance
test. This prevents later source changes from changing the comparison.

```bash
git fetch origin codex/vldb-one-image-launch codex/vldb-native-probes-pin \
  codex/vldb-succinct-stream-verifier codex/vldb-succinct-ordinal-pages
git worktree add --detach /tmp/tl-orders 64b209b533c4cc805fd5ab9e4c65b6397f0f0f50
cd /tmp/tl-orders
T=bench/vldb/unified/trial
bash "$T/order_build.sh" /tmp/tl-order-build
export TL_ORDER_SUITE=/tmp/tl-order-build/tools
python3 -B "$T/order_cases.py" "$TL_ORDER_SUITE"
(cd "$T" && python3 -B -Werror -m unittest test_order_run)
```

Use Rust 1.100.0 and Python 3.11 or newer on Linux x86-64. For an
independent replication, finish the parent scale census and packet on
the same boot first. Set `STORE` to its immutable snapshot and `PRIMARY`
to the directory containing `host.json` and `source/rows.bin`. Place the
parent registration beside it as `$PRIMARY/../protocol.json`. Use a new
output directory, preserve every exit status and run the phases serially.

```bash
driver=$(git rev-parse HEAD)
export RAYON_NUM_THREADS=1
ulimit -v 25165824
python3 -B "$T/order_register.py" "$TL_ORDER_SUITE" "$driver" \
  "$(cat /proc/sys/kernel/random/boot_id)" "$PRIMARY/../protocol.json" new.json
for part in native projection
do
  code=0
  python3 -B "$T/order_run.py" "$part" new.json "$part" \
    --execute "$TL_ORDER_SUITE" "$STORE" "$PRIMARY" || code=$?
  echo "$code" >"$part.status"
  python3 -B "$T/order_run.py" "$part" new.json "$part"
done
```

The checked-in [freeze](freeze) binds the original registration, wrapper
and transfer checksums. [The offline verifier](recheck-orders.py) checks
archive membership and hashes, including the signatures of large files
retained on the measurement host, then reconstructs every successful phase.
A rebuilt binary may have a different checksum. Use the new registration
for that build and label it as a separate experiment.

## Initial controls

[Linux build records](linux-smoke.json) preserve an early adapter failure
from omitting `wdbench/src/memory.rs` and the corrected package. Both
stream implementations accepted the registered billion-row preflight and
rejected the 16 GiB grant. Preflight is a capacity calculation, with no
evidence yet of resident peak or a completed load. Three constructed
relations cover duplicate POS inputs, the two u64 extremes, sparse IDs,
skew and repeated structure. All 18 ordered comparisons passed and all
54 corrupted, truncated or extended inputs were rejected. A separate
macOS build reproduced all three construction reports exactly. Simulated
cache receipts in unit tests are excluded from the measurement ledger.
