//! TripleLight storage: the in-memory and on-disk triple stores, the term dictionary, and the durable store (WAL,
//! overlay, compaction) in `store`.
// Paths used throughout this crate (`crate::model`, `crate::storage::Snapshot`, ...).
pub(crate) use triplelight_core::model;
pub use triplelight_core::storage::{Dictionary, Probe, Snapshot, StorageError};
pub(crate) mod storage { pub use crate::*; }
#[cfg(test)]
pub(crate) use triplelight_exec as exec;

pub mod store;
pub use store::wide_tables;

#[cfg(all(test, feature = "rdf-12"))]
mod rdf12_tests;

mod memory;
pub use memory::MemorySnapshot;

#[cfg(unix)]
pub mod disk_index;

#[cfg(unix)]
mod base_format;

#[cfg(unix)]
mod block_codec;

/// The v6 block codec's own encode, parse, decode and seek, for the #177 round 5 microbenchmark
/// (`rdf-faults/blockproto`): it times the code the product runs, not a copy. Off by default; not a public API.
#[cfg(all(unix, feature = "bench"))]
pub mod bench_v6 {
    use crate::model::TermId;
    use crate::block_codec::v6;
    /// One encoded block with its parsed layout, as the block cache keeps it.
    pub struct Block { pub bytes: Vec<u8>, layout: v6::Layout<3> }
    impl Block {
        /// The block's tag: 0 FOR, 1 runs, 2 dictionary.
        pub fn tag(&self) -> u8 { self.bytes[0] }
        /// Every row, fully checked (the product's `View::decode`).
        pub fn decode(&self) -> Vec<[TermId; 3]> { self.layout.view(&self.bytes).decode().expect("bench block decodes") }
        /// The first row `>= key` (the product's `View::lower_bound`).
        pub fn lower_bound(&self, key: &[TermId]) -> usize { self.layout.view(&self.bytes).lower_bound(key) }
    }
    /// Every layout of `rows` (sorted, unique, 1-256 rows), tag-rotated as the writer does: `[FOR, runs, dictionary]`.
    pub fn encode_each(rows: &[[TermId; 3]]) -> [Option<Block>; 3] {
        v6::encode_each(rows, true).expect("bench rows encode").map(|b| b.map(|bytes| {
            let layout = v6::Layout::parse(&bytes, rows.len()).expect("bench block parses");
            Block { bytes, layout }
        }))
    }
}

#[cfg(unix)]
mod term_block_codec;

#[cfg(unix)]
mod lazy_dictionary;

#[cfg(unix)]
mod external_sort;

#[cfg(unix)]
mod fixed_sort;

#[cfg(unix)]
pub mod external_build;
#[cfg(all(test, unix))]
mod external_build_tests;

#[cfg(unix)]
mod derived_order;
#[cfg(unix)]
pub use derived_order::trace as derived_trace;

#[cfg(unix)]
mod disk_snapshot;
#[cfg(unix)]
pub use base_format::{ALL_ORDERS, REQUIRED_ORDERS};
#[cfg(unix)]
pub use disk_snapshot::{DiskBase, DiskGraph, DiskSnapshot, StatsProducer, build_disk_snapshot, build_disk_snapshot_with_workers, set_stats_producer, write_disk_dataset, write_disk_snapshot};
