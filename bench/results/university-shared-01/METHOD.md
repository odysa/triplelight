# Method and evidence

## Which data does the result describe?

This study uses all eight predicates of the repository's synthetic university graph. The custom `gen_lubm` function in `bench/vldb/workload.py` fixes 24,000 faculty members, 48,000 course numbers and 1,200,000 students. Its labels, repeated links and modular assignments induce substantial order and nesting. A course number interpreted under a different context can identify another target. The detector works on observed identities, so it preserves those differences. This discovery case has no sampling or held-out population. A UBA-generated graph could have entirely different structure.

### Historical import and public reproduction

1. **Source text.** The original N-Triples stream contained 9,720,000 lines and occupied 1,595,369,550 bytes. A prior membership check found one distinct triple for every line and no unresolved ranks or duplicates. The first attempt to index the lexical templates exceeded its 20,000-template budget. Correcting how it split the variable field yielded 433 templates and complete membership checks under the same bound. The digest of the successful proof and its counts are in `lineage.json`.
2. **Term identity.** TripleLight revision `3fd098abc42227d8c89a8f573455ae0618d52cd9` produced the native snapshot with `--build-external --orders=4 --parallel-load=1 --build-memory-mb=128`. The common dictionary is the original RDFDID04 file, 14,585,454 bytes. The loader memory flag applies only to the historical build. No native index from that build enters either side of the comparison.
3. **Ranks.** Sort all distinct native IDs together across subject, predicate and object roles. Rank the result from one. The sorted array of 3,697,111 unsigned 64-bit IDs contains exactly two contiguous runs. The 48-byte lift has a 16-byte heading and two 16-byte records, each holding a 32-bit start rank, a 32-bit count and the initial 64-bit native ID. The public post-check expands both runs in batches and checks the ordered array digest. All serialized integers here use little-endian order.
4. **Independent integer construction.** `generate.py` constructs the synthetic graph using integer roles and the original lexical sorting rules. It recreates 1,296,111 named identities and 2,401,000 literal identities. The two student-label orders correspond to entering and leaving each node of a decimal trie. Contexts use the lexical order of the residue modulo 20 and the context number. A terminal marker after decimal descendants reconstructs the local numeric-label ordering. The generator streams triples in strict subject–predicate–object order through two SHA-256 digests, one for dense 32-bit fields and one for native 64-bit fields. Both must match the historical projections before page construction.

`lineage.json` pins the generator module, source text, historical executable, dictionary, rank projection, lift, original proof records and the ordered-key and compressed-byte digests of all 16 streams. Readers with the originals can compare those hashes directly. To rerun the original generator, first verify its module SHA-256 and use an unused destination because the function returns early if the destination exists. Check the resulting text length and digest before importing it. The portable replay starts at the integer graph and requires none of those original files. The Rust sources match the historical research implementation byte for byte. No static library or outside code archive is bundled.

## What does the baseline pay for?

Let each predicate own its distinct subject–object pairs. Every role has two independently sorted projections, with the leading rank multiplied by 2²² and the trailing rank added. Each stream begins with a 16-byte header and a 16-byte entry per block of at most 256 keys. Each entry gives the first absolute key, byte offset and compressed length. Within the block the first delta is zero. The rest are consecutive differences. Transpose the bytes of these 64-bit deltas into eight lanes and compress each block separately at zstd level 3. A seek searches the first-key directory and decodes the selected block. One cached block per direction is charged at read time.

| Predicate ordinal | Rows | PSO bytes | POS bytes | Final representation |
|---:|---:|---:|---:|---|
| 0 | 1,200,000 | 1,057,851 | 926,049 | Class hierarchy |
| 1 | 1,200,000 | 348,292 | 1,597,519 | Nested pair |
| 2 | 1,200,000 | 198,242 | 184,575 | Class hierarchy |
| 3 | 1,200,000 | 450,447 | 1,618,149 | Nested pair |
| 4 | 1,200,000 | 869,002 | 331,246 | Class hierarchy |
| 5 | 2,400,000 | 1,732,633 | 1,607,577 | Class hierarchy |
| 6 | 48,000 | 16,793 | 17,216 | Original pages |
| 7 | 1,272,000 | 214,407 | 198,395 | Ordered runs |

