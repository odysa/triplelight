# Building a shared RDF index from HDT

This is the source packet for the [eight-slot intake study](../incidence-intake-01/README.md). It separates two sources of construction cost. The first is the temporary file that moves dictionary IDs from the importer to the numeric producer. The second is how the writer represents both directions of a predicate. Each comparison holds the other choice fixed.

```text
                        ┌─ code file ──┐                         ┌─ SEG
HDT → dictionary + IDs ─┤              ├─ HDT producer → PSO ────┤
                        └─ pipe ───────┘                         └─ HELD
```

The producer validates the ordered 1,253,567,798-triple numerical stream. The SEG writer builds the segmented relation. The [HELD writer](held/src/main.rs) prices the reverse order from block summaries before allocating inverse positions. When the three frequent labels and a compressed cold stream cost less, the writer emits the corresponding packet. Otherwise it builds the segmented fallback. The [original algorithm description](held/README.md) documents the exact choice. Both writers consume the same PSO handoff. Neither requires a prebuilt SEG graph or a V5 store as its input.

## Frozen scope

The [design](protocol/DESIGN), [schedule](protocol/schedule.txt) and [upstream commitments](protocol/pins.txt) retain the original [plan](protocol/PLAN), SHA-256 `47563ba280156ba850a4f25ea75f2abe97f3cbb205799365717f6bcdb9b1606f`. Slots zero through three select SEG/file, HELD/pipe, SEG/pipe and HELD/file. Slots four through seven reverse that sequence. Each cell occupies positions summing to seven. A common linear time drift cancels when both repetitions complete. Nonlinear drift, carryover and filesystem pressure can remain. Keep both raw repetitions, failures, missing cells and regressions. Two repetitions do not establish statistical significance.

