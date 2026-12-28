# Reacquire the dependency-history studies

Use these scripts for **new observations**. The sibling `first/` and `spelling/` directories handle recorded-table replay separately. The only input packet needed for new observations is the unmodified sibling `generator/`. Run the commands from `methods/`. Paths below are relative to that directory.

## Check the workload without running an engine

Use Python 3.12 and the standard library. Reserve new names for the work tree, build target and exports. Keep the work tree outside all four packets. The smoke test creates and removes a temporary directory within `methods/`.

```sh
shasum -a 256 -c SHA256SUMS
(cd ../generator && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror test.py
W=../../dependency-work
B=../../dependency-target
python3.12 -IBS -Werror prepare.py generate "$W"
python3.12 -IBS -Werror prepare.py verify "$W"
```

The numeric event seed recovers 30 pinned dependency states. The generator checks the independent closure and all 145 candidate panels. Of those, 79 have requests. Empty panels receive no calls. Across the active panels each form asks 2,685 ordered slots with 1,541 positive slots. Exactly 5,108 dependency edges plus two ticket triples per slot give a shared 10,478-triple graph. See the [generator documentation](../generator/README.md) for the 58 review panels including 21 empty ones, overlapping families, logical checks and optional public history regeneration.

| Form | Binding pattern | Path |
|---|---|---|
| v | VALUES with integer slots | `?x p+ ?y` |
| w | Same VALUES | `?y ^p+ ?x` |
| t | Ticket IRI binds x then y | `?x p+ ?y` |
| i | Ticket IRI binds x then y | `?y ^p+ ?x` |
| u | Ticket IRI binds y then x | `?x p+ ?y` |
| z | Ticket IRI binds y then x | `?y ^p+ ?x` |

Here p denotes the state predicate. The form pairs v/w, t/i and u/z differ only by the path rewrite. The t/u and i/z pairs swap two triple patterns. Every query projects slot, x and y in order and sorts by slot. Repeated pairs keep distinct slots. A VALUES slot is an XSD integer and a ticket slot is a padded IRI. Only compare the full typed rows between forms using the same slot representation.

`identity.json` seals both sets of input files and deterministic orders. For each study the byte inventory hashes LF-terminated lines with SHA-256, two spaces and the relative filename in lexical order under `inputs/`. The typed inventory hashes LF-terminated tab-separated rows with query key, row count and SHA-256 of the ordered bindings array, sorted by key. Array serialization uses compact ASCII JSON with sorted object keys and no final newline. The session and per-block manifests under `orders/` use one label or key per line. They are regenerated from the scheduling rule for each run.

## Prepare both references and the one shared store

Set `JENA_CP` to the local Jena 5.4.0 classpath with ARQ, TDB2 and all dependencies. Use JDK 21 on PATH. Set `SOURCE` to a clean checkout of public TripleLight commit `21bdaff90aadda0d3c76e6be420c0e9c1ad6a151`. Its tree `b6f1af87e99ba0d562f162b9b90949f124a224f5` matches the measured source. Use the checkout as published. The offline Rust build requires rustup toolchain 1.100.0 and a prepopulated dependency cache for its lockfile.

```sh
python3.12 -IBS -Werror prepare.py oracle "$W" first --classpath "$JENA_CP"
python3.12 -IBS -Werror prepare.py oracle "$W" spelling --classpath "$JENA_CP"
sh build.sh "$SOURCE" "$B"
python3.12 -IBS -Werror prepare.py store "$W" "$B/workers"
```

For a single study, only its own oracle command is required. Each oracle uses one JVM with 1 GiB heap ceiling and 8 MiB thread stacks. The first uses the default in-memory ARQ model and parser. Spelling uses a same-term model, strict SPARQL 1.1 parsing, optimization and value extensions disabled, and one active processor. Both require successful completion and compare every projected binding with the expected ordered, typed bag. Keep JVM output separate from native timings.

`build.sh` uses a fresh release target, three build jobs, one Rayon thread, no incremental compilation and locked offline dependencies. It unsets the Rust flag and wrapper overrides. The store command supplies only PATH and one Rayon thread, with `build-disk inputs/work.nt store --parallel-load=1`. Both studies use copies of this single six-file store. The script checks its exact bytes and saves the two locally built binary digests for consistency during acquisition. Different linkers or platforms can produce different binaries.

