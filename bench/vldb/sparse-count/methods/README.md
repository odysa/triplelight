# Rerunning the sparse COUNT measurements

The [published panel](../../../results/sparse-peer-01/) replays arithmetic from reduced records. This companion supplies the measured timing routines, the three original Rust source files and a separate driver for a **new** local run. The [input generator](../) reproduces the graph, queries and typed reference answers. The companion does not include the historical databases, raw replies, installed programs or build products.

## What the clocks cover

| Interface | Store preparation | Measured interval |
|---|---|---|
| Embedded Rust | Python creates the image. A new native process reopens it. | Before query parsing through a fully materialized SPARQL JSON byte vector. The parent grades each reply before acknowledging it. |
| Embedded Python | Python creates the image. A second Python process reopens it. | Binding call through complete UTF-8 JSON bytes, including TripleLight encoding or PyOxigraph serialization. |
| Loopback HTTP | Separate CLI loaders create fresh images. A native server reopens each one. | POST dispatch through complete response consumption and connection close. Each call opens a new connection. Form encoding precedes the clock. |

Loading, statistical readiness, opening, the initial graph check, answer grading and shutdown are outside the per-query clocks. The measured HTTP server command lines are in `worker.py`. TripleLight builds four orders, verifies the image, then waits for statistics on open. Oxigraph loads and optimizes before serving. Embedded Oxigraph also flushes the store. The Rust input files are read before its native clock begins. Worker offsets belong to one process and cannot be compared as absolute timestamps.

Run each interface independently. The four blocks start TripleLight, Oxigraph, Oxigraph and TripleLight first, respectively. Blocks 0 and 1 use forward input order. Blocks 2 and 3 use reverse order. Each start receives a fresh image and one graph COUNT, followed by two 15-query sweeps in the same process. Query order coincides with progression through the run. The first sweep follows the gate. Neither the protocol nor the ratios isolate a cache or language effect.

Require eight exact graph gates, 240 exact SELECTs, successful stages and clean closes. A failure stops the schedule and suppresses timing for the whole attempt. Retain unserved slots, logs and failed scratch. Preserve a failed attempt before starting a separate new attempt. The original first HTTP launch stopped during listener verification before any gate. `first-listener.txt` preserves that check for inspection. The driver uses the corrected listener check from the successful attempt.

## Inspect provenance offline

Run the following from this directory. CPython 3.12 on a Unix system suffices for the synthetic tests. They forbid process launches, sockets and database imports, and exercise registration, all three receipt formats, listener checks and refusal of incomplete results.

```sh
python3.12 -IBS -Werror test_offline.py
```

`sources.json` records the registered source digests, native executable digests, engine artifact digests and the byte ranges retained in this distribution. For each range, `start` is a zero-based byte offset in the original source. `offset` is the offset in the distributed file. `length` and `sha256` apply to the identical bytes. The three Rust programs are byte-identical to the recorded sources. The Python transport functions, native frame decoder, clock boundaries, answer verifier and reductions retain their registered bytes. The public driver supplies reviewer-local inputs, registration and launch glue. The original private Python wrappers are represented by their digests and extracted ranges. Verifying the complete original files requires access to those files.

The lock templates preserve the transitive dependency records. Only the two local harness package names changed. The TripleLight manifest also uses a reviewer-local sibling checkout. These changes and independent compilation can affect binary hashes. Keep the fresh registration with your report. The driver records local artifact hashes and permits a different build for comparison. It cannot attest the compiler invocation or checkout provenance.

## External requirements for a new acquisition

