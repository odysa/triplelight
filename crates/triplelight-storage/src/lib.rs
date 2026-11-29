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
mod index;
#[cfg(unix)]
pub use index::disk_index;

#[cfg(unix)]
mod sort;

#[cfg(unix)]
mod dictionary;

#[cfg(unix)]
pub mod external_build;
#[cfg(all(test, unix))]
mod external_build_tests;

#[cfg(unix)]
pub use disk_snapshot::derived_order::trace as derived_trace;

#[cfg(unix)]
mod disk_snapshot;
#[cfg(unix)]
pub use index::base_format::{ALL_ORDERS, REQUIRED_ORDERS};
#[cfg(unix)]
pub use disk_snapshot::{DiskBase, DiskGraph, DiskSnapshot, build_disk_snapshot, build_disk_snapshot_with_workers, write_disk_dataset, write_disk_snapshot};
