# Persistence and disk formats

This page describes how TripleLight stores data on disk: the commands, the store directory and its write-ahead log,
the immutable base formats, how bases are built, opened and verified, and the block cache. The code is in
`crates/triplelight-storage` (`store.rs`, `disk_snapshot/`, `disk_index/`, `lazy_dictionary/mod.rs`,
`external_build/mod.rs`).

## Commands

```sh
# Build a base directory from N-Triples (fails if the directory exists). By default it keeps four of the six
# triple orders, an RDFSNAP6 base (see "Kept orders" below).
triplelight build-disk data.nt ./snapshot
# Keep all six orders instead, a layout that versions before RDFSNAP6 can open.
triplelight build-disk data.nt ./snapshot6 --orders=6
# Query a base, or check every block and cross-index invariant (also prints each file's size).
triplelight query ./snapshot 'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }' --disk
triplelight verify ./snapshot
# Serve a durable store: a base plus a write-ahead log (needs `--features server`).
triplelight serve-store ./store 7878 --disk --init data.nt
```

## The store directory

A durable store (`Store`, used by `serve-store` and the embedded APIs) is a directory:

| Entry | Contents |
| --- | --- |
| `CURRENT` | one line naming the active base: `base-<n>`, or `dataset-1 base-<n>` once named graphs are in use |
| `base-<n>/` | an immutable base, never modified after it is written |
| `wal.log` | the change sets committed since that base was written |
| `LOCK` | held by the one process that has the store open |

**Commits.** A commit appends its change set to the WAL as one record, fsyncs, and then publishes a new read
snapshot. Concurrent commits share one fsync (group commit). Readers hold a consistent snapshot (the base plus the
changes up to some commit), which later commits never change. A commit refuses to insert a term larger than 16 MiB
(the parsers' token limit); removals are always accepted, so a term that an older binary let in can still be deleted.

**WAL records.** One line per change, then a line `C`. A change is `+ <triple> .` or `- <triple> .` (the default
graph, N-Triples), `+ <triple> <graph> .` or `- <triple> <graph> .` (a named graph, N-Quads), `G+ <graph>` (a graph
joins the catalog) or `G- <graph>` (it leaves, with its triples). A record holds the net effect of one update, so
replaying it on a state that already contains it changes nothing. Recovery replays complete records and truncates a
torn tail.

**Named-graph fence.** A binary that predates named graphs would read the first named-graph line as a torn tail and
truncate the log there. So before the first record that touches a named graph, `CURRENT` is rewritten as
`dataset-1 base-<n>`. Older binaries accept only `base-<n>`, so they refuse such a store before reading its WAL. The
change is one-way.

**Compaction** writes the base plus the WAL as a new base `base-<n+1>`, opens it to validate it, atomically replaces
`CURRENT` (write a temporary file, fsync, rename, fsync the directory) and then empties the WAL. A crash leaves either
the old base with the full WAL or the new base with a WAL whose records re-apply as no-ops. Base directories that
`CURRENT` does not name are deleted at open. Readers that still hold the old base keep it until they drop it, so old
and new bases can exist on disk at the same time. Compaction keeps the order set of the base it replaces.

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

- **Triple orders** are the files `spo`, `sop`, `pso`, `pos`, `osp`, `ops`. The writer uses `RDFIDX05`.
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
  bits (1 IRI, 2 blank node, 3 literal). Within a kind, ID order is term-text order, so the same blocks serve both
  lookups: by ID, by binary search on IDs; by term, by taking the kind from the text's first byte (`<`, `_` or `"`)
  and binary-searching that kind's blocks by their last term text. Both paths share cache entries. See
  [lazy-dictionary-design.md](lazy-dictionary-design.md).
- **Upgrades and downgrades.** Older bases stay readable and are rewritten in the current format at their next
  compaction. There is no downgrade: a binary refuses a manifest version newer than it knows.

### Kept orders (`RDFSNAP6`)

On the 54 LUBM, WatDiv and BSBM benchmark queries, SPO, PSO and POS are used by most queries, OSP by one, and SOP and
OPS by none, yet SOP is as large as SPO (task #73). Every one of those queries binds its predicate. An `RDFSNAP6` base can therefore keep a subset of the orders. After
the magic come two bytes, the kept orders (bit *i* is `Perm::ALL[i]`, in the order SPO, SOP, PSO, POS, OSP, OPS) and
1 if the base holds named graphs (else 0), then the identities of only the kept files. Every base keeps SPO, PSO,
POS and OSP; `open` refuses any other set.

When SOP or OPS is absent, the base answers it with the same rows in the same order (`derived_order.rs`):

- With the first two key columns bound, SOP `[s,o,..]` is read from OSP `[o,s,..]` and OPS `[o,p,..]` from POS
  `[p,o,..]`. The third column is already sorted there, so this is a lookup in a kept order with no group sort.
- Otherwise rows come from the kept order with the same first column (SPO for SOP, OSP for OPS), one first-column group
  at a time, and each group is sorted. A seek within one group reads the group once and then binary-searches it.
  Only a scan with nothing bound reads and sorts the whole table, one group at a time.

The same rules apply to the quad orders `gsop` and `gops`. **New bases keep four orders by default:** imports and
`build-disk` from N-Triples write `RDFSNAP6` with SPO, PSO, POS and OSP. `--orders=6` writes all six in the
`RDFSNAP4`/`RDFSNAP5` layout, which binaries from before `RDFSNAP6` can open; a four-order base they refuse. Turtle
input always builds six orders, and `build-disk` exits with an error if it is asked for four. A base keeps its set
across compactions, so stores created before the four-order default keep six; only a new build changes the set.
Measured on LUBM-100, WatDiv-100 and BSBM-10M (#73): four-order stores are 36%, 34% and 16% smaller, return the same
answers on all 54 benchmark queries and three exploration queries, and take 0.2–0.7% longer in total, which is within
run-to-run noise.

## Building a base

`build-disk` (and a store's first import) chooses a strategy from the input size. If three times the N-Triples file
size fits the build budget, an in-memory loader parses it and writes the base; otherwise an external-sort builder
writes it from sorted scratch runs. The budget is advisory (not a peak-memory limit): `--build-memory-mb=N`, by default
half of physical memory, or 256 MiB if that cannot be read. The in-memory path writes all six orders, so it is taken
only for a six-order build (`--orders=6`); with the default four orders every N-Triples build uses the external
builder. `--build-external` also forces it. Compaction always uses the external builder. Turtle input uses the
in-memory loader. The
external builder writes its scratch files inside the output directory and deletes them before writing the manifest.

The in-memory path writes `RDFSNAP3` with all six orders. Its IDs are assigned in first-seen order, and the unified
dictionary needs term-text order within each kind, which the external builder produces. Such a base becomes
`RDFSNAP4` (or `RDFSNAP5`) at its first compaction. Since the four-order default, a new small N-Triples store skips
this path and is a one-dictionary `RDFSNAP6` base from the start; only Turtle input and `--orders=6` builds of small
inputs still produce `RDFSNAP3`.

A failed build can leave an incomplete directory, but it has no `MANIFEST`, so nothing opens it as a base.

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
