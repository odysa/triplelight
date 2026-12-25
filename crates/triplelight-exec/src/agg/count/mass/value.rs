//! Nonnegative bag weights. Clamp only at one above the largest output
//! integer, so a later zero factor can still annul an oversized product.
use crate::storage_failure;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct Mass(u128);

impl Mass {
    const LIMIT: u128 = u64::MAX as u128 + 1;
    pub(super) const ONE: Self = Self(1);
    pub(super) const ZERO: Self = Self(0);

    pub(super) fn times(self, other: Self) -> Self {
        Self(self.0.saturating_mul(other.0).min(Self::LIMIT))
    }
    pub(super) fn plus(self, other: Self) -> Self {
        Self((self.0 + other.0).min(Self::LIMIT))
    }
    pub(super) fn padded(self) -> Self {
        Self(self.0.max(1))
    }
    // The mandatory baseline has already counted each contributing
    // occurrence once. Even a clamped correction of LIMIT - 1 will
    // exceed the output range after adding that positive baseline.
    pub(super) fn excess(self) -> Self {
        Self(self.0.saturating_sub(1))
    }
    pub(super) fn fits(self) -> bool {
        self.0 < Self::LIMIT
    }
    pub(super) fn exact(self) -> u64 {
        u64::try_from(self.0).unwrap_or_else(|_| {
            storage_failure(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                "aggregate count overflow",
            ))
        })
    }
}

impl From<u64> for Mass {
    fn from(n: u64) -> Self {
        Self(u128::from(n))
    }
}
