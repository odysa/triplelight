# Collection and verification protocol

## Inputs and scope

The [preceding study](../incidence-billion-01/METHODS.md) fixes the V5 snapshot, dictionary, feed, calibration and emitted predicate-first streams. [audit.py](audit.py) pins six upstream files by SHA-256 and checks the earlier PSO and POS comparison receipts. The single segmented file has SHA-256 `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8`. New assignments of the same RDF terms to different numeric IDs can change every stream.

The [recorded driver](capture.py) is byte-preserved. Only the `whole` scope belongs to this experiment. The launch sequence is SPO, OSP, SOP, OPS, PSO, POS. Each order starts a fresh reader. Each worker receives a one-thread Rayon setting and shares the run’s private scratch directory. The Linux soft and hard virtual address limits are 12 GiB per process, with a 2 GiB override and 4 GiB per-file limit for the reference sorter. The reader admits at most 300 million rows and 3 GiB per predicate, with a logical budget of 300 million cells. It refuses a whole-image work estimate above 10 GiB. The model includes packed column payload, validation buffers, spans and radix queues. It excludes allocator and process overhead.

Admission reads the segmented directory, then traverses the frames through a 64 KiB buffer and moves validated columns into a vector. Predicate-first orders stream a single cursor at a time. The remaining orders merge up to 8,604 predicate cursors by anchor key. Predicate-last orders with a shared anchor also merge the tails. No expanded collection of triples is sorted by the candidate.

Each launch has a 3,450-second deadline. On Linux with 4 KiB pages the meter requests eviction and checks that every listed file has zero resident pages before worker creation. The four live comparisons check the segmented image followed by all six V5 files, totaling 8,412,126 pages per launch. The two digest comparisons check only the image, 1,954,212 pages each. This check concerns those files at that instant. CPU, device and other caches remain uncontrolled. The driver checks the input identity set before and after the six stages and rehashes the segmented image.

## Reference argument and consistency checks

The [feed](../incidence-billion-01/feed/README.md) enforces strict increase and checks the V5 graph dimensions. In each live comparison the driver reads at most 1 MiB per side, requires equal contents through simultaneous EOF and records a digest of the equal stream. Matching prefixes followed by a failed writer, incomplete counts or different exit status cannot pass. The driver compares stdout in memory. The full raw streams are never staged.

For SOP and OPS the [reference filter](reference/reorder.rs) changes `(a,b,c)` into `(a,c,b)` and sorts each equal-`a` group by the pair `(c,b)`. Swapping is a bijection on each group. Previous and next groups already have strictly ordered first keys. Concatenation preserves all rows and gives the unique target order. The filter checks order on input and output, exact group multiplicity and count, and two canonical SPO diagnostics. The commutative diagnostics detect some implementation errors. The evidence for the transformed stream comes from the live byte comparison. Replay also requires the raw sources in SPO and SOP, and in OSP and OPS, to have matching SHA-256 values within each pair.

The [published predicate census](../incidence-billion-01/data/whole.csv.gz) supplies independent checks on queue work. Let `A` count distinct (leading term, predicate) pairs and `G` count distinct leading terms from the sorter. Subject and object values of `A` are 825,288,511 and 369,686,747. In SPO and OPS each anchor is enqueued or bypasses the queue exactly once. In SOP and OSP the excess of pushes plus bypasses over `A` counts every output row at a shared anchor. With `P` predicates and `N` rows this excess must lie between `A−G+ceil((A−G)/(P−1))` and `N−max(0,2G−A)`. Each shared key absorbs at most `P−1` duplicate anchors. At least `max(0,2G−A)` keys are private to one predicate. The largest unresolved subject group in SOP must equal the largest subject degree in the sorter.

