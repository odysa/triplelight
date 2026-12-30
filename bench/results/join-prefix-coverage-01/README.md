# How much of an ordered join do block margins determine?

**At a 64-slot target, 80.041% of the P279 outer slots belong to blocks with fully determined P106 join prefixes. Those blocks cover just 1.136% of the answers.** Many slots have few or no partners. A coverage measure that gives every input slot equal weight misses that concentration.

This experiment counts what can be inferred when subject lengths and per-block object frequencies are known but the object-to-subject assignments are hidden. Each outer slot contributes the number of inner triples with the same object. A block passes only if every legal assignment preserves every ordered prefix sum. A rejected block can still have useful fixed cuts, including its endpoint. The [sibling proof](../join-prefix-proof-01/) explains the general certificate. This packet tests the complete-row, unrestricted case and separately documents where its data came from.

| Outer → inner | Certified blocks | Certified slots | Positive slots covered | Answer mass covered |
|---|---:|---:|---:|---:|
| P106 → P106 | 3.259% | 3.265% | 3.265% | 9.148% |
| P106 → P279 | 3.505% | 3.511% | 3.564% | 4.121% |
| P279 → P106 | 80.018% | 80.041% | 43.569% | 1.136% |
| P279 → P279 | 37.415% | 37.444% | 37.444% | 45.737% |

Both cross joins have 368,869,491 answers. No Cartesian product was materialized. The [five target sizes](study/TABLES.md) cover both single and simultaneous inner-degree certificates. The underlying [counts](study/evidence/summary.tsv) use separate denominators for blocks, slots, positive slots and mass.

**Scope.** These are two complete predicates from one numeric graph, about 0.93% of its triples. Coverage depends on the numeric dictionary order. It does not establish a SPARQL result order, an engine speedup or performance on an entire graph. A weight certificate can locate a cumulative boundary without identifying the binding stored there.

## Independent checks

```mermaid
flowchart LR
    H["Original HDT"] --> S["Two mapped subject–object tables"]
    S --> R["Registered numeric SPO"]
    R --> W["Complete subject rows and paired degrees"]
    W --> T["Tight cuts from margins"]
    W --> A["Exchanges from one assignment"]
    T --> C["210 census records"]
    A --> C
    A --> D["57 displacement witnesses"]
    W --> P["Exhaust two-row alternatives"]
    P --> D
```

- The historical [tight-cut classifier](study/PROOF.md) uses margins alone. The [exchange audit](AUDIT.md) starts from a feasible assignment. A full replay requires the two native implementations to regenerate the same 210 class and total records, including all bit counts.
- A Python [finite oracle](study/oracle.py) enumerates 15,576 small binary matrices in 2,511 margin classes. Each native implementation must match all 57,008 weighted inputs.
- At target four, 31,732 blocks have two rows of degree two and three active labels. There are [57 explicit counterexamples](displacements.tsv) in this subset. Both rows keep their weighted totals, yet an interior prefix changes. One is from P106 and 56 are from P279. Across **all** target-four shapes the joint classifier found 58 displaced blocks. The additional block has five slots.
- The [byte model](study/PRICE.md) estimates 13,153,320 bytes for lossless assignments at the cheapest tested target per predicate. The [historical Huffman wavelet](source/wave-report.json) used 12,145,348 bytes for navigation, including rank and select. Both comparisons exclude the same 13,979,016 bytes of axes and container metadata. The lossless model lacks accelerated inverse navigation. Its combined price is already higher. No full serialized margin index was built here.

## What a failed block can still determine

The [address audit](addresses.py) checks the 57 disclosed cases at the finer granularity of an individual output ordinal. For a physical slot to yield the same (slot, inner offset) under both fillings, its cumulative starting mass must agree. When it does, the smaller of its two degrees counts the invariant addresses at that slot. This test says nothing about the identity of the object returned.

For example, at P106 slot 69,821 the two possible rows give degree sequences 4, 942 | 942, 4 and 942, 4 | 4, 942. The row boundary stays at 946. Only the first four offsets of the first and third slots agree, giving **8 invariant addresses out of 1,892** for this block.

| Outer → inner | Selected blocks | Addresses | Fixed addresses |
|---|---:|---:|---:|
| P106 → P106 | 1 | 1,892 | 8 |
| P106 → P279 | 1 | 4 | 0 |
| P279 → P106 | 56 | 0 | 0 |
| P279 → P279 | 56 | 3,060,644 | 320 |

These [counts](controls/addresses.json) describe cases selected because they failed the whole-block joint test. They cannot estimate address coverage on a representative sample. To check the arithmetic independently or additionally compare all prefix decisions and slot minima with two compiled certificates and an independent per-slot solver, use the following commands. The second requires the [prefix](../join-prefix-intervals-01/README.md) and [single-slot](../join-prefix-proof-01/ORDINAL.md) packages.

```sh
python3.12 -IBS -Werror addresses.py | cmp - controls/addresses.json
python3.14 -IBS -Werror addresses.py --proof ../join-prefix-intervals-01 --ordinal ../join-prefix-proof-01 | cmp - controls/addresses.json
```

## Local replay

