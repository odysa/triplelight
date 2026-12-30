# Fused HDT ingestion on Darwin

One frozen campaign issues A, B, B, A on one machine and boot. Both arms read the same HDT through the same trusted pipe importer and producer with a 6,144 MiB feeder budget and 9 prefix bits. A uses the current guarded direct writer. B changes only the writer executable, adding a joint-degree table and a per-frame diagnostic. Both use the identical arguments 1253567798 image.coarse 4814939928. See [spec.py](spec.py) for pins and [worker.py](worker.py) for exact command construction.

No native campaign or historical input is included. The two synthetic Python tests and admission protocol do not establish a measured outcome.

## Holder commands

Use a private idle Mac, immutable inputs, physical absolute paths and one interpreter version throughout acquisition. Set KIT to this directory and PIN to its independently obtained SHA256SUMS digest. Set D to the physical enclosing work directory. Supply FUSED, its trusted executable digest FPIN, the approved HDT and a fresh OUT outside the source and binary trees. Keep all raw receipts private because paths and host identifiers are present.

~~~bash
set -euo pipefail
umask 077
(cd "$KIT" && printf '%s  SHA256SUMS\n' "$PIN" | shasum -a 256 -c - && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror "$KIT/tests.py"
joint_intake_trial() {
  python3.12 -IBS -Werror "$KIT/trial.py" --kit "$PIN" "$@"
}
joint_intake_freeze() {
  joint_intake_trial freeze "$OUT" \
    --guard "$D/coarsebuild1089/guard-kit-01" --prior "$D/coarse1079/full-01" \
    --bin "$D/coarsebuild1089/guard-build-01/bin" \
    --bin-sha 5c10a3d9a930e660c65bd00deac1ba30a0a1bdfc14e12d196e6ca2d720a1b5fa \
    --fused "$FUSED" --fused-sha "$FPIN" --source "$HDT" "$@"
}
joint_intake_freeze --rehearse
joint_intake_freeze
~~~

The rehearsal validates source, binaries, prior metadata, HDT stat, host and free space without issuing an arm or creating OUT. The feeder authenticates the HDT contents during construction. The actual freeze prints a plan digest. Record it externally as PLAN. Stop on any error and retain the whole campaign.

~~~bash
joint_intake_trial arm "$OUT" "$PLAN"
joint_intake_trial arm "$OUT" "$PLAN"
joint_intake_trial arm "$OUT" "$PLAN"
joint_intake_trial arm "$OUT" "$PLAN"
joint_intake_trial close "$OUT" "$PLAN"
~~~

Each successful arm prints an accepted digest. Retain the separate close digest as CLOSED. Metadata replay works on a relocated complete campaign with the original kit. An optional independent copy of the registered TLJDM001 file permits a fresh comparison to both recorded B stats tables.

~~~bash
python3.14 -IBS -Werror "$KIT/trial.py" --kit "$PIN" replay "$OUT" "$PLAN" "$CLOSED"
# Optional
joint_intake_trial replay "$OUT" "$PLAN" "$CLOSED" --joint "$PRIOR_JOINT"
~~~

An incomplete campaign has no paired result. Use joint_intake_trial status "$OUT" "$PLAN" for marker diagnostics only. It exits nonzero by design. No retry, substitution, out-of-order arm or unissued slot can produce a closed result. A failure after launch can leave partial payloads, logs or processes. Check for surviving processes before another campaign. Do not reuse incomplete directories. Host prechecks can refuse before an assignment begins.

## Evidence boundary

The control inventory pins guard-kit-01, guard-build-01/bin and the historical 1089 driver. The supervisor executes the bundled modified monitor. It never patches the control tree. The earlier order proof anchors the exact 4,814,939,928-byte TLCRS001 image to both PSO and POS. Each worker must reproduce the complete writer ledger and diagnostics, dictionary and pipe receipt. The trusted producer checks HDT, code stream and PSO commitments. Its recorded diagnostics and exit also attest the pipe importer, which has no separate wait4 record.

B adds 52,559,916 bytes of TLJDM001 at 33fb5829cad14774e8cefd8d1914bda4343c57bf60820efd55902b74a7efc9b3 and image.coarse.stats of at most 1 MiB. The joint census checks all 8,604 frames, 3,276,390 occupied cells, margins, frame identities, degree-class counts and pivot selection. Maximum row-class edge mass wins, with smaller degree breaking ties. A single column class skips every edge. Otherwise skipped equals pivot mass. The visits column is an algebraically checked writer counter for non-skipped incidence. It does not measure physical device I/O. The bitmap and counter bounds are 8 ceil(n/64) and 4 times the class product. The declared workspace must fit 2,304 MiB and is distinct from sampled RSS.

The supervisor takes two passes over every complete payload after worker exit. First it hashes regular single-link files against trusted pins. The second pass independently streams the bytes, parsing joint cells and checking their digest while validating the retained stats. Only an exact verified inventory is removed, one registered inode at a time in that arm's fresh directory. The two small diagnostic copies remain in the record. No persistent database aliases are created. An interrupted removal can leave a partial directory and cannot be accepted. Offline replay authenticates recorded checks and rebuilds metrics. Rehashing a removed graph would require a fresh construction.


## Resource and timing boundaries

Each launch requires 12 GiB free. An independent one-second supervisor guards a 1 GiB floor and six hours plus sixty seconds. Within the construction clock, the inherited monitor sleeps 180 ms between polls, enforces a 512 MiB floor, stops at a sampled 17 GiB process-group RSS or six hours, and rejects any sampled code-map spill. Worker files are individually capped at 4,814,939,928 bytes. The coincident logical storage ceiling is 7,913,700,784 bytes for A and 7,967,309,276 for B. This includes 12 MiB slack. Accepted samples require all three roles observed simultaneously, no gap above six seconds and the exact final file lengths. Logical and allocated peaks deduplicate names by inode. Short-lived files, unlinked bytes and transient RSS spikes may escape sampling. Shared pages can be counted twice.

Construction wall time includes importer, pipe transport, feeder validation, producer and writer overlap, flushes and terminal samples. Supervisor preflight, subsequent admission, independent rehash and removal are separate. Never sum overlapping feeder clocks or role RSS maxima. The two prespecified pairs use A0 against B1 and A3 against B2. B/A above one means a slower construction. Keep both signed differences, full order and all failures. There is no cache-state reset, no cold-cache guarantee and no population inference from two pairs. Product byte totals include the dictionary, TLCRS001 and, only for B, TLJDM001. Sampled storage includes diagnostics and the map receipt as well.

## Provenance

strict.py and identity.py are unchanged from coarseingest1090/public, SHA256SUMS digest 37d5189989db97526c4a19692d9dfb9780d68706837448ce0a24b8b0e14d46ce. proofreader.py retains its importer, feeder, binary and ledger checks. measure.py adapts its independent sample replay to a single pipe phase and the added outputs. meter.py adapts coarsebuild1089/driver, digest d0c1591d2080e7a1b15167e04b359ea1341447e8119646d20d680936395c2a6c, to these output classes and explicit supervisor checkpoints. Tests cover synthetic joint pivots, malformed streams, resource traces, independent floors, command isolation, staging-link deduplication and guarded removal of miniature files. They do not launch workers.