## Acquire one complete study at a time

Use an otherwise idle Mac with standard English BSD `time -l` output. Run at normal priority without affinity, intentional pauses or OS cache eviction. Keep the work path short enough for the embedded worker argument list, and allow room for one fresh store and all answer files per session. Do not run the two studies concurrently.

```sh
S=first
python3.12 -IBS -Werror acquire.py diagnose "$W" "$S" "$B/workers"
python3.12 -IBS -Werror acquire.py measure "$W" "$S" "$B/workers"
python3.12 -IBS -Werror acquire.py export "$W" "$S" "../../new-$S"
```

Change `S` to `spelling` for the other study and repeat the last three commands. The diagnostic sweep runs both APIs on lexically ordered query keys, two passes, separately from measurement. It checks the requested strategy, eligibility, direction, positive length, known predicate, absence of fallback and equality of nine counters across passes and APIs. The canonical JSON digest of these counters must match `identity.json`. Stock has no trace. A diagnostic or setup mismatch stops the run.

| Study | Forms | Arms | Queries per pass | Returned rows per pass | Sessions | Calls |
|---|---|---|---:|---:|---:|---:|
| first | v t i | N P M S | 237 | 4,623 | 64 | 30,336 |
| spelling | v w t i u z | N F R H B P M S | 474 | 9,246 | 128 | 121,344 |

The stock arm N leaves `TL_CRJ` unset. F, R, H, B, P, M and S select forward, reverse, heuristic, independent, paired, meeting and saturated-meeting respectively. Only diagnostics set `TL_CRJ_LOG`. The native environment starts with the system default executable path, C language, one Rayon thread and `BENCH_CACHE_MIB=128`.

Each study has eight blocks. Embedded runs first in even blocks and HTTP first in odd ones. Each API visits every arm exactly once per block. See `design.py` for the rotating arm rows and `test.py` for independently enumerated orders. Within each block all sessions and both passes use one identical query order. Blocks 0–3 sort the keys by SHA-256 of the ASCII string `salt|block|key`, using `order-183` for first and `order-twin-184` for spelling. Block 7 minus b reverses block b. Preserve block, API, arm, pass and key pairing in any analysis.

The launcher uses one fresh Python 3.12 process under `/usr/bin/time -l` with isolated mode, bytecode writes disabled, site disabled, warnings as errors and input redirected from the null device. Each session runs one native child on a fresh copy. The second pass reuses that process. The first pass can encounter warm filesystem pages and earlier queries in the same process.

* Embedded uses `embedded_bench ROOT ids passes ANSWERS QUERIES...` and preserves the native query and separate drop clocks. ROOT contains `CURRENT` and the copied `base-0`.
* HTTP uses `triplelight serve DB PORT --disk --cache-mb=128` on loopback. Wait for the statistics-ready message and a successful socket probe. URL-encode all requests before startup. Open a new connection per POST. Measure from connection construction through receipt of the entire JSON body. Close after stopping the clock. Buffer response bodies for subsequent validation. The drop column is zero.
* Session wall time spans store copying through worker completion and response collection, before validation. Worker peak and CPU are child resource usage. The launcher counters cover the enclosing process as well. Keep these separate from per-call times.

## Review new observations

Export requires every job to exit successfully in schedule order, two complete passes, every expected response with a matching digest, exact ordered terms and matching native clocks. It retains failures in the work tree and refuses a partial report. Start a fresh run after failure. Keep raw logs local.

The first export has `calls.tsv.gz` with session, pass, ordinal, query, status, rows, query_ns and drop_ns. The spelling export has `calls.tsv` with api, block, arm, pass, case and ns. The case column includes the form prefix. Both include `sessions.tsv`, `diagnostics.tsv`, `launcher.tsv` and a profile. Numeric session, block, position, pass and ordinal indices start at zero. Each table has a tab-separated header and LF endings.

For a separate portability trial only, `measure --portable` permits Linux or macOS, skips the Darwin launcher and labels the profile accordingly. Linux child peak is converted from KiB to bytes. All workload, reference, store and diagnostic gates still apply. The portable export omits `launcher.tsv`. OS scheduling, library builds, allocator behavior, cache state, local classpath and loopback transport can vary across installations. The deterministic checks establish workload and answer identity. Clocks, resource consumption and exact worker binaries remain specific to the acquisition.
