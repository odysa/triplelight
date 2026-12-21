# Demand-paged discovery replay

Registered on 2026-12-21 at 22:47 UTC, after inspecting all prior
10M attempts and before evaluating these pages against the large
image. This is a memory diagnosis on training data. The two original
refusals at 256 MiB and the subsequent [all-policy
replay](larger.md) at 1,536 MiB remain separate. Primary endpoints
here are query admission under **256 MiB**, result fidelity, packed
reader work and resident bytes. No elapsed-time estimates.

```text
Earlier    endpoint signatures → FIFO Vec<Visit> + optional Vec<Step>
                                   ↓ replacement arrays on growth
                               position pages → bilateral contacts

New        same signatures → pointer directories per active or passive class
                                ├ 256 (head,depth) pairs
                                └ optional 256 parent slots + 256 raw IDs
                             same position pages → same contacts
```

## Rule and boundary

The [storage plan](../../../reach/ordered/paired/mod.rs) changes only
how a cursor appends a first discovery and how it looks one up. The
[log](../../../reach/ordered/paired/cursor/log.rs) holds an append-only
sequence. Insertion number `i` names slot `i mod 256` on page
`floor(i/256)`. Directory growth copies pointers alone. The queue
record has two unsigned 32-bit words. A parallel parent page, present
only when emitting witnesses, has a lane of 32-bit predecessor ranks
and a separate lane of unmodified 64-bit RDF IDs. The two lanes
avoid padding per row. The last page of every nonempty log is charged
in full. A passive clock with no positive expansion still pays for
its seeds. It searches their sorted list and needs no position pages.

Require H ≤ 2^32−1 image heads or issue an explicit overflow refusal
before search. This restriction does not depend on the largest RDF ID.
The sorted seeds are deduplicated. On the first advance all their
ranks are entered in the visited structure. Later candidates only
append on a fresh visited claim. Thus the queue has length at most H
and both a head and a valid parent fit below 2^32−1. Following parent
ranks strictly decreases position by at least one and leads to a seed,
so the stored depth is bounded by H−1 too. The all-ones 32-bit parent
is reserved for seeds. Neither zero nor the all-ones RDF ID changes.

Induct on cursor operations in a successful run. Seeds occupy the
same ranks and have identical head equality tests. A compressed
record expands exactly to its original three logical data (rank in
the log, head and depth) and, when requested, its original predecessor
and raw bridge. Consequently short-list probes, all breaks on depth,
first-discovery claims and tie breaks use the same values. Contact
order and the winning predecessor chains agree. The original graph
reader sees the same schedule of calls, including any suspended
read. This gives identical nominal packed bytes and packed address
trace. Cache references here cover only the immutable graph. Queue
locality and allocator traffic remain separate. Access to rank `i`
takes constant time. Pointer growth has amortized constant cost per
page. Small frontiers can pay more space and more writes.

## Bill

[Admission](../../../reach/ordered/budget.rs) charges every requested
payload capacity cumulatively, including released arrays and transient
growth. Vector headers inside cursor banks, trace vectors, position
directories and all page pointer arrays are ordinary elements of these
allocations. Include occupied input slices, grouping copies, active and
passive queues, position maps, suspended reader state, returned
rectangles and one reusable path vector of exactly the longest
returned chain. The CLI reserves that vector in full before
enumerating any occurrence. Only requested slots are charged.
The same charge includes a 64 KiB allowance for the fixed query
context, root headers, stack locals and temporary page construction,
plus 64 B for every nonzero allocation request including the inputs.
These planning allowances are explicit assumptions. Safe Rust has
no portable upper bound on actual allocation metadata, stack usage or
address-space overhead. A failed charge returns without publishing a
count or any partial witnesses. Reading a failed request can still
consume physical work.

For a queue with q discoveries let b = ceil(q/256). The
charged queue pages occupy 2,048 b bytes and optional parent pages
3,072 b bytes. Each nonempty log pays eight times (2c−2) bytes of
directory growth on this 64-bit build, with c the first power of two
at least max(2,b). Each page adds 256 initialized record slots and
one pointer append over the old logical append bill. Independently
check the 257 extra writes per page. For each mode the populated
discovery slots cost 8 or 20 bytes per discovered rank. The extra
space is bounded by 255 such records per nonempty class. One traced
singleton therefore needs 5,120 bytes of page storage for 20 bytes of
data, before any directory overhead.

For H = 530,219, saturation of one traced active clock requires
2,072 pages per log, 10,608,640 bytes of page payload, 131,040 bytes
of cumulative pointer growth and at most 4,344,600 bytes of visited
state. Allow 64 B each for 4,144 pages, 24 pointer-directory requests
and 4,177 visited allocations. For 16 saturated reverse clocks these
four charges total 249,893,760 bytes. This subtotal excludes passive
seeds, grouping, graph access state, root storage and result charges.
It suggests all ten calls may fit. It is insufficient to guarantee
admission. The untouched higher-cap comparison used a different
logical bill, excluding input, output-buffer and fixed allowances.
Changing a request cap also changes whether an answer is available.
Never substitute partial packed costs for completed costs.

Each child additionally reopens and validates the whole image.
Reader, instrumentation, I/O and process overhead sit outside the
256 MiB operator budget. The physical process measures include them.
[The Darwin observer](resident.py) rejects any maximum child RSS or
peak memory footprint reaching 2 GiB. Every 250 ms while the request
is running, it samples the total RSS of the worker and its time
wrapper, killing that process group at the threshold. It reports
maximum single-process virtual size among samples. Short calls can
finish before the first sample. Virtual size includes shared mappings.
Darwin aliases RLIMIT_AS and RLIMIT_RSS and rejected the proposed
2 GiB limit on this machine, so no hard address-space cap is claimed.

## Fixed diagnostic

Use only the archived 10M synthetic SPO and reverse-runs image.
The [runner](paged.py) verifies both the original primary/extra
ledgers and the independent higher-cap ledger by digest. Check the
full 17×17 demand by raw reverse BFS. Run forward, reverse, paired,
credit and sliced in that order, scalar with packed cache observation
first, then the full witness product per schedule. Apply the same
180 s timeout, one low-priority worker, 15 GiB free floor and a
16-minute outer allowance. Record all ten attempts. Treat refusals as
failures to admit. Every successful call must reproduce every previous
higher-cap search field including cache counters, emitted paths and
ties. Only the explicit allocation bill, serialized buffer capacities
and page initialization writes may differ. Verify every returned
edge against the full raw stream. The separately registered funded
transfer remains unchanged.

Compile under Rust 1.100.0 from this revision in the radical directory
and use the paths for the original oracle, archive and source directory.
Save the executable digest before launching. From this machine the
measured executable SHA-256 is `20af12d5120a7a9068f8ded88f8adab127388165cb089efda1db1a18edb68417`.
Rebuilds record their own.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    --cfg 'feature="footprint"' study/paired.rs -o "$EXE"
cd study/fixtures/head_pairs
HEAD_EXE="$EXE" HEAD_ORACLE="$ORACLE" python3 -B -m unittest test_paged.py
nice -n19 python3 -B paged.py "$OUT/paged.jsonl" --exe-sha256 "$HASH" \
    --exe "$EXE" --oracle "$ORACLE" --sources "$SOURCE" --image "$IMAGE"
python3 -B paged.py "$OUT/paged.jsonl" --exe-sha256 "$HASH"
```
