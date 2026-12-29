# Did POS range reuse activate?

**Yes, in each of the eight instrumented sections.** On the mini repeat sweep both APIs hit all 75 eligible lookups, out of 2,902,963 predicate/object probes each. Only four of the 36 requests read fewer POS bytes. Two read more, and the sweep used eight additional read calls. For the COUNT controls, every request read exactly the same number of bytes in both arms, including all requests with hits.

## Coverage and scope

This separate diagnostic used block 0 of each targeted suite. The 36 original mini queries used typed Jena solution bags. The 280 transformed COUNT controls used exact typed integers from an independent HDT scan. All 288 mini and 2,240 COUNT answer slots passed. Each mini sweep returned 17,258 solution rows and each COUNT sweep returned 280 rows. Pairing corresponding requests across arms yielded 1,264 pairs. No failed, skipped, replaced or timed-out slots occurred.

Each suite ran offsets then reuse on the same compact snapshot with 1,253,567,798 triples. Each arm ran embedded owned results then HTTP, one new process per API. Each process ran its entire roster twice in the same order. The prelaunch survey observed zero resident pages across both images. Requests within the fresh sweep can warm later requests. Repeat kept the same process and index. All eight startup counter vectors were zero.

The four services ran on one Linux boot with source checks, leases at admission, Landlock write confinement, a 12 GiB service limit and no swap. Both APIs used four Rayon threads, a 1,024 MiB cache, a 1,024 MiB query budget with spill and optimizer statistics disabled. Each API used one diagnostic binary across the two arms. Only reuse requested and enabled the range path. All services exited successfully. Embedded workers exited 0. Each HTTP worker received the planned SIGTERM after its last response and event, yielding status −15. All HTTP responses had status 200.

## Eligibility and hits

Each row below applies separately to embedded and HTTP. A probe qualifies when at least two successive 256-row frame endpoints share the predicate/object prefix. A hit is a successful reuse decision. One request can issue many probes. A first sweep can already contain hits.

| Suite and sweep | Requests with probes / total | With eligible probes | With hits | Hits / eligible | Hits / probes | First / following misses |
|---|---:|---:|---:|---:|---:|---:|
| mini fresh | 31 / 36 | 19 | 18 | 54 / 75 | 54 / 2,902,963 | 21 / 0 |
| mini repeat | 31 / 36 | 19 | 19 | 75 / 75 | 75 / 2,902,963 | 0 / 0 |
| counts fresh | 165 / 280 | 86 | 86 | 86 / 172 | 86 / 307 | 85 / 1 |
| counts repeat | 165 / 280 | 86 | 86 | 172 / 172 | 172 / 307 | 0 / 0 |

One eligible mini request on each fresh sweep had no hit. All eligible COUNT requests had at least one hit, even on the first sweep. The offsets arm counted the same probes and eligible lookups in every matched request and made zero reuse decisions. Equal counts leave key order and identity unresolved. The summary stream cannot distinguish reuse within a request from carryover across requests.

## Byte and call exceptions

The table shows POS payload bytes and read calls in offsets → reuse order. Net is offsets minus reuse. The three request counts classify requests with hits by their total POS bytes under reuse. Every request without hits tied on bytes.

| Suite | API | Sweep | POS bytes | Net bytes | POS calls | Less / same / more | Hits in requests with no decrease |
|---|---|---|---:|---:|---:|---:|---:|
| mini | embedded | fresh | 34,160,982 → 34,157,824 | 3,158 | 80,610 → 80,608 | 2 / 15 / 1 | 37 |
| mini | embedded | repeat | 32,851,783 → 32,844,543 | 7,240 | 77,925 → 77,933 | 4 / 13 / 2 | 59 |
| mini | HTTP | fresh | 34,165,191 → 34,157,824 | 7,367 | 80,613 → 80,608 | 3 / 15 / 0 | 35 |
| mini | HTTP | repeat | 32,850,380 → 32,843,140 | 7,240 | 77,924 → 77,932 | 4 / 13 / 2 | 59 |
| counts | each API | fresh | 357,806 → 357,806 | 0 | 266 → 266 | 0 / 86 / 0 | 86 |
| counts | each API | repeat | 0 → 0 | 0 | 0 → 0 | 0 / 86 / 0 | 172 |

For mini fresh, embedded decreases totaled 4,561 bytes and increases 1,403 bytes. HTTP decreases totaled 7,367 bytes with no increases. Each mini repeat had 13,710 fewer bytes in four requests and 6,470 additional bytes in two. Ten fewer calls and eighteen additional calls explain the net increase.

Read counters cover all POS payload activity during a request, including reads satisfied by the page cache. They cannot isolate eligible lookups, establish the cause of a difference or measure physical device traffic. This one fixed-order block supports no population estimate, timing conclusion or inference that any other process activated the optimization.

## Published evidence

- [Workers](workers.tsv) records one row per process. Service exit is shared by both API workers in its arm. Boolean fields use 0 and 1.
- [Vectors](vectors.tsv) separates startup from the two sweeps. Each sweep sums request deltas. `Pair` counts predicate/object probes, `Eligible` the qualifying subset. With reuse enabled, `ColdFirst` and `ColdNext` count misses at the first and following boundaries and sum with `Hit` to `Eligible`. `HitEof` counts hits at end of index. `HitRows` sums logical rank spans over hits, including revisits. `ReadCalls` and `ReadBytes` count payload reads and bytes. `ReadError`, `Retry`, `Clear` and `OffsetError` count read errors, retries, mark clears and offset errors. All four and `HitEof` stayed zero.
- [Outcomes](outcomes.tsv) groups matched requests by suite, API and sweep. `shape_changes` counts requests where Pair or Eligible differed across arms. `hit_*` and `nohit_*` count requests by byte direction. `hits_*` counts individual hits in those groups. `calls_*` counts requests by read-call direction. Gross decreases and increases stay separate.

## Reproduction

From this directory run the following under CPython 3.12 or 3.14. Use `shasum -a 256 -c SHA256SUMS` on macOS. The public replay checks the aggregate counts, outcomes, arithmetic and pinned tables. The tests include malformed event streams, lost rows, altered counters and plausible changes that only the digest catches.

```sh
sha256sum -c SHA256SUMS
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
```

Independent verification of raw answers and request attribution requires the private inputs. [The offline wrapper](rebuild.py) pins the diagnostic kit, registration, plan, final receipt, audit manifest and both binaries by SHA-256. It verifies the nested manifests and reruns the original analysis, requiring byte-identical ledger and summary files. It also independently decodes the raw counters, checks request order, process and index continuity, and compares each arm and each paired difference against the ledger before rebuilding the three public tables. All per-request evidence remains private.

Set `KIT` to the sealed diagnostic 339 kit and `ARCHIVE` to the intact diagnostic 340 archive, including empty directories. Use a new `OUTPUT` outside both inputs and this directory, under an existing private parent. This command runs offline and never launches an engine.

```sh
python3.12 -IBS -Werror rebuild.py --kit "$KIT" --archive "$ARCHIVE" --output "$OUTPUT"
```
