//! One entry holds only the relevant interval of lane bits. The
//! all-ones byte pattern lies strictly outside the current alphabet.
use super::{Delivery, Totals, Work};

#[derive(Default)]
pub(super) struct Table {
    data: Box<[u8]>,
    width: usize,
    shift: u32,
}

impl Table {
    pub(super) fn prepare(
        plan: Delivery,
        bounds: Option<(usize, usize)>,
        active: u64,
        b: &mut Totals,
        w: &mut Work,
    ) -> Self {
        let Some((classes, runs)) = bounds else {
            return Self::default();
        };
        if !matches!(plan, Delivery::Compact | Delivery::Funded)
            || active == 0
            || active == u64::MAX
        {
            return Self::default();
        }
        let shift = active.trailing_zeros();
        let upper = (active >> shift) + 1;
        let width = (64 - upper.leading_zeros() as usize).div_ceil(8);
        if plan == Delivery::Funded && runs * (16 - width) < classes * (16 + 2 * width) {
            return Self::default();
        }
        let length = classes * width;
        b.tables += 1;
        b.writes += length as u64;
        b.peak = b.peak.max(length);
        w.buffered += classes as u64;
        Self {
            data: vec![255; length].into_boxed_slice(),
            width,
            shift,
        }
    }

    pub(super) fn fetch(
        &mut self,
        code: u64,
        lookup: impl FnOnce() -> u64,
        b: &mut Totals,
        w: &mut Work,
    ) -> u64 {
        if self.width == 0 {
            b.probes += 1;
            w.read_bytes += 16;
            return lookup();
        }
        let start = code as usize * self.width;
        let slot = &mut self.data[start..start + self.width];
        let mut bytes = [255; 8];
        bytes[..self.width].copy_from_slice(slot);
        b.cached += 1;
        b.reads += self.width as u64;
        w.read_bytes += self.width as u64;
        if bytes != [255; 8] {
            b.hits += 1;
            bytes[self.width..].fill(0);
            return u64::from_le_bytes(bytes) << self.shift;
        }
        b.probes += 1;
        w.read_bytes += 16;
        let mask = lookup();
        // Active is the exact set of roots removed from the pending frontier.
        // A caller must never introduce another root during a paired layer.
        assert_eq!((mask >> self.shift) << self.shift, mask);
        assert!((mask >> self.shift) < (u64::MAX >> (64 - self.width * 8)));
        slot.copy_from_slice(&(mask >> self.shift).to_le_bytes()[..self.width]);
        b.writes += self.width as u64;
        mask
    }
}
