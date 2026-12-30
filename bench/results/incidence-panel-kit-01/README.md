# Reproduce the two five-arm incidence panels

These drivers measure index construction and numeric pair queries on two predicate extracts. The question is how much space and work remain when each native control already counts directly from groups. Every arm receives the same ordered input. Each process must report the right counts and each page must contain the expected IDs.

The historical panels used one macOS arm64 boot. They compared a prefix-based V5 adapter with two revisions of TLRECT02. The labels `04` and `10` identify implementations of the same image format. Use the separate source and extraction kits for executables, predicate tables and independent source validation. This directory contains no production graph, executables or host-specific captures.

## Check the kit without running an engine

Use CPython 3.12 or 3.14 with the standard library on macOS or Linux. Run the commands from this directory. The tests use private temporary directories. They replace process launches and measurement clocks with fixtures.

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py -v
```

The 11 checks cover the generated graph, seals, plan creation, corrupted inputs, pages and certificates, failures, timeouts, duplicate retention, resumption and both complete 50-slot schedules. They check the six projected CSV headers and row counts. The projected plan digest test substitutes the archived graph and executable identities in memory. The workload for the simulated executions is always synthetic. No mock time or size is research evidence.

Optionally set `AUDIT` to the trusted companion directory containing `sanitize.py`, `evidence.py` and `columns.json`. This additional check pins those files and exercises the public projection on both simulated panels.

```sh
python3.12 -IBS -Werror test_projection.py "$AUDIT"
```

## Prepare external files

Use one quiet host for both panels. macOS uses `sysctl` for boot checks. Linux reads the kernel boot identifier. Linux is useful for replication on another platform. Treat any different boot, platform or executable as a new capture. Record hardware class, software versions, build flags, source digests and deviations separately.

| Shell variable | Required artifact |
|---|---|
| `NATIVE` | V5 prefix pair adapter with arms A and B and a nominal 128 MiB cache |
| `RECT04` | Initial TLRECT02 program with the `build` and `pair` commands |
| `RECT10` | Revised TLRECT02 program with the same commands |
| `SPO155` | Complete P106 extract, 8,531,447 triples, 204,754,728 bytes |
| `SPO158` | Complete P106 and P279 extract, 11,659,405 triples, 279,825,720 bytes |
| `WORK` | New private directory on a disk with room for retained images, proofs, scratch and failures |

Each input has strictly increasing unique `(subject, predicate, object)` tuples. Store three unsigned little-endian 64-bit IDs per row without headers. ID assignment and both byte streams must match [the pins](pins.json). The P106 self-pair includes diagonal assignments. Cases 155 and 158 have respectively 3,798,059,560,441 and 368,869,491 full bindings over 16,096 and 4,500 matched centers.

Set `NATIVE_SHA256`, `RECT04_SHA256` and `RECT10_SHA256` to the expected lowercase SHA-256 digests from trusted build receipts. If using the exact [historical executables](historical.json), omit the corresponding `--native-sha256` and `--rect-sha256` flags and values. Without an explicit override, planning requires the original digest. A rebuild override pins the chosen executable for this run. The experimenter must verify the source revision separately. Program tags alone cannot establish provenance.

Check the input bytes once before planning. The independent source verifier in the extraction workflow is still needed to establish the original RDF-to-ID mapping and the reference answers.

```sh
python3.12 -IBS -Werror - "$SPO155" "$SPO158" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd()))
from reference import cases, identity, need
pins = cases()
for key, src in zip(("155", "158"), sys.argv[1:], strict=True):
    need(identity(Path(src)) == pins[key]["source"], f"source mismatch for {key}")
    print(key, pins[key]["source"]["sha256"])
PY
```

## Plan and run

Keep the work directory private. Plans store a local boot identifier, interpreter and platform details, paths and timestamps. Requests and logs can contain paths, free-space readings and error messages. Use only trusted binaries and private plans. The SHA-256 seals detect accidental drift. They do not authenticate a stranger's executable or plan.

For a small pipeline check, `--toy` generates the pinned 85-triple graph inside the new plan directory. The independent nested-loop oracle computes its 1,162 bindings. This optional command sequence launches real engines. Keep it separate from the two panels.

```sh
set -eu
umask 077
python3.12 -IBS -Werror panel.py plan "$TOY_OUT" --toy \
  --native "$NATIVE" --native-sha256 "$NATIVE_SHA256" \
  --rect "$RECT04" --rect-sha256 "$RECT04_SHA256" --rect-version 04
python3.12 -IBS -Werror panel.py run "$TOY_OUT"
python3.12 -IBS -Werror panel.py report "$TOY_OUT"
```

For the matched study, create both plans before the first build. Each plan fixes 50 ordered rebuild slots. Keep the native binary and both inputs unchanged. Ensure no other benchmarks run concurrently. The advisory lock covers one output directory only.

```sh
set -eu
umask 077
mkdir -m 700 "$WORK"
python3.12 -IBS -Werror panel.py plan "$WORK/initial" \
  --native "$NATIVE" --native-sha256 "$NATIVE_SHA256" \
  --rect "$RECT04" --rect-sha256 "$RECT04_SHA256" --rect-version 04 \
  --source-155 "$SPO155" --source-158 "$SPO158"
