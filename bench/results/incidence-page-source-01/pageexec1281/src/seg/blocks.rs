//! File-aligned reads. Only directory shape is exposed to estimation.
//! Each block shared by distinct streams lives until this frame closes.
use super::{Column, Frame};
use crate::{check, lookup::Lookup};
use std::{fs::File, io, os::unix::fs::FileExt};

const PAGE: u64 = 4096;
const META: u8 = 16;
pub(crate) const PIVOT: u32 = 16;

#[derive(Default, Clone, Copy)]
pub(crate) struct Mark {
    pub(crate) flags: u32,
    pub(crate) low: [u32; 2],
    pub(crate) high: [u32; 2],
}
impl Mark {
    fn see(&mut self, side: usize, flags: u32, d: u32) {
        self.flags |= flags;
        if flags & PIVOT != 0 {
            if self.low[side] == 0 || d < self.low[side] {
                self.low[side] = d;
            }
            self.high[side] = self.high[side].max(d);
        }
    }
}

#[derive(Default, Clone, Copy)]
struct Page {
    mark: Mark,
    readers: u8,
    hold: bool,
    retained: u32,
}

#[derive(Default)]
pub(crate) struct Bill {
    pub(crate) pages: u64,
    pub(crate) bytes: u64,
    pub(crate) selected: u64,
    pub(crate) selected_bytes: u64,
    pub(crate) metadata: u64,
    pub(crate) metadata_bytes: u64,
    pub(crate) shared: u64,
    pub(crate) cross: u64,
    pub(crate) charged: usize,
}

pub(crate) struct Bank<'a> {
    source: &'a File,
    eof: u64,
    base: u64,
    pages: Vec<Page>,
    last: [usize; 4],
    stream: [Vec<u8>; 4],
    retained: Vec<Vec<u8>>,
    reads: u64,
    bytes: u64,
}

