# Predicate catalog controls

The [specification](../../study/fixtures/predicates.md) and
[driver](../../study/catalog.rs) define the four arms. Each synthetic
graph has 16,384 distinct triples, one PO label per subject. Subjects
are permuted by (2053i+47) mod 16384. Objects increase in steps of
two from 2⁴⁰ within each predicate. Different predicates share objects.
Other incidence and owner structures have identical serialized sizes.

```text
Sorted source → flat, cuts, sampled, guarded
                ↓ serialize → validate
                ↓ four independent cold bundles
             compare raw answers and modeled wire reads
```

The [first panel](periodic.tsv) used index (8191i+193) mod 16384.
This intentionally recorded order in fact clusters into two small
regions. After observing that limitation the [second panel](spread.tsv)
used stride 6353 instead, retaining the same 257 queries per bundle.
Both ledgers include all cases. These are diagnostic synthetic runs.

| PO shape | P | Flat image B | Guarded B | Exact PO reads B | First object seeks B |
|---|---:|---:|---:|---:|---:|
| Single run | 1 | 90,413 | 90,413 | 99,288 → 99,288 | 313,152 → 313,152 |
| 1,024 per key | 16 | 90,413 | 82,311 | 129,480 → 70,896 | 364,904 → 423,936 |
| Same, full u64 extent | 16 | 213,293 | 82,439 | 129,480 → 81,424 | 364,904 → 480,792 |
| One 15,361 run, rest singletons | 1,024 | 110,893 | 92,295 | 131,416 → 99,272 | 376,880 → 477,272 |
| Two per key | 8,192 | 90,413 | 78,223 | 129,864 → 50,344 | 360,424 → 1,481,872 |
| Aligned 512 per key | 32 | 90,413 | 80,295 | 129,608 → 68,192 | 365,784 → 421,312 |
| Each block split 1+511 | 64 | 92,461 | 80,359 | 129,496 → 70,056 | 365,792 → 769,768 |
| Distinct contiguous keys | 16,384 | 88,365 | 59,710 | 98,640 → 42,360 | 299,656 → 238,296 |

The two read columns use the spread order and compare flat with guarded.
Exact PO alternates present and absent objects. First object seeks
request the first OPS row for the specified object at or above a
known predicate. The two other bundles count a predicate and seek
by subject. Costs meter inspected packed bases and words, counting
rereads. Each bundle also replays two initially cold eight-way LRU
models for the presumed serialized addresses, using 64-byte lines
and no prefetch. Neither model predicts a process time.

Mixed blocks expose the main penalty. With two labels per predicate
the object seek bundle uses over four times the logical reads.
The 32 KiB simulated misses nevertheless decline from 2,697 to
2,028, while the subject bundle rises from 1,528 to 2,100. Checked
opening also costs more. For this case decode grows from 573,440
to 857,328 and validation from 3,268,560 to 11,209,128 logical
bytes. The all-distinct case instead bypasses the predecessor step.
The storage guard alone does not select the cheapest lookup method.
