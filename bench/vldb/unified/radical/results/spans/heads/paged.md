# Ten paged discovery calls on the archived 10M graph

[Source and registration](../../../study/fixtures/head_pairs/paged.md)
at `48756569b9dcd1f3c27c919ff9da1ce044830e95` ran once on 2026-12-21 from 23:00
through 23:01 UTC. The [immutable receipt](paged.jsonl) has SHA-256
`44e0e077eb84eb120dc215b172da0a1208eb4a92b1e8e89a52d2ad4f5b7fc383`. This is a structural diagnosis
on one known synthetic graph, one already inspected predicate and one
weighted endpoint panel. Shared-machine times have no inferential role.

```text
First   256 MiB arrays →  8/10 calls completed, 2 reverse refusals
Second 1536 MiB arrays → 10/10 calls completed, all 8 earlier successes replayed
Here    256 MiB pages  → 10/10 calls completed, all 10 earlier successes replayed
```

All lanes returned weighted total 1,504 over the 17×17 occurrences.
An independent full reverse BFS reproduced all 289 positive lengths.
Each schedule returned 256 class rectangles, 1,482 IDs and 904 interior
steps. Every ordered witness ID, split, occurrence index, source, target
and rectangle matched its higher-cap control. All 900 distinct emitted
edges across the five schedules passed the strict raw SPO scan. Query
packed-byte charges, simulated cache counters, initial/replacement
contact counts and all other common search fields matched. Buffered
writes increased by exactly 257 per page, accounting for 256
initialized slots and one directory append.

## Admission and residency diverged

[First and second controls](README.md) remain in their original
denominators. Compare completed work only in the next table.
The old charge includes earlier superseded vectors. The new charge
includes superseded vectors, full discovery pages, visited state,
allocator allowances, a fixed context, occupied inputs and one reusable
longest path. See the [measurement boundary](../../../study/fixtures/head_pairs/paged.md).
Each row is an independent reopen and query. Each scalar call includes
cache observation. Each proof call emits all actual paths.

| Schedule | Mode | Flat full charge B | Paged charge B | Allocations | Superseded B | Page slack B | Old peak RSS B | New peak RSS B |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Forward | Scalar | 4,213,568 | 2,325,664 | 1,463 | 271,536 | 34,464 | 55,279,616 | 54,837,248 |
| Forward | Proof | 6,749,296 | 3,046,152 | 1,792 | 296,720 | 86,160 | 56,377,344 | 54,476,800 |
| Reverse | Scalar | 338,483,968 | 134,786,624 | 95,410 | 531,488 | 44,616 | 219,037,696 | 181,501,952 |
| Reverse | Proof | 606,965,744 | 224,239,112 | 123,957 | 816,624 | 111,540 | 269,746,176 | 274,415,616 |
| Paired | Scalar | 57,169,024 | 56,455,904 | 49,983 | 273,936 | 35,488 | 106,414,080 | 106,004,480 |
| Paired | Proof | 62,178,672 | 58,006,664 | 50,586 | 301,520 | 88,720 | 109,199,360 | 107,544,576 |
| Credit | Scalar | 66,026,976 | 63,712,000 | 56,470 | 276,288 | 30,376 | 114,212,864 | 112,820,224 |
| Credit | Proof | 73,445,072 | 65,863,368 | 57,264 | 306,224 | 75,940 | 116,817,920 | 115,212,288 |
| Sliced | Scalar | 64,317,664 | 61,772,608 | 54,763 | 276,288 | 35,256 | 111,788,032 | 112,230,400 |
| Sliced | Proof | 71,735,760 | 63,738,952 | 55,498 | 306,224 | 88,140 | 114,622,464 | 112,214,016 |

Reverse proof completed below the query allowance, yet peak RSS grew
by 4,669,440 bytes. Its page payload totaled 145,090,560 bytes. The
directory and page initialization steps added 14,565,732 logical writes.
The proof's returned vector capacity fell from 134,242,560 to 87,341,312
bytes. Its exact longest-path buffer took 56 bytes, versus a 64-byte
growing buffer previously. Query charges include superseded allocations
regardless of whether they remained resident, and the process also
contains the 42,515,517-byte graph, opening state, code, I/O and allocator
overheads. The observations establish improved admission against this
bill. They cannot establish a universal peak-memory improvement.