The streams total 11,368,393 bytes. Every image pays 420 more for a 32-byte header, eight 48-byte slots and one 4-byte CRC32C. Shared slots reference one component and identify their local role. The reader requires a gap-free sequence of bodies with each role used once. The validation transport adds 144 bytes to the input feed only. It is never needed by a reopened index.

## How the representation is admitted

The builder compares complete sorted subject sets. It checks a constant number of distinct targets per subject, uniform target frequency and exclusive target ownership by distinct sorted tuples. These conditions partition the subjects by tuple. The detector also compares memberships when chaining partitions. For each child, the entire class must lie inside a single parent. Equal widths must induce the same partition. Histograms alone cannot establish either condition.

Six roles have an identical set of 1,200,000 subjects. The four grouped roles have the following structure.

| Ordinal | Classes | Subjects per class | Targets per class | New binary levels | Branch bytes | Label support | Mapping |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 100 | 12,000 | 1 | 0 | 8 | 412 | 4 |
| 4 | 1,000 | 1,200 | 1 | 4 | 243,552 | 56 | 3,952 |
| 0 | 24,000 | 50 | 1 | 5 | 238,624 | 21,101 | 32,859 |
| 5 | 24,000 | 50 | 2 | 0 | 0 | 43,498 | 47,442 |

The first partition already has the required order. The last reuses the penultimate partition. Within a parent, stable binary splits put the children in first-occurrence order. Stability keeps subjects sorted inside every class. Rank on the branch bits sends a subject ordinal into its class. Select recovers that ordinal from the class and position within it. Mapping target order to tuple order uses a permutation represented by increasing runs and stable splits. Each role pays for the support and mapping of its own labels. Adding four 16-byte role headers and a four-byte stage count to the table gives **631,576 bytes**.

Ordinals 1 and 3 each pair a subject with one unique target. Their combined object support is contiguous. One role marks openings, the other closings. A stack walk must prove that every closing belongs to the subject at the current opening and that all positions are covered. The reader reconstructs the mate distances from the support. Nesting depth and the number of distinct distances are each capped at 16. One permutation maps subjects to closes. Matching the endpoints supplies the other role in both directions. The nested representation occupies **448,877 bytes** including 60,305 bytes of axes, 388,520 bytes of permutation and 52 bytes of framing.

The resulting six-role body uses 448,877 + 631,576 + 24 = **1,080,477 bytes** for 8,400,000 triples. Ordinal 6 declines the proposed single-class layout. It would use 75,045 bytes serialized and 123,241 retained against a 34,009-byte page allowance. Its 48,000 triples keep both compressed projections. Ordinal 7 has nonuniform frequencies. A 300-run representation costs 45,928 bytes for its 1,272,000 triples. It stores one axis and pairs of run starts and targets, then reconstructs the reverse run order on open.

```text
  1,080,477  shared body
     34,009  unchanged page pair
     45,928  ordered runs
        420  global directory and checksum
  ---------
  1,160,834  serialized index
 14,585,454  common term dictionary
         48  common rank lift
 ----------
 15,746,336  combined bytes
```

## Selection and ablation

`candidates.json` lists each proposed alternative by array index. Its six fields are representation, predicate mask, wire size, retained size, displaced page bytes and eligibility. Bit i selects predicate ordinal i. `ledger.json` records selections, component prices, rejected proposals, planner vector capacities and validation counts. `readback.json` summarizes the fresh primary replay.

For each non-page candidate require both wire and retained sizes to fit the sum of displaced page bytes. Original pages are always available, with an extra 4,200 retained bytes per pair for reader state and caches. Minimize serialized bytes among disjoint covers, then retained bytes including a 16-byte slot per selected body. The global directory costs 420 serialized bytes or 304 retained bytes. `account.py` uses forward dynamic programming from the empty mask. Every transition adds an eligible disjoint mask. An exact cover can be put in any order, so all reachable covers participate. This is an optimum over the bounded offers only.

