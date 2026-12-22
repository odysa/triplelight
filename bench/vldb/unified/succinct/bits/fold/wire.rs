//! A single-level pivot retains TLSUCC20. TLSUCC21 stores both widths.
//! Validate the physical interval and the complete terminal alphabet.
use super::{malformed, width, Bits, Decoder, Fold, Matrix, SupportRanks, Work};
use std::io;

impl Fold {
    pub(in super::super::super) fn multiple(self) -> bool {
        self.depth > 1
    }

    pub(in super::super::super) fn header(self, ranks: SupportRanks) -> [u64; 2] {
        let layout = if self.multiple() {
            (self.levels_low() as u64) << 48 | u64::from(self.depth) << 56
        } else {
            0
        };
        [
            ranks.mask() | (u64::from(self.pivot) << 32) | layout,
            u64::from(self.first) | (u64::from(self.active) << 32),
        ]
    }

    pub(in super::super::super) fn restore(
        reader: &mut Decoder,
        m: usize,
        [subjects, sigma]: [usize; 2],
        [profile, cuts]: [u64; 2],
        multiple: bool,
    ) -> io::Result<(Bits, Matrix)> {
        if m > u32::MAX as usize || !(3..=super::super::super::P_LIMIT).contains(&sigma) {
            return Err(malformed());
        }
        let (low, depth) = if multiple {
            (((profile >> 48) & 255) as usize, (profile >> 56) as usize)
        } else {
            if sigma.is_power_of_two() || profile >> 48 != 0 {
                return Err(malformed());
            }
            (width(sigma) - 1, 1)
        };
        let mut fold = Self::dimensions(sigma, low, depth).ok_or_else(malformed)?;
        let t = (profile >> 32) as u16 as usize;
        let first = cuts as u32 as usize;
        let active = (cuts >> 32) as usize;
        let window = fold.window();
        if multiple != fold.multiple()
            || t + window > sigma
            || first < t
            || active < window
            || first + active + (sigma - t - window) > m
        {
            return Err(malformed());
        }
        fold.first = first as u32;
        fold.active = active as u32;
        fold.pivot = t as u16;
        let k = fold.low_alphabet();
        let ranks = SupportRanks::checked(profile & u64::from(u32::MAX), m, k)?;
        let (marks, mut matrix) = ranks.restore(reader, m, [subjects, k])?;
        let w = &mut Work::default();
        // Lower groups are in numeric order. These two equalities make
        // every following translation into the clipped span safe.
        if matrix.boundary(0, t, w) != first
            || matrix.boundary(m, t + fold.lanes() - 1, w) != first + active
        {
            return Err(malformed());
        }
        reader.require(depth as u128 * Bits::stream_bytes(active))?;
        for _ in 0..depth {
            matrix.layers.push(Bits::decode(reader, active)?);
        }
        matrix.fold = Some(Box::new(fold));
        // Every legal terminal must have positive weight. Incomplete
        // rectangles may only leave unused cells after the final label,
        // so its cut must reach the end of the physical interval.
        let mut previous = 0;
        for p in 0..sigma {
            let next = matrix.boundary(m, p, w);
            if next <= previous || (p + 1 == t + window && next != first + active) {
                return Err(malformed());
            }
            previous = next;
        }
        Ok((marks, matrix))
    }
}