impl<'a> Bank<'a> {
    pub(crate) fn new(f: &Frame<'a>, eof: u64) -> Self {
        let base = f.labels.directory / PAGE;
        let stop = f.inverse.unwrap_or(f.labels).end.div_ceil(PAGE);
        let mut pages = vec![Page::default(); (stop - base) as usize];
        // There are four disjoint, ordered byte regions. Only their ends
        // can share a file page. Pin each such boundary conservatively.
        for a in [Some(f.labels), f.inverse].into_iter().flatten() {
            for b in [a.directory, a.data, a.end] {
                if b % PAGE != 0 {
                    pages[(b / PAGE - base) as usize].hold = true;
                }
            }
        }
        Self {
            source: f.labels.source,
            eof,
            base,
            pages,
            last: [usize::MAX; 4],
            stream: std::array::from_fn(|_| vec![]),
            retained: vec![],
            reads: 0,
            bytes: 0,
        }
    }
    fn idx(&self, off: u64) -> usize {
        (off / PAGE - self.base) as usize
    }
    fn len(&self, i: usize) -> u64 {
        PAGE.min(self.eof - (self.base + i as u64) * PAGE)
    }
    pub(crate) fn marks(&self) -> impl Iterator<Item = (&Mark, u64, bool)> {
        self.pages
            .iter()
            .enumerate()
            .map(|(i, p)| (&p.mark, self.len(i), p.readers & META != 0))
    }
    #[inline]
    pub(super) fn read(&mut self, off: u64, lane: usize) -> io::Result<u64> {
        let pos = self.idx(off);
        let within = (off % PAGE) as usize;
        let len = self.len(pos);
        let page = &mut self.pages[pos];
        let view = if page.retained != 0 {
            &self.retained[page.retained as usize - 1]
        } else if lane < 4 && self.last[lane] == pos {
            &self.stream[lane]
        } else {
            check(page.readers == 0, "duplicate block load")?;
            let buf = if lane == 4 || page.hold {
                self.retained.push(vec![0; len as usize]);
                page.retained = self.retained.len() as u32;
                self.retained.last_mut().unwrap()
            } else {
                self.last[lane] = pos;
                self.stream[lane].resize(len as usize, 0);
                &mut self.stream[lane]
            };
            self.source.read_exact_at(buf, off - within as u64)?;
            self.bytes += len;
            self.reads += 1;
            &*buf
        };
        page.readers |= 1 << lane;
        Ok(u64::from_le_bytes(
            view[within..within + 8].try_into().unwrap(),
        ))
    }
    pub(crate) fn bill(&self, mut expected: impl FnMut(&Mark) -> Option<bool>) -> io::Result<Bill> {
        let mut out = Bill::default();
        for (i, p) in self.pages.iter().enumerate() {
            let used = p.readers & 15;
            if let Some(hit) = expected(&p.mark) {
                check(hit == (used != 0), "selected page mismatch")?;
            }
            let n = self.len(i);
            if p.readers != 0 {
                out.pages += 1;
                out.bytes += n;
            }
            if p.readers & META != 0 {
                out.metadata += 1;
                out.metadata_bytes += n;
            }
            if used != 0 {
                out.selected += 1;
                out.selected_bytes += n;
            }
            out.shared += u64::from(used.count_ones() > 1);
            out.cross += u64::from(used & 3 != 0 && used & 12 != 0);
        }
        check(
            out.bytes == self.bytes && out.pages == self.reads,
            "reader union",
        )?;
        out.charged = self.pages.capacity() * size_of::<Page>()
            + self.retained.capacity() * size_of::<Vec<u8>>()
            + self
                .retained
                .iter()
                .chain(&self.stream)
                .map(Vec::capacity)
                .sum::<usize>();
        Ok(out)
    }
    fn cover(&mut self, a: u64, b: u64, side: usize, mask: u32, d: u32) {
        let start = self.idx(a);
        let end = self.idx(b - 1);
        for page in &mut self.pages[start..=end] {
            page.mark.see(side, mask, d);
        }
    }
    // Each positive-width contiguous slot range touches exactly this
    // interval of payload words, including the partially used end words.
    fn span(
        &mut self,
        c: Column<'_>,
        side: usize,
        start: u64,
        end: u64,
        mask: u32,
        d: u32,
    ) -> io::Result<()> {
        if mask == 0 || start >= end {
            return Ok(());
        }
        let mut slot = start;
        while slot < end {
            let (local, stop, origin, width) = if c.page == 0 {
                (slot, end, 0, if c.code == 65 { 0 } else { c.code })
            } else {
                let id = slot / c.page;
                let at = c.directory + 16 * id;
                self.cover(at, at + 16, side, mask, d);
                // Skip the base word. The planner only sees width and origin.
                let meta = self.read(at + 8, 4)?;
                check(meta & 127 <= 64, "planning width")?;
                (
                    slot % c.page,
                    end.min((id + 1) * c.page),
                    meta >> 8,
                    meta & 127,
                )
            };
            if width > 0 {
                let from = c.data + 8 * (origin + local * width / 64);
                let to = c.data + 8 * (origin + ((local + stop - slot) * width).div_ceil(64));
                check(from < to && to <= c.end, "planning span")?;
                self.cover(from, to, side, mask, d);
            }
            slot = stop;
        }
        Ok(())
    }
    pub(crate) fn price(
        &mut self,
        f: &Frame<'_>,
        map: &Lookup,
        classify: impl Fn(usize, u32) -> u32,
    ) -> io::Result<()> {
        for (side, axis) in [Some(f.labels), f.inverse].into_iter().enumerate() {
            let Some(axis) = axis else { continue };
            if axis.code == 0 || axis.code == 65 {
                continue;
            }
            let mut d0 = 0;
            let mut start = 0;
            let mut end = 0;
            let mut visit = |d: u32| -> io::Result<()> {
                if d != d0 {
                    if d0 != 0 {
                        self.span(axis, side, start, end, classify(side, d0), d0)?;
                    }
                    start = end;
                    d0 = d;
                }
                end += u64::from(d);
                Ok(())
            };
            if side == 0 {
                map.rows.each(|_, d| visit(d))?;
            } else {
                for j in 0..f.g as usize {
                    visit(map.cols.degree(j))?;
                }
            }
            visit(0)?;
            check(end == f.n, "pricing coverage")?;
        }
        Ok(())
    }
}
