# One full HDT to SEG build, before measurements

This is a Linux acquisition kit, with **no new run result**. The only dataset input is the existing 13,455,782,866-byte WDBench HDT from [Zenodo 13741626](https://doi.org/10.5281/zenodo.13741626). The importer applies the collision-checked derived-55-v1 substitutions. All outputs are fresh. No V5 files, old dictionary, inverse table, sorted runs or graph images are read. The pinned V5-derived hashes are reference commitments.

## Corrected receipt contract, seg-direct-02

The previous two-JSON-only producer check and empty dictionary stderr check were incompatible with the pinned Rust tools. A prior Mac acquisition completed dictionary creation and stopped at its wrapper's empty-stderr test. The small [receipt](reference.json) and [diagnostics](reference.stderr) are from that attempt. They contain counts and commitments only. This revision retains the failure and requires a fresh plan. No previously constructed data file can satisfy an input argument in place of the HDT.

* The dictionary command must exit successfully with empty stdout. Both acquisition and replay require exactly 128 stderr bytes, matching the two LF-terminated messages from `Variant::finish` and `write_dictionary_map`. The first reports one language substitution and 54 IRI substitutions. The second reports 2,393,006,085 compressed bytes, 11 name runs and 20 literal runs. These runs are internal compressed buffers. The number is neither peak memory nor temporary disk. The Rust limits are 6 GiB combined and 128 runs per kind. The exact measured values are additionally pinned. If another Zstandard build changes that total, keep the mismatch as a failed attempt for separate review.
* The map receipt must match the 692-byte reference, including its code-table hash, counts and triples offset 6,894,095,612. Independent hashing of the newly produced data remains mandatory. No existing payload is borrowed.
* The producer's successful stderr contains exactly **six lines**. The Python launcher emits one preflight JSON object. The shared HDT reader `packed::edges` logs `825288511 predicate groups, 1253567798 triples` once for the full census and once for each of three scatter passes. The final Rust JSON object authenticates the PSO stream, plan and timing fields. Unexpected lines, missing scans, wrong counts, alternate JSON layouts and stale commitments fail both gates. Tests use the producer's success template with artificial clocks. A live full producer transcript was unavailable when this protocol was prepared.
* The in-memory runs, all four scan lines and the two JSON objects are validated as distinct records. The acquisition preserves their original bytes and the small-result replay authenticates the raw files. The checks are deliberately specific to these source and format pins.

## Admission

| File | Logical bytes | Role |
| --- | ---: | --- |
| dictionary.unified | 3,086,177,252 | Retained canonical term dictionary |
| codes.u64le | 2,918,431,112 | Intermediate retained for validation and diagnostics |
| image.seg | 8,004,449,712 | Retained shared graph |
| All three | 14,009,058,076 | Simultaneous before evidence and filesystem costs |
| Minimum actual free **after** staging | 14,545,928,988 | 14,205,009 KiB rounded up |

14,462,692 KiB free leaves only 800,738,532 bytes over payloads and 263,867,620 over admission. Recheck after binaries and kits land. A new HDT copy, another graph image, a full 30,085,627,152-byte sorted stream or an ordinary Cargo target can invalidate this plan. Do not run the separate smoke conversion. No file is automatically purged. A successful run leaves the intermediate on disk. Dictionary plus graph occupy 11,090,626,964 logical bytes or 8.847249412 bytes/triple. That excludes the intermediate, reports, transactional metadata and any absent query-serving features. Do not compare this payload as a feature-equivalent replacement for a whole serving database.

Require a private, writable, idle, non-tmpfs Linux filesystem with hard links, directory fsync, space available to the unprivileged user and no tighter quota. The script samples free space and requires room for the remaining payload plus 384 MiB throughout child execution. It credits no more than the smaller of allocated bytes, visible logical length and that file's target. RLIMIT_FSIZE caps each map output at the dictionary length and the writer at exactly 8,004,449,712 bytes. The stock SEG byte cap is also set to that value. This is **not a filesystem reservation**. Competing writes, speculative preallocation, kernel stalls and quotas can still force a failure. A host requiring a strict guarantee needs an isolated quota or a larger dedicated volume.

## Inputs and launch

Use frozen source revision `37569c4438a9cfeb98b6551814b034a64def9c1c` plus the exact combined map and feeder patch in contract.py. Have the builder retain its source inventory, lockfiles, target architecture, compiler and linker versions, Cargo flags, test receipts and program hashes. With Rust 1.100.0 and the staged source, the build target is `cargo build --release --locked --manifest-path bench/vldb/hdt/Cargo.toml --bin triplelight-import-hdt --bin hdt-pso`. Keep the target on a different volume. The CLI switch is `--wdbench-codemap HDT NEW_MAP`. It takes no worker count or other positional flag.

launch.py and pins.json are byte-identical copies from the direct HDT feeder. The original shell helper assumes a source checkout, both kits, Git, GNU time at /usr/bin/time, sha256sum, cmp and Bash. Its default pipeline clock excludes the dictionary. This independent wrapper calls the same pinned importer, Python launcher and stock SEG writer directly. It uses Linux CPython 3.11+ with the standard library, procfs, dedicated cgroup v2 and wait4. No date, time, Git, Rust or Java executable is used by the measurement. Keep the same Python executable when freezing and running.

Set KIT to this frozen directory, J to a canonical existing private 0700 directory, HDT to the staged original, PATCH to the combined diff, IMPORT and FEED to the two Linux executables and RECT to the stock segmented writer. Supply the two program digests from the independently sealed release build, the expected boot digest including the newline in /proc/sys/kernel/random/boot_id, and an immutable build provenance file PROOF. The optional proof is hashed and should be archived next to the plan. The default writer hash is from the earlier full conversion. A rebuilt writer needs an explicit --rect-sha and equivalent build records. Only the exact stock bytes and reader protocol can pass.

~~~sh
set -euo pipefail
umask 077
PY=$(command -v python3.12)
(cd "$KIT" && sha256sum -c SHA256SUMS)
"$PY" -IBS -Werror "$KIT/local.py" --patch "$PATCH"
"$PY" -IBS -Werror "$KIT/run.py" freeze \
  --importer "$IMPORT" --importer-sha "$IMPORT_SHA" --feeder "$FEED" --feeder-sha "$FEED_SHA" \
  --rect "$RECT" --hdt "$HDT" --boot-sha "$BOOT_SHA" --patch "$PATCH" --proof "$PROOF" \
  --output "$J/result" --plan "$J/plan.json" > "$J/plan.sha"
~~~

Preserve the emitted plan digest independently before starting. Use one dedicated service with one observer. The service must contain only this process at admission and exit. Set UNIT to a new, unique unit name. Keep shell log files outside result. Capture the outer exit and service status even on failure.

~~~sh
PIN=$(cat "$J/plan.sha")
set +e
systemd-run --user --wait --pipe --unit="$UNIT" --service-type=exec \
  -p MemoryMax=12G -p MemorySwapMax=0 -p KillMode=control-group \
  -p RuntimeMaxSec=22200 -p TimeoutStopSec=45 \
  "$PY" -IBS -Werror "$KIT/run.py" run --plan "$J/plan.json" --sha "$PIN" \
  >"$J/service.out" 2>"$J/service.err"
rc=$?
set -e
printf '%s\n' "$rc" > "$J/service.rc"
test "$rc" = 0
~~~

The supervisor prints `complete FINAL_SHA` only for a sealed success. Independently preserve that value. For local or transferred private replay include every ordinary file in result and exclude only its work subdirectory, which contains the large payloads. Paths, command records and host metadata are private. Never upload the raw packet as a public benchmark.

~~~sh
"$PY" -IBS -Werror "$KIT/replay.py" "$J/result" "$PIN" "$FINAL_SHA" >"$J/report.json"
~~~

Replay checks the committed phase records, command schedule, status, clocks, directory report, hashes and resource accounting without invoking an engine. It relies on the original on-host physical hashes and stream counters. Recomputing them from the actual files is additional work. Missing receipts, a supervisor kill, either failed pipe arm, a pressure abort, a digest disagreement or an outer nonzero status mean no accepted build. Keep failed directories including partial artifacts and service logs. A retry is a distinct frozen run.

## Independent checks and costs

1. The dictionary CLI hashes the complete HDT through its parser descriptor, checks the reference dictionary and syncs dictionary, map and receipt. We check the output schema and pins before moving on. The input is shared-locked and bound by device, inode, length, modification and change times. Both binary phases authenticate the source. The observer does not pre-read it for a third warmup. The 55 substitutions belong to the pinned importer. This is an uncontrolled-cache measurement.
2. launch.py verifies the dictionary before exec. With 6,144 MiB and nine prefix bits the producer authenticates the map, censuses all rows and streams full PSO to a pipe. Independent cumulative predicate counts from the old SEG directory give three contiguous partitions with 411,765,094, 407,384,396 and 434,418,308 rows. A smaller maximum cannot fit three. The model charges 5,038,014,180 bytes. The 6 GiB compressed-run ceiling applies separately to dictionary preparation. The Linux dictionary peak is unknown. The 12 GiB service covers all processes and cache. Process maxima cannot be added as simultaneous memory.
3. The writer publishes one synced temporary inode by hard link. The wrapper fsyncs the work directory after both process exits. The durable interval starts before dictionary spawn and ends there. It includes checks, worker startup, reap latency and the interstage gap. Separate clocks exclude the later validation stages. The numeric clock includes dictionary rehash and producer source authentication. CPU, faults, block counters and maximum RSS are per child. Cgroup peaks are cumulative per service. io.stat and cpu.max may be absent from a delegated user service. A device rotational hint can be unknown or virtual.
4. The post-build SEG directory must byte-match the earlier 8,604-predicate report. The 8,604 code table predicate IDs must be valid unique tagged IRIs matching the directory. Both full decoded streams are independently counted and hashed in blocking pipes. Finally dictionary, translation and image are rehashed. The map digest is recomputed by this run and checked against the prior Mac metadata, producer and disk. The dictionary, directory, physical SEG, PSO and POS pins are independent earlier references. No matching image is used as input.
5. The observer samples approximately every 100 ms. It tracks live tree files and unlinked regular descriptors of the directly launched processes, deduplicating hard links and descriptors by device and inode. Pairs are logical and allocated bytes using file length and 512 times st_blocks. Scratch counts the code map, ancillary and observed unlinked files. Transient additionally counts the still-named SEG stage. Total includes every simultaneous working file. Evidence logs are outside those payload statistics and inside the free-space guard. Samples can miss short lifetimes, closed-but-mapped files, delayed allocation and rename races. Receipts retain maxima, minimum free space, races, maximum sampling gap and periodic samples. Do not sum independent peaks.

## Local checks

~~~sh
python3.12 -IBS -Werror tests.py
python3.14 -IBS -Werror tests.py
python3.12 -IBS -Werror local.py --patch "$PATCH" --staged "$COPY" "$MAP_KIT" "$FEED_KIT" --whole "$OLD_WHOLE"
~~~

The optional final command checks both source subsets against the original kits and validates the archived conversion's directory and structured writer outputs. It needs no V5 files. Tiny tests use the two captured map receipts, synthetic producer clocks, controlled child exits, a mock cgroup and a simulated low-space trip. They do not run the real importer or demonstrate that a full run will fit.
