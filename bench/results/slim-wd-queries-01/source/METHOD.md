# Worker contract and limits

[run.json](run.json) records the two successful registrations and the exact image, executable, collector and scorer digests. Each registration includes both APIs. All 152 captured worker command lines and environments matched the templates below at packaging time. The private collectors, paths and original worker logs are omitted. The public [acquisition](../acquisition/README.md) and [activation](../activation/README.md) packets carry the outcomes.

## Three independent registrations

1. The earlier stock embedded worker died before the combined startup marker. The service recorded one out-of-memory kill at its 12 GiB limit with swap off. Neither HTTP nor a compact worker ran. Of 45,504 planned calls, 288 were skipped in the first job and 45,216 were blocked. [startup.json](startup.json) preserves the registration, binary digests and census separately. No query latency can be assigned. The evidence does not identify the allocation responsible.
2. The timed campaign restarted from block zero under a new registration. Only this campaign supplies performance measurements. Both APIs bypassed optimizer statistics. This changes startup and can change plans. It leaves default-configuration performance unresolved.
3. The separate diagnostic used two other executables with additional event guards. Counters establish activation in those processes alone. Its clocks were for sequencing and supervision.

All ran against `derived-55-v1` with 1,253,567,798 triples. S used the clean release and ordinary V5 image. O and R shared the revision 5 executables and the compact offsets image. R alone requested `TL_SLIM_RANGES=1`. The O/R contrast varies this setting at fixed layout. Comparisons with S change reader code and layout together. There is no patched reader on unchanged V5 in these registrations.

## Assignment and cache state

Each timed cohort ran six blocks. The 36 original mini SELECT queries came first. The second cohort contains 280 transformed COUNT controls. Their independent references are Jena solution bags and typed integers from an HDT scan respectively. The controls answer different queries from the originals. Neither cohort represents the full WDBench corpus.

| Block | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| Arm order | S O R | R O S | O S R | R S O | O R S | S R O |
| First API | Embedded | HTTP | HTTP | Embedded | Embedded | HTTP |

A job ran the first API cold then reopened, followed by the second API cold then reopened. Each of these four processes ran the same ordered files twice, fresh then repeat. This yields 5,184 mini and 40,320 COUNT calls across 36 jobs. The diagnostic retained only block zero and O then R, embedded then HTTP, cold processes only. Its four jobs produced 288 mini and 2,240 COUNT calls.

Each cold start required zero observed resident pages on both images before launch. The controller used `POSIX_FADV_DONTNEED` on the 12 file descriptors with up to three rounds, then checked full `mincore` readback and a second prelaunch survey. There was no global cache flush. Startup itself can warm data. A reopened process followed the successful cold process without eviction. It required some active pages resident and zero on the idle image. Each process started with a fresh application cache. Repeat retained all process state. A cold start describes the initial page-cache observation, with no guarantee of cold individual queries or device caches.

## Exact worker invocations

These are argument templates for a supervised worker. Each capitalized placeholder denotes one argument except the ordered list of query files. The loopback port was assigned per HTTP process.

```text
embedded_bench DB owned passes EXPORT QUERY_FILES...
triplelight serve DB PORT --disk --cache-mb=1024 --no-stats --query-memory-mb=1024 --query-timeout=60
```

The child environment started empty. `HOME`, `TMPDIR` and `TRIPLELIGHT_SCRATCH_DIR` named its new private worker directory. `PATH` used Python's `os.defpath`. The rest were `LC_ALL=C`, `TZ=UTC`, `TRIPLELIGHT_HOST=127.0.0.1`, `RAYON_NUM_THREADS=4` and `BENCH_CACHE_MIB=1024`, plus the arm and diagnostic settings. The Rayon request does not cap all operating system threads. The server chooses its request worker count separately. Requests were serial.

* **Embedded** reads `DB/CURRENT` equal to `base-0` plus LF, opens `DB/base-0` directly as a `DiskSnapshot` and checks the full SPO count. It never opens a writable database. The readiness line is `disk snapshot ready without optimizer statistics`. The ordered query files are named `000000.rq` onwards. Their text is read before measurement. `EXPORT` must be absent. `TL_EXPORT_PIPE` must be unset.
* **HTTP** opens the bare snapshot at `DB`. Readiness requires `optimizer statistics: off` and `serving SPARQL at http://127.0.0.1:PORT/sparql` with the assigned port. Each POST to `/sparql` sent a pre-encoded `query` form parameter as `application/x-www-form-urlencoded`, requested `application/sparql-results+json` and used `Connection: close`. Acceptance required HTTP 200, one matching media type and a nonempty complete response. Planned shutdown sent SIGTERM after the final request.
* **Diagnostic only** adds `TL_SLIM_SUMMARY=1` and `TL_SLIM_DIAG=2*j+b`, evaluated as a decimal integer. Job numbers `j` were 340001 through 340004 in the diagnostic order above, with `b=0` for embedded and `b=1` for HTTP. After each HTTP body the collector allowed up to five more seconds inside the worker budget for the corresponding guard-drop event. This prevented a following request or shutdown from overtaking the event.

The embedded primary clock in `bench/vldb/passes.rs` surrounds the closure in [owned.rs](build/owned.rs). It includes creation of the spill budget and interrupt, `query_with` using owned terms, SELECT validation and full row-slice traversal through `black_box`. Both results are serialized to files after the clock. Drop has a separate timer. One correction to [the historical plan](build/PLAN.md) matters for replication. The fingerprint callback is supplied but **never called** in `passes` mode because the breadth-first path short-circuits the check. The HTTP monotonic interval begins before constructing each new connection and ends after the response body drains. It includes server serialization and loopback transport. Treat the two clocks separately.

## Safety conditions

The workers depend on isolated read-only inputs and a protected service. Bare snapshots contain exactly `MANIFEST`, `dictionary.unified`, `spo`, `pso`, `pos` and `osp`. Each job used dedicated files on the same boot with a fixed eight-logical-CPU affinity. The controller froze full hashes before measurement and rechecked file identities, headers and footers. The private view linked individual files directly into the HTTP database directory or the embedded `base-0` subdirectory. Only exports, spill space and private wrapper data belong in writable output.

The source mounts themselves were writable. Symlinks alone allow writes through their targets. The supervisor retained read-only descriptors and used fresh non-root Linux services, `NoNewPrivs`, inherited Landlock write confinement with ABI at least 3 and canaries, separate private output directories, advisory locks and inotify watches. Short exclusive leases on all twelve files were checked and released before worker opens. These observations cannot rule out intervening access, event coalescing, pre-existing writable descriptors or unrelated host processes. Dedicated idle inputs and exclusive custody throughout are essential. Keep prototype images separate from production readers.

Each service had a 12 GiB memory limit and zero swap. Four Rayon threads, a 1,024 MiB engine cache and a 1,024 MiB spilling budget per query were requested. The query budget is distinct from peak process memory. Limits were 60 seconds inside the engine, 62 seconds per request under supervision, 320 seconds to readiness and 900 seconds per worker. The collector capped HTTP bodies at 32 MiB. The scorer checked 32 MiB and 100,000 rows on both APIs. Embedded file export lacks a streaming row cap. Use only bounded, pre-validated rosters. Preserve every failure and all unexecuted slots. Never substitute a later result into an earlier registration.