python3.12 -IBS -Werror panel.py plan "$WORK/revised" \
  --native "$NATIVE" --native-sha256 "$NATIVE_SHA256" \
  --rect "$RECT10" --rect-sha256 "$RECT10_SHA256" --rect-version 10 \
  --source-155 "$SPO155" --source-158 "$SPO158"
panel_status=0
for study in initial revised
do
  python3.12 -IBS -Werror panel.py run "$WORK/$study" || panel_status=1
  python3.12 -IBS -Werror panel.py report "$WORK/$study" || panel_status=1
done
test "$panel_status" -eq 0
```

Each report creates and prints a fresh `extract-*` directory. Save the plan hashes separately. Preserve every unsuccessful attempt, including partial directories, stderr and reports. Running `run` again on the same boot checks retained proofs, skips existing slots and starts only missing ones. A failed or interrupted slot stays failed. Keep the failed panel if a new study is necessary. Use a fresh output for that study.

Use `INITIAL_EXTRACT` and `REVISED_EXTRACT` for the two selected report directories. If the separate native rank experiment has also been collected, set `RANK_OUTPUT` to its private root. The companion sanitizer writes a fresh projection. Inspect the scope flags and retain the private originals. Never publish the raw work tree. Report failures separately after reviewing the redactions.

```sh
python3.12 -IBS -Werror "$AUDIT/sanitize.py" \
  "$INITIAL_EXTRACT" "$REVISED_EXTRACT" "$RANK_OUTPUT" "$WORK/projected"
```

## Measurement and audit contract

* A stores SPO, PSO, POS and OSP V5 indexes. B stores all six independently. The other arms are `forward-auto`, `dual-stars-plain` and `dual-stars-auto`. Each case uses five Latin rounds with each arm in each position once. Case order alternates and the second case has a two-row shift. Predecessors are not fully balanced. Compare within case and round. The two revisions ran serially, so between-panel differences can include host drift.
* Every build starts after a complete source digest read. Builder `total_ns` includes loading IDs, construction and synced output. It excludes RDF parsing, term dictionaries and sorting. Native totals include some work between phase clocks. All `bytes_per_triple` values include the physical bundle. Native `v5_bytes_per_triple` excludes its 96-byte adapter envelope. The driver authenticates the image before the scan process opens it. There is no cold-cache guarantee.
* Separate processes run scan, jump, view, pages and native probe in that order. Each count or view method runs once and then three more times. Repeat time is the median of those three calls. `best_count` retrospectively picks the minimum per metric. No selector runs. The seven width-127 pages start at 0, 1, 1023, floor(N/2), N−68, N and 2^64−1. The page process builds one directory. Kernel clocks exclude vector reservation and file output. `pages_open_view_seven_ns` adds that process's open, view and seven kernel clocks. Process wall time also covers launch and exit.
* Each child gets one Rayon thread and a 180-second watchdog. The build admission guard checks for 96 bytes per triple plus 768 MiB free. Later checks allow restoration and proofs. This guard cannot guarantee space for every retained failure. `wait4` supplies per-child peak RSS. Temporary disk samples count allocated scratch blocks at about 10 ms intervals. Short-lived or unlinked files can be missed. Input, persistent image, certificate and page outputs are separate. Run-level maxima cover service and build phases. The process table also records proof phases.
* Every call checks count, matched centers and largest product. Every page checks length and digest. The first successful instance of each image per case produces a post-measurement factor certificate. Its pinned bytes describe sorted centers and both ordered leaf lists. The verifier reconstructs the seven pages by rank arithmetic and checks the digests. Reused proofs point to the earlier matching image. Failed slots retain their artifacts. The optional `--orders` checks and alternate schedules were disabled in the matched panels.
* Each complete historical panel yielded `runs.csv` (50), `processes.csv` (320, including proof reuse markers), `calls.csv` (740), `pages.csv` (350), `summary.csv` (10), `contrasts.csv` (60) and `qa.json`. The public projection drops `free_before`. Conditional ratio columns depend on nonzero reference observations. A different receipt schema, missing ratio column or incomplete capture can fail projection. Keep the raw evidence and describe the difference.

These experiments concern two ordered ID extracts. They cannot establish whole-store storage, end-to-end ingestion, HTTP or embedded SPARQL latency, or full-corpus behavior.

## Source lineage

[Historical digests](historical.json) link the original private plans, public plan projections, binaries, original source files and unchanged code sections. [The kit manifest](SHA256SUMS) pins this release. The two original drivers differed only in their available executable tags and paths.

The resource sampler, receipt checks, extractor and `pins.json` are byte-identical to the captured versions. The portable driver accepts explicit binary and input paths, checks rebuild digests, requires a revision tag and creates the synthetic graph in private output. The original unused enrollment helper was removed. The boot check, scheduling, plan fields, slot execution, retention, resume logic, toy oracle and certificate verification retain their original code. The tests pin these shared source sections. The dormant Linux cache helper in the original sampler is outside this protocol. The panels call only its `identity` and `run` functions.

The distributed copies of `receipt.py` and `extract.py` each omit one final blank line. Appending one LF to either file recovers the original byte stream. This change does not affect Python execution.
