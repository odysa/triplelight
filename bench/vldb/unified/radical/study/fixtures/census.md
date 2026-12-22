# Sizing the stitched subject grammar

The separate census predicts the structural inputs to construction on a
machine where allocating the entire relation might fail. It builds no index.

```text
Before
  SPO → batches → provisional spans and boundary corrections in RAM
              └─→ sorted token runs on disk → merge → packed index → counts

After, sizing only
  SPO → one bounded star + preceding active labels → exact C, H, H0, J, K
  POS → last (predicate, object) pair             → exact D, P
```

From the radical directory, compile the standalone program and its comparison
against the actual streamed builder.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O study/fixtures/census.rs -o /tmp/census
rustc +1.100.0 --edition=2021 -D warnings --test study/fixtures/census.rs -o /tmp/census-test
/tmp/census-test --test-threads=1 --exact tests::canonical_and_physical_pos_with_short_reads tests::census_agrees_with_build_across_every_three_star_pattern_and_seam
/tmp/census spo input.spo 65536
/tmp/census pos input.pos
```

All records contain three little-endian u64 values. Use `-` for stdin.
`spo` reads canonical [S,P,O] ordered by SPO, including the headerless
production dump. `pos` reads [P,O,S] in POS key order, as emitted by
`TripleBatch.cols` from a native POS scan. `pos-spo` instead takes canonical
[S,P,O] records sorted by POS. Each pass rejects decreasing keys or short
records and collapses consecutive duplicates. Verify that both passes read the
same graph and agree on distinct rows. Sortedness alone cannot authenticate
an order or detect an entire missing record. Sizes exclude the input dump.

For cap b, greedily pack consecutive complete stars up to b edges. A star of
degree above b is a singleton with no sharing across either neighbor.
Each such star adds one provisional and one final head and its degree to C.
For ordinary stars merge the sorted active and entering labels. A new label
starts a token, and an unmatched old label ends one. Count unique first
subject ranks among runs ending at the same rank to obtain final heads H.
Each token ends provisionally at its first batch seam or earlier natural end.
Counting unique starts among those provisional endings gives H0. Every
continuation across a seam adds one extension J. The first continuation for
a token adds one patched slot K. A boolean on its active entry suffices.

The default b is 65,536. The cap may be 1 to 1,048,576. SPO retains one
bounded star, two active layers and two ending buffers, each O(b), even for a
larger giant. Merging costs O(N) plus sorting the ending ranks in batches
of at most b. POS retains O(1) state. Both use a 1 MiB input buffer and
write no scratch. Counts, sizes and maximum ranges are exact for this
construction policy. The model for resident memory also needs allocation
overheads and phase overlap. The caps do not imply a memory limit for
the index builder itself.

## Native pair inventory

```text
Before
  SPO → outline ─┐
  POS → labels ──┴→ reverse image → validation → verified SPO

With the optional preflight
  SPO census ─┐
  POS census ─┴→ native_budget.py → per-phase inventory and decision
                                  └→ candidate launch or defer
```

For example, use both complete census receipts from the same immutable
snapshot and the same star cap as the planned construction.

```sh
python3 -B study/fixtures/native_budget.py spo.txt pos.txt \
  --address-gib 24 --headroom-mib 1024 --scan-gib 6 --available-gib 41
python3 -B study/fixtures/native_budget.py --wd-stress \
  --address-gib 24 --headroom-mib 1024 --scan-gib 6 --available-gib 41