* A quiet machine and a private, fresh working directory supplied as `WORK` below. Use an absolute path. The reference acquisition used Apple silicon macOS and CPython 3.12.12. The HTTP listener parser requires macOS and its system `lsof`. Other systems require a separately documented port.
* An independently verified TripleLight checkout at revision `8e9283fdc2571c551fc48c4220d1bd93688b3203` under a directory named `triplelight` immediately inside `WORK`. A snapshot at the currently checked out revision can differ. Record any substitution.
* For both embedded modes, matching CPython packages for TripleLight and PyOxigraph 0.5.14 under one site-packages directory supplied as `PACKAGES`. The original TripleLight package metadata reported 0.1.0. Use the pinned checkout's Python binding with its default features. The reader expects the registered ABI3 shared library filenames. The Rust API must be able to reopen images created by the corresponding binding.
* For HTTP, supply the TripleLight executable built with the server feature and Oxigraph 0.5.14 CLI as `TL_CLI` and `OX_CLI`.
* For Rust, provision Rust 1.100.0 and the locked crate sources, native build tools and libraries. The following build is offline. Neither lockfiles nor source checksums provide missing dependencies.
* The generated expected answers reproduce the normalized archived Jena ARQ 5.4.0 results. Independent reacquisition of Jena results needs an external ARQ 5.4.0 installation. To compare its 15 JSON responses, see the [generator instructions](../). No Java process runs as part of this driver.

## Prepare inputs and Rust binaries

Set `WORK` to the absolute working directory and supply the other variables described above for the desired interface. The output paths below must be fresh. Keep all working data outside the publication directory.

```sh
set -eu
umask 077
set -C
python3.12 -IBS ../generate.py --out "${WORK:?}/inputs"
```

Only the Rust interface requires the following staging and compilation. Each crate has an independent workspace. The template materializer verifies all recorded source fragments before copying them. It does not modify the engine checkout.

```sh
python3.12 -IBS run.py stage-rust "$WORK/rust"
export CARGO_TARGET_DIR="$WORK/target"
export CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_INCREMENTAL=0
rustc +1.100.0 -vV > "$WORK/compiler.txt"
cargo +1.100.0 build --release --locked --offline -j 2 --manifest-path "$WORK/rust/tl/Cargo.toml" > "$WORK/build-tl.log" 2>&1
cargo +1.100.0 build --release --locked --offline -j 2 --manifest-path "$WORK/rust/ox/Cargo.toml" > "$WORK/build-ox.log" 2>&1
```

## Register and run

Use the line for the desired interface. Keep each plan private because it records local file locations. The registration verifies the fixture digest, reads all input hashes and checks the exact registered cohort. It hashes the supplied modules and executables without starting them.

```sh
python3.12 -IBS run.py plan embedded --input "$WORK/inputs" --packages "${PACKAGES:?}" > "$WORK/embedded.json"
python3.12 -IBS run.py plan rust-json --input "$WORK/inputs" --packages "$PACKAGES" --tl "$WORK/target/release/peer-count-tl" --ox "$WORK/target/release/peer-count-ox" > "$WORK/rust-json.json"
python3.12 -IBS run.py plan http --input "$WORK/inputs" --tl "${TL_CLI:?}" --ox "${OX_CLI:?}" > "$WORK/http.json"
```

Choose `embedded`, `rust-json` or `http`. Inspect the plan and retain its SHA-256 independently before collection. The example selects one newly registered Rust attempt.

```sh
API=rust-json
PLAN="$WORK/$API.json"
OUT="$WORK/$API-01"
shasum -a 256 "$PLAN"
```

Set `PIN` from that retained value. A fresh acquisition creates databases and starts workers. HTTP also starts temporary loopback listeners. The driver removes only each successful worker's new transient scratch. The 120-second cycle cap covers preparation plus measurement. Entry requires 1,536 MiB free. Checks sample available space with a 768 MiB floor and a 512 MiB loss threshold. They do not bound transient peaks. Two Rayon threads are requested. Total threads and memory use are not controlled.

```sh
python3.12 -IBS run.py run --plan "$PLAN" --pin "${PIN:?}" --out "$OUT"
```

Retain the printed receipt SHA-256 externally as `RECEIPT`. Regrade a closed packet with the same driver, even after removing the graph and engine binaries.

```sh
python3.12 -IBS run.py replay --out "$OUT" --pin "$PIN" --receipt "${RECEIPT:?}"
```

Exit 3 indicates an incomplete attempt with timings withheld. A missing receipt or invalid capture precludes a result. On success, each phase reports all four geometric means of 15 paired Oxigraph-to-TripleLight durations, their median, per-block sums, starting orders and query directions. Above one favors TripleLight. These are fresh local observations and must remain separate from the [historical results](../../../results/sparse-peer-01/).
