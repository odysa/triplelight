//! Each label is in one future owner-block bucket or has finished.
//! Cursor links, posting positions and optional cached fields fit a word.
use super::super::Column;
#[cfg(feature = "footprint")]
use super::footprint;
use super::{filled, ScanWork};
use crate::contract::Work;
const BLOCK: usize = 4096;
const BITS: u32 = BLOCK.trailing_zeros();

fn width(x: usize) -> u32 {
    usize::BITS - x.leading_zeros()
}

struct Format {
    link: u32,
    position: u32,
    residual: bool,
    tag: u32,
}
#[derive(Clone, Copy)]
struct Step {
    link: usize,
    position: usize,
    local: usize,
    end: usize,
}

impl Format {
    fn new(labels: usize, tokens: usize) -> Self {
        let link = width(labels);
        let position = width(tokens.saturating_sub(1));
        let residual = position + link + BITS <= 64;
        let tag = position + link + if residual { BITS } else { 0 };
        Self {
            link,
            position,
            residual,
            tag,
        }
    }
    fn pack(&self, s: Step) -> u64 {
        let mut word = s.link as u64 | ((s.position as u64) << self.link);
        if self.residual {
            word |= ((s.local % BLOCK) as u64) << (self.link + self.position);
        }
        let count = s.end - s.position;
        if self.tag < 64 && width(count) <= 64 - self.tag {
            word |= (count as u64) << self.tag;
        }
        word
    }
    fn unpack(&self, word: u64) -> Step {
        let link = word & ((1 << self.link) - 1);
        let position = (word >> self.link) & ((1 << self.position) - 1);
        let local = if self.residual {
            (word >> (self.link + self.position)) as usize % BLOCK
        } else {
            BLOCK
        };
        let count = if self.tag < 64 { word >> self.tag } else { 0 };
        Step {
            link: link as usize,
            position: position as usize,
            local,
            end: if count == 0 {
                0
            } else {
                (position + count) as usize
            },
        }
    }
}

pub(super) struct Calendar<'a> {
    direct: &'a Column,
    by_label: &'a Column,
    format: Format,
    links: Vec<u64>,
    heads: Vec<u32>,
    slots: Vec<u32>,
    next: usize,
}

impl<'a> Calendar<'a> {
    pub fn bytes(tokens: usize, labels: usize) -> usize {
        8 * labels + 4 * (tokens.min(BLOCK) + tokens.div_ceil(BLOCK))
    }

    pub fn new(
        direct: &'a Column,
        by_label: &'a Column,
        work: &mut Work,
        report: &mut ScanWork,
    ) -> Option<Self> {
        let labels = by_label.len() - 1;
        let n = direct.len();
        let mut out = Self {
            direct,
            by_label,
            format: Format::new(labels, n),
            links: filled(labels, 0)?,
            heads: filled(n.div_ceil(BLOCK), labels as u32)?,
            slots: filled(n.min(BLOCK), 0)?,
            next: 0,
        };
        #[cfg(feature = "footprint")]
        footprint::arrays([
            4 * out.slots.len(),
            4 * out.heads.len(),
            8 * out.links.len(),
        ]);
        let mut position = 0;
        for t in 0..labels {
            let end = by_label.at(t + 1, work) as usize;
            let local = direct.get(position, work) as usize;
            out.schedule(t, position, end, local, work, report);
            position = end;
        }
        Some(out)
    }

    fn schedule(
        &mut self,
        label: usize,
        position: usize,
        end: usize,
        local: usize,
        work: &mut Work,
        report: &mut ScanWork,
    ) {
        #[cfg(feature = "footprint")]
        {
            footprint::access(1, local / BLOCK / 2);
            footprint::access(2, label);
        }
        let head = &mut self.heads[local / BLOCK];
        let link = std::mem::replace(head, label as u32) as usize;
        self.links[label] = self.format.pack(Step {
            link,
            position,
            end,
            local,
        });
        report.scheduled += 1;
        work.sorted += 1;
        work.buffered += 1;
    }

    fn load(&mut self, block: usize, work: &mut Work, report: &mut ScanWork) {
        #[cfg(feature = "footprint")]
        footprint::access(1, block / 2);
        let mut t = self.heads[block] as usize;
        while t < self.links.len() {
            #[cfg(feature = "footprint")]
            footprint::access(2, t);
            let item = self.format.unpack(self.links[t]);
            let mut j = item.position;
            let end = if item.end == 0 {
                report.end_reloads += 1;
                self.by_label.at(t + 1, work) as usize
            } else {
                item.end
            };
            let mut local = if item.local == BLOCK {
                report.slot_reloads += 1;
                self.direct.get(j, work) as usize % BLOCK
            } else {
                item.local
            };
            loop {
                #[cfg(feature = "footprint")]
                footprint::access(0, local / 2);
                self.slots[local] = t as u32;
                report.placed += 1;
                work.sorted += 1;
                work.buffered += 1;
                j += 1;
                if j == end {
                    break;
                }
                let i = self.direct.get(j, work) as usize;
                if i / BLOCK != block {
                    self.schedule(t, j, end, i, work, report);
                    break;
                }
                local = i % BLOCK;
            }
            t = item.link;
        }
    }

    pub fn take(&mut self, work: &mut Work, report: &mut ScanWork) -> u32 {
        let i = self.next;
        if i.is_multiple_of(BLOCK) {
            self.load(i / BLOCK, work, report);
        }
        self.next += 1;
        #[cfg(feature = "footprint")]
        footprint::access(0, (i % BLOCK) / 2);
        self.slots[i % BLOCK]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_word_capacity_and_reloaded_fields() {
        for labels in [1, 2, 11, 1 << 20, 1 << 24, 1 << 28, u32::MAX as usize] {
            for n in [labels, u32::MAX as usize] {
                let fmt = Format::new(labels, n);
                for pos in [0, n / 2, n - 1] {
                    let item = Step {
                        link: labels,
                        position: pos,
                        local: n - 1,
                        end: n,
                    };
                    let x = fmt.unpack(fmt.pack(item));
                    assert_eq!(x.link, labels);
                    assert_eq!(x.position, pos);
                    assert_eq!(x.local, if fmt.residual { (n - 1) % BLOCK } else { BLOCK });
                    assert_eq!(x.end, if width(n - pos) <= 64 - fmt.tag { n } else { 0 });
                }
            }
        }
    }
}

#[cfg(test)]
mod large {
    use super::*;
    #[test]
    fn partial_counts_above_the_tag_range_reload_only_their_end() {
        let n = 300_000usize;
        let d = 65_536usize;
        let direct = Column::new(&(0..n as u64).collect::<Vec<_>>());
        let offsets = std::iter::once(0)
            .chain((n - d + 1) as u64..=n as u64)
            .collect::<Vec<_>>();
        let by_label = Column::increasing(&offsets);
        let mut w = Work::default();
        let mut report = ScanWork::default();
        let mut table = Calendar::new(&direct, &by_label, &mut w, &mut report).unwrap();
        for i in 0..n {
            let t = table.take(&mut w, &mut report);
            assert_eq!(t as usize, i.saturating_sub(n - d));
        }
        let too_long = (n - d + 1) - u16::MAX as usize;
        assert_eq!(report.end_reloads, too_long.div_ceil(BLOCK));
        assert_eq!(report.slot_reloads, 0);
    }
}