(cd study/fixtures && python3 -B -m unittest test_native_budget.py test_sizing.py)
```

Read `fits` in the JSON for the native paired builder and
`walk-smaller-spo` in separate processes. Process limits exclude producers.
`preallocated_fits` models both label writers reserving D entries up front.
`--available-gib` is disk assigned exclusively to the output image after
other reservations. Round down to whole GiB, including when given decimal
GB. The checker never launches a process. Parsing success includes rejected
proposals. Distinct row counts must agree. Duplicate source multiplicities
may differ. Matching counts cannot establish snapshot identity. Repeat a
trusted SPO feed and check the entire ordered output before accepting an image.

For S subject ranks let m_i count distinct heads starting at rank i.
Their distinct positive lengths sum to at least m_i(m_i+1)/2. For H=qS+r
heads the least such sum is S q(q+1)/2 + r(q+1), since moving one entry
from a larger bucket to a smaller bucket whose size differs by two or
more strictly reduces this sum. Every additional token beyond H contributes
at least one more row. Binary search for the largest H with the lower
bound at most N, adding C−H if C is known. The bound ignores finite right
edges, so remains safe on suffixes and around giants.

A packed extent e uses ceil(n bit_length(e)/64) u64 words. A zero extent
costs no words. For the two unreserved columns the model assumes the
64-bit target and the pinned Rust Vec behavior, beginning at four words
and doubling upon overflow. For each final capacity j > 4 words, its last
doubling is on key floor(64(j/2)/width)+1. Charge the new and old buffers
at once. When P grows O is still one element behind. When O grows P
already has that key. Earlier growth within a column is dominated because
both capacities are nondecreasing. Other phases charge star layers, raw
rank and expiry vectors, links, offsets, permutation, samples, reverse
merge, and growth overlap separately. A laminar stack has depth at most
the ordinary degree cap since each simultaneously active head owns a
different label on a common rank. A giant has no overlapping neighbor.

For the reverse image the 237 bytes of framing cover 13 column headers,
the signature and total. There are at most floor(2C/17) cycle samples,
from at most ceil(l/16) samples on each cycle of length l > 16.
The streamed `walk` checker pays a bitmap, the interval proof can briefly
rebuild links, and the ready proof pays at most 20 ceil(C/64) bytes.
The smaller sweep uses at most 4C bytes for routing. It either reserves
16 min(D,N−C) bytes for carry, or uses a 4S-byte prepass and then reserves
16 times the actual maximum number of active long labels, at most 16b.
A prepass that fits the scan budget runs whenever cheaper than the initial
carry estimate. These are separate phases. Caller buffers, executable,
allocator metadata, retained freed extents, page cache and stack require
a separate allowance. The model is a conditional inventory of vector
requests. It cannot guarantee RSS, address space availability or latency.

The stress mode assumes at most 1,253,567,798 rows, 92,498,623 subjects,
8,604 predicates and b=65,536. It simultaneously maximizes extents, C, D,
rank auxiliaries, offset widths and head geometry, even when those maxima
would require different graphs. This gives H ≤ 435,710,805, an image
ceiling of 42,375,408,557 bytes and sweep vectors ≤ 5,384,265,684 bytes
when the 4S prepass is permitted. The native and replay process inventories
of 57,470,153,204 and 47,759,674,241 bytes reject the 24 GiB proposal
without a census. Rejection shows the limits of the available information.

The earlier synthetic singleton scenarios have the following estimated
maxima in GiB with zero assumed giants. They illustrate sensitivity to D.
The decision uses unrounded bytes and the example 1 GiB headroom.

| D | retained label slack | growth overlap | native | preallocated | verify | fits |
|---:|---:|---:|---:|---:|---:|:---|
| 400,000,000 | 1.716 | 1 | 14.700 | 12.984 | 15.925 | yes |
| 700,000,000 | 4.503 | 2 | 22.802 | 18.299 | 22.969 | yes |
| 1,253,567,798 | 10.574 | 4 | 34.437 | 23.863 | 28.532 | no |

These phases peak at different times. The growth overlap applies at the
posting phase only. The 700M replay has little margin. An unmeasured
allocator or extra caller state can exhaust it. On the archived 10M
reverse control, the wire ceiling is 43,947,277 bytes for an actual
42,515,517-byte image.

## Reserving the exact POS label count

```text
Paired reader
  shared outline → Catalog → growing P and O → unchanged reverse format

Counted reader
  shared outline + exact D → Catalog → reserved P and O → same reverse format
                                 └→ reject excess or missing labels
```

Compile the same standalone scan worker. The two additional modes require
the exact number D of distinct (predicate, object) pairs at the end of
the command. A row count, object count or number of postings is not D.
An empty relation requires D=0. Use `pair-counted` for canonical [S,P,O]
rows ordered by POS or `native-counted` for physical [P,O,S] records.
Separate inputs can be streams. No second simultaneous stdin is supported.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O study/ingest.rs -o /tmp/scan
python3 -B study/fixtures/counted.py /tmp/scan /tmp/census
/tmp/census spo input.spo 65536 > spo.txt
/tmp/census pos-spo input.pos-spo > pos.txt
python3 -B study/fixtures/native_budget.py spo.txt pos.txt \
  --address-gib 24 --headroom-mib 1024 --scan-gib 6 --available-gib 41 > budget.json
D=$(python3 -c 'import json,sys
r=json.load(open("budget.json"))
if not r["preallocated_fits"]:
    sys.exit("proposal exceeds inventory")
print(r["dimensions"]["labels"])') || exit 1
/tmp/scan pair-counted file input.spo 65536 input.pos-spo new.image "$D" &&
  /tmp/scan walk-smaller-spo input.spo new.image 6442450944
```

The final output path must be fresh. With ordinary SPO and POS builders
still available, count the census passes, pipe setup and input costs in
a cold comparison. A reused census needs a separate comparison and a
matching snapshot. If both streams are immutable and the optional count
is right, the two writers receive the same values in the same order and
at the same bit widths. Reservation only changes capacity. Each new key
begins exactly one consecutive group because POS decreases are rejected
and only adjacent duplicates collapse. A lower count fails before
appending the excess key even if the last legal key has disjoint runs.
A higher count fails at completion, or before consuming POS if greater
than the number of tokens. The two word reservations use checked
multiplication and `try_reserve_exact`. Other construction arrays retain
their ordinary allocations. Incorrect but plausible counts can still
consume memory before rejection. Enforce external resource limits, check
every producer and consumer exit status, and retain failed-run costs.

The CLI check compares both formats for caps 4 and 65,536 on 943 distinct
triples, duplicate POS rows, nonconsecutive IDs, 257 keys and both u64
endpoints. It checks exact ordered replay of every accepted image and
absence of an output on incorrect calls. `--prior` can name an older
worker with the ordinary paired modes. Local checks also compare every
image to that prior worker. The two caps yield 6,421 and 5,469 bytes,
respectively.
