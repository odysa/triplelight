//! Snapshot format metadata and typed term encoding.

#[cfg(unix)]
pub(crate) mod base_format;
#[cfg(unix)]
pub(crate) mod manifest_v8;
pub mod typed_date;
pub mod typed_term;
