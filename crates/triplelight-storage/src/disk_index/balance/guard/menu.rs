//! A complete option menu in one 36-byte directory entry. Keep prices
//! out of this representation so it can be queried at a different rate.
use super::{FIRST, INLINE, LAST, MERGED, PREFIX, SLICE, SUFFIX, WHOLE};
use crate::disk_index::{invalid, shared};
use std::io;

const TAGS: [u8; 8] = [INLINE, WHOLE, PREFIX, SUFFIX, SLICE, MERGED, FIRST, LAST];
const ENDS: usize = 6;
pub(super) type Record = [u8; 36];

#[derive(Clone, Copy, Default, PartialEq, Debug)]
pub(super) struct Cost {
    stored: u16,
    source: u16,
    calls: u8,
}

impl Cost {
    pub(super) fn totals(self) -> [u64; 3] {
        let s = u64::from(self.stored);
        [s, s + u64::from(self.source), u64::from(self.calls)]
    }

    fn price(self, rate: u32) -> u64 {
        let [s, b, _] = self.totals();
        1000 * s + u64::from(rate) * b
    }

    fn fits(self, base: Self) -> bool {
        self.totals()
            .into_iter()
            .zip(base.totals())
            .all(|(x, y)| x <= y)
    }
}

#[derive(Default, PartialEq, Debug)]
pub(super) struct Menu([Cost; 8]);

impl Menu {
    pub(super) fn offer(
        &mut self,
        tag: u8,
        size: usize,
        source: usize,
        calls: usize,
    ) -> io::Result<()> {
        if size > shared::MAX_BYTES || source > 2 * shared::MAX_BYTES || calls > 2 || size == 0 {
            return Err(invalid("invalid POS menu cost"));
        }
        let slot = TAGS.iter().position(|&kind| kind == tag).unwrap();
        self.0[slot] = Cost {
            stored: size as u16,
            source: source as u16,
            calls: calls as u8,
        };
        Ok(())
    }

    pub(super) fn pack(self, id: u32) -> io::Result<Record> {
        let [local, whole, prefix, suffix, slice, merged, first, last] = self.0;
        let mut out = [0; 36];
        out[..4].copy_from_slice(&id.to_le_bytes());
        // Whole-frame donors need at most 6,171 bytes. Two unmerged
        // slices need at most 4,096 bytes. Each endpoint needs <=2,048.
        // 3 * (13+13) + 2 * (13+12) = 128 bits.
        let mut packed = 0u128;
        for (action, bits) in [
            (prefix, 13),
            (suffix, 13),
            (slice, 13),
            (first, 12),
            (last, 12),
        ] {
            if action.source >= 1 << bits {
                return Err(invalid("POS donor exceeds packed size"));
            }
            packed = (packed << 13) | u128::from(action.stored);
            packed = (packed << bits) | u128::from(action.source);
        }
        out[4..20].copy_from_slice(&packed.to_le_bytes());
        out[20..22].copy_from_slice(&(local.stored | u16::from(slice.calls) << 13).to_le_bytes());
        // Bytes 22 and 23 hold action choices and the assigned allowance.
        let filtered = u16::from(whole.stored as usize == shared::FILTER_REFERENCE);
        out[24..26].copy_from_slice(&(whole.source | filtered << 14).to_le_bytes());
        out[26..28].copy_from_slice(&merged.source.to_le_bytes());
        // Bytes 28..36 are a transient cache for gains and winning tags.
        if Self::unpack(&out) != self {
            return Err(invalid("POS menu cannot be packed losslessly"));
        }
        Ok(out)
    }

    pub(super) fn unpack(entry: &Record) -> Self {
        let prices = u16::from_le_bytes(entry[20..22].try_into().unwrap());
        let whole = u16::from_le_bytes(entry[24..26].try_into().unwrap());
        let merged = u16::from_le_bytes(entry[26..28].try_into().unwrap());
        let mut bits = u128::from_le_bytes(entry[4..20].try_into().unwrap());
        let mut pair = |width: u32| {
            let source = (bits & ((1 << width) - 1)) as u16;
            bits >>= width;
            let stored = (bits & 8191) as u16;
            bits >>= 13;
            Cost {
                stored,
                source,
                calls: u8::from(source > 0),
            }
        };
        let last = pair(12);
        let first = pair(12);
        let mut slice = pair(13);
        slice.calls = (prices >> 13) as u8;
        let suffix = pair(13);
        let prefix = pair(13);
        let inline = Cost {
            stored: prices & 8191,
            source: 0,
            calls: 0,
        };
        let whole = if whole == 0 {
            Cost::default()
        } else {
            Cost {
                stored: shared::REFERENCE as u16 + 2 * (whole >> 14),
                source: whole & 16383,
                calls: 1,
            }
        };
        let merged = if merged == 0 {
            Cost::default()
        } else {
            Cost {
                stored: slice.stored,
                source: merged,
                calls: 1,
            }
        };
        Self([inline, whole, prefix, suffix, slice, merged, first, last])
    }

    pub(super) fn local(&self, rate: u32, base: usize) -> usize {
        let goal = self.0[base];
        let mut best = base;
        for i in ENDS..self.0.len() {
            let next = self.0[i];
            let old = self.0[best];
            if next.stored > 0
                && next.fits(goal)
                && (next.price(rate), next.calls) < (old.price(rate), old.calls)
            {
                best = i;
            }
        }
        best
    }

    pub(super) fn cost(&self, index: usize) -> Cost {
        self.0[index]
    }

    pub(super) fn profile(&self, rate: u32, expanded: bool) -> Profile {
        let mut levels = [(self.0[0].price(rate), 0, 0); 3];
        let count = if expanded { self.0.len() } else { ENDS };
        for (i, &cost) in self.0[1..count].iter().enumerate() {
            if cost.stored == 0 {
                continue;
            }
            let rank = (cost.price(rate), cost.source, i + 1);
            let k = usize::from(cost.calls);
            levels[k] = levels[k].min(rank);
        }
        levels[1] = levels[1].min(levels[0]);
        levels[2] = levels[2].min(levels[1]);
        Profile {
            gains: [levels[0].0 - levels[1].0, levels[1].0 - levels[2].0],
            choices: levels.map(|x| x.2),
        }
    }

    pub(super) fn tag(index: usize) -> u8 {
        TAGS[index]
    }
}

/// Two 27-bit gains and three 3-bit choices fit in 63 bits. For unusually
/// high prices recalculate the exact u64 gains on demand instead of clipping.
pub(super) struct Profile {
    pub(super) gains: [u64; 2],
    pub(super) choices: [usize; 3],
}

const WIDTH: u32 = 27;
const MASK: u64 = (1 << WIDTH) - 1;

impl Profile {
    pub(super) fn cache(self, entry: &mut Record) {
        let [a, b] = self.gains;
        let [x, y, z] = self.choices.map(|v| v as u64);
        let cached = if a.max(b) > MASK {
            u64::MAX
        } else {
            a | (b << WIDTH) | (x << 54) | (y << 57) | (z << 60)
        };
        entry[28..36].copy_from_slice(&cached.to_le_bytes());
    }

    pub(super) fn load(entry: &Record, rate: u32, expanded: bool) -> Self {
        let cached = u64::from_le_bytes(entry[28..36].try_into().unwrap());
        if cached == u64::MAX {
            return Menu::unpack(entry).profile(rate, expanded);
        }
        Self {
            gains: [cached & MASK, cached >> WIDTH & MASK],
            choices: [54, 57, 60].map(|shift| (cached >> shift) as usize & 7),
        }
    }
}
