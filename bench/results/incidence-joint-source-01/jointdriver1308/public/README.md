# Controlled joint-degree census and warm scan replay

The experiment compares evaluating nine degree statistics from a complete SEG incidence scan with evaluating them from a previously constructed contingency table. One arm keeps every positive cell in sparse form. The other can reconstruct a removed row and column, paying for both margins. The test runs the same numeric predicates on all three arms. It measures the extra construction work separately. It cannot establish RDF query latency, file-cache cold behavior or a general-purpose replacement for adjacency.

## Enrollment

Use trusted CPython 3.12 or 3.14 with `-IBS -Werror`. The real acquisition requires Apple Silicon Darwin. The synthetic run also supports Linux. Use canonical physical paths throughout, including the parent of a fresh destination. In particular run `pwd -P` inside any aliased temporary root. Keep a single owner, immutable inputs including hardlink aliases, no competing workloads and a dedicated fresh area. The controller never runs a compiler or shell command.

Each pin is a detached SHA-256 commitment from a trusted source. Record each printed digest outside the directory it authenticates. The unkeyed digests provide integrity under that trust assumption. They do not authenticate a publisher by themselves. Keep source, toolchain and executable build evidence separately. Binary pins identify the exact processes but cannot prove how they were built.

Set `KIT` from an independently held hash of this packet's SHA256SUMS. Supply the three exact original source directories as `BUILD_SRC`, `ORACLE_SRC` and `WIRE_SRC`. The source inventory check needs no graph or binary. All remaining controller commands stand alone. No sibling path or dataset location is compiled into the collector.

```bash
set -euo pipefail
umask 077
K=$(pwd -P)
printf '%s  SHA256SUMS\n' "$KIT" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
ctl=(python3.12 -IBS -Werror "$K/gate.py")
audit=(python3.14 -IBS -Werror "$K/gate.py")
"${ctl[@]}" sources "$KIT" "$BUILD_SRC" "$ORACLE_SRC" "$WIRE_SRC"
python3.12 -IBS -Werror tests.py "$ORACLE_SRC"
python3.14 -IBS -Werror tests.py "$ORACLE_SRC"
```

The source roots are jointbuild1291, jointoracle1292 and jointwire1293/public. Use their documented release builds with Rust 1.100.0, overflow checks on and a single codegen unit. Provide `FWD`, `REV` and `WIRE` as paths to the three binaries and their independently approved `F_SHA`, `R_SHA` and `W_SHA`. Use the signed reverse fixture generator to qualify all three binaries on a private test run first.

```bash
mkdir -m 700 "$ROOT"
python3.12 -IBS -Werror "$ORACLE_SRC/fixture.py" "$ROOT/tiny"
tools=(--forward "$FWD" "$F_SHA" --reverse "$REV" "$R_SHA" --wire "$WIRE" "$W_SHA")
"${ctl[@]}" freeze "$KIT" tiny "$ROOT/reg.json" --seg "$ROOT/tiny/graph.seg" "${tools[@]}"
```

For the real run, change ROOT to a fresh directory and use this enrollment instead. Supply the pinned SEG file and **the complete admitted marginreal1264 histogram acquisition directory** in HIST. HPIN is the original independently retained SHA-256 of `HIST/EVIDENCE.sha256`. It differs from both the histogram TSV digest and the histogram source digest. An extractor-only or synthetic receipt is refused. Use the same machine, boot, Python minor version and physical files for freeze, acquire and time.

```bash
mkdir -m 700 "$ROOT"
"${ctl[@]}" freeze "$KIT" real "$ROOT/reg.json" --seg "$SEG" "${tools[@]}" --hist "$HIST" "$HPIN"
```

The real enrollment fixes 8,004,449,712 bytes of SEG at digest `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8`. It requires the prior histogram protocol, exact source commitment, and original forward-label answer and audit commitments. The controller regenerates the **complete** degree histogram and prior frame control TSV from the new cells in Python. The control includes the independent Q11 of each of 8,604 frames. Both TSV digests and all totals must match the prior sealed histogram. The original upstream transcript remains a trusted dependency. No predicate identifiers or upstream transcript bodies are needed here.

## Acquire once, validate, then measure

Use the printed registration digest as RPIN. Store the emitted acquisition evidence digest as APIN before proceeding to the next command. Use TPIN from the timing stage. Relative argv tokens denote files in the private acquisition directory. The two native phases are deliberately separate. The second replays the entire first phase before admitting any timed process.

```bash
REG="$ROOT/reg.json"
A="$ROOT/acquired"
T="$ROOT/timed"
"${ctl[@]}" acquire "$KIT" "$REG" "$RPIN" "$A"
# Record APIN independently.
"${audit[@]}" check "$KIT" "$A" "$APIN"
"${ctl[@]}" time "$KIT" "$REG" "$RPIN" "$A" "$APIN" "$T"
# Record TPIN independently.
"${audit[@]}" check "$KIT" "$A" "$APIN" "$T" "$TPIN"
```

