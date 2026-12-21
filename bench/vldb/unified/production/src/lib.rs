//! Current immutable TripleLight orders, with a dictionary-external ID image.
//! A native base uses its real DiskSnapshot. ID-only construction also needs
//! the engine's private POS transposition and permutation routing. Link those
//! sources verbatim in this isolated binary, preserving the storage crate API.

#[path = "../../contract.rs"]
pub mod contract;
mod image;
mod native;
mod orders;
mod queries;
pub use native::{Receipt, dump};
pub use queries::{Independent, Production, Shared};

// Private dependencies of the current raw index modules. Keep this bridge
// in the benchmark crate. No second copy of the packing algorithm lives here.
use triplelight_core::{model, storage, storage::Probe};
#[path = "../../../../../crates/triplelight-storage/src/block_codec/mod.rs"]
mod block_codec;
#[path = "../../../../../crates/triplelight-storage/src/derived_order.rs"]
#[expect(
    clippy::type_complexity,
    reason = "upstream derived-order memo types use the main workspace lint policy"
)]
mod derived_order;
#[path = "../../../../../crates/triplelight-storage/src/disk_index/mod.rs"]
#[expect(
    clippy::type_complexity,
    reason = "upstream cache types use the main workspace lint policy"
)]
#[expect(
    dead_code,
    reason = "imported index also implements dataset and dictionary APIs unused on raw triples"
)]
mod disk_index;
#[path = "../../../../../crates/triplelight-storage/src/fixed_sort.rs"]
#[expect(
    dead_code,
    reason = "production order jobs use serial fixed sorts, leaving the parallel method unused"
)]
mod fixed_sort;

// Raw images are immutable. The derived-order sorter must never create a
// store scratch directory under an unrelated CURRENT. Its normal read-only
// fallback selects TRIPLELIGHT_SCRATCH_DIR, then the process temporary dir.
mod store {
    pub(crate) const SCRATCH_DIR: &str = "scratch";
    pub(crate) fn is_read_only_root(_: &std::path::Path) -> bool {
        true
    }
}

/// Keep both the public native reader and raw-ID reader on the selected
/// effective budget. Call before opening either backend.
pub fn set_cache_budget_mb(mb: usize) -> std::io::Result<()> {
    triplelight_storage::disk_index::set_cache_budget_mb(mb)?;
    disk_index::set_cache_budget_mb(mb)
}

// --all-targets also checks FixedSort's own production oracle tests.
#[cfg(test)]
#[path = "../../../../../crates/triplelight-storage/src/external_sort.rs"]
mod external_sort;
