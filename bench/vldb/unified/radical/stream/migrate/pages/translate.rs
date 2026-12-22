//! Consecutive slots of a head undergo the same translation. A block with
//! no interior change stores the displacement directly in its rank word.
//! A split block stores its first displacement's index and a change mask.
#[cfg(feature = "footprint")]
use super::super::super::traffic::Tracker;
use super::{Extent, PageWork};

const BLOCK: usize = 32;

pub(super) struct Translation {
    blocks: Vec<u64>,
    shifts: Vec<u32>,
}

impl Translation {
    pub fn new(heads: Vec<Extent>, tokens: usize, work: &mut PageWork) -> Self {
        let mut out = Self {
            blocks: Vec::new(),
            shifts: Vec::new(),
        };
        if heads.first().is_none_or(|h| h.begin == 0)
            && heads.windows(2).all(|p| p[0].end == p[1].begin)
        {
            work.sections = usize::from(tokens != 0);
            return out;
        }
        out.blocks.reserve_exact(tokens.div_ceil(BLOCK));
        let mut first = 0usize;
        let mut last = None;
        for head in heads {
            let delta = head.begin.wrapping_sub(first as u32);
            let end = first + (head.end - head.begin) as usize;
            if last != Some(delta) {
                work.sections += 1;
                if !first.is_multiple_of(BLOCK) {
                    let word = &mut out.blocks[first / BLOCK];
                    if *word as u32 == 0 {
                        let previous = (*word >> 32) as u32;
                        *word = (out.shifts.len() as u64) << 32;
                        out.shifts.push(previous);
                        work.mixed += 1;
                        work.indirect += BLOCK.min(tokens - first / BLOCK * BLOCK);
                    }
                    *word |= 1u64 << (first % BLOCK);
                    out.shifts.push(delta);
                }
                last = Some(delta);
            }
            out.blocks
                .resize(end.div_ceil(BLOCK), u64::from(delta) << 32);
            first = end;
        }
        assert_eq!(first, tokens);
        work.blocks = out.blocks.len();
        work.shifts = out.shifts.len();
        out
    }

    fn at(&self, expiry: usize, observe: impl FnOnce(usize)) -> usize {
        if self.blocks.is_empty() {
            return expiry;
        }
        let word = self.blocks[expiry / BLOCK];
        let mask = word as u32;
        let base = (word >> 32) as u32;
        let shift = if mask == 0 {
            base
        } else {
            let index =
                base as usize + (mask << (BLOCK - 1 - expiry % BLOCK)).count_ones() as usize;
            observe(index);
            self.shifts[index]
        };
        (expiry as u32).wrapping_add(shift) as usize
    }

    pub fn observe(self) -> Lookup {
        Lookup {
            #[cfg(feature = "footprint")]
            blocks: Tracker::new(8 * self.blocks.len()),
            #[cfg(feature = "footprint")]
            shifts: Tracker::new(4 * self.shifts.len()),
            map: self,
        }
    }
}

pub(super) struct Lookup {
    map: Translation,
    #[cfg(feature = "footprint")]
    blocks: Tracker,
    #[cfg(feature = "footprint")]
    shifts: Tracker,
}

impl Lookup {
    pub fn slot(&mut self, expiry: usize) -> usize {
        #[cfg(feature = "footprint")]
        if !self.map.blocks.is_empty() {
            self.blocks.touch(expiry / BLOCK);
        }
        self.map.at(expiry, |_i| {
            #[cfg(feature = "footprint")]
            self.shifts.touch(_i / 2);
        })
    }
    pub fn finish(self, _work: &mut PageWork) {
        #[cfg(feature = "footprint")]
        {
            _work.lookups = [self.blocks.finish(), self.shifts.finish()];
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn check(heads: &mut [Extent], i: usize) {
        if i < heads.len() {
            for j in i..heads.len() {
                heads.swap(i, j);
                check(heads, i + 1);
                heads.swap(i, j);
            }
            return;
        }
        let expected = heads
            .iter()
            .flat_map(|h| h.begin..h.end)
            .collect::<Vec<_>>();
        let sections = expected.windows(2).filter(|p| p[0] + 1 != p[1]).count() + 1;
        let mut report = PageWork::default();
        let map = Translation::new(heads.to_vec(), expected.len(), &mut report);
        let mut indirect = 0;
        for (e, &dest) in expected.iter().enumerate().rev() {
            assert_eq!(map.at(e, |_| indirect += 1), dest as usize);
        }
        assert_eq!(report.sections, sections);
        assert_eq!(report.indirect, indirect);
        assert!(report.shifts <= expected.len().min(2 * (sections - 1)));
        assert_eq!(report.blocks == 0, sections == 1);
    }

    #[test]
    fn all_orders_of_six_heads_and_boundary_displacements() {
        for lengths in [
            [1; 6],
            [32; 6],
            [1, 31, 31, 1, 1, 64],
            [16, 31, 32, 33, 63, 65],
            [7, 2, 7, 8, 2, 3],
        ] {
            let mut end = 0;
            let mut heads = lengths.map(|length| {
                let begin = end;
                end += length;
                Extent { begin, end }
            });
            check(&mut heads, 0);
        }
    }
}
