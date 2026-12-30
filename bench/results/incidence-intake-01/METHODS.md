# Reading and verifying the intake measurements

The [source packet](../incidence-intake-source-01/README.md) contains the registration, schedule, driver reconstruction and program identities. The plan digest is `47563ba280156ba850a4f25ea75f2abe97f3cbb205799365717f6bcdb9b1606f`. The historical measurements are specific to an arm64 Mac, Darwin 27.0.0, ten logical CPUs and the registered binaries. This post-acquisition extractor was designed after seeing the first two results. Its checks and sensitivity scenarios supplement the original registration.

## Verification without a graph

Use a trusted checkout. Start in this directory. Set PIN to the externally retained SHA-256 of SHA256SUMS and SOURCE to the sibling source packet. The sibling argument is optional for standalone verification. Both interpreters should print the same receipt.

~~~sh
set -eu
umask 077
echo "$PIN  SHA256SUMS" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
for py in python3.12 python3.14
do
    "$py" -IBS -Werror verify.py check "$PIN" "$SOURCE"
    "$py" -IBS -Werror tests.py "$PIN"
done
~~~

The verifier reconstructs every admitted receipt, phase and sample, checks SHA-256 commitments and recomputes the published tables. The tests independently reduce rows, compare CPU totals and throughput denominators and reject mutations of the construction clock, PSO identity, sample RSS, driver log and outer commitment. Synthetic values test interaction signs, cancellation of a linear drift, slot-zero sensitivity, missing-cell suppression and diagnostic privacy. None enters an observations file.

For an independent replay using the original drivers, install the sibling packets specified by the source release. Set TMP to an empty, private directory outside both packets. No native binary runs during this replay.

~~~sh
python3.12 -IBS -Werror verify.py restore "$PIN" "$TMP/records"
python3.12 -IBS -Werror "$SOURCE/release.py" restore "$TMP/original"
while read -r slot driver seal
do
    for py in python3.12 python3.14
    do
        "$py" -IBS -Werror "$TMP/original/$driver/audit.py" "$TMP/records/$slot" "$seal" >"$TMP/$slot-$py.log"
        cmp "$TMP/$slot-$py.log" "$TMP/records/$slot/summary.json"
    done
done <"$TMP/records/seals.tsv"
~~~

## Measurement boundaries

The numerator is exactly 1,253,567,798 triples. Divide its product with 10⁹ by the driver's construction wall in nanoseconds. Keep the unrounded ratio for contrasts. The producer reads one census and three scatter passes. The variant replaces one language tag and 54 IRIs. The registered source rehash precedes enrollment. Producer checks inside the clock still count. Final payload hashing, publication, independent readback and scratch recycling happen outside it.

In a file attempt the map phase runs first. The next phase runs the producer and writer concurrently. In a pipe attempt that second phase covers all workers, including the importer launched by the producer. The driver gap equals total construction wall minus serial phase durations. It includes phase record and handoff overhead. The feeder reports six subclocks and a residual. Preflight can overlap code handling in pipe mode. The time from the beginning of the phase to a process being reaped includes launcher and polling time. Neither that duration nor the writer clock is a separately additive stage. NA marks an inapplicable or unavailable measurement, never an estimated zero.

Darwin wait4 user and system seconds are reported for directly reaped processes only. The summed CPU field converts each logged seconds value to the nearest nanosecond for arithmetic. Its underlying precision is unchanged. Producer accounting can include waited descendants. Pipe importer success follows from producer admission. There is no independent importer CPU or wait4 peak in this route. Child CPU excludes the driver, its sampler and unrelated background activity. Ratios over one are possible with concurrent processes.

The nominal sample cadence is 180 ms plus work. Gap measurements include the first and last phase intervals. The group RSS is a per-sample sum of observed role RSS values, each counted once. Shared pages may count more than once. The peak is the maximum of this simultaneous sum across both phases where applicable. Separate wait4 high-water marks have a different scope. Phase traces and role coverage remain available through record restoration.

Named files on one filesystem are counted once per inode. Logical size is the observed length. Allocated size is 512 times st_blocks. Each row includes dictionary, codes, staged image, completed image, map metadata and other named files. For each size measure, scratch is codes plus other files. Transient adds the staged image. Terminal footprint is the final build sample. The final pair is dictionary plus completed image and excludes code spill and map metadata. Compute sums at one time before maximizing. Component peaks can occur at different times. A staged file may be published between samples before its final length is observed. A file-route temporary code file can remain present in the terminal sample. In-memory compressed dictionary sort runs are outside disk charges. Allocation, sync calls and sampled bytes provide no device-level traffic or cache-cold measurement.

## Contrasts and sensitivity

Let A, B, C and D denote SEG file, SEG pipe, HELD file and HELD pipe. The first block uses slots (0, 2, 3, 1) in this notation. The second uses (7, 5, 4, 6). Each contrast is computed separately in each block, followed by its equal-weight mean only if both are available. All simple differences appear in pairs.tsv with the raw operands. The signed percentage equals 100 times the difference divided by the base when that base is positive. For zero bases only the absolute difference is defined. Loss and gain refer to one metric in one block and carry no significance claim. The both-change comparison D−A is descriptive. It cannot isolate the writer or the handoff.

- Transport differences are B−A and D−C. Their mean is the transport effect.
- Writer differences are C−A and D−B. Their mean is the writer effect.
- The interaction is (D−C)−(B−A), equivalently (D−B)−(C−A), without halving.
- Repeat differences compare the second observation of each cell with its first.

All exact estimates, including differences of rates, are integers or rational numbers. Slot weights are explicit in effects.tsv. Positive time or space differences mean more cost. Positive throughput differences mean higher rate. No significance tests or missing-run estimates are used. An incomplete observation suppresses only those estimates requiring it. Within-cell repeat differences and all full-scope means require both observations.

A metadata operation reported at 12:57:20 UTC lasted 1.3 seconds in slot 0, beyond the requested 0.5-second limit. Small documentation and fixture operations were permitted throughout the campaign. OS and UI work was uncontrolled. If a contrast has raw value d and slot-zero weight w, the first illustrative scenario is d − 1.3s × w. The nonnegative extra time at which that term alone could reduce the contrast to zero is d/w when defined. A separate scenario assigns each slot an independent hypothetical shift within ±0.5 seconds. The resulting radius is 0.5s times the sum of absolute weights. The table flags when zero is reachable in either scenario. Actual interference could be smaller or larger. The original observations and paired estimates remain unchanged. The reverse-only result provides a comparison excluding the reported slot-zero operation.

## Provenance and limits

The binding captures each planned position, exit records and named metadata hashes, including both original manifests. The first two attempt hashes are fixed independently in the checker. Later commitments are bound by the publication snapshot. Keep that snapshot digest separately. The collector accepts no path supplied by a manifest and never inspects a database. Only fixed, validated receipt content is distributed. Repeated byte strings are stored once in receipts.json.gz by SHA-256. The HELD per-predicate ledger of decoded stream hashes is checked against the original census commitment at collection and represented by its digest. HELD writer decisions remain in the recoverable native record.

Raw acquisition and failure logs stay private. A failed or incomplete slot retains its recorded exit codes and metadata hashes with no observations inferred. A malformed claimed success is classified invalid and its measurements are withheld. Unobserved means that no recognized metadata was present. A duplicate reclamation record, when available, binds an existing receipt and the recorded payload names, sizes, hashes and link topology. Its presence does not independently prove the current files or inode identities. Fresh runs and different machines need their own registration and pins. These releases describe one fixed acquisition.
