# Complete SPO over the reverse grammar

[Protocol and proof](../../../../../../../docs/unified-radical.md#ordered-full-scans-using-monotone-posting-lists)
used revision `e3fb10a31ad8f49b02e28e2bc20e8ffab5a00be9`. One worker
ran on a shared local host. All 24 [panel streams](panel.jsonl)
and both [10M streams](large.jsonl) agreed row for row with their
sources. The campaign checked each image hash before and after reads.
No timing inference follows from these structural checks.

## Panel

Reads count nominal packed bytes including repeated accesses. The old
point path uses a separate one-result seek for startup. The new routes
capture the counter immediately before the first callback. Both new
routes had the same complete read counts on all eight panel graphs.
Scratch is requested vector storage and excludes allocator slack,
observation state, the common index, the verifier and output sink.

| Graph | Old complete B | New complete B | Old first B | Scatter first B | Blocks first B | Scatter scratch B | Blocks scratch B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Identical | 52,000,000 | 32,500,416 | 112 | 456 | 456 | 320 | 452 |
| Cluster | 521,815,184 | 44,616,512 | 5,632 | 6,478,672 | 6,478,672 | 514,224 | 1,044,736 |
| Stripe | 789,915,280 | 56,438,504 | 368 | 20,313,056 | 4,690,560 | 4,000,000 | 1,045,364 |
| Shift | 1,017,723,592 | 38,677,984 | 10,528 | 3,795,768 | 3,795,768 | 250,000 | 487,404 |
| Unique | 494,730,400 | 61,625,000 | 144 | 26,000,064 | 26,000,064 | 4,000,000 | 8,017,364 |
| Wide | 492,736,872 | 59,625,000 | 104 | 26,000,056 | 26,000,056 | 4,000,000 | 8,017,364 |
| GO terms | 115,345,248 | 8,141,264 | 1,824 | 3,298,088 | 2,748,712 | 245,736 | 210,524 |
| Citations | 300,833,424 | 17,601,768 | 19,776 | 6,748,544 | 920,392 | 1,485,748 | 301,524 |

The old point path reached its first result with fewer reads for every
graph. The new routes used fewer packed reads over the complete result
in every case. Blocks improved scratch over scatter on Stripe and the
two real inputs. Where nearly every label occurs once, retaining one
cursor per label costs more than the temporary dense array.

## Ten million triples

The immutable 42,515,517-byte image retained SHA-256
`a81c1a01f0750dabdf7e58e7d24bcfbf30913609897626b914995ef6b577287c`.
The [prior verification](../routing/pages-large.jsonl) recorded
9,844,353,112 logical packed bytes for the complete point path. Both
new methods performed a 2,000,000-byte temporary prepass that proved
only six carried labels ever coexist. It was released before the
main scan. Both methods placed all 8,094,746 tokens. The first-read
numbers include metered preflight accesses. All query counters exclude
the cost of opening and validating the image.

| Measure | Scatter | Blocks |
| --- | ---: | ---: |
| Logical packed reads B | 588,591,760 | 610,409,808 |
| First result packed B | 206,217,736 | 80,603,416 |
| Requested scratch B | 32,379,080 | 11,149,444 |
| Scheduled cursors | 0 | 7,548,691 |
| Posting-end reloads | 0 | 1,179,203 |
| Local position reloads | 0 | 0 |
| Ordered positions | 8,122,144 | 15,670,835 |
| Buffered positions | 8,285,272 | 15,833,963 |
| Process peak RSS B including open and diagnostics | 114,573,312 | 122,404,864 |
| Modeled 2 MiB image fills | 2,061,221 | 9,054,850 |
| Modeled 2 MiB slot fills | 7,310,097 | 256 |
| Modeled 2 MiB bucket and link fills | 0 | 2,262,473 |
| Sum of four 2 MiB models | 9,371,318 | 11,317,579 |
| Sum of four 32 KiB models | 24,200,605 | 30,030,777 |

The block scheduler saves requested scratch and reduces startup reads
relative to the temporary transpose. Its interleaved posting access
costs more modeled fills and needs repeated end lookups. In this run
the process peak also moved in the opposite direction to the requested
scan vectors. Individual cache models have no interference and each has
its own full capacity. Their sum cannot predict hardware misses. See
the protocol for exclusions and work accounting.

Verify from the radical directory with

```sh
python3 -B study/fixtures/scans/spo.py results/spans/scans/panel.jsonl
python3 -B study/fixtures/scans/spo.py results/spans/scans/large.jsonl --large
```

## Startup certificates

[Comparison protocol](../../../../../../../docs/unified-radical.md#certifying-reverse-incidence-without-inverse-queries)
used `defbcccfcc36611abdce1eb537750bad13ad243d`. All twelve
independent opens succeeded and all image hashes were unchanged. The
[three small controls](open-panel.jsonl) also passed complete streaming
SPO equality. The [10M case](open-large.jsonl) uses the pinned SHA-256
above. Each method ran once in a fresh, instrumented process on a
shared host. The opening clock starts after the file is in memory.

| 10M measure | Original | Heads | Ready |
| --- | ---: | ---: | ---: |
| Packed reads during decoding B | 303,552,648 | 303,552,648 | 303,552,648 |
| Packed reads during structural checks B | 10,556,265,016 | 3,595,713,296 | 744,732,000 |
| Of those, incidence phase B | 10,267,619,128 | 3,307,067,408 | 456,086,112 |
| Incidence workspace B | 8,483,504 | 2,120,876 | 2,529,620 |
| Token-level owner span checks | 8,094,746 | 7,190,243 | 7,190,243 |
| Peak process RSS B | 110,837,760 | 102,367,232 | 103,858,176 |
| Diagnostic elapsed s | 24.614 | 5.888 | 2.185 |

The common checks inspected 288,645,888 nominal packed bytes. The
direct methods separately visit each of 530,219 heads to accumulate
area. Both avoid per-post owner checks for the 904,503 singleton
labels. Ready omits the per-token predecessor search, reducing
incidence reads by a factor of 22.51 against the original. The memory
selector would choose Heads on this graph and retain the extra
predecessor work. Timings include the packed-load observer. The
differences in this counter's overhead, fixed method order, lack of
repetitions and shared machine prevent a timing claim.

| Control | H | C | Original B | Heads B | Ready B |
| --- | ---: | ---: | ---: | ---: | ---: |
| One star | 1 | 8,192 | 16 | 4 | 1,024 |
| Repeated star separated by one other row | 3 | 16,385 | 48 | 12 | 5,140 |
| Singleton heads | 8,192 | 8,192 | 131,072 | 0 | 0 |

These last columns count only requested incidence workspace. On the
one-star case both new methods read 208,912 packed bytes during the
incidence phase. There is no predecessor search to avoid at H=1.
With two separated stars Ready instead reads 434,256 B versus 827,504 B
for Heads, at much greater workspace cost. These fixtures show why an
all-input memory improvement cannot be inferred.

```sh
python3 -B study/fixtures/scans/opening.py results/spans/scans/open-panel.jsonl
python3 -B study/fixtures/scans/opening.py results/spans/scans/open-large.jsonl --large
```