The source is the [13741626 HDT](https://doi.org/10.5281/zenodo.13741626) with the fixed `derived-55-v1` procedure, including one language-tag correction and 54 IRI substitutions. The [byte and hash gates](manifests/identity.json) include the program identities, full output hashes and readback commitments. The [SEG manifest](manifests/seg.txt) also records build-log digests. The [HELD manifest](manifests/held.txt) has three executable entries. The importer and producer hashes agree across both.

| Object | Exact bytes | Scope |
|---|---:|---|
| HDT input | 13,455,782,866 | Rehash before a slot |
| 364,803,889 codes | 2,918,431,112 | Temporary file or pipe payload |
| Unified dictionary | 3,086,177,252 | Both arms |
| SEG graph | 8,004,449,712 | Numerical payload |
| HELD graph | 5,710,156,120 | Numerical payload |
| PSO or POS | 30,085,627,152 | One decoded order per digest |

The two-file graph and dictionary totals are 11,090,626,964 bytes for SEG and 8,796,333,372 for HELD. These are byte commitments. The experiment measures construction of these files. It gives no measurement of a complete serving installation, query latency, or loading arbitrary RDF inputs.

The SEG verifier compares the new artifact hashes with the earlier [direct-build receipts](../incidence-direct-01/README.md), including the earlier reader's PSO and POS commitments. It performs no new POS scan. HELD additionally uses the [independent reversible reader](../incidence-reversible-01/README.md) outside the construction clock. It checks all 8,604 per-predicate records, both order streams and three stable readback hashes. Clocks and memory observations make each new verification seal specific to that run. A piped code stream can be checked via the producer's verified commitment after consumption. Only the file arm also permits a separate code-file rehash.

## Restore and check offline

Start in this directory with its sibling results packets installed. Use a trusted checkout, Bash, CPython 3.12 and 3.14, a private local workspace and physical absolute paths without symlinks. Authenticate [SHA256SUMS](SHA256SUMS) before running code. The commands below read source metadata, reconstruct the archives and test both historical drivers with small fixtures. They do not import HDT.

```sh
set -euo pipefail
umask 077
R=$(cd .. && pwd -P)
X=$(mktemp -d)
X=$(cd "$X" && pwd -P)
shasum -a 256 -c SHA256SUMS
for py in python3.12 python3.14
do
  "$py" -IBS -Werror release.py check
  "$py" -IBS -Werror tests.py "$R"
done
python3.12 -IBS -Werror release.py restore "$X/archive"
for py in python3.12 python3.14
do
  "$py" -IBS -Werror "$X/archive/seg/tests.py"
  "$py" -IBS -Werror "$X/archive/held/driver/tests.py" "$R/incidence-reversible-01/evidence/frames.tsv"
done
```

[release.py](release.py) verifies the sibling manifests and borrows only authenticated members. The [direct source](../incidence-direct-01/REPRODUCE.md) supplies the common contract, launch code, pins and historical receipts. Sixteen reference records are reconstructed from its successful observations and checked individually. The pipe patch regains a missing space on each empty context line. The original driver digests are `880bcac88b7066cd579b5d3bf518e1197293dba2e73f72913fc931b685f551eb` for SEG and `094a2f6783e97b58de27663e451b717d671f37e499905b8a0146c4e282296e01` for HELD. The full HELD source archive is `f878e266c55779367a55d11bdb1633755a81e0f9219779750253bba45eb5b5fe`. Check these inner manifests in the restored directories. The shipped inventory covers the distributed subset.

## Native reconstruction

Use a quiet arm64 Mac, Rust 1.100.0, Git, patch and locally cached locked Cargo dependencies. Set `REPO` to a local clone containing [revision 37569c4438](https://github.com/odysa/triplelight/tree/37569c4438a9cfeb98b6551814b034a64def9c1c). The sibling direct-build procedure also uses the history, joins and segmented writer packets. Set `HDT` to the original immutable file. Use one private filesystem with hard links, directory sync and no concurrent writers. Keep CPU availability, allocator settings, scratch location and machine generation fixed.

```sh
W="$X/build"
bash build.sh "$REPO" "$R" "$W" >"$X/build.log" 2>"$X/build.err"
python3.12 -IBS -Werror "$W/sources/seg/tests.py" --probe
python3.12 -IBS -Werror "$W/sources/held/driver/tests.py" \
  "$R/incidence-reversible-01/evidence/frames.tsv" --probe
```

[build.sh](build.sh) starts from the sibling's verified 649-input direct source, applies the [four-file pipe change](feeder/trial.sha256) and checks all 650 resulting source inputs before and after compilation. It tests the standalone HELD writer against SEG followed by independent conversion on synthetic cases. The probes exercise Darwin process-group attribution. No binaries are distributed.

Fresh build manifests list executable bytes only. Retain fresh build logs separately. The historical SEG manifest covered additional log files, whose hashes cannot be inferred from another build. The fresh SEG manifest digest can therefore differ even for identical executable bytes. The helper requires the original program hashes for all four executables, including both common front-end tools. A platform, path or toolchain change can cause a mismatch. In that case keep the failed build and its logs. A newly registered binary generation needs a separate comparison. The unchanged HELD driver specifically enforces the two front-end hashes.

## Fresh attempts

[slot.sh](slot.sh) runs a single index from the schedule and records every invoked command's exit status and diagnostics in the fresh attempt directory. The example launches the first slot only.

```sh
bash slot.sh "$R" "$W" "$HDT" 0 "$X/attempt-0"
```

For the complete campaign, execute indices 0 through 7 once each in order with separate output paths. The drivers require at least 14 GiB free at entry for SEG and 12 GiB for HELD. Reserve additional capacity for all retained outputs, the input, build and validation. Keep compact evidence and unsuccessful artifacts intact. These scripts never recycle outputs. They do not reconstruct the host-specific scratch retention and clone operation described in the historical plan. Treat different free-space trajectories as a replication limitation.

Record the printed per-slot seal externally. A successful launch includes independent metadata replay under both interpreters. The HELD slot also requires full readback. Construction failures, metadata failures and readback failures have different scopes. Keep the observed failure and use a new path for any retry. The [paired evidence](../incidence-intake-01/README.md) documents the historical observations separately. This archive alone establishes no timing result.

## Reading the measurements

Use `1,253,567,798 × 10⁹ / wall_ns` for construction triples per second. The clock starts immediately before the first phase. It includes worker launches, dictionary construction, handoff, pair execution, checks between phases, directory sync, terminal disk sampling and the final phase record. In pipe mode the producer launches the importer and the writer can wait for dictionary construction. The overlapping per-process intervals and nested feeder preflight must never be summed. Outer source hashing, final artifact rehash, publication and independent readback are outside this clock. Source verification makes a cold-cache interpretation unsupported.

The [SEG meter](seg/meter.py) and [HELD meter](held/driver/meter.py) sample approximately every 180 ms plus work. For each sample, sum concurrent role RSS values in bytes, converting Darwin `ps` KiB by 1,024. The peak is the largest sample across phases. The importer appears once inside the producer process group. Parent and child may count shared pages twice. Separate `wait4` high-water values cover direct children and cannot replace the sampled sum.

Named files on one filesystem are counted once per inode, preferring a published image over its staged name. Compute logical size from file length and allocated size as `512 × st_blocks`. For each measure, scratch equals codes plus other named files. Transient equals scratch plus the staged image. The total includes dictionary, image and map metadata. Compute per-sample sums before maxima. An importer diagnostic for in-memory compressed sort runs creates no disk charge. Brief allocations, unlinked files and short memory peaks can escape the sampler. Allocation reports filesystem accounting. Physical device traffic is unmeasured. The drivers enforce a 512 MiB free-space floor, sampled RSS below 17 GiB, a logical payload ceiling with 12 MiB overhead and a six-hour construction deadline.
