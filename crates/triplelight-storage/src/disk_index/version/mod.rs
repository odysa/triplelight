//! A writer selects the block encoding and binds it to its version magic.
//! Readers only use the persisted magic, regardless of build settings.
//!
//! The directory reader normalizes all supported encodings before any
//! cursor can observe a fence, byte offset or reference to another file.

mod directory;
pub(super) use directory::IndexDirectory;
pub(super) mod slim;

use super::{MAGIC_V6, MAGIC_V17, MAGIC_V18, SupportedWidth, TermId, Width};
use crate::block_codec::{self, Packing, Policy};
use std::io;

// Resolve once per index, outside every hot frame loop. Only the V5
// triple codec is eligible. Earlier versions and quads stay unchanged.
pub(super) fn v5_packing<const N: usize>() -> Packing {
    if N == 3 && std::env::var("TL_FAST_V5").as_deref() == Ok("1") {
        Packing::Fast
    } else {
        Packing::Standard
    }
}

/// Compressed index version to write (`V3` = `OLDER`, `V4` = `ROTATED_SHA`, `V5` = `MAGIC` with CRC-32C).
#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum IndexVersion {
    #[cfg(test)]
    V3,
    #[cfg(test)]
    V4,
    V5(Packing),
    V6(Policy),
    V17,
    V18,
}
impl IndexVersion {
    pub(super) fn current<const N: usize>() -> Self {
        if N != 3 {
            return Self::V5(Packing::Standard);
        }
        match std::env::var("TL_ADAPTIVE").as_deref() {
            Ok("gap") => Self::V6(Policy::Gap),
            Ok("dict") => Self::V6(Policy::Dictionary),
            Ok("all") => Self::V6(Policy::All),
            Ok("stratified") => Self::V17,
            Ok("lag") => Self::V18,
            _ => Self::V5(v5_packing::<N>()),
        }
    }
    pub(super) fn encode<const N: usize>(self, block: &[[TermId; N]]) -> io::Result<Vec<u8>> {
        match self {
            Self::V6(codec) => codec.encode(block),
            Self::V17 => Policy::encode_stratified(block),
            Self::V18 => Policy::encode_lagged(block),
            #[cfg(test)]
            Self::V3 => block_codec::encode(block, false, Packing::Standard),
            #[cfg(test)]
            Self::V4 => block_codec::encode(block, true, Packing::Standard),
            Self::V5(packing) => block_codec::encode(block, true, packing),
        }
    }
    pub(super) fn crc32c(self) -> bool {
        matches!(self, Self::V5(_) | Self::V6(_) | Self::V17 | Self::V18)
    }
    pub(super) fn magic<const N: usize>(self) -> &'static [u8; 8]
    where
        Width<N>: SupportedWidth<N>,
    {
        match self {
            #[cfg(test)]
            Self::V3 => <Width<N> as SupportedWidth<N>>::OLDER,
            #[cfg(test)]
            Self::V4 => <Width<N> as SupportedWidth<N>>::ROTATED_SHA,
            Self::V5(_) => <Width<N> as SupportedWidth<N>>::MAGIC,
            Self::V6(_) => MAGIC_V6,
            Self::V17 => MAGIC_V17,
            Self::V18 => MAGIC_V18,
        }
    }
}

pub(super) fn reserve<T>(len: usize) -> io::Result<Vec<T>> {
    let mut values = Vec::new();
    values.try_reserve_exact(len).map_err(io::Error::other)?;
    Ok(values)
}
