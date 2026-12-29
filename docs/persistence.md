# Persistence and disk formats

Choose the directory type first. A **snapshot** contains an immutable base with a `MANIFEST`.
A **store** holds a base generation plus a write-ahead log (WAL). Use `build-disk` to create a
snapshot for direct reads. Use the shell, the [embedded API](embedded/README.md) or
`serve-store` with `--disk` to create a store for updates. Give each its own directory.

## Commands

```sh
# Build a base directory from N-Triples (fails if the directory exists). By default it keeps four of the six
# triple orders, an RDFSNAP6 base (see "Kept orders" below).
triplelight build-disk data.nt ./snapshot
# Build a separate snapshot with all six orders.
triplelight build-disk data.nt ./snapshot6 --orders=6
# Query a base, or check every block and cross-index invariant (also prints each file's size).
triplelight query ./snapshot 'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }' --disk
triplelight verify ./snapshot
# Create or open a durable disk store with the server feature.
triplelight serve-store ./store 7878 --disk --init data.nt
```

## The store directory

The [store implementation](../crates/triplelight-storage/src/store.rs) manages these entries.

| Entry | Contents |
| --- | --- |
| `CURRENT` | Format markers and the active base name |
| `base-<n>/` | One immutable generation |
| `wal.log` | Committed changes since that base was written |
| `LOCK` | Advisory directory lock |

A writer takes an exclusive lock, including a normal `serve-store` process with `/update`
disabled. For concurrent read-only processes, open the existing disk store with
`triplelight serve-store ./store 7878 --disk --read-only` on a separate port per process.
This mode requires an existing `LOCK`, excludes writers, rejects `--init` and leaves the
store directory unchanged. Each process has its own cache. See the
[shared-reader tests](../tests/cli/server_readonly.rs).

Use `--disk` consistently for a store created by `Database` or the shell.
Without that flag, `serve-store` uses an N-Triples base loaded into memory.

### Commit and recovery

A commit appends a change set, syncs the log and publishes a new read snapshot. Concurrent
commits can share a sync. A reader sees all changes through one commit. Inserts reject terms
larger than 16 MiB. Older oversized terms can still be deleted.

Each record contains one line per change followed by a line `C`. A change uses `+` or `-`
with an N-Triples or N-Quads statement, or `G+` or `G-` with a graph name to create or drop
a graph. A record holds the net effect of an update. Reapplying it to a snapshot that
already includes that effect leaves the snapshot unchanged.

Each sync writes a batch with a `B <len> <hash>` header. The length counts the record bytes.
The hash is the first 16 hexadecimal digits of their SHA-256. Older unbatched records
remain readable. During recovery the reader checks for a valid batch after any damage.

- If a later valid batch exists, opening fails with the damaged offset and leaves the log intact.
- Otherwise recovery treats the invalid suffix as a torn tail. A writable open truncates it.
  A read-only open ignores it. Corruption in the last acknowledged batch can also look like
  a torn tail, so this check cannot recover every acknowledged change after media damage.

Before an incompatible write, `CURRENT` gains the corresponding one-way format marker.
The full form is `walcrc-1 rdf12-1 dataset-1 base-<n>`. Unused markers are absent.
The markers require support for WAL batches, RDF 1.2 terms and named graphs,
respectively. Incompatible readers refuse the store before replaying the log.

### Compaction

Compaction merges the base and WAL into a new base `base-<n+1>`, opens it to validate it,
then replaces `CURRENT` atomically. The writer syncs the temporary file, renames it, syncs
the directory and then empties the WAL. After a crash, recovery sees the old base with
the full WAL or the new base where replaying those changes has no effect.

A writable open removes abandoned base directories. Readers can keep an old base alive
alongside its replacement. Allow disk space for both. Compaction retains the order set
of the base it replaces.

## Base formats

A base directory holds a `MANIFEST`, written last, and the files it names. The manifest starts with an 8-byte
version and lists a 32-byte SHA-256 identity for each file, which `open` checks. For a block-indexed file (the triple
and quad orders and the `RDFSNAP3`+ dictionaries) the identity covers its header and block directory; for the
`RDFSNAP2` legacy dictionary it is a SHA-256 of the whole file. The graph catalog ends with a SHA-256 of everything
before it, and the manifest holds that same checksum.

