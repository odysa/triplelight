//! Exact prices for two opposite-role heads on an integer grid.
//!
//! The same arithmetic accepts a copy bound or a known price cutoff.
//! Admission, activation, delivery and rollback live in the two clocks.

use std::num::NonZeroU64;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

const MIN_TICKS: u32 = 64;
// The individual-payment proof needs enough complementary mass to
// absorb one rounding tick. Smaller masses use the clipped split.
const MIN_MASS: u32 = 7;

pub(super) const NONE: u32 = u32::MAX;
pub(super) const FORWARD: u8 = 1;
pub(super) const REVERSE: u8 = 2;
pub(super) const BOTH: u8 = FORWARD | REVERSE;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    Configuration,
    Bounds,
    Stale,
    Role,
    CopyLimit,
    Delivered,
    Overflow,
    Invariant,
}

pub(super) type Checked<T> = Result<T, Error>;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(u8)]
pub enum Role {
    #[default]
    Forward,
    Reverse,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(u8)]
pub(super) enum Phase {
    #[default]
    Reserve,
    Private,
    Active,
}

/// Masks use bit 0 for forward and bit 1 for reverse. A bid covers
/// all activations and reports the reserve flags at its start.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Event {
    pub ticks: u32,
    pub steps: u8,
    pub reserves: u8,
    pub activations: u8,
    pub deliveries: u8,
}

pub(super) fn add(counter: &mut u64, amount: u64) -> Checked<()> {
    *counter = counter.checked_add(amount).ok_or(Error::Overflow)?;
    Ok(())
}

// The sole synchronization is at construction. A recycled slot ID does
// not make an old head valid. Never recycle a scope, even after overflow.
pub(super) fn fresh_scope() -> Checked<NonZeroU64> {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let mut current = NEXT.load(Relaxed);
    loop {
        let next = current.checked_add(1).ok_or(Error::Overflow)?;
        match NEXT.compare_exchange_weak(current, next, Relaxed, Relaxed) {
            Ok(_) => return NonZeroU64::new(next).ok_or(Error::Invariant),
            Err(observed) => current = observed,
        }
    }
}

/// The width and resolution are both full u32 values. A compact clock
/// can impose a tighter limit at its own representation boundary.
#[derive(Debug)]
pub(super) struct Basis {
    width: u32,
    ticks: u32,
    reciprocal: u64,
}

impl Basis {
    pub(super) fn new(width: u32, ticks: u32) -> Checked<Self> {
        if width < 2 || ticks < MIN_TICKS {
            return Err(Error::Configuration);
        }
        let scale = (u128::MAX / u128::from(width)).isqrt() + 1;
        Ok(Self {
            width,
            ticks,
            reciprocal: u64::try_from(scale).map_err(|_| Error::Overflow)?,
        })
    }

    pub(super) fn width(&self) -> u32 {
        self.width
    }

    pub(super) fn ticks(&self) -> u32 {
        self.ticks
    }

    /// Exact ceil(z / sqrt(width)) for 0 <= z <= width * ticks.
    /// The reciprocal overestimates the product by less than one.
    /// For the comparison a*sqrt(width) <= width*(ticks+1) < 2^64.
    pub(super) fn up(&self, z: u64) -> Checked<u64> {
        if z > u64::from(self.width) * u64::from(self.ticks) {
            return Err(Error::Bounds);
        }
        let z = u128::from(z);
        let a = (z * u128::from(self.reciprocal)) >> 64;
        let below = u128::from(self.width) * a * a < z * z;
        u64::try_from(a + u128::from(below)).map_err(|_| Error::Overflow)
    }

    /// Private payment for the full adjusted mass at this claim.
    /// The cumulative clock uses this bound only for activation.
    pub(super) fn ceiling(&self, claim: u32) -> Checked<u64> {
        if claim > self.ticks {
            return Err(Error::Invariant);
        }
        let f = u64::from(claim);
        let mass = u64::from(self.width - 1) * u64::from(self.ticks);
        self.up(mass + f)?.checked_sub(f).ok_or(Error::Invariant)
    }

    /// The full-claim ceiling equals ceil(sqrt(width) * ticks) - ticks.
    /// Keep subtraction in u64 even if the result is compact.
    pub(super) fn activation(&self) -> Checked<u64> {
        self.ceiling(self.ticks)
    }

    pub(super) fn heavy(&self, share: u32) -> bool {
        share > self.ticks - MIN_MASS
    }

    /// Only use the adjusted mass after the reserve has drained.
    pub(super) fn mass(&self, clipped: bool, share: u32) -> Checked<u32> {
        let ordinary = self.ticks.checked_sub(share).ok_or(Error::Invariant)?;
        Ok(if clipped {
            if self.heavy(share) { 0 } else { self.ticks }
        } else {
            ordinary
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quotients_cover_square_boundaries_and_maximum_products() {
        let top = u32::MAX;
        for n in [
            2,
            3,
            4,
            5,
            9,
            10,
            64,
            127,
            511,
            65535u32.pow(2),
            top - 1,
            top,
        ] {
            for q in [64, 100, 103, 65535, 65536, 1 << 30, top] {
                let price = Basis::new(n, q).unwrap();
                let width = u64::from(n);
                let ticks = u64::from(q);
                let end = width * ticks;
                for z in [0, 1, width, ticks, end - 1, end] {
                    let expected = if z == 0 {
                        0
                    } else {
                        1 + ((u128::from(z).pow(2) - 1) / u128::from(width)).isqrt()
                    };
                    assert_eq!(u128::from(price.up(z).unwrap()), expected);
                }
                assert_eq!(price.up(end + 1), Err(Error::Bounds));
                assert_eq!(price.activation().unwrap() + ticks, price.up(end).unwrap());
            }
        }
    }

    #[test]
    fn clipping_uses_strictly_less_than_seven_remaining_ticks() {
        for q in [64, 103, 65536, u32::MAX] {
            let price = Basis::new(2, q).unwrap();
            assert!(!price.heavy(q - 7));
            assert!(price.heavy(q - 6));
            assert_eq!(price.mass(false, q - 7), Ok(7));
            assert_eq!(price.mass(true, q - 6), Ok(0));
            assert_eq!(price.mass(true, 6), Ok(q));
            assert_eq!(price.mass(true, 0), Ok(q));
            if q < u32::MAX {
                assert_eq!(price.mass(true, q + 1), Err(Error::Invariant));
            }
        }
    }
}
