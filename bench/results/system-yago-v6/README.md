# YAGO physical ablation and exact ID handoff

**The storage gain in the primary build comes entirely from two controls.**
On compact, adaptive lanes save 1,217,996 bytes and IRI compression saves
1,348,304 bytes. On expanded the savings are 4,625,437 and 1,348,239.
The priced sharing policy rejects every offer at its 64-byte call
debit. Packed staging changes no final file. A single zero-debit
exception on expanded exposes the cost of using an obsolete local
size estimate.

## Design and replication

These are the [same two YAGO subsets](../system-yago-v5/), executable
`b936ea84` and builder options as the HTTP diagnostic. Both subsets
reuse a biased prefix. [Protocol and source](../../vldb/yago_layout/README.md)
explain input preparation, price checks and workspace guards. The
[initial ledger](ledger.json.gz) and [complete replication](replica.json.gz)
contain 44 cells each, with every timing, retained file digest, encoded
length array, sorted relation digest, selection and refusal. The
[initial](summary.json) and [replicated](replica.json) summaries include
all paired marginal effects. Each pass also has a separate checked export
per graph. Both grids completed 44/44 on one shared host. All six physical
file digests match across passes in all 44 cells. Timing varied widely.

YAGO is from the YAGO team at Télécom Paris. Source and adapted data
are under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
Please cite [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

## Exact decomposition

A enables adaptive encoding. S transposes POS with priced sharing.
T tries IRI compression. R stages packed runs. These four factors
span all 16 subsets per graph. The table collapses byte ties, with
four configurations per cell arising from independent choices of S
and R. The second measurement repeated every file digest, including
cases where S changes file order while preserving length.

| A | T | Compact bytes | B/triple | Expanded bytes | B/triple |
|---|---|---:|---:|---:|---:|
| Off | Off | 9,270,738 | 30.934 | 26,520,489 | 26.473 |
| On | Off | 8,052,742 | 26.870 | 21,895,052 | 21.856 |
| Off | On | 7,922,434 | 26.435 | 25,172,250 | 25.127 |
| On | On | 6,704,438 | 22.371 | 20,546,813 | 20.510 |

For each subset use the empty baseline length minus the cell length
as savings. Subtract the effects of all strict nonempty subsets to
obtain each higher-order interaction. All interaction terms and both
single-factor S and R effects are exactly zero for logical bytes.
Every R pair is also identical file by file.

| File | Compact bytes saved | Expanded bytes saved |
|---|---:|---:|
| Dictionary | 1,348,304 | 1,348,239 |
| SPO | 399,034 | 1,363,444 |
| PSO | 199,229 | 834,429 |
| POS | 185,882 | 1,143,850 |
| OSP | 433,851 | 1,283,714 |
| Manifest | 0 | 0 |
| Total | 2,566,300 | 5,973,676 |

Adaptive ASTR has 4,009 gap and 2,163 local dictionary lanes on compact,
17,236 and 6,813 on expanded. Both projections contain 164,652 IRIs
in 644 blocks, all compressed when T is on. Lexical rank includes the
literals, so the same IRIs can have different IDs across the two
graphs. Compact has 71,306 literals in 279 compressed blocks. Expanded
has 772,619 in 3,019 blocks, including one retained raw. The complete
term mapping and sorted row digests agree across every layout **within**
a graph. The packed dictionary sizes are 2,732,649 and 9,082,558
bytes. Their corresponding native exports match the existing sorted
relation byte streams by SHA-256, covering 299,694 and 1,001,790 triples.

## Why sharing stalled

The unpriced control accepts every representable block. Savings here
use the same encoding and the scatter-only local POS lengths. The
donor columns are the cost of independently loading every descriptor
once versus charging distinct donor payloads once over the entire scan.
They exclude descriptor bytes and all calls. Neither is a measured
query trace.

| Graph | Encoding | Intervals / blocks | Rows | POS bytes saved | Donor bytes | Distinct donor bytes | Repeated bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| Compact | V5 | 114 / 1,171 | 29,102 | 80,844 | 162,284 | 115,794 | 46,490 |
| Compact | Adaptive | 114 / 1,171 | 29,102 | 61,041 | 135,619 | 92,535 | 43,084 |
| Expanded | V5 | 1,074 / 3,914 | 274,750 | 879,503 | 1,386,193 | 788,051 | 598,142 |
| Expanded | Adaptive | 1,074 / 3,914 | 274,750 | 642,614 | 1,340,275 | 748,012 | 592,263 |

On compact 78 of 150 donors are used twice. On expanded 954 of 1,193
are used twice. The rest are used once. Sharing and adaptive encoding
compete for the same bytes. The unpriced adaptive saving is 19,803
and 236,889 bytes smaller than with V5. On expanded the resulting
adaptive file set is 19,904,199 bytes, 19.869 B/triple. This is a
storage control with higher potential read charges. It does not
change any engine default.

On compact 1,057 blocks are ineligible because POS rows do not form
one consecutive OSP interval. The other 114 fail the donor byte gate
even when the call price is zero. On expanded 2,840 are ineligible
and 1,073 adaptive offers already exceed the V5 comparator before
the call. V5 itself selects none even at zero debit. The conventional
64-byte policy matches the scatter-only snapshot for both encodings.

The remaining expanded adaptive offer is logical POS block 2,543,
starting at OSP row 514,665, both zero-based. Its 256 rows would
occupy 443 bytes under V5 and occupy 79 bytes adaptively. Its donors
are 132 and 259 bytes. The explicit zero-price gate accepts
`22 + 132 + 259 = 413` against 443. At a 64-byte debit the charge
is 477 and the gate refuses. The zero-price choice saves just
`79 − 22 = 57` stored bytes while adding 391 donor bytes to an
independent read. That is 334 more bytes than the adaptive local
frame on a single cold read, before any call charge. This is an
actionable counterexample to treating a V5 comparison as an
adaptive I/O guarantee.

## Ingestion and resources

One thread per external loader, 256 MiB advisory budget. Within each
cell the first number is the initial grid and the second the fresh
replication. Relative order was identical in the two grids. Peak
workspace is sampled allocated space, including the growing store.
Excess subtracts the final allocated size. Peak memory is child RSS.

| Graph | Arm | Triples/s | RSS MiB | Workspace MiB | Excess MiB |
|---|---|---:|---:|---:|---:|
| Compact | Base | 541,961 / 718,229 | 45.0 / 41.2 | 27.2 / 33.7 | 18.4 / 24.9 |
| Compact | ASTR | 456,634 / 719,723 | 44.3 / 45.3 | 32.0 / 32.5 | 25.6 / 26.1 |
| Expanded | Base | 472,043 / 591,448 | 98.1 / 98.4 | 119.9 / 122.4 | 94.6 / 97.1 |
| Expanded | ASTR | 514,195 / 586,081 | 109.2 / 109.1 | 125.9 / 137.0 | 106.2 / 117.4 |

The primary expanded comparison changes sign on replication.
Across the eight expanded R contrasts the geometric mean throughput
ratio with R divided by without R was 0.789 initially and 1.048 on
replication. Dedicated temporary folders had no observed files at
sample times. Build scratch was present in the workspace. Snapshots
every 50 ms can miss short peaks or unlinked files. These timings
and the higher expanded RSS do not justify a default change.
There was no query-time comparison of the six new POS controls here.
