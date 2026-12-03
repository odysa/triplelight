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
/// One memory budget for caches and query work (next-gen L3).
pub use triplelight_core::memory as memory_manager;
/// The process's one memory budget (L3), sized by the cache budget when first used: every store opened with
/// `DiskSnapshot::open` holds its directories and charges its index and dictionary caches here, so the caches of
/// several open stores share one limit instead of one each. Set `set_cache_budget_mb` before the first open.
pub fn process_memory() -> std::sync::Arc<crate::memory_manager::MemoryManager> {
    static MEMORY: std::sync::OnceLock<std::sync::Arc<crate::memory_manager::MemoryManager>> = std::sync::OnceLock::new();
    std::sync::Arc::clone(MEMORY.get_or_init(|| crate::memory_manager::MemoryManager::new(disk_index::cache_budget_mb().saturating_mul(1024 * 1024))))
}
#[cfg(unix)]
pub use base_format::{ALL_ORDERS, REQUIRED_ORDERS};
#[cfg(unix)]
pub use disk_snapshot::{DiskBase, DiskGraph, DiskSnapshot, build_disk_snapshot, build_disk_snapshot_with_workers, write_disk_dataset, write_disk_snapshot};