[SOP and OSP](data/reader.csv) count a second queue operation for each row in a group that spans multiple predicates. The reader enqueues a leaf or bypasses the queue while the same cursor remains the winner. Thus `shared_tail_rows = queue_pushes + bypass − A`. SOP gives `1,693,280,135 + 379,342,485 − 825,288,511 = 1,247,334,109`. OSP gives `275,106,335 + 634,694,961 − 369,686,747 = 540,114,549`. The anchor and leaf counts describe work, with one output per triple. The combined counts provide no direct CPU-time attribution.

## Temporary disk and memory

The reference sorter holds up to 2²⁵ pairs of 16 bytes each. A larger group writes [unlinked sorted runs](reference/spill.rs) and merges them before processing the next key. At most 38 runs are possible on this input, below the 64-run compaction threshold. For the maximum global degree `D`, the largest live logical spill is zero at or below the threshold and `16D` bytes above it. The pair capacity field reports bytes reserved for pairs. Vector growth may temporarily hold two allocations.

The per-predicate maxima bound `D` from below by their maximum and from above by their sum. The subject interval is [8,307, 97,154], so SOP cannot spill. The object interval is [37,280,216, 88,208,352], so OPS must spill between 596,483,456 and 1,411,333,632 bytes at peak. These are bounds from the earlier census. Cumulative spill writes and peak live bytes are distinct quantities.

A stronger bound checks the cumulative write count. For `k` spilling objects, each predicate with `n` rows, `g` objects and maximum degree `d` can contribute at most `min(kd, n−max(g−k,0))` rows. Summing over all predicates bounds every choice of those `k` objects. At `k=8` the upper bound is 247,393,036 rows, below the 268,435,464 needed for eight spills. Thus at most seven objects can spill. This check needs no identities beyond the published aggregate census.

The independent [OPS sorter](data/resources.csv) observed a maximum degree of 37,280,466. Exactly one object spilled, so `16 × 37,280,466 = 596,487,456` bytes is both the peak live payload and the cumulative logical write count. The sorter reserved a 536,870,912-byte pair vector and reached 540,672,000 bytes RSS. The SOP maximum degree of 8,345 fits in a 262,144-byte pair vector. Its process peak was 29,646,848 bytes RSS.

The temporary-directory meter sampled allocated blocks about every 10 ms. Each sample reported zero bytes. Unlinked runs escape directory enumeration, so these observations give no upper bound on physical temporary storage. The spill counters describe logical file content. They exclude filesystem allocation rounding, metadata and journal costs. The candidate writes its output to the pipe and the spill here belongs to the independent reference.

Linux `wait4` reports per-child peak RSS and block-I/O counters. RSS is converted from KiB to bytes. The [reader](data/reader.csv) peaked between 8,011,653,120 and 8,011,943,936 bytes across orders. The modeled working set of 8,083,239,280 bytes on every launch is a preflight estimate. Actual process peaks are separate observations. A sum of individual peaks bounds the simultaneous sum of those per-process RSS figures from above. The largest such upper bound was 9,789,009,920 bytes for OPS. Shared memory can be counted repeatedly and the maxima can occur at different times. These figures exclude the Python supervisor and do not measure whole-machine or container peak memory.

The timer starts before spawning and stops after the waits. Opening includes directory parsing, reading all frames and validating packed columns. The reported opening range uses the minimum and maximum of six `open_ns` values. Reader scan timing includes the comparator’s and sorter’s backpressure. Cache setup, the driver’s outer image hashes and the later audit are outside the timed pipeline. The reference workloads differ, so these timings cannot isolate or rank candidate scan latencies.

## Evidence boundary

The [private exporter](prepare.py) checks the original archive, every unpacked member and four external SHA-256 commitments. The code reads each archive member in order without extracting files. A missing, duplicate, unexpected, non-regular or changed member fails the audit.

