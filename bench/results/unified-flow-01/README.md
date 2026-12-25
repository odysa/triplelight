# Full-relation migration and native probe registration

The [measured results and replay](analysis.md) cover the two migrations,
720 executed probes and two refused warm batches.

The [registered order](protocol.json) fixes 14 launches on the same Linux
boot as [the projection](../unified-scale-01/protocol.json). Use the exact
1,253,567,798-row immutable four-index snapshot. Retain every attempt,
including a refusal at admission. No experiment changes the database.

```mermaid
flowchart TB
  subgraph before["Projection"]
    S[Native SPARQL snapshot] --> P[SPO systematic 100M rows]
    P --> B[Measured independent layouts]
  end
  subgraph after["Full relation"]
    S --> U[Checked ordered SPO reader]
    S --> V[Checked ordered POS reader]
    U --> E[Adaptive strip writer]
    U --> F[Grammar migration]
    V --> F
    U --> T[One-pass probe reference]
    P --> Q[Four fixed anchor ranks]
    Q --> T
    E --> X[Ordered grid probes]
    S --> Y[Native probes]
    T --> R[Compare ordered results]
    X --> R
    Y --> R
    U --> Z[Full ordered comparisons]
    V --> Z
    E --> Z
    F --> Z
  end
```

## Scope

Measure the cost of migrating already ordered data. A complete raw SPO
file would occupy 30,085,627,152 bytes. The new writers receive bounded
pipes, without materializing that file. E receives one SPO stream and
F receives independent SPO and POS streams, each with a separate reader.
The measured process group includes each snapshot open, decode, order
check, SHA-256 digest, stream transfer, writer, output flush and data sync.
No elapsed-time cap is reset inside one phase. Report logical triples
migrated per second separately from input rows read per second. F reads
twice as many input rows. A parse, dictionary build and external sort
are outside this experiment. This cannot establish N-Triples ingestion
throughput.

Require a cold start for the specified input order files and, on
validation, the candidate image. Other snapshot components opened by a
reader can be resident. Each measured probe process starts with its entire
input file set checked by Linux `mincore`. E checks its sole image, A all
six snapshot files. Preparing and testing pages is outside the measurement,
with preparation time recorded. A failed cache check fails the phase.
These conditions concern host file pages at launch. Later requests in a
batch can benefit from earlier ones. Device and CPU caches are uncontrolled.

Each stream has a 2,700-second phase cap. Probes have a 600-second batch
cap, no additional workers and a fixed within-batch request order. Every
process inherits a 24 GiB address-space limit. The streaming monitor also
stops the group above 24 GiB sampled aggregate RSS or below 4 GiB free.
The 20 ms polling interval can miss short spikes. Shared memory can be
counted twice. Report the largest per-process RSS and sum of high-water
marks alongside sampled RSS. Track allocated scratch blocks separately
from serialized bytes. Keep full and partial images in the evaluation
directory. Include their digests and lengths in the portable inventory.

## What constitutes a match

1. Pin all store files, releases, traces and successfully captured stream
   digests. Use four draws with replacement from the registered systematic
   projection, seed 21764. Flip bit 62 in the object for negatives.
   A separate complete SPO pass rejects absent positives or present
   negatives before any probe timing can qualify. No resampling.
2. Compare reconstructed SPO row by row to a fresh producer for both
   images. For E also attempt an independent POS comparison at the end,
   even if an earlier probe fails. F uses a separately charged cycle-walk
   open and a 6 GiB sweep budget. Report declines. F has no six-order
   probe arm here. All build numbers are conditional on validation,
   with unverified images reported separately.
3. A and E each answer 120 requests per start. For each of the six orders
   and each anchor, test a positive and negative full key, two-coordinate
   prefix, single-key range and lower-bound seek. With two coordinates
   fixed the remaining IDs increase even in the reference SPO stream.
   The known second coordinate exists, so the first third coordinate of
   that pair resolves its seek. Require the same counts and ordered
   64-bit folds as this independent filter. Fold collisions remain
   possible. The full-stream comparisons use exact row equality.
4. Report cold A E E A and warm E A A E without pooling starts. Show
   the number of successful batches, timings including process launch,
   individual request p50/p95/p99 by nearest rank, and open costs where
   available. The disk baseline opens one snapshot. E reopens its archive
   per request and pays index navigation. Charge synthesized orders in
   full. Four anchors cannot characterize WDBench latency. These are Rust
   primitive probes, outside the separate HTTP and embedded SPARQL study.

Charge every payload, navigation, replica and framing byte. Show image
bytes per distinct triple and the additional cost of the unchanged
dictionary plus native manifest. The latter is an accounting proxy.
Neither prototype supplies a bootable full-store manifest here.

## Reproduce

The [protocol](protocol.json) records source IDs, compiler, Linux binaries,
drivers and build evidence. Build with Rust 1.100.0 at the respective
revisions. Use separate checkouts per source. In `bench/vldb/unified`
of each checkout, use these commands with `suite` set to a fresh absolute
directory.

```sh
# tile at the tile revision
rustc +1.100.0 --edition=2021 -O -D warnings adaptive/panel.rs -o "$suite/tile"
# grammar at the grammar revision
rustc +1.100.0 --edition=2021 -O -D warnings radical/study/ingest.rs -o "$suite/grammar"
# production adapter at the baseline revision
cargo +1.100.0 build --manifest-path production/Cargo.toml --locked \
  --bin native-probes --bin production-feed --release
cp production/target/release/{production-feed,native-probes} "$suite/"
```

For a new machine create a distinct registration with its boot ID,
binary digests and unchanged design. At the driver revision use
`trial/native_flow.py PROTOCOL SUITE STORE PRIMARY OUTPUT` through
Python 3.11 or later under `ulimit -v 25165824`. PRIMARY names the scale
run's result directory. The [archived launcher](wd2-flow-vm) refuses any
other boot in the original run. Its [file inventory](drivers.sha256)
covers the Python and shell source shipped to the VM.

```sh
# From the driver checkout, with the registration and raw output available
t=bench/vldb/unified/trial
python3 -B "$t/flow_replay.py" "$OUTPUT" "$PROTOCOL"
# For the portable archive use the omitted image sizes and digests
python3 -B "$t/flow_replay.py" result protocol.json --inventory flow.inventory
```

The full archive checker requires a private, empty extraction directory
containing the authenticated `flow.tgz`. Give `recheck-flow.py` the
campaign directory containing `bench/vldb` at the pinned driver revision,
the protocol, driver hashes and transfer manifest, followed by `flow`.
It verifies the archive contents independently of the retained VM images.
A run without a final receipt stays incomplete.
