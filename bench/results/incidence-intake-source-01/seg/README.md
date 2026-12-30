# Mac A/B for the diskless codemap handoff

One launch consumes one original HDT and a sealed binary directory. It creates a fresh private destination. The `file` arm uses the original importer, checked launcher and feeder commands. The `pipe` arm invokes `hdt-pso --codemap-pipe` with the same importer as a child. Both use the same SEG writer and identical source, settings, postconditions and clock boundaries. No candidate observations ship here.

## Run on a quiet Mac

Start in this directory. BIN is the sealed release directory containing SHA256SUMS, triplelight-import-hdt, hdt-pso and rect. PIN is the SHA-256 of that manifest from the build receipt. Use bare executable names in the manifest. HDT is the original 13741626 file. DEST must be an absent directory under a private writable parent. Use immutable trusted binaries and input and exclude other writers. The programs, launcher, source size and kit are checked before construction. Both tools independently validate the original source hash during construction.

~~~sh
set -euo pipefail
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py --probe
python3.12 -IBS -Werror acquire.py pipe "$BIN" "$PIN" "$HDT" "$DEST"
SEAL=$(shasum -a 256 "$DEST/record/SEAL" | cut -d ' ' -f1)
python3.12 -IBS -Werror audit.py "$DEST/record" "$SEAL"
python3.14 -IBS -Werror audit.py "$DEST/record" "$SEAL"
~~~

For a new matched control, use `file` instead of `pipe` and a separate fresh destination. Use the same binaries for an isolated comparison. Decide order and repetitions before starting. Run serially and retain losses and failures. The ordinary tests use synthetic metadata and prior small receipts only. The optional probe starts short Python processes to test Darwin process-group RSS attribution before launching large tasks. It needs no HDT, Rust or network.

Both arms require at least **14 GiB free at launch**. Each requires its own capacity if prior outputs are retained. Sampling enforces a 512 MiB live floor, less than 17 GiB combined RSS, a six-hour construction cutoff and the relevant payload plus 12 MiB logical-byte ceiling. These are polling controls. Use a dedicated filesystem with headroom and an independent timeout if a hard limit is needed. The file-size limit inherited by all children must allow the SEG file. A 1 MiB producer limit inherited by the importer will fail. The environment fixes one Rayon thread and uses the private work directory for TMPDIR. Neither caches nor physical cores are isolated.

Only **ready/db** is the paired database. Until all exit, metadata, hash and seal gates pass, only pending exists. The immutable dictionary and graph are linked under db without copying and exposed with a single directory rename. The original paths remain under ready for independent rehash. `audit.py RECORD SEAL --ready DEST/ready` rereads all large artifact bytes and checks the links. Run this outside controlled windows. Ordinary replay reads only records. Preserve the externally printed seal. An audit against a seal computed after edits cannot establish provenance.

Failures retain partial outputs under pending, process stderr and stdout, traces, phase receipts, failure.json and the run seal where the controller can still write. Replaying a sealed failure returns a nonzero status. Abrupt host loss, SIGKILL or exhausted disk may prevent sealing. Never reuse a failed destination. A post-rename interruption can leave a complete pair. Inspect the failure record and rehash it before use. Diagnostics from failed local runs are private until reviewed for paths.

## Boundaries and resources

Construction starts immediately before the first phase and ends after process exits, final directory syncs, terminal disk sampling and the last phase record. The file arm includes map handoff checks between phases. The pipe arm includes importer launch, dictionary creation, transfer and admission inside the producer. These boundaries follow the historical acquire.py construction wall. Directory sync, sampling, logs and scheduling cost remain included. Final artifact rehash and publication are outside construction. The feeder preflight overlaps codes_ns in pipe mode. Never add their durations. Writer elapsed time may include the waiting time for dictionary creation. Use wall_ns for throughput.

- Darwin wait4 reports each direct exit, user/system seconds and ru_maxrss bytes. A direct child's accounting may include waited descendants. Importer success in pipe mode follows from the producer's mandatory child wait and admission. The wrapper does not invent a separate grandchild wait4 or CPU result. On failure consult producer.stderr and direct exit statuses. An indirectly observed exit may be unknown.
- BSD ps samples only the workers' fresh session process groups and attributes the sole producer child separately to importer. Its RSS is included exactly once in each sampled sum. A successful report requires a positive sample of each expected role. Samples include all workers concurrently visible, not a sum of unrelated process peaks. No IDs, commands or source paths are written to the sample table. The interval is 180 ms plus work, and the full trace and largest gap are retained. Shared pages may be counted more than once.
- Footprints deduplicate hard links by device/inode, give image.seg priority over the writer's temporary name and report logical bytes separately from st_blocks × 512. Scratch combines the code file and other named scratch. Transient adds the staged SEG inode. Small map metadata counts towards total only. Brief or unlinked files may escape the samples. Allocation reflects filesystem behavior, never physical media traffic. The existing dictionary sort runs are compressed **in RAM** as boxed byte slices. The 2,393,006,085-byte diagnostic is not a disk charge. The handoff removes the 2,918,431,112-byte code file. Its 14 bytes per code of overlapping importer and feeder arrays can reach 5,107,254,446 bytes before overhead.
- Historical reference timing is descriptive. It used a different acquisition script, binary build and sample retention, with an earlier failed diagnostic-gate attempt. A solitary sequential ratio cannot isolate the transport effect or support a cold-cache claim.

## Evidence and scope

The exact historical BUILD manifest is pinned to `ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b`. reference.json retains the relevant byte-identical small records from the second Mac run, cross-checked with the independent writer archive. Its 678,110,814,166 ns construction wall covers map plus build. Historical verification and links took the overall clock to 948,912,588,416 ns. Comparing a new construction time with that longer interval would overstate any gain.

The gate replays the previous successful inspection and both complete 30,085,627,152-byte order-stream commitments. This run independently checks the new SEG and dictionary lengths and SHA-256 values against those exact payloads, validates the map commitment, and checks the producer's own PSO stream attestation. Equal bytes imply the same deterministic output **under the historical reader**. There is no fresh POS scan or claim that another reader is correct. The file arm also rehashes the actual raw code file. Pipe replay can only inspect its commitment after the bytes are consumed. No existing graph or dictionary is read as a build input.

contract.py, launch.py and pins.json are unchanged from seg-direct-02. Full replay rechecks the record manifest, matched tool hashes from the sealed build manifest, clocks, sample rows, peaks, all role coverage, diagnostic text, receipts and the generated summary. Keep build provenance externally alongside the binary manifest.
