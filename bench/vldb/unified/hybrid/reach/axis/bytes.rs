//! Axis-local prefilter for at most sixteen distinct, ordered u64s.
//! A code can exclude ranks, but a code match alone earns no credit.
use super::Roster;

const ONES: u128 = u128::MAX / 255;
const HIGH: u128 = ONES << 7;

/// Byte storage keeps u64 alignment without the extra padding that
/// an aligned u128 can impose on the surrounding factor.
#[derive(Default)]
#[repr(C)]
pub(super) struct Codes {
    lanes: [u8; 16],
    origin: u64,
    shift: u32,
}

impl Codes {
    fn code(&self, key: u64) -> u64 {
        key.saturating_sub(self.origin) >> self.shift
    }

    pub(super) fn build(keys: Roster<'_>) -> Self {
        let n = keys.len();
        debug_assert!((1..=16).contains(&n));
        let first = keys.id(0);
        let span = keys.id(n - 1) - first;
        let coarse = (u64::BITS - span.leading_zeros()).saturating_sub(7);
        let shift = coarse + u32::from(span >> coarse >= 126);
        let mut codes = Self {
            lanes: [127; 16],
            origin: first.saturating_sub(1 << shift),
            shift,
        };
        for rank in 0..n {
            let code = codes.code(keys.id(rank));
            debug_assert!(code <= 126);
            codes.lanes[rank] = code as u8;
        }
        codes
    }

    /// The mask covers the equal-code bucket, including unused padding
    /// for a saturated query. Intersect with live ranks before accessing
    /// any key. Only the cut needs an explicit cap.
    pub(super) fn bounds(&self, key: u64) -> (u128, usize, usize) {
        let code = self.code(key);
        let zone = match code {
            0 if key < self.origin => 0,
            0 => 1,
            1..=126 => 2,
            127 => 3,
            _ => 4,
        };
        let q = u128::from(code.min(127)) * ONES;
        let lanes = u128::from_le_bytes(self.lanes);
        // Every lane's minuend is at least 128. Each subtrahend is
        // at most 127, so subtraction cannot borrow across lanes.
        let left = 16 - (((lanes | HIGH) - q) & HIGH).count_ones();
        let right = (((q | HIGH) - lanes) & HIGH).count_ones();
        ((1u128 << right) - (1u128 << left), right as usize, zone)
    }
}