| Policy | Available choices in addition to the page fallback |
|---|---|
| `pages` | None |
| `units` | Unit mappings and compatible nested pairs with natural runs or singleton runs |
| `single` | One owner at a time, including unit, class and run alternatives |
| `group` | Both previous sets plus separate multi-role partitions |
| `fused` | All choices, including shared origins and bounded rank repairs |
| `maximal` | A reduced search over the same formats |

These policies are distinct ablations. The first two alternatives to pages are incomparable. The reduced planner tries one maximal class chain within a bounded cohort of equal subject sets. It looks for a compatible partner for a unit role and tries a run encoding for a failed profile. The ordinary catalogue had 122 offers, including 90 fused prices derived from checked constituents. The reduced search had 13 offers. Both searches built the same complete profiles before pricing candidates. The two final images agreed byte for byte on this graph. A synthetic test crosses class boundaries without changing class sizes and the reduced planner loses to the catalogue. Both still return the same ordered rows.

### What does sharing alone remove?

The separate group costs 652,885 bytes and the pair 448,905. A grouped subject axis spans 1,295,139 positions. Its 20,237 words use 128 unique eight-byte patterns and one-byte codes. The axis therefore costs 24 + 1,024 + 20,237 = 21,285 bytes. Its removal plus 28 bytes of redundant framing saves **21,313 bytes** in every eligible fusion here. The retained heap for this axis includes 5,060 four-byte rank checkpoints, giving 41,501 bytes. The disappearing family handle costs 184 bytes on the reference ABI, and the body slot costs 16. The retained saving is **41,701 bytes**. The price ledger checks fusion against all compatible constituent alternatives, including those the planner ultimately skips.

## Access, joins and validation

With one predicate fixed, PSO or POS is already sorted on the two other coordinates in the requested order. A global seek accounts for the predicate coordinate in comparisons, including ties on earlier axes. The merge uses at most one cursor per participating predicate. Initial work depends on the number of predicate streams, and each emitted triple can require a heap update. Six logical orders do not imply six constant-time lookups.

For fixed-object star intersections the tuple of any grouped label determines a subject class. Two such classes in the same hierarchy are either nested or disjoint. Inconsistent filters yield zero. Otherwise the smallest class supplies the count. For a restricted subject range, translate both prefix endpoints through the stable partitions and subtract. A unit label narrows the request to a single subject whose membership can be checked directly. A request crossing physical bodies uses exact posting intersection. For the two nested roles an object interval translates to a primary interval plus corrections for arcs live at its boundaries. The reader also checks sparse changes to endpoint ownership.

Each full fused scan matched all 9,720,000 source triples in each of SPO, SOP, PSO, POS, OSP and OPS order. Validation checked strict global order, per-predicate projection membership and complete consumption. Each other primary policy checked 1,024 rows per order. Each tested layout used 4,776 local position checks and 619 tuple probes per order, with all four prefix lengths and selected range restarts. The identical maximal image needed no second complete scan. The fused reader matched direct enumeration on 5,760 fixed intersections, including 1,152 conventional fallbacks, and on 24 nested-pair windows in both role orientations. These checks use integer set semantics. The operator under test counts distinct subjects satisfying fixed-object filters. Multi-range joins with independent free variables require additional multiplicity handling outside this test. They do not test higher-level query bags, lexical collation, mutations or durability.

The native driver selects probes by known role ordinal. The other four validated layouts each received 210 fixed intersections, compared with 5,760 for the fused layout. The same compressed input supplied the reference projections. The resulting checks cover correctness on this graph. The unequal workloads and shared planning process preclude comparing running time or peak memory by layout.

## Sensitivity and limits

