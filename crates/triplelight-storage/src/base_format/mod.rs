//! Shared physical encoding choices. Both memory and disk honor the
//! value policy when creating a base. Only a manifest or stream header
//! controls decoding. The disk directory belongs to the format so neither
//! the reader nor the external builder depends on its counterpart.
pub(crate) mod values;

#[cfg(unix)]
mod layout;
#[cfg(unix)]
pub use layout::*;
#[cfg(unix)]
pub(crate) mod directory;

#[cfg(all(test, unix))]
mod tests;