| Private object | SHA-256 |
|---|---|
| Compressed archive | `c2f88f80cea78dda9337e0b94160dab3cdfc5f6332017b11d81f71bade2a4cf7` |
| Observation manifest | `a706adfcc64345cfd1578615dfbdad92169b0697dd87d54fbf5be3273bd3026f` |
| Build record | `682344a494f0197e56616cbb4736e53acbf3f7322faa5c250b5d1342077a069d` |
| Six-order capture manifest | `dcac12e54ec74747fb44dadc2ba51778a32ae6f2218f699d532513c4dcea0d52` |

The [build record](data/build-record.txt) contains 56 commitments. Ten binary files remained on the machine. The archive includes the other 46 build files, the build record itself, 36 capture files, their manifest, the ordered path list and the observation manifest, totaling 86 regular files. The recorded `all` binary is the six-order reader. The program named `reader` in the wider build record was a separate tool. Only `all` and `reorder` from that build were used here, together with the previously pinned `fullfeed`. The original build outputs show 64 passing reader tests and five passing reference tests. All twelve measured workers and the driver exited successfully. The archive contains a single six-order acquisition and no failed attempt.

The exporter checks the exact commands and process order, identity agreement with the earlier boot and stock files, cache coverage, stage results, console and final summary. Absolute paths, timestamps, file identifiers, boot identity and free-form logs stay private. Checks requiring those private fields remain attestations by the exporter.

The [public packet](data/receipts.json) preserves the six-order capture manifest as relative names and digests. It retains 25 original JSON records with their key order, including the twelve worker reports, six usage records, six verification records and final summary. Replay reconstructs the single-line bytes including final newlines, validates each original manifest entry and checks the external capture commitment. The build and capture records also allow public reconstruction of the path list and observation manifest. Only the private exporter can rehash the archive and the omitted files. Replay checks schemas, limits, counts, reference agreement, queue and spill bounds and all three regenerated CSV tables against the [projection commitments](data/pins.json) and release checksums. A trusted revision or independently retained manifest hash anchors the package.

For historical export, set `RAW` to the private `check655` directory. Its parent must contain the sealed archive, observation manifest and path list. Set `PREVIOUS` to the directory with the earlier `whole01-CAPTURE` and `whole01/plan.json` and `NEW` to a fresh output path.

```sh
python3.12 -IBS -Werror prepare.py "$RAW" "$PREVIOUS" "$NEW"
diff -r data "$NEW"
```

For a separate sealed failure append `--failed "$RECORD_SHA" "$CAPTURE_SHA"`. This mode requires a nonzero exit. It writes `failure.json`, returns nonzero and emits no success tables. It retains file digests, order states, available exit codes, timings and a bounded error classification. Keep every failed attempt. An unsealed or damaged run must be retained privately and investigated separately. Substituting receipts from another attempt changes the seals.

## Independent replication

To reconstruct only the reader, set `READER` to the [bounded decoder's restored source](../incidence-reader-01/README.md) and `NEW` to a fresh directory. The script checks both source inventories and the patch with zero fuzz. The resulting Rust source manifest has SHA-256 `404628142b5aaba1d0562e223f72fb59ec52da0f7f87bf0b8938400242b50ff5`.

```sh
sh restore.sh "$READER" "$NEW"
```

For a separate Linux run, start with a fresh completed [conversion replication](../incidence-billion-01/METHODS.md). Preserve its `SOURCE`, `STORE` and `RUN` absolute paths, fullfeed binary, reference logs and `graph.seg`. Set and export `READER` as above. Use the same Linux prerequisites with `shasum`, `patch`, Rust 1.100.0 and Python 3.12. Use an exclusive machine with sufficient RAM for the full compressed image and overlapping reference workers. The driver requires more than 2,500 MiB free before each launch. File cache eviction affects other users of these files.

```sh
export SOURCE STORE RUN READER
PYTHON=python3.12 bash collect.sh
```

The collector checks the original V5 hashes before and after, builds and tests the reader and independent filter, runs the unchanged driver, seals the attempt and compares newly measured stream digests with the published ones. A new acquisition retains its own source and executable identities, timings, process statistics and raw seals. The private historical exporter requires the original source and identity chain.