The separate rotation selects 64 equally spaced labels in the object order of role 3 and permutes them cyclically. These are unique opening positions. They occur nowhere else in the generated graph. The ordered projections change by 1,797 compressed bytes in total. The direct pair fails the ownership test. The repair verifies that its corrections permute exactly the same support. It costs 12 + 64 × 8 = 524 serialized bytes and 512 retained bytes, with the original pair unchanged. Restoring the prior meaning of ranks outside the index requires an additional 16 + 64 × 8 = 528 bytes on both sides.

| Rotated layout | Serialized index | Combined bytes |
|---|---:|---:|
| Pages | 11,370,610 | 25,956,640 |
| Unit mappings | 8,724,396 | 23,310,426 |
| Standalone | 3,708,287 | 18,294,317 |
| Separate groups | 2,103,232 | 16,689,262 |
| Shared support with repair | 1,161,358 | 15,747,388 |

The rotated comparison changes two choices at once. Separate groups exclude rank repair, while shared support admits it. Allowing repair with separate groups gives a catalogue price of **1,182,671 bytes**. Add offers 30, 10, 7 and 9 from the reordered catalogue in `candidates.json` and 420 bytes of framing. This intermediate price comes from the ledger and has no separate native image. Of the 941,874-byte gap in the table, 920,561 bytes come from enabling repair and 21,313 bytes from sharing the subject support.

Ordered scans and seeks in this test use the rotated ranks. The inverse map recovers original identities, but applying it to successive output rows can change their order. For example, the first two changed labels lift to the last and first original labels in the cycle. Preserving the original object order through this translation requires additional work that the test excludes.

This sensitivity test uses exactly the 64-edit allowance and leaves subject membership and class structure unchanged. Repair declines synthetic 65- and 180-change cases, which use other exact choices. The bounded detector assumes clean sorted input after page validation. The tests also cover wrong target ownership, equal marginals with crossed memberships, mismatched subjects, rank and prefix boundaries, damaged directories and truncated payloads. CRC32C detects accidental corruption. The external SHA-256 commitments bind content to the reference run.

## Resource accounting

| Simultaneous vector capacities in the primary planner | Catalogue | Reduced search |
|---|---:|---:|
| Input arrays and compressed references | 166,888,393 | 166,888,393 |
| Detected profiles | 97,160,800 | 97,160,800 |
| Candidate buffers held | 22,696,364 | 1,751,094 |
| Sum | 286,745,557 | 265,800,287 |

The input charge includes two full 64-bit projections per triple plus the original compressed streams. For a profile with n rows, arity d and class width w, the vectors occupy 8(n/d + n/w) bytes plus 4n/d when w exceeds one. Seven predicates pass profiling. The candidate bank includes available capacity in serialized alternatives, including rejected-by-price bodies. Fusion prices are inferred before selection and checked when emitted.

These vector totals exclude transient sorting, hash tables, temporary decoding, allocations for objects, extra copies made by validation and allocator overhead. They are neither peak RSS nor memory limits. The candidate bank has a 96 MiB cap, which does not cap temporary construction. The reference process drops the first planner before constructing the reduced one. The separate loaded-index measure includes the reader, directory, actual vector capacities and page caches. It excludes source references, dictionary residency, query buffers, executable code, filesystem caches and allocator overhead. Serialized bytes are file lengths, independent of filesystem allocation.

The prototype caps a root at 12 predicate owners, one proposed class chain at six roles, a predicate at 2²² rows and one root image at 256 MiB. All three term positions share one 22-bit rank space. With ranks starting at one, this graph leaves room for 497,192 additional identities. Family bodies have a 64 MiB limit, and profiling admits at most 16 targets per subject. These are compile-time limits. Falling back to pages handles a declined representation within the supported envelope. Exceeding graph-level limits can reject the entire build. The driver assumes the eight roles and relationships of this workload. Extending it to larger or different graphs requires separate evidence for discovery cost, ordered merging, rank translation and memory pressure. There are no measured speedups, streaming construction guarantees or cross-dataset estimates here.