Every worker passed a 2 GiB independent peak check. For the ten calls,
peak memory footprint ranged from 53,690,848 to 273,728,112 bytes, with
6–102 samples of resident process-group size per call. Maximum observed
group RSS was 275,415,040 bytes. Sampled single-process virtual sizes
ranged from 500,551,286,784 to 500,552,712,192 bytes including shared
mappings. The independent oracle separately peaked at 73,449,472 bytes
RSS and 72,827,360 bytes footprint. Apple virtual reservations are much
larger than resident usage. No hard address-space limit is claimed.

## A pre-expansion certificate and a failed width assumption

An [independent Python calculation](../../../study/fixtures/head_pairs/admission.py)
uses input lengths, retained class count, peak occupied signature slots
*before* any equal-class truncation, and H. These are known once both
signatures have been built. Use the actual grouping peak, since visible
seed counts alone need not include a temporarily stored repeated signature.
This particular request has 16 distinct IDs and 16 classes on each side
with 17 occurrences. No equal-class truncation occurred and each heading
set contains no duplicate heads. Distinct incidences of a fixed head
and terminal would otherwise duplicate the same triple. The original
paid controls already established H = 530,219 and 32 / 19,231 seeds.

For each growing vector bound the cumulative requested elements by
twice its next covering power of two minus two, with a first capacity
of two. Include one allowance per growth request. At most H records
occur per active clock. Each passive sequence is bounded by the lesser
of H and the peak occupied signature slots across that entire axis. A
fully populated position table is safe for each active clock. Charge
all class-pair hit slots even if none succeeds. A shortest head walk
cannot repeat a head, since shortening a repetition in the head graph
preserves both boundary incidences and hence gives a positive path.
A zero-transition head walk still spells one edge. Thus even a shortest
positive cycle needs at most H + 1 raw IDs. No measured charge or search
depth enters this bound.

The first provisional script, SHA-256
`739511726ce7d6846cd8bd9e5052c6e657a68b63828a8f338cc69c4477bcf82e`,
used `request(256)` for the optional sliced state. A pre-replay
test failed on `size_of::<Stream>() <= 256` because its point iterator
carries a separate pending stack. Raising that one argument to 512
produced SHA-256
`66fba2e58dd129eab4b2d43ebe9945c332445d05c2316b8be6b5024487a8ee8d`
at 22:58 UTC, before the 23:00 replay. On this 64-bit build endpoint,
class, cursor, trace, hit, stream, vector and word widths measured
16, 48, 176, 32, 88, 344, 24 and 8 bytes. The script allows
16, 64, 512, 64, 128, 512, 24 and 8. These ceilings are build
dependent. No reader or schedule changed. Other inputs, larger
layouts and the separately funded policy need independent admission.

| Schedule | Scalar upper B | Product upper B | Certified at 256 MiB |
|---|---:|---:|---|
| Forward | 148,106,816 | 261,297,120 | Both |
| Reverse | 145,534,016 | 254,922,720 | Both |
| Paired | 290,367,424 | 504,729,952 | Neither |
| Credit | 290,367,424 | 504,729,952 | Neither |
| Sliced | 290,385,856 | 504,748,384 | Neither |

A failed sufficient test gives no conclusion about actual demand.
The measured executable retains incremental admission for all cases.

## Verify

After checkout, use the radical study's head_pairs directory.

```sh
HASH=20af12d5120a7a9068f8ded88f8adab127388165cb089efda1db1a18edb68417
python3 -B paged.py ../../../results/spans/heads/paged.jsonl --exe-sha256 "$HASH"
python3 -B admission.py
python3 -B -m unittest test_admission.py
```

The offline verifier checks all archived calls, their activated
settings, the reference comparisons and edge-set digest. Re-reading
the raw graph and replaying BFS requires the original input artifacts.
