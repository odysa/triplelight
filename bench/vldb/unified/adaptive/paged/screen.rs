//! Lossless filters for a hierarchy of aligned occupancy summaries.
//! A negative result can suppress a child without changing its sort key.
//! Boolean propagation may also use the guaranteed occupied cells.
mod build;
mod geometry;
mod regions;
use super::{guard, read_word, Entry, Triple};
pub(super) use build::Cascade;
pub(crate) use build::{Estimate, Screening};
use geometry::{Grid, FULL};
pub(super) use regions::Extent;
use std::io;

pub(super) const MAGIC: &[u8; 8] = b"TLMASK01";
const MAX_HEIGHT: usize = 6;
const SINGLE: [u8; 3] = [1, 2, 4];

fn spare(bounds: Entry) -> usize {
    [1, 0, 2]
        .into_iter()
        .find(|&i| bounds.low[i] == bounds.high[i])
        .unwrap_or(3)
}

fn width(h: usize) -> u32 {
    16 + 6 * h as u32
}
fn budget(bounds: Entry, h: usize) -> u32 {
    58 - width(h) + 64 * u32::from(spare(bounds) != 3)
}
fn low_mask(n: u32) -> u128 {
    (1u128 << n) - 1
}

fn radix(selected: u8, limit: u32) -> u32 {
    match selected.count_ones() {
        1 => limit,
        2 => limit.isqrt(),
        3 => match limit {
            0..=7 => 1,
            8..=26 => 2,
            27..=63 => 3,
            _ => 4,
        },
        _ => unreachable!(),
    }
}

/// Tag bits 0..2 select one or more dimensions. Bit 3 asks for
/// occupied tuples in a single joint grid instead of marginal sets.
#[derive(Clone, Copy, Default)]
pub(super) struct Screen {
    tag: u8,
    bits: u128,
    bins: u32,
}

impl Screen {
    fn new(tag: u8, bits: u128, limit: u32) -> Self {
        let bins = match tag {
            0 => 0,
            1..=7 => limit / tag.count_ones(),
            _ => radix(tag & 7, limit),
        };
        Self { tag, bits, bins }
    }

    fn size(self) -> u32 {
        if self.tag >= 8 {
            self.bins.pow((self.tag & 7).count_ones())
        } else {
            self.bins * self.tag.count_ones()
        }
    }

    fn save(self, mut e: Entry, h: usize) -> io::Result<Entry> {
        let k = spare(e);
        let w = width(h);
        guard(e.bytes > 0 && e.bytes < 1u64 << w && self.bits <= low_mask(budget(e, h)))?;
        let code = (k as u64) | (u64::from(self.tag) << 2) | ((self.bits as u64) << 6);
        e.bytes |= code << w;
        if k < 3 {
            e.high[k] = (self.bits >> (58 - w)) as u64;
        }
        Ok(e)
    }

    fn marginals(self, mut accept: impl FnMut(usize, u128) -> bool) -> bool {
        let mut bits = self.bits;
        for (i, axis) in SINGLE.into_iter().enumerate() {
            if self.tag & axis == 0 {
                continue;
            }
            if !accept(i, bits & low_mask(self.bins)) {
                return false;
            }
            bits >>= self.bins;
        }
        true
    }

    fn valid(self, e: Entry) -> bool {
        if self.bits > low_mask(self.size()) {
            return false;
        }
        match self.tag {
            0 => true,
            1..=7 => self.marginals(|i, bits| Grid::new(e, SINGLE[i], self.bins).valid(e, bits)),
            _ => Grid::new(e, self.tag & 7, self.bins).valid(e, self.bits),
        }
    }

    fn matches(self, e: Entry, lo: Triple, hi: Triple) -> bool {
        match self.tag {
            0 => true,
            1..=7 => self
                .marginals(|i, bits| Grid::new(e, SINGLE[i], self.bins).window(lo, hi) & bits != 0),
            _ => Grid::new(e, self.tag & 7, self.bins).window(lo, hi) & self.bits != 0,
        }
    }

    fn cost(self, e: Entry) -> u64 {
        match self.tag {
            0 => FULL,
            1..=7 => {
                let mut hits = [256u64; 3];
                self.marginals(|i, bits| {
                    hits[i] = Grid::new(e, SINGLE[i], self.bins).count(i, bits);
                    true
                });
                hits.into_iter().map(|x| x + 256).product::<u64>() - 256 * 256 * 256
            }
            _ => Grid::new(e, self.tag & 7, self.bins).joint_cost(self.bits),
        }
    }
}

/// Restore canonical bounds and length before ordinary navigation.
/// The 6-bit header exists only where a complete subtree fits in
/// 16+6h length bits. Older formats never enter this method.
pub(super) fn split(mut e: Entry, h: usize) -> io::Result<(Entry, Screen)> {
    if h > MAX_HEIGHT {
        return Ok((e.checked()?, Screen::default()));
    }
    let w = width(h);
    let code = e.bytes >> w;
    e.bytes &= (1u64 << w) - 1;
    let spare_axis = (code & 3) as usize;
    let tag = ((code >> 2) & 15) as u8;
    guard(matches!(tag,0..=7|11|13..=15))?;
    let mut bits = u128::from(code >> 6);
    if spare_axis < 3 {
        bits |= u128::from(e.high[spare_axis]) << (58 - w);
        e.high[spare_axis] = e.low[spare_axis];
    }
    let e = e.checked()?;
    guard(spare_axis == spare(e))?;
    let screen = Screen::new(tag, bits, budget(e, h));
    guard(screen.valid(e))?;
    Ok((e, screen))
}

#[derive(Default)]
pub(crate) struct Visits {
    pub(crate) records: u64,
    pub(crate) metadata: u64,
    pub(crate) tests: u64,
    pub(crate) joint: u64,
    pub(crate) rejects: u64,
    pub(crate) rows: u64,
    pub(crate) bytes: u64,
}

impl Visits {
    pub(super) fn read(
        &mut self,
        raw: &[u8],
        h: usize,
        logical: &mut u64,
    ) -> io::Result<(Entry, Screen)> {
        if h <= MAX_HEIGHT {
            // Re-decode the length word and, when used, the duplicated
            // upper bound. Each word is charged even on an inactive tag.
            let words = 1 + u64::from((read_word(raw) >> width(h)) & 3 != 3);
            self.records += 1;
            self.metadata += 8 * words;
            *logical += 8 * words;
        }
        split(Entry::parse(raw), h)
    }

    /// Called only on the nonempty intersection with the ordinary box.
    pub(super) fn reject(
        &mut self,
        filter: Screen,
        e: Entry,
        rows: u64,
        lo: Triple,
        hi: Triple,
    ) -> bool {
        if filter.tag == 0 || (lo == e.low && hi == e.high) {
            return false;
        }
        self.tests += 1;
        self.joint += u64::from(filter.tag >= 8);
        if filter.matches(e, lo, hi) {
            return false;
        }
        self.rejects += 1;
        self.rows += rows;
        self.bytes += e.bytes;
        true
    }
}
