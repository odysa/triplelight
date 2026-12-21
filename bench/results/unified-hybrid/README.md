# Building the same two directories without an object-ordered edge vector

A 10M skew graph produced a 28,682,776-byte role image under all eleven
constructor settings measured across three campaigns. This is an **index**
size. The 10M fixture is a sparse ID stream without a deployable dictionary.
At 1,001,790 YAGO rows, the 2,599,320-byte image and the independently
packed dictionary and manifest together occupy 11,682,048 bytes. The related
299,694-row view requires 3,686,851 bytes, missing 12 bytes per row by
90,523 bytes. The [component analysis](../../../docs/vldb/role-components.md)
holds the IDs fixed and separates dictionary savings and image savings.

## Construction invariant

```mermaid
flowchart LR
 subgraph Before
   S[Sorted SPO] --> Q[Compare subject neighborhoods]
   Q --> I[Reorder retained positions by object]
   I --> O[Compare incoming signatures]
 end
 subgraph After
   A[Sorted SPO] --> B[Mark duplicate subject rows]
   B --> C[Walk retained SP groups]
   C --> D[Split the affected object classes]
   R[Object ID range or ranked bands] --> D
   D --> E[Emit aliases to the smallest ID]
   E --> F[Mask redundant rows and build the same relation]
 end
```

After subject grouping, an incoming signature is a set of retained
`(subject,predicate)` keys. Deleting an alias subject never changes equality
of two such signatures. Every deleted key is present exactly when its
representative is present, since subject equivalence includes the entire
predicate and object pair.

The [refinement step](../../vldb/unified/hybrid/grouping/refine.rs)
processes one SP group at a time. Before each group, seen objects share a
label exactly when they agree on all previous groups. Unseen objects start
one new class on their first group. Each old class splits into touched
and untouched members, so agreement on the new group extends the invariant
by induction. The stamp identifies the unique touched child of a class in
this group. Leave an initially untouched singleton in place. A singleton
*left by earlier moves* still belongs to the same split and must follow
its peers if touched. Adjacent duplicates are skipped. Recycle a label
after its last old member moves. No moved object can occur a second time
in this group. The next group starts with a different stamp. Emit each
class with the smallest object ID and reuse the existing directory,
relation and navigation algorithms.

This uses ordinary partition refinement and rank on a membership bitmap.
The experiment tests whether a stream of retained RDF groups suffices for
the second directory and what it costs under differing term-ID geometry.
It does not establish a new general partition-refinement theorem or remove
the subject-building stage. We still keep the row input, subject grouping
and bit mask resident. The constructor is not a bounded-RAM external sort.

Let `n` count input rows, `u` distinct objects, `m` aliases, `w` the sum
of inclusive ID spans in the 16 high-nibble bands, and `h` the high-water
number of class cells. The first split child can precede the release of
its parent. Each allocated cell has a live member except for one child
in creation and recycled holes, so `h ≤ u+1`. The class array costs
`12h` logical bytes during splitting. Class minima later use `8h` bytes
and alias pairs use `16m` before directory packing. These are component
sizes, excluding vector slack, allocator and concurrently live state.
The linear pass accepts only inputs within the existing position and
sentinel limits.

* `refine` uses a flat 32-bit array when the complete span fits `n`.
* `bands` concatenates nonempty band intervals in key order. At `w ≤ n`
  it uses `4w` label bytes.
* `ranked` marks present IDs before splitting. At `w ≤ 16n` it uses
  `4u + 12 ceil(w/64)` bytes for labels, membership and word prefixes.
  Both band variants add constant-size descriptors and checked offsets.
* Outside each guard the same splitter uses a hash table. This adds an
  `O(m log m)` final alias sort, with expected `O(n)` visits otherwise.
  Array modes use `O(n+w)` time for incoming classification, including
  initialization and enumeration. They never order a second edge array.
  The [100M trial](../../vldb/unified/trial/scale.md) records the actual
  dispatch separately from the requested mode.

## Within-revision results

[G7, G8 and G9](role-builds.json) each run a forward list of builders then
its reverse, with one independent process for every entry. The 40, 30
and 40 rebuilt images all matched the corresponding reference byte digest.
The table uses G9 only. Each cell gives mean process CPU seconds and
larger peak RSS in decimal MB over two runs. Shared Darwin arm64 host,
unknown cache, one Rayon worker. These are exploratory process costs, not
isolated elapsed-time effects.

| Graph | Subject grouping | Refine | Bands | Ranked |
|---|---:|---:|---:|---:|
| Compact | .128 / 25.48 | .109 / 32.69 | .092 / 23.51 | .097 / 20.86 |
| Expanded | .449 / 74.78 | .303 / 94.39 | .198 / 74.97 | .191 / 76.12 |
| GO | .026 / 8.67 | .022 / 8.65 | .022 / 8.68 | .023 / 8.67 |
| Citations | .062 / 21.64 | .049 / 23.00 | .049 / 20.20 | .052 / 22.72 |
| Skew | 2.793 / 488.01 | 1.934 / 491.59 | 1.896 / 490.93 | 1.900 / 490.62 |

On expanded YAGO the first splitter increases high-water RSS by 19.61 MB.
Bands recover most of this. On skew, no G9 splitter improves peak RSS
over subject grouping. On citations, rank adds work and 2.52 MB over
bands. Refine's CPU result on skew changes from 1.608 s in G8 to
1.934 s in G9. The measured binaries, host loads and runs differ. This
is why cross-revision times are unsuitable for attributing a speedup.
The initial G9 lint run rejected constant-size chunk iteration. The
published worker uses typed array chunks.

## Replay from the repository root

```sh
python3 -B -m docs.vldb.role_history | cmp - bench/results/unified-hybrid/role-builds.json
python3 -B -m unittest docs.vldb.test_role_components
```

The [archive](role-builds.zip) contains 1,595 raw UTF-8 files and 81
identity records for large data files, images, dictionaries and binaries.
An identity has a ZIP entry comment `identity-only`. Its body is a JSON
record of original size and SHA-256, never a copy of the original object.
The archive is read directly without filesystem extraction. The checker
recomputes the 4,596 typed matches and 36 memory stops from the two YAGO
views on G4, including the diagnostic passes. These are 4,632 submissions,
not 4,632 distinct SPARQL queries. It checks launches, byte sums and
constructor identities. Independent rehashing of the large files still
requires the historical launch tree. The [checked binary and input
identities](component-check.json) and builder ledger record the measured
source revisions. Use the corresponding `trial/group_panel.py` with no
option, `--refinement` or `--bands` respectively.

YAGO material in the registered query panels is adapted from
[YAGO 4.5](https://doi.org/10.1145/3626772.3657876) by the YAGO team
at Télécom Paris under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
The two subsets share source data and are not independent replications.
