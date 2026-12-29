# Which accesses count in TripleLight?

The [two-level result](README.md) counts shared misses along a specific cached block-access route. The unit of analysis is a request for a decoded block in a fixed index. Different physical orders have separate block IDs and caches. An ordered logical result does not establish ordered physical requests.

## Source correspondence

Paths and line numbers refer to the files pinned in [SOURCE.sha256](SOURCE.sha256), relative to the repository root. File verification is optional. From a matching checkout run `shasum -a 256 -c "$KIT/SOURCE.sha256"`, setting `KIT` to this directory. No source files are needed for the mathematical replay.

* In `crates/triplelight-storage/src/disk_index/mod.rs`, lines 56–62, 188 and 707–737, each index has 16 shared shards. Each shard starts with the larger of one and the integer quotient of the per-index share in bytes by $16\cdot256\cdot(8N)$ bytes for row width $N$. An optional packed pool can reduce it, as shown in `disk_index/packed.rs` lines 271–288. For a triple index opened with nine shares and a 1 MiB aggregate target the quotient is one. The compressed lengths of individual blocks do not determine slot counts.
* In `disk_index/mod.rs` lines 454–470 and 769–825, a thread checks an eight-entry memo keyed by instance, epoch and block ID, separate by row width. A hit swaps the entry with slot zero and skips the shared cache. Otherwise an access to the shared cache precedes rotating the memo one slot and putting the requested block first. A memo entry can retain a block after shared eviction.
* Lines 826–876 select the shard by block ID modulo 16. A hit sets its reference bit. A serialized miss reads and decodes, uses the second-chance queue and inserts with the bit set. Concurrent reads can race before insertion. A generation change can suppress an insertion.
* Lines 63–122 and 461–467 describe process-wide counters. Memo hits do not enter shared hit counts. Lines 1039–1122 include uncached reads and a route that can use hits but bypass insertion on misses. The separate dictionary uses sampled eviction and admission in `lazy_dictionary/mod.rs` lines 137–156 and 244–313. A decoded-cache miss does not imply a physical disk read.

## Reading the bound

With the eight-entry memo, at least seven block slots per targeted shard suffice in the common-order model. Establish the following before applying the result to an index trace.

1. Start with the same empty memo and empty shards. Use the same index instance throughout a run, one fixed thread and epoch, equal capacities across compared runs, and no calls from other operators or indexes.
2. Count cached block calls before memo lookup. The unfiltered preparation visits distinct IDs. Both the filtered preparation and the first target must be subsequences of that same list. Repetitions use the entire target in the same order.
3. Verify the insertion rule. Every memo miss consults the shared tier, every shared miss loads and inserts once, and no failure, cancellation, bypass, generation change or competing insertion occurs.

These preconditions can fail in an otherwise correct evaluation. One sorted scan can touch a block repeatedly. Shard-local order can coexist with a different global order. A new request need not clear the caches. A filter can change the subsequent operator's access path. Process-wide counters alone cannot establish the required ordering, containment or absence of interleaved calls. This analysis neither estimates wall time nor attributes an observed change to a cache.
