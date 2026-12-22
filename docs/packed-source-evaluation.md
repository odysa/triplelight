# Can a compressed source repay the cost of retaining it?

Both experimental modes avoided 62,542 of 5,509,882 application bytes
and 42 of 12,090 POS reads over 384 calls. Neither changed scratch
grants, scalar probes or evictions. Only 26 of the 96 four-call
sequences needed fewer bytes. Each mode added 20,368 B across the
96 separate snapshots. On the shared host the signed call intervals
show a publication cost and a reuse benefit. The evidence supports
keeping the settings **off by default**.
An [independent WDBench eligibility check](packed-source-fences.md)
found that all 248 skewed mandatory POS subsets violate both dense
source guards on the billion-triple mapping.

## Comparison

The [registered protocol](packed-source-protocol.md) fixed the three
choices, workload, prospective forecast and processing order before
the new worker ran. The graph and workload had already informed the
[offline model](packed-source-pricing.md). Each sequence starts with
a fresh snapshot of the same 371,162 generated triples and runs A, B,
A, B. Same uses A = B. Cross alternates two different conjunctions.
These are binary and ternary POS intersections in Rust. No query
planner, dictionary loading, HTTP or operating system cache reset is
inside the call interval.

```mermaid
flowchart LR
  subgraph Before
    A[Clipped source scan] --> B[Candidate batch] --> C[Target masks]
  end
  subgraph After
    D{All selected frames checked?} -->|Yes| E[Replay retained words]
    D -->|No| F[Read selected frames]
    F --> G[Spare already pinned or commit after validation]
    G --> H[Candidate batch]
    E --> H
    H --> I[Same target masks]
  end
```

