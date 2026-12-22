//! A tile has consecutive POS pages. Its optional fences index the
//! pages by their maximum original POS key even after local scheduling.
use super::{
    check,
    compiler::{self, Construction, Policy},
    geometry::Geometry,
    invalid,
    read::{self, Window},
    word::{field, pack, PAGE},
};
use crate::contract::{Triple, Work};
use std::io;

const ENTRY: usize = 14;
fn index_length(pages: usize) -> usize {
    if pages > 1 {
        ENTRY * pages
    } else {
        0
    }
}
fn end(data: &[u8], page: usize) -> usize {
    u64::from_le_bytes(data[page * ENTRY..page * ENTRY + 8].try_into().unwrap()) as usize
}
fn key(data: &[u8], page: usize) -> u64 {
    field(&data[page * ENTRY + 8..], 6)
}

pub(super) struct Tiles {
    pub sizes: Vec<u64>,
    pub offsets: Vec<u64>,
    pub body: Vec<u8>,
}

fn distinct(source: &[Triple]) -> impl Iterator<Item = Triple> + '_ {
    source.chunk_by(|x, y| x == y).map(|run| run[0])
}

impl Tiles {
    pub fn build(
        source: &[Triple],
        grid: &Geometry,
        mode: Policy,
        report: &mut Construction,
    ) -> Self {
        let mut sizes = vec![0u64; grid.count()];
        for point in distinct(source) {
            sizes[grid.index(point)] += 1;
        }
        let mut offsets = Vec::with_capacity(sizes.len() + 1);
        let mut count = 0;
        let mut meta = 0;
        for &rows in &sizes {
            offsets.push(count);
            count += rows;
            let pages = (rows as usize).div_ceil(PAGE);
            meta += index_length(pages) + pages;
        }
        let mut low = vec![0u64; count as usize];
        for point in distinct(source) {
            let cursor = &mut offsets[grid.index(point)];
            low[*cursor as usize] = pack(point);
            *cursor += 1;
        }
        let mut body = Vec::with_capacity(6 * low.len() + meta);
        let mut start = 0;
        for coordinate in &mut offsets {
            let next = *coordinate as usize;
            let base = body.len();
            *coordinate = base as u64;
            let values = &mut low[start..next];
            if values.len() > 1 {
                values.sort_unstable();
            }
            let pages = values.len().div_ceil(PAGE);
            body.resize(base + index_length(pages), 0);
            for (position, chunk) in values.chunks(PAGE).enumerate() {
                compiler::encode(chunk, mode, &mut body, report);
                if pages > 1 {
                    let at = base + position * ENTRY;
                    let next = (body.len() - base) as u64;
                    body[at..at + 8].copy_from_slice(&next.to_le_bytes());
                    body[at + 8..at + ENTRY]
                        .copy_from_slice(&chunk.last().unwrap().to_le_bytes()[..6]);
                }
            }
            start = next;
        }
        drop(low);
        offsets.push(body.len() as u64);
        body.shrink_to_fit();
        Self {
            sizes,
            offsets,
            body,
        }
    }

    pub fn duplicated_keys(fence_bytes: u64) -> u64 {
        6 * (fence_bytes / ENTRY as u64)
    }

    pub fn totals(&self) -> [u64; 3] {
        let (mut n, mut page_count, mut fences) = (0, 0, 0);
        for &rows in &self.sizes {
            n += rows;
            let pieces = (rows as usize).div_ceil(PAGE);
            page_count += pieces as u64;
            fences += index_length(pieces) as u64;
        }
        [n, page_count, fences]
    }

    pub fn validate(&self) -> io::Result<()> {
        if self.offsets.len() != self.sizes.len() + 1
            || self.offsets[0] != 0
            || self.offsets.last() != Some(&(self.body.len() as u64))
        {
            return Err(invalid());
        }
        for (i, &n) in self.sizes.iter().enumerate() {
            let tile = self
                .body
                .get(self.offsets[i] as usize..self.offsets[i + 1] as usize)
                .ok_or_else(invalid)?;
            if n > tile.len() as u64 {
                return Err(invalid());
            }
            let pages = (n as usize).div_ceil(PAGE);
            let mut low = index_length(pages);
            if low > tile.len() {
                return Err(invalid());
            }
            let mut last = None;
            for j in 0..pages {
                let high = if pages == 1 { tile.len() } else { end(tile, j) };
                let bytes = tile.get(low..high).ok_or_else(invalid)?;
                let (first, final_key) = check::page(bytes, PAGE.min(n as usize - j * PAGE))?;
                if last.is_some_and(|v| first <= v) || pages > 1 && key(tile, j) != final_key {
                    return Err(invalid());
                }
                low = high;
                last = Some(final_key);
            }
            if low != tile.len() {
                return Err(invalid());
            }
        }
        Ok(())
    }

    pub fn scan<F: FnMut(u64, &mut Work) -> bool>(
        &self,
        i: usize,
        window: Window,
        tail: usize,
        work: &mut Work,
        count: &mut u64,
        mut consumer: Option<&mut F>,
    ) -> bool {
        let n = self.sizes[i];
        work.read_bytes += 8;
        if n == 0 {
            return true;
        }
        if window.full() && consumer.is_none() {
            *count += n;
            return true;
        }
        let tile = &self.body[self.offsets[i] as usize..self.offsets[i + 1] as usize];
        work.read_bytes += 16;
        let pages = (n as usize).div_ceil(PAGE);
        if pages == 1 {
            return read::page(tile, window, tail, work, consumer, count);
        }
        let (lower, upper) = window.fences();
        let mut j = if lower == 0 {
            0
        } else {
            let (mut lo, mut hi) = (0, pages);
            while lo < hi {
                let m = (lo + hi) / 2;
                work.read_bytes += 6;
                if key(tile, m) < lower {
                    lo = m + 1;
                } else {
                    hi = m;
                }
            }
            lo
        };
        if j == pages {
            return true;
        }
        let mut i = if j == 0 {
            index_length(pages)
        } else {
            work.read_bytes += 8;
            end(tile, j - 1)
        };
        while j < pages {
            let stop = end(tile, j);
            work.read_bytes += 8;
            if !read::page(
                &tile[i..stop],
                window,
                tail,
                work,
                consumer.as_deref_mut(),
                count,
            ) {
                return false;
            }
            if upper < super::word::KEY {
                work.read_bytes += 6;
                if key(tile, j) >= upper {
                    break;
                }
            }
            i = stop;
            j += 1;
        }
        true
    }
}
