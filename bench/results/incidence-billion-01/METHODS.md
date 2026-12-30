# Collection and release protocol

## Inputs

Use the exact six-file static V5 snapshot identified by [the graph manifest](feed/graph.json). This consumer expects the existing global dictionary order and the `derived-55-v1` mapping. Reassigning term IDs can legitimately change every resulting byte. The two named dictionary IDs in [calibration.json](calibration.json) are needed to bind the independent storage references. The per-predicate tables replace all IDs with their sorted ordinal and an optional public property name.

Use an isolated Linux machine with Rust 1.100.0, warm local Cargo dependencies for an offline build, Bash, standard GNU utilities, util-linux, a filesystem with hard links and Python 3.12. The stock Rust tree supplies the physical reader, temporary-storage meter and resident-page probe. Use the [pinned source revision](https://github.com/odysa/triplelight/tree/37569c4438a9cfeb98b6551814b034a64def9c1c). The [original segmentation kit](../incidence-segments-01/README.md) supplies the exact standalone Rust tree. The later streaming writer and bounded reader are separate experiments. [Source and capture commitments](pins.json) record the identities.

## Collect a separate replication

Set the following absolute paths in the environment.

| Name | Meaning |
|---|---|
| `SOURCE` | Stock TripleLight checkout at the indicated revision |
| `SEGMENT` | Recovered standalone source with baseline segmentation applied |
| `STORE` | Immutable six-file V5 snapshot |
| `RUN` | Fresh output directory outside all inputs |

Run `bash collect.sh` from the kit directory. The script validates the source helpers and snapshot, reconstructs the original two Python drivers, builds both Rust programs and starts calibration before the full experiment. The graph is opened read-only. The procedure uses per-file `POSIX_FADV_DONTNEED` and residency checks. Do not run it on files serving other clients. It requires free space above the selected image cap plus 3,000 MiB at the beginning of each scope, in addition to the existing snapshot and build products. The graph-sized raw stream is never staged. Keep both process statuses, measurements and failures and use a fresh directory for subsequent attempts.

The original collection used 4 KiB pages. Each measured driver and worker ran with soft and hard virtual address-space limits of 12,884,901,888 bytes. The reported resident set peaks come from Linux `wait4` and exclude the Python driver. The temporary-directory counter samples regular files using allocated 512-byte blocks. The timer starts before child creation and ends after waiting for both exits where applicable. Cache setup, post-run image hashing, directory aggregation and receipt verification are outside that timer. The stock reader and segmented process run concurrently during both byte comparisons.

[The feed](feed/README.md) emits unsigned little-endian 64-bit triples in the requested physical order, enforcing strict increase and the expected row count. A full pass covers all predicates. A calibration pass restricts the feed to all P106 and P279 triples. The builder admits 300,000,000 rows and 3 GiB per predicate, 300,000,000 logical cells and a file cap of 1 GiB on calibration or 15 GiB on the full graph. The child environment fixes one Rayon thread and a separate temporary directory. Each phase has a 2,400-second deadline. The frozen graph is checked before and after the replication.

The [historical driver](capture.py) includes the exact two-predicate output commitment for the full run. The calibration version differs by the absence of that one check, which depended on the result of calibration. The two source hashes are verified independently. The replication substitutes a minimal version of the separate reference's statistics file. Only the calibrated predicate identities, row counts and two physical digests are used by the original driver. Compilation paths, preflight work and executable hashes may differ on a new machine. The collector does not merge new records into the published inputs.

## Projecting the historical receipts

The [projection](prepare.py) uses the original private archive and its unpacked files. It checks the archive digest and all 74 regular members against the sealed inventory, then checks the build receipts, worker identity, original driver hashes, file-identity agreement, boot agreement, scope manifests, exact commands, status files and logs. It verifies the repeated PSO feed, compares order-independent predicate diagnostics across PSO and POS, and checks both calibrated properties against the earlier storage pass. The compressed CSV files preserve the predicate-level quantities needed for independent arithmetic without recording the entire dictionary. Absolute paths, wall-clock timestamps, inode and device details and boot identifiers stay private.

The four original build and test commands exited successfully. Rust ran 52 tests with zero failures. The stock Cargo build emitted eight manifest warnings that the homepage duplicated the repository field, each with its own summary line. The [portable receipts](data/receipts.json) retain the warning count, diagnostic lengths and hashes. Both acquisition drivers and all 16 measured children exited successfully. No failed attempts are present in this acquisition.

From this directory, with `RAW` set to the directory containing the original archive and its unpacked members, and `NEW` to a fresh output directory, run

```sh
python3.12 -IBS -Werror prepare.py "$RAW" "$NEW"
diff -r data "$NEW/data"
diff -r expected "$NEW/expected"
```

The export keeps one row per predicate in increasing dictionary order. It records three source row counts, two degree profiles, observed frame rows, both membership counts, per-side byte and navigation costs, offsets and lengths. The reader must report one subject membership per triple and one object membership per distinct POS object. Its navigation counters are included in side costs. For each frame, 56 bytes plus both side costs equal its extent. The directory and footer add 32 bytes per predicate plus 32 bytes. Joining the two selected single-predicate bodies removes both outer 24-byte headers and writes one common 24-byte header.

Only the two named, pinned acquisitions belong to this experiment. The export fails closed on missing stages, changed identities, diagnostic output in a required-empty file, child failure, timeouts or inconsistent comparisons. Retain any failed collection and inspect it separately. Removing a failed stage or replacing it with a new execution cannot reproduce the historical inventory. The archive is not required for routine offline replay.
