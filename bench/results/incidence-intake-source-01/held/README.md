# Direct HDT to HELD prototype

The standalone writer consumes the existing strict PSO pipe and constructs TLHELD01. The full build has no input SEG, V5 index or existing dictionary. It writes no SEG or PSO file. Only preflight constructs a toy SEG oracle. No production source or defaults change. **This packet forecasts a target. It has no new native measurements.**

## Trusted, idle Mac

Use absolute paths. OLD is pipeline953/bin01, REF is census965/public, HDT is the original WDBench 13741626 file. BUILD, DEST and CHECK must be absent paths with private parents. The build checks both upstream manifests and tests the writer against the existing writer followed by the census encoder. Use the printed bin/SHA256SUMS digest as PIN.

```bash
shasum -a 256 -c SHA256SUMS
bash build.sh "$OLD" "$REF" "$BUILD"
cat "$BUILD/check.log" "$BUILD/compare.json"
python3.12 -IBS -Werror driver/tests.py "$REF/evidence/frames.tsv" --probe
python3.12 -IBS -Werror driver/acquire.py pipe "$BUILD/bin" "$PIN" "$HDT" "$DEST"
```

Use the **printed** record/SEAL digest as SEAL. The last optional step uses the independent census decoder to verify every per-predicate PSO and POS digest, plus both full 30,085,627,152-byte streams. It writes only digest records. This separate decoder reconstructs forward and inverse positions one frame at a time.

```bash
python3.12 -IBS -Werror driver/audit.py "$DEST/record" "$SEAL"
python3.14 -IBS -Werror driver/audit.py "$DEST/record" "$SEAL" --ready "$DEST/ready"
python3.12 -IBS -Werror readback.py "$REF" "$BUILD" "$DEST/ready/db/graph.held" "$CHECK"
```

Metadata replay checks the forecast against 8,604 prior frame receipts and tests both handoffs, negative receipts, process-group parsing and inode handling. It needs no graph or native tools. The separate --probe above starts dummy Darwin processes.

```bash
python3.12 -IBS -Werror project.py "$REF/evidence/frames.tsv" | cmp - driver/forecast.json
python3.14 -IBS -Werror driver/tests.py "$REF/evidence/frames.tsv"
```

## Deciding before building the inverse

The input is strict little-endian (p,s,o) u64 triples in PSO order. Only the feeder's 29-bit dictionary ordinals with tags 1 for predicates, 1 or 2 for subjects, and 1 through 3 for objects are accepted. The writer ranks objects by bitset and prefix counts when together they cost at most one u32 lane. The sparse alternative sorts a copy of the object values and uses binary search. Neither permutes PSO positions. Dense ranking costs linear work. Sparse ranking can cost O(n log n).

The fallback stores object ranks F and, unless F is monotone, the stable inverse. Walking F backwards puts position x at j = --ends[F[x]]. Every j is assigned once in precisely the required tie order. To price this inverse retain four extrema for each chunk of 64 consecutive destinations j. They are the minimum and maximum of x and of x-j. Their unions recover the exact width and base for plain and slope-one coding on every aligned 64 through 1,024 slot page. A page's residual base is its minimum global residual plus its start. Signed differences fit i64 on this subset. Strict comparisons, metadata cost, word padding and page order match Auto. Shift decremented ends once to restore the directory. This costs 32 bytes per chunk in place of a vector of positions.

The alternative packet price depends on the three highest-frequency labels (ties favor smaller ordinals), the cold population and alphabet, and any 64-lane blocks with a second hot incidence on a subject. Retain the incoming hot state and subject starts for each such block. Root width is two. Subsequent levels consume up to two low-order cold-label bits. Rank counters widen above 65,536 rows independently per level. Only a strict byte winner gets a packet. Stream masks directly, buffer the current level's rank cuts, compact cold labels in place and skip the last unnecessary permutation. Ties and losses emit TLRECT02 frames. Only declined nonmonotone frames allocate explicit inverse positions in a second scatter.

## Falsifiable predictions from the old census