Use Python 3.12 or 3.14 and Rust 1.100.0 with rustfmt on a 64-bit host. Run from this directory. The offline command checks the archive, tables, historical source identities, 57 disclosed examples, synthetic input controls and the two classifiers. It creates temporary standalone executables and needs no graph or network.

```sh
PYTHON=python3.12 bash verify.sh
```

To include the Java extractor's six-triple round trip, set `SYNTH_JDK` and `SYNTH_LIB` to the JDK and JAR directory described below. The miniature fixture contains subject-only and object-only terms with colliding role IDs. The controls also reject unsorted or duplicate tuples, partial tables, incorrect role mappings and wrong physical orders.

With the registered SPO file, verify its physical order, reverse projection hashes and input digest, then regenerate all classes and witnesses. The second command includes the first check.

```sh
python3.12 -IBS -Werror derive.py raw "$RAW"
PYTHON=python3.12 bash verify.sh raw "$RAW"
```

The full check matches the two independent scans to the [census](study/evidence/census.tsv) and compares native and Python displacement lists byte for byte. The Python replay also reproduces the archived [sample and denominator checks](study/evidence/witness.json). Offline checks alone establish the logic of the examples. The external input is needed to verify their locations and completeness.

## Deriving the input

The [historical registration](source/registration.json) selects both complete direct-property tables for `multiple_bgps/158`. The [receipt](source/receipt.json) records 11,659,405 triples and 279,825,720 bytes. The complete file SHA-256 is `3833ff0d82803dac854f949a305a95b830aab65781a2f760eab09e5f7bf032a3`.

Use the WDBench HDT from [Zenodo 13741626](https://doi.org/10.5281/zenodo.13741626), 13,455,782,866 bytes and 1,253,567,798 triples. The [pins](source/pins.json) specify its SHA-256, graph dimensions, ledger, both SO digests and all eight required hdt-java 3.0.10 dependency files. Supply JDK 21 and those JARs locally, with their registered filenames in one directory. Choose a new absolute path for OUT. The scripts download nothing.

```sh
python3.12 -IBS -Werror derive.py ids "$HDT"
python3.12 -IBS -Werror derive.py hdt "$HDT" "$OUT" --jdk "$JDK" --lib "$LIB"
PYTHON=python3.12 bash verify.sh raw "$OUT/rows.bin"
```

The first command checks only the 46,983-byte compressed predicate payload and the file length. The second verifies the full HDT before and after the scan. It maps the file without a side index and checks the dictionary sizes, total triple count and exact projected tables. The historical Java heap cap is 1 GiB, excluding mapped pages and native allocations. Allow 373,100,960 bytes for the two tables and raw file together, plus classes and scratch space.

If the two verified files `P106.so` and `P279.so` already exist in TABLES, use this shorter route instead of scanning the HDT.

```sh
python3.12 -IBS -Werror derive.py tables "$TABLES" "$OUT"
```

### Which numbers are ordered?

1. The HDT predicate dictionary uses one-based ordinals **61 and 1,682** for the direct P106 and P279 IRIs. The [payload receipt](source/predicates.json) pins the front-coded dictionary region. The [historical extractor](source/HdtTables.java) looks up the complete IRIs and verifies both round trips. It scans HDT subject–predicate–object order.
2. Subject IDs remain unchanged. Let S = 92,498,623 subjects and C = 33,580,954 shared terms. A raw object ID o maps to o when o ≤ C and to S + o otherwise. This leaves a gap and preserves numeric object order. A subject-only term and an object-only term with the same raw number cannot collide.
3. Each SO table is strictly ordered by the numeric word `(s << 32) | mapped_o`, stored little-endian. The merge orders records lexicographically by three integers `(s, property_number, mapped_o)`, stored as three little-endian u64s. The property numbers are **106 and 279**. There are 8,531,447 and 3,127,958 records respectively.
4. Filtering this SPO file by one predicate preserves that predicate's PSO slot order. The census replaces the distinct mapped objects by increasing zero-based ranks separately per predicate after aligning the two degree vectors by mapped ID. A POS traversal would group subjects by object. Only the inner group sizes are needed here, so no separate POS file is built. Frequency order used by the tight-cut proof is a separate calculation. The physical sequence never follows frequency order. Neither native TripleLight dictionary IDs nor lexical RDF order are inputs to this experiment.

The [source ledger](source/history.json) identifies the exact historical Java and Python files. The [projection receipt](source/projection.json) independently pins each SO stream. The [graph ledger](source/variant.json) identifies the chosen graph variant. The numeric projection does not apply lexical rewrites.

### Archive identity

The [offline run](controls/synthetic.json) and [full SPO run](controls/full.json) record the tool versions, successful fixture controls, runner output, exit status and input digests. The [dictionary check](controls/predicate-ids.json) used the pinned predicate payload. The [raw check](controls/raw.json) consumed the existing registered extraction. A new 1.25-billion-triple HDT export was not performed during this audit.

The [original study manifest](controls/acquisition.sha256) has SHA-256 `0ccbd5d6e150cca741e981b2658db6d90c52de95951741c0d516731b333aa001`. The publication copy removes one final blank line in its proof. The [archive checker](check.py) restores that byte in memory and verifies the entire original manifest. All original programs and measurements are byte-identical. Historical working names in the archived notes identify their original research runs. Use this page for the public entry points and the [audit](AUDIT.md) for their interpretation.