| Manifest | Dictionary | Triple orders | Named graphs |
| --- | --- | --- | --- |
| `RDFSNAP2` | one legacy file, loaded fully at open | six | no |
| `RDFSNAP3` | `dictionary.term` and `dictionary.id` | six | no |
| `RDFSNAP4` | `dictionary.unified` | six | no |
| `RDFSNAP5` | `dictionary.unified` | six | six quad orders and `graphs` |
| `RDFSNAP6` | `dictionary.unified` | the kept set (at least four) | if its named-graph flag is set: the kept quad orders and `graphs` |
| `RDFSNAP7` | `dictionary.unified` | the kept set, as `RDFSNAP6` | as `RDFSNAP6`, then `triple_terms` (RDF 1.2 builds only; see `docs/rdf12-storage-design.md`) |

`RDFSNAP7` marks a base holding RDF 1.2 terms; builds without the `rdf-12` feature refuse it. An `RDFSNAP7` base
written by a pre-release `rdf-12` build (main e51312ec, before #168) has no `triple_terms` table and is refused with
"RDFSNAP7 base without a triple-term table: rebuild it".

- **Triple orders** are the files `spo`, `sop`, `pso`, `pos`, `osp`, `ops`. The default writer uses `RDFIDX05`.
  Readers also accept `RDFIDX02`, `RDFIDX03` and `RDFIDX04`. A block holds up to 256 sorted triples.
  The first column is delta-coded and the others are stored relative to their block minima. Each column
  is bit-packed to its widest value. Since `RDFIDX04`, rotating the four kind bits to the low end of each ID
  is an option for non-leading columns. The high bit of the width byte records this choice.
- **Quad orders** (`RDFSNAP5` and later with named graphs) are the files `gspo` … `gops`, with the graph ID
  first. The writer uses `RDFQIX03`. Readers also accept `RDFQIX01` and `RDFQIX02`. The **catalog**
  `graphs` (`RDFGRA01`) lists every named graph's ID and triple count, empty graphs included.
- **Block integrity and upgrades.** The directory stores each block's last key, byte length and checksum.
  New triple and quad indexes use four-byte CRC-32C on the stored block bytes for accidental corruption
  detection. Older indexes retain their 32-byte SHA-256 block checksums. The SHA-256 identity over the header
  and directory is unchanged in scope. CRC-32C provides weaker collision resistance, and stores require
  trusted storage. Older binaries cannot read newly built or compacted indexes. Keep a compatible backup
  before upgrading if rollback is required.
- **The unified dictionary** (`RDFDID04`; `RDFDID03` and `RDFDID02` are still read) is one front-coded file in ID
  order. Each entry is framed with varints (the ID as a delta from the previous entry's, then the prefix and suffix
  lengths; `RDFDID02` used a fixed 16 bytes). In `RDFDID04` each block starts with a codec byte: 0 for a raw block, 1
  for one zstd frame (level 3). The writer compresses literal blocks, when that is smaller, and leaves IRI and blank
  node blocks raw. The checksum covers the stored bytes. IDs carry their kind in the top four
  bits (1 IRI, 2 blank node, 3 literal, 4 RDF 1.2 triple term). Within a kind, ID order follows term text.
  Readers can binary-search the same blocks by ID or by the last term text of each block for that kind.
  Both paths share cache entries. See
  [lazy-dictionary-design.md](lazy-dictionary-design.md).
- **Upgrades and downgrades.** Older bases stay readable and are rewritten in the current format at their next
  compaction. There is no downgrade: a binary refuses a manifest version newer than it knows.

### Kept orders (`RDFSNAP6`)

On the 54 LUBM, WatDiv and BSBM benchmark queries, SPO, PSO and POS are used by most queries, OSP by one, and SOP and
OPS by none, yet SOP is as large as SPO (task #73). Every one of those queries binds its predicate. An `RDFSNAP6` base can therefore keep a subset of the orders. After
the magic come two bytes, the kept orders (bit *i* is `Perm::ALL[i]`, in the order SPO, SOP, PSO, POS, OSP, OPS) and
1 if the base holds named graphs (else 0), then the identities of only the kept files. Opening fails if any of SPO, PSO,
POS or OSP is missing from the order set.

When SOP or OPS is absent, `derived_order.rs` returns the same rows in the same order.

- With the first two key columns bound, SOP `[s,o,..]` is read from OSP `[o,s,..]` and OPS `[o,p,..]` from POS
  `[p,o,..]`. The third column is already sorted there, so this is a lookup in a kept order with no group sort.
- Otherwise rows come from the kept order with the same first column (SPO for SOP, OSP for OPS), one first-column group
  at a time, and each group is sorted. A seek within one group reads the group once and then binary-searches it.
  Only a scan with nothing bound reads and sorts the whole table, one group at a time.

The same rules apply to the quad orders `gsop` and `gops`. Compaction preserves the order
set of the base it replaces. Changing the order set requires a fresh build. Older readers
must recognize each index format and any markers in `CURRENT`, even with all six orders.

Measured on LUBM-100, WatDiv-100 and BSBM-10M (#73): four-order stores are 36%, 34% and 16% smaller, return the same
answers on all 54 benchmark queries and three exploration queries, and take 0.2–0.7% longer in total, which is within
run-to-run noise.

## Building a base

The default four-order N-Triples build uses external sort even for small files. It keeps SPO,
PSO, POS and OSP in an `RDFSNAP6` base with a unified dictionary. Scratch files live inside
the output directory during construction. A failed build can leave an incomplete directory.
The builder writes `MANIFEST` last.

- With `--orders=6`, a regular N-Triples file can use the in-memory path when three times
  its size fits the strategy budget. Use `--build-external` to force external sorting.
  Pipes always use the external path. `--build-memory-mb=N` sets an advisory target.
  Its default is half of physical memory or 256 MiB when memory size is unknown.
- The in-memory path assigns first-seen IDs and writes `RDFSNAP3`. Turtle input uses this
  path and rejects an explicit `--orders=4`. A six-order external build or compaction
  writes `RDFSNAP4` or, with named graphs, `RDFSNAP5`.
- N-Triples input containing RDF 1.2 terms requires the `rdf-12` feature and takes
  the external path to write `RDFSNAP7`. Compaction always uses external sort.

### Experimental index builds

Leave `TL_ADAPTIVE` and `TL_SHARED_POS` unset for the default writer. For a separate test
snapshot, select an [experimental block encoding](experimental-block-encodings.md) with
`TL_ADAPTIVE=all`, `TL_ADAPTIVE=stratified` or `TL_ADAPTIVE=lag`. These select `RDFIDX06`, `RDFIDX17` and
`RDFIDX18`, respectively. Readers use the format stored in each file. The
[writer selection](../crates/triplelight-storage/src/disk_index/version/mod.rs) leaves
graph-first quad indexes unchanged.

For the default graph, the external builder can scatter OSP rows into POS order with
`TL_SHARED_POS=transpose`. Setting `TL_SHARED_POS=share` also lets eligible POS blocks reference
OSP intervals. The builder can fall back to sorting. Keep the OSP file with the rest of
the snapshot. See [shared permutation storage](shared-permutation-storage.md) and the
[build and verification evidence](experimental-evidence.md#storage-and-construction).
A successful `verify` checks internal consistency. Comparing with the source graph and
checking SPARQL answers require independent tests.

## Experimental compact V5 directories

An eligible build uses the external V5 writer with at most 2^29 dictionary
terms and exactly SPO, PSO, POS and OSP. The input may already be ordered
or require sorting. A named graph, including an empty one, or RDF 1.2
terms disable compact directories. So do the shared and transposed POS
options above. Adaptive codecs keep their own formats. Unknown values of
`TL_SLIM_V5` leave the writer unchanged.

| Writer value | POS magic | POS directory |
|---|---|---|
| `literal` | `TLSDIR01` | 17 bytes per full frame, including its three fence IDs and checksum |
| `repeat` | `TLSDIR02` | Save eight bytes whenever a fence repeats the preceding predicate and object |
| `offsets` | `TLSDIR03` | As for `repeat`, with two boundary counts per repeated run |

SPO, PSO and OSP use the literal encoding for all three settings. A short
final frame adds two length bytes. The V5 frame payload is unchanged.
The file header carries the directory length in place of the usual
block size. Reopen the snapshot with a reader that recognizes its magic.
No writer setting is needed on reopen. Older binaries cannot open it.

`TL_SLIM_READ` selects a validation strategy when a compact file opens.
All modes use the same files and decoded rows. Leave it unset to run the
original scalar checks. Ordinary files ignore this setting.

| Value | Checks after checksum, decoding and fence validation |
|---|---|
| `fold` | Combine strict tuple order and ID-domain checks in one pass. |
| `group` | Also specialize for one or two constant leading columns, checking every interior value against the claimed prefix. |
| `cuts` | Keep the scalar row checks. Verify each claimed POS cut against the adjacent rows in the ordered frame. |
| `both` | Use grouped validation and the POS cut check together. |

A failed fast check falls back to the exact scalar check or partition
search. Only a verified frame may supply a cached endpoint. The separate
`TL_SLIM_RANGES=1` option permits reuse of verified POS endpoints within
the same cache epoch. The read strategies add no per-frame storage and
do not require range reuse. These experiments remain opt-in.

A missing or unknown read strategy uses scalar validation. Range reuse
requires the offsets layout. A packed predicate probe or word stream can
read a compact frame directly only when its upper fence and the preceding
fence have the same leading pair and the same final ID tag. In that case,
strict order between the fences confines the final IDs to one legal
interval, and no boundary count is assigned to that frame. Otherwise
the regular frame reader checks every ID and any boundary counts. This
rule also applies to the first frame, which has no preceding fence.
The [process tests](../tests/cli/slim.rs) check format selection, reopening,
payload identity and query answers.

## Opening and verifying

`open` reads the manifest and every file's header and block directory, and checks versions, bounds and identities.
Data blocks are read later, on demand, with positional reads, and each block's checksum is checked before use; a
failure is returned as a storage error. Keep base files immutable while open: a block already in the cache is
served even if the file changes underneath it. The checksums detect accidental corruption; they do not authenticate
files.

`triplelight verify` (`DiskSnapshot::verify`) rereads every kept order, including
the RDF 1.2 parts table where present. It checks equality across orders, ID
resolution, dictionary ordering, named-graph quad orders and catalog counts.
It then prints the base file sizes. This exhaustive pass runs on demand.

When the SPO cache can hold all its decoded blocks and a directory of subject
runs, verification pins the blocks and indexes each subject's range by two
adjacent offsets. An exact binary search compares predicate and object within
that range. Only one pass may pin a given index at a time. Wide ID ranges,
overlapping passes and insufficient space retain the ordinary membership
probe. Validation still rereads the on-disk bytes.

If the decoded SPO index exceeds its cache share, repeated probes can be
expensive. Try `triplelight verify <base> --scratch=<temporary-directory>`
or `DiskSnapshot::verify_with_scratch`. This always selects the external
algorithm. Plain `verify` needs no scratch and can finish faster, especially
when the cache holds SPO. [Wave 41](perf-vldb-wave41.md) compares the two
modes. [Wave 46](perf-vldb-wave46.md) measures how sorting one predicate at
a time changes verification time and scratch space.

Use an existing writable directory you control outside the immutable
base. For the worst case allow 12 bytes per **default graph** triple, or
24 if any SPO ID requires the wider layout, plus filesystem overhead.
The compact layout supports base tags 1 through 4 and ordinals below
2^29. The verifier unlinks its private file immediately and releases its
space on close. An I/O error fails verification. Keep the directory and
its ancestors stable during use.

The external algorithm reads triple blocks outside the query cache. When
there are at most 24,576 distinct predicates (12,288 for wide IDs) and at
least as many PSO blocks as predicates, it compares one predicate at a
time. It checks the predicate of each row, sorts the POS endpoint pairs
into subject–object order and compares them with the corresponding PSO
run. A run of up to 6,291,456 pairs fits in memory. Larger runs reuse the
scratch file, with 8 bytes per pair (16 for wide IDs) in the largest run.
The remaining orders stream through per-predicate cursors against PSO or
POS, with at most 48 MiB of active endpoint pairs.

Otherwise the verifier partitions each non-SPO order by SPO key range,
sorts one range of up to 4,194,304 triples at a time and compares every
key with SPO. Both algorithms release write buffers before sorting. A
sort holds up to 48 MiB of compact records or 96 MiB of wide records.
Dictionary, reference, RDF 1.2 and named-graph checks still apply.
Quad orders and their catalog use the ordinary verification path.

## Block cache

The decoded block cache targets one quarter of physical memory (macOS
`hw.memsize`, Linux `MemTotal`) or 256 MiB if unknown. Commands that support
`--cache-mb=N` can override it. Both verification modes accept this option
after the base directory. It sets the cache target and leaves the external
sort buffers unchanged. Each open base has its own target. The dictionary
receives three shares, each retained triple or quad order receives one, and
RDFSNAP7 adds one share for the parts table. Without that table a four-order base has seven
shares (eleven with four quad orders) and a six-order base has nine (fifteen
with six quad orders). The PSO share also funds predicate projections.

Blocks are allocated on demand. A minimum of one block per shard, allocator
overhead and metadata fall outside the target.

A fresh process starts with an empty block cache, but the operating system's page cache may still hold the files.
