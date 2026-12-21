//! Current immutable TripleLight orders, with a dictionary-external ID image.
//! A native base uses its real DiskSnapshot. ID-only construction also needs
//! the engine's private POS transposition and permutation routing. Link those
//! sources verbatim in this isolated binary, preserving the storage crate API.

#[path = "../../contract.rs"]
pub mod contract;
mod dictionary;
mod image;
mod native;
mod orders;
mod queries;
pub use dictionary::Terms;
/// Replay the private raw-order writer against an immutable native POS base.
/// Both physical implementations must agree on every canonical frame.
pub use disk_index::audit_pos as audit_raw_pos;
pub use native::{Receipt, digest_hex, dump};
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

// Use the same decoder and dictionary cache as a native read-only base.
// Include the writer dependencies for source compatibility, never call a
// conversion or ingestion function from the term-only reader.
mod base_format {
    pub(super) use triplelight_core::ntriples::MAX_TOKEN as MAX_TERM;
}
#[path = "../../../../../crates/triplelight-storage/src/external_sort.rs"]
#[cfg_attr(
    not(test),
    expect(
        dead_code,
        reason = "only imported native dictionary writers depend on the general sorter"
    )
)]
mod external_sort;
#[path = "../../../../../crates/triplelight-storage/src/lazy_dictionary/mod.rs"]
#[expect(
    dead_code,
    reason = "only the checked unified reader is used, not the upstream conversion and writing routines"
)]
#[expect(
    clippy::type_complexity,
    reason = "upstream caches use the main workspace lint policy"
)]
mod lazy_dictionary;
#[path = "../../../../../crates/triplelight-storage/src/term_block_codec.rs"]
#[cfg_attr(
    not(test),
    expect(
        dead_code,
        reason = "dictionary reader does not write upstream term blocks"
    )
)]
mod term_block_codec;