| Quantity | Target |
|---|---:|
| Triples | 1,253,567,798 |
| Wins / ties / losses | 8,271 / 258 / 75 |
| Rows on winning frames | 1,236,917,886 |
| Explicit inverse vectors / largest length | 309 / 8,083,716 |
| Explicit positions in those vectors | 16,649,783 |
| Nonidentity positions avoided versus constructing every fallback | 1,236,917,460 (98.67%) |
| Numeric HELD / historical SEG bytes | 5,710,156,120 / 8,004,449,712 |
| Same dictionary bytes | 3,086,177,252 |
| Total database bytes | 8,796,333,372 (7.0170 B/triple) |

These skipped positions are cumulative. Pricing and cold-label scattering still move data. The 2,294,293,592-byte reduction is the earlier format effect. This route targets eliminating the intermediate SEG and its conversion, with zero additional final byte savings over the existing HELD encoder.

The no-header TSV on stdout commits i, n, g, axes bytes, forward bytes, inverse bytes, packet bytes, decision, output frame bytes, explicit inverse positions and modeled writer bytes. Admission checks the complete ledger, writer counters, map, PSO, source, dictionary and the prior HELD archive SHA-256 0f14be5e3e7e94631001e8e9541b30a5f78f50f0ad4ca1bac47c50e98ecc3d0e. Exact bytes bind earlier numeric proofs. Any SPARQL or fresh readback claims require separate runs.

## Resource model

Let n and g count rows and distinct objects, C be the next power of two covering max(64,n) capped at 300M, and b,d be ceilings of n/64,g/64. Checked vector capacities plus a fixed 16 MiB allowance for 100,000 directory entries and stream buffers yield 16 MiB plus the maximum of three terms in bytes.

- Growth uses at most 12C for two lanes and a moving allocation.
- Pricing uses at most 8C + 4n + 4g + 108b + 64d for two lanes, distinct keys, ends, events and five profiles. Earlier dense bitsets fit 4n with keys using 4g.
- Emission uses at most 4C + 4(2n+g) + 76b + 64d + 16 ceil(n/256). Release subjects and their profile, then use one extra lane for cold scatter or the declined inverse.

The modeled maximum is 3,695,881,304 bytes over these frames and 5,623,027,216 at the 300M row cap. This excludes runtime, allocator retention and other processes. There is no spill fallback. The feeder charges 5,038,014,180 bytes for three scatter passes under 6 GiB. Overlapping importer and feeder code arrays can use 5,107,254,446 bytes before dictionary sort buffers and overhead.

Require 12 GiB free in addition to the 13,455,782,866-byte HDT. The optional file control retains 2,918,431,112 extra code bytes. Use a fresh destination for it. The pipe arm writes no code file. Every 180 ms plus work, sample RSS and deduplicated named files. Guards require 512 MiB free, under 17 GiB summed RSS, payload plus 12 MiB ancillary logical files, and under six hours construction. Brief allocations and unlinked files may escape sampling. Shared pages can count twice. The inherited file limit must allow HELD.

## Integrity and clocks

The supervisor adapts pipewatch953, pins the deployed importer and feeder, requires the existing derived-55-v1 corrections, and checks receipts, exits, clocks and footprints. The feeder waits for the importer, checks the code digest and complete PSO commitment. The writer checks order, roles, lengths, frame limits and trailing input. It syncs and links inside private staging. Only after admission does the supervisor link graph.held and dictionary.unified under db and rename staging to ready. Only ready/db is a database. Preserve failed runs with partial outputs, logs and seals. Kills, post-rename interruptions and disk exhaustion can leave incomplete evidence.

Wall time covers dictionary work, transport, partitioning, streaming, sync and terminal sampling. Rehash, link publication and readback are separate. Producer and writer overlap. Pipe importer success follows from the checked producer exit. It has no separate wait4 timing. Historical SEG construction under BUILD ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b took 678,110,814,166 ns with different binaries and handoff. Any speed claim requires matched serial repetitions against the same pipe feeding rect followed by census conversion with equal verification. Retain failures and losses.
