# Whole-list execution on a fixed numeric SEG graph

This experiment computes the bag count of three edges of the same predicate in an alternating path. For every edge (x,y), multiply its original row degree by its original column degree, then sum across the frame. The graph has distinct edges. This is a standalone weighted-count experiment with one answer per predicate. It measures neither generic joins nor the production SPARQL engine.

## Experimental arms

All five modes build the same S/E degree structures, validate the same interval schedule and use the same compressed SEG reader. The full scans also pay the setup costs. These matched controls do not establish a speedup over a tuned standalone engine.

| Mode | List access |
|---|---|
| full-row | All forward labels |
| full-col | All inverse slots, including implicit identity mappings |
| uniform | Best single orientation per predicate, omitting its largest degree class by mass separately in each variable interval |
| local | Best single orientation in each interval |
| mixed | Supplied selective policy with strict gains for each two-sided choice |

A constant message on either axis permits either restricted plan to charge zero lists there. Ties prefer row then column and the lower omitted degree. Across all arms the price of a chosen list is its entire original length, including fixed neighbors. The separate solver selects thresholds from the two degree histograms alone. The worker validates the cuts, budgets and residual invariants independently. It does not search for a better corner than the supplied optimum.

For a column of degree c its guaranteed prefix ends at the last tight cut at or below c. A coalesced forced interval contains every integer cut. Add the product of c and the row-weight prefix sum once per column. For the remaining intervals, subtract forced incidence mass from both margins and accumulate the residual edge count and both weighted first moments. On a chosen row or column read its entire list. Count overlaps only at their forward occurrence, skip paid forced entries and subtract each included variable edge once. Any unseen rectangle with a constant weight on one side now needs only the other moment. For a certified low cut at most one edge remains. Its contribution is the product of residual moments. For a high cut subtract the analogous product for the at-most-one missing edge from the complete rectangle. The worker enforces both bounds. No residual adjacency, sorted vertex permutation or Cartesian intermediates are materialized.

The unit of account is an original logical F or V entry. Contiguous descriptor and payload accesses use separate 4 KiB buffers and report both distinct touched words and actual bytes requested, including packed neighbors. Implicit inverse entries contribute to the price without any V payload. These counters exclude S, E and headers. They do not measure physical disk traffic. A compact row-owner index stores a start bit per forward position plus one 32-bit boundary degree per 64 positions. A byte per column and an exception bitmap with rank and u32 values handle degrees above 255. The reported maximum combines these arrays and the S/E cursors. It excludes schedule state, sparse buffers and stack. Process peak RSS covers the whole worker.

## Commands

Use physical absolute paths in a private immutable workspace on Apple Silicon Darwin. Requirements are Bash, shasum, rustup with Rust 1.100.0 and CPython 3.12 and 3.14. Keep the sibling `../hist` unchanged. Set `KIT` from an independent commitment to this folder's SHA256SUMS, and `ROOT` to a fresh path outside both source directories. The authenticated parent histogram stage and independent solver are prerequisites for real data.

```bash
set -euo pipefail
umask 077
printf '%s  SHA256SUMS\n' "$KIT" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
(cd ../hist && printf '%s  SHA256SUMS\n' d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413 | shasum -a 256 -c - && shasum -a 256 -c SHA256SUMS)
mkdir -m 700 "$ROOT"
python3.12 -IBS -Werror tests.py
python3.14 -IBS -Werror tests.py
EXE="$ROOT/worker"
rustc +1.100.0 -vV > "$ROOT/toolchain.txt"
rustc +1.100.0 --edition 2024 -Dwarnings -Coverflow-checks=yes --test main.rs -o "$ROOT/unit"
"$ROOT/unit"
rustc +1.100.0 --edition 2024 -Dwarnings -Coverflow-checks=yes -Ccodegen-units=1 -O main.rs -o "$EXE"
shasum -a 256 "$EXE"
```

Record this build digest separately as `BINARY`. Supply `PACK` for supporttruth1179 and `SOLVER` for margin1261. The fixture derives its truth directly from the uncompressed edges. Its 1,764 frames include the 77 neutral graphs, every nonempty 3 by 3 bitmap, both defect states for high and low cuts, large and aligned degrees, random graphs and multiple distinct intervals. Fourteen malformed policy controls must fail with the expected diagnostic. Keep their partial output.

```bash
python3.12 -IBS -Werror factory.py "$ROOT/pool" "$PACK" "$SOLVER"
python3.14 -IBS -Werror negative.py "$EXE" "$ROOT/pool" "$ROOT/failures"
SEG="$ROOT/pool/graph.seg"
INPUT=(pool "$ROOT/pool")
RUN="$ROOT/synthetic"
```

For the real campaign, use the exact registered SEG, previously audited histogram folder `HIST` and its detached evidence digest `HPIN`, and the matching independent solver output `PLAN` with a detached SHA-256 of its summary.json as `PPIN`. Select a different prefix. Preserve the two original stages separately.

```bash
INPUT=(real "$HIST" "$HPIN" "$PLAN" "$PPIN")
RUN="$ROOT/real"
```

For either set, first trace and audit. Retain the emitted evidence keys externally as `A` and `B` respectively after the two run commands. Every path ending in trace or time must be fresh and the parent must exist.

```bash
python3.12 -IBS -Werror gate.py run "$KIT" trace "$EXE" "$BINARY" "$SEG" "$RUN-trace" "${INPUT[@]}"
python3.14 -IBS -Werror gate.py audit "$KIT" "$RUN-trace" "$A"
python3.12 -IBS -Werror gate.py run "$KIT" time "$EXE" "$BINARY" "$SEG" "$RUN-time" "${INPUT[@]}" "$RUN-trace" "$A"
python3.14 -IBS -Werror gate.py audit "$KIT" "$RUN-time" "$B" "$RUN-trace" "$A"
```

Each stage takes shared locks, checks identities and hashes SEG, worker and policy before and after the full sequence. Admission costs are separate. The process limit is 900 seconds per real worker and 20 per synthetic worker, with an 8 GiB RSS acceptance ceiling, 1 GiB free-space floor and 320 MiB per-output cap. Stop on the first failure and preserve `INCOMPLETE.sha256` and all partial files. A new attempt needs a new directory.

Trace runs full-row, uniform, mixed, local and full-col once. Time repeats that sequence followed by its reversal in fresh processes. Every frame's deterministic counters and answer must match the trace. The parent polls at roughly 20 ms and records wait4 metrics. Per-frame clocks include S/E preprocessing, schedule construction, each direction and final arithmetic separately. Worker wall time also includes open, validation, serialization and polling. The independent histogram extraction and policy search occur outside the worker. No cold cache claim is justified after admission hashing. First and second rounds are separate observations under uncontrolled OS caching. Report all zeros and losses. The `mixed_minus` section retains paired signs and aggregate deltas by round against each baseline. Individual frame clocks can be too short to support reliable speed ratios.

Replay authenticates receipt inventory, admitted solver and histogram commitments, independent answer table, all price and work identities, resource bounds and signs. It assumes trusted original stage digests and does not recreate the graph, rerun the solver, or verify unselected entries. Full coverage is 8,604 frames and 1,253,567,798 edges.