All 864 processes completed. The 1,152 diagnostic calls and 34,560
separate timed calls matched the independent sorted ID counts and
digests. All 384 disabled diagnostics reproduced the previous
combined reader's entire trace and replies. The new physical forecast
matched every observed field. Every timed route, seek count and probe
count matched its diagnostic. The [earlier six hit errors](packed-clipped-evaluation.md#forecast-errors)
remain in that earlier study.

### Physical cost

Both [spare](packed-source-owners.md) and [commit](packed-source-commit.md)
gave the same physical totals in every cell. The table reports 24
sequences per cell. The final column adds retained source bytes across
the four call boundaries of each sequence. It measures occupancy in
byte-calls, independent of elapsed time.

| Cache MiB | Panel | Off B | Retained B | Off reads | Retained reads | Fewer / same / more B | Extra byte-calls |
|---:|---|---:|---:|---:|---:|---:|---:|
| 11 | Same | 2,447,047 | 2,433,160 | 7,642 | 7,633 | 3 / 21 / 0 | 8,352 |
| 11 | Cross | 1,410,071 | 1,392,687 | 3,960 | 3,948 | 10 / 14 / 0 | 28,336 |
| 64 | Same | 783,774 | 769,887 | 196 | 187 | 3 / 21 / 0 | 8,352 |
| 64 | Cross | 868,990 | 851,606 | 292 | 280 | 10 / 14 / 0 | 28,336 |

At either budget the same panel added 2,088 B for three captures,
then replayed nine times. Cross added 8,096 B for 12 captures and
replayed 12 times. Source admission was refused 20 and 24 times on
same at 11 and 64 MiB respectively and 16 times per cross panel.
All refusals used ordinary scans. No source refund occurred.
The extra peak credit summed over calls equals the extra byte-calls
above. This accounting excludes allocator rounding and process RSS.

Commit reconstructed 4,406 source IDs in same, 17,626 in cross.
Clipping excluded zero and two IDs respectively. Cumulative charges
for staging excluded IDs inside already granted workspace were
4,096 and 16,384 B. The panel provides little stress on discarded
IDs. Independent [native controls](packed-source-commit.md)
exercise 511 discarded IDs, cancellation, corruption and competing
reservations. In particular, pinning during a scan caused a competing
grant failure in spare that commit avoided.

### First use versus reuse

These timings were collected on a shared Darwin arm64 host amid other
local jobs with one low-priority serial worker. The table combines
paired signs across the four cells for the four-call stage. Role is
the **registered** forecast for spare even when measuring another arm.
Each range spans the four cell medians of paired differences in ns.
A positive difference means a longer interval. The comparison does
not assume independent samples.

| Left minus right | Role | Shorter / longer / tied | Median range ns | Minimum / maximum ns |
|---|---|---:|---:|---:|
| Spare − off | Capture | 192 / 521 / 7 | +583 to +2,374 | −37,167 / +24,375 |
| Spare − off | Replay | 965 / 42 / 1 | −1,876 to −1,584 | −35,584 / +17,958 |
| Spare − off | Refusal | 689 / 1,094 / 41 | +83 to +167 | −28,917 / +45,751 |
| Spare − off | Bypass | 2,640 / 2,763 / 261 | −41 to +42 | −3,200,958 / +206,166 |
| Commit − off | Capture | 181 / 538 / 1 | +875 to +2,501 | −36,584 / +32,292 |
| Commit − off | Replay | 975 / 33 / 0 | −1,958 to −1,542 | −35,542 / +22,166 |
| Commit − off | Refusal | 786 / 985 / 53 | −43 to +125 | −26,041 / +37,375 |
| Commit − off | Bypass | 2,812 / 2,580 / 272 | −42 to +41 | −3,088,583 / +197,625 |
| Commit − spare | Capture | 288 / 424 / 8 | +42 to +375 | −27,541 / +28,709 |
| Commit − spare | Replay | 497 / 456 / 55 | −1 to 0 | −19,292 / +22,458 |
| Commit − spare | Refusal | 1,007 / 762 / 55 | −83 to −42 | −47,126 / +33,374 |
| Commit − spare | Bypass | 2,859 / 2,521 / 284 | −42 to 0 | −227,792 / +197,625 |

Across 5,664 bypass pairs, commit minus off summed to −16.28 ms,
far larger than −2.33 ms summed over 1,008 replays. A bypass never
attempts retention. This negative control cautions against assigning
the aggregate throughput movement to retention. In the separate
first-only stage, 305 of 432 commit captures were slower than off.
Cell median differences ranged from +1,333 to +2,209 ns.

Below, rates use total calls divided by summed call intervals.
A four-call worker handles 24 snapshots, or 96 calls. Each p50/p95/p99
triple uses 576 final-phase calls in µs. Paired CPU is the median of
24 differences in whole-process user plus system time, including
startup, snapshot opening, term resolution and exit. The
[replay](../bench/vldb/packed_study/source_release.py) also reports
every stage and phase, paired sums, all three comparisons and extrema.

| Cache MiB | Panel | Calls/s off / spare / commit | Off final µs | Commit final µs | Paired CPU µs commit − off |
|---:|---|---:|---:|---:|---:|
| 11 | Same | 3,991 / 4,060 / 4,099 | 12.3 / 1,171.5 / 1,375.6 | 11.0 / 1,155.0 / 1,405.2 | +28 |
| 11 | Cross | 8,261 / 8,255 / 8,268 | 9.2 / 1,044.0 / 1,157.5 | 8.5 / 1,059.5 / 1,174.8 | +26 |
| 64 | Same | 46,039 / 46,764 / 46,822 | 7.5 / 45.2 / 49.8 | 7.1 / 45.4 / 49.7 | −47 |
| 64 | Cross | 51,804 / 52,749 / 52,874 | 7.2 / 43.1 / 61.7 | 6.5 / 42.6 / 58.8 | −120 |

At 11 MiB final p99 increased in both commit cells. At that budget
the paired CPU medians increased for both options on both panels.
The experiment cannot separate small rate changes from shared-host
interference.

## Historical scalar comparison and limits

The following post hoc comparison uses the
[earlier scalar worker](packed-clipped-evaluation.md) on exactly the
same physical snapshot and sequences. Only the read counters are
compared across binaries. The disabled controls reproduced the
earlier combined reader exactly.

| Cache MiB | Panel | Cursor B | Commit minus cursor B | Fewer / same / more B | Largest increase B |
|---:|---|---:|---:|---:|---:|
| 11 | Same | 2,443,427 | −10,267 | 4 / 8 / 12 | 2,547 |
| 11 | Cross | 1,427,294 | −34,607 | 6 / 7 / 11 | 2,264 |
| 64 | Same | 787,169 | −17,282 | 5 / 6 / 13 | 9,975 |
| 64 | Cross | 875,992 | −24,386 | 6 / 4 / 14 | 4,174 |

At 11 MiB on same, the previous combined reader read 3,620 B more
than the cursor. Retention reversed the aggregate difference.
Nevertheless **50 of 96 sequences still read more than the cursor**.
At 64 MiB the cursor required zero bytes after first use. Retention
left 16,989 B per repeated phase and 9,288 B per crossed return.
If these costs stayed fixed, a fifth same phase would leave a 293 B
aggregate margin and a sixth would lose it. Another crossed A,B
pair would leave 5,810 B and the following pair would lose it.
These are conditional calculations. No fifth call was measured.

## Reproduction

```sh
p=bench/vldb/packed_study
z=bench/results/vldb-packed-source
python3 -B "$p/source_release.py" "$z" > source-report.json
python3 -B "$p/source_context.py" "$z" > source-context.json
shasum -a 256 "$z"/*.gz source-report.json source-context.json
python3 -B -m unittest discover -s "$p" -p 'test_source*.py'
```

The [diagnostic archive](../bench/results/vldb-packed-source/physical.json.gz)
and [processing archive](../bench/results/vldb-packed-source/processing.json.gz)
contain every scheduled process. [Receipt tests](../bench/vldb/packed_study/test_source_receipts.py)
pin the files, executable and both replay hashes. The registered
report digest is
`15ac685fab81c583ece410510f5bd70bedad9a4c34a995f4432b4c62b0c5b976`.

To recollect, fetch `codex/vldb-packed-source-worker` and
`codex/vldb-lease-preflight`. Follow the
[endpoint build commands](packed-overlap-evaluation.md#reproduction)
through the worker checksum with `pin=cc19b1b354ba29105f9a46a71d1807f586dd301d`,
add `--release` to the storage example build and copy
`release/examples/overlap_probe`. Use a fresh temporary directory,
one build job and a minimum 15 GiB free. Then run the frozen collector.

```sh
p=$src/bench/vldb/packed_study
nice -n 15 python3 -B "$p/source_collect.py" "$tmp/fixture" "$tmp/loader" \
  "$tmp/worker" "$tmp/private" "$tmp/new" --revision "$pin"
python3 -B "$p/source_release.py" "$tmp/new" > "$tmp/new-report.json"
```

The physical forecast belongs to the measured registration. New
binaries and timing samples require separate identity checks.