The registration seals the exact symbolic job order, source and binary commitments, image, histogram authority and supervision policy. Freeze checks paths and worker hashes. Both acquisitions hash the enrolled files before and after under advisory shared locks. The timing phase also locks and rehashes every acquisition file including the saved manifest. Filesystem identities and alias exclusions are checked separately. Replays read the selected evidence directories alone.

1. Build forward over S, E and F. Build independently in reverse over S, E and V. Require identical `joint.bin` and `direct.tsv` hashes by the end of the second child. Run a third direct batch check without cell construction against the reverse answers.
2. Build the two wires once from the forward cells and independently run the raw table reader on the reverse cells. For each wire, compare all reconstructed cells to the reverse table, then reconstruct its direct answers. Require every worker to exit cleanly with the exact protocol output.
3. Replay every frame in Python with arbitrary-precision arithmetic, strict ordering and margin divisibility. Compute all nine statistics, check the wedge identity and regenerate both wire byte streams and the physical frame selector ledger. Compare all 11 output identities. The tiny campaign additionally checks the independent 521-frame, 7,023-edge and 1,539-cell test commitments.
4. Only after these checks, run two reversed blocks. The first block orders direct Q11, adaptive batch, sparse Q11, direct batch, adaptive Q11, sparse batch. The second block reverses that sequence exactly. Each fresh process emits its own initial warm-up, then two measured full sweeps. Check all frame answers in the workers, then validate every reported count, Q11 sum, extent, memory counter and clock envelope in the collector. No failed pair enters a ratio.

## Accounting and rejection

Run only during an approved quiet period. At 45 seconds per direct sweep the four direct timing processes alone need roughly nine minutes. The forward build and direct control each cost another graph traversal, with an additional reverse traversal, wire work, preflights and hashing. A sub-30-minute run is plausible but unguaranteed. The 1,200 s ceiling applies separately to each native phase including its input scans. Parent recovery, post-failure hashing and external replays can add time. Direct timing allows 360 s per process, wire timing 90 s, forward and reverse construction 300 and 600 s. The full schedule in the registration lists all bounds.

Darwin wait4 reports peak RSS in bytes. Linux fixture runs convert KiB to bytes. Wall time spans launch through reap with 4 ms polling plus scheduler delay. It includes startup, answers, internal checks and teardown. CPU times are in microseconds. The process group is stopped at the deadline or a failed guard. CPU and per-file limits are applied before exec. The controller enforces a 2 GiB free-space floor, 512 MiB per file, 2 MiB per stdio stream and an 8 GiB peak RSS **post-run acceptance** ceiling. This last check is not a live memory sandbox. Preserve a separate OS memory guard when required.

`process.tsv` lists all successful workers per phase. Acquisition `summary.json` separates the forward process, reverse oracle, shared two-format wire construction and remaining worker checks. Charging the whole dual builder to a single format would include work for the other format. Timing `calls.tsv` retains all 36 sweeps with measured and warm-up rows separate. `paired.tsv` reports numerator and denominator times in nanoseconds for each block, their ratios, and the geometric mean of the two block ratios. Pooled time sums only trial 1 and 2 within each process. Wall ratios instead include all process work, including the wire preflight. The wire component clock covers in-memory decoding into a reused result buffer. Direct time covers reconstructing per-frame degree lookups and scanning the original SEG axes. The scratch columns follow each worker's own accounting, excluding result buffers, allocator and other private state. Logical extent and axis bytes do not establish physical I/O. The mirrored order controls a simple position trend. It does not remove cache carryover, and two measured sessions per cell do not establish tail latency.

On worker refusal, timeout, malformed output, pin drift, resource breach or mismatch, the supervisor halts the remaining assignments, retains the attempted files and records `failure.json` plus a detached `INCOMPLETE.sha256` digest where possible. The `failed KIT DIR DIGEST` action validates and prints this refusal and exits nonzero. Preserve failed, partial and unsealed directories. No resume is supported. Use fresh paths and retain the original failure if another run is necessary. Before registration or admission, invalid inputs can be rejected without launching any child. Capture both controller streams privately even for rejected calls.

## Redacted local export

The following action creates local files only. It verifies the private seals, removes paths, identities and boot hashes, and includes a compressed copy of the anonymous occupied cells. Cells reveal numeric degree correlations by predicate ordinal. Review disclosure scope before sharing. No SEG file, RDF terms, graph identifiers, executable, private controller log or original registration body is included.

```bash
P="$ROOT/portable"
"${ctl[@]}" publish "$KIT" "$A" "$APIN" "$T" "$TPIN" "$P"
# Record the printed release digest as PPIN.
"${audit[@]}" replay "$KIT" "$P" "$PPIN"
```

The release contains both original manifest digests, process and sweep records, summary tables, the approved histogram receipt and the cell stream. Offline replay recomputes controls and wire commitments, then derives the two original manifest digests using the blinded registration's length and digest. Compare those digests to the independently held APIN and TPIN. This enables audit of numerical agreement and timing arithmetic without reconstructing process execution or proving a raw graph identity from degree counts alone.
