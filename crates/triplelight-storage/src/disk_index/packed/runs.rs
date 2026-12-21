//! Sparse postings preserve the FOR body. A resident lane keeps two
//! relative fences, the payload position, width and row count in 16 B.
//! The upper fence already stored by the index bounds the space needed
//! before the first read. No array of expanded IDs is allocated.
use super::{LISTS, words::Words};
use crate::{
    block_codec,
    disk_index::{BLOCK_ROWS, invalid, reader::TailFrame},
    model::TermId,
};
use std::{io, ops::Range};

const PAD: usize = 8;

fn bits(x: u64) -> usize {
    (u64::BITS - x.leading_zeros()) as usize
}

pub(super) struct Layout {
    origin: u64,
    lanes: usize,
    bytes: usize,
}

impl Layout {
    pub(super) fn new(
        lo: TermId,
        hi: TermId,
        range: &Range<u64>,
        directory: &[[TermId; 3]],
        check: &dyn Fn(),
    ) -> Option<Self> {
        u32::try_from(hi.0.checked_sub(lo.0)?).ok()?;
        let first = usize::try_from(range.start / BLOCK_ROWS).ok()?;
        let last = usize::try_from((range.end - 1) / BLOCK_ROWS).ok()?;
        // Allow four bytes per boundary ID. For every intervening lane,
        // its minimum is at least the previous fence plus one, hence
        // width <= bits(high - previous - 1). Eight trailing zero bytes
        // make the final unaligned 64-bit load safe even for a singleton (width zero).
        let boundary = if first == last {
            // A short prefix may occupy only part of one logical frame.
            // Count that slice exactly once, including a full aligned frame.
            range.end - range.start
        } else {
            BLOCK_ROWS - range.start % BLOCK_ROWS + (range.end - 1) % BLOCK_ROWS + 1
        };
        let mut bytes = PAD + 4 * boundary as usize;
        for (i, pair) in directory[first..last].windows(2).enumerate() {
            if i.is_multiple_of(256) {
                check()
            }
            let span = pair[1][2].0.checked_sub(pair[0][2].0)?.checked_sub(1)?;
            bytes = bytes.checked_add(bits(span) * 32)?;
        }
        u32::try_from(bytes).ok()?;
        Some(Self {
            origin: lo.0,
            lanes: last - first + 1,
            bytes,
        })
    }

    pub(super) fn bytes(&self) -> Option<usize> {
        self.lanes
            .checked_mul(size_of::<Lane>())?
            .checked_add(self.bytes)
    }

    pub(super) fn build(
        self,
        count: u64,
        fill: impl FnOnce(&mut dyn FnMut(TailFrame<'_>) -> io::Result<()>) -> io::Result<()>,
    ) -> io::Result<Option<Runs>> {
        let mut lanes = Vec::new();
        let mut data = Vec::new();
        if lanes.try_reserve_exact(self.lanes).is_err()
            || lanes.capacity() != self.lanes
            || data.try_reserve_exact(self.bytes).is_err()
            || data.capacity() != self.bytes
        {
            return Ok(None);
        }
        data.resize(self.bytes, 0);
        let mut offset = 0;
        let mut seen = 0;
        fill(&mut |frame| {
            if lanes.len() == self.lanes {
                return Err(invalid("extra tail frame"));
            }
            let lane = Lane::store(self.origin, &mut data, &mut offset, frame)?;
            seen += lane.len() as u64;
            lanes.push(lane);
            Ok(())
        })?;
        if seen != count || self.lanes != lanes.len() {
            return Err(invalid("incomplete tail projection"));
        }
        Ok(Some(Runs {
            origin: self.origin,
            lanes,
            data,
            count,
        }))
    }
}

struct Lane {
    base: u32,
    last: u32,
    offset: u32,
    count: u16,
    width: u8,
}

fn load(bytes: &[u8], offset: usize) -> u64 {
    u64::from_le_bytes(bytes[offset..offset + 8].try_into().unwrap())
}

impl Lane {
    fn repack(
        data: &mut [u8],
        offset: usize,
        n: usize,
        id: impl Fn(usize) -> u64,
    ) -> io::Result<(u64, u64, u16, u8, usize)> {
        let base = id(0);
        let last = id(n - 1);
        let width = bits(last - base);
        let end = offset + (width * n).div_ceil(8);
        if width > 32 || end > data.len() - PAD {
            return Err(invalid("decoded tail exceeds fence bound"));
        }
        for i in 0..n {
            let bit = i * width;
            let at = offset + bit / 8;
            let word = load(data, at) | ((id(i) - base) << (bit % 8));
            data[at..at + 8].copy_from_slice(&word.to_le_bytes());
        }
        Ok((base, last, n as u16, width as u8, end))
    }

    fn store(
        origin: u64,
        data: &mut [u8],
        pos: &mut usize,
        frame: TailFrame<'_>,
    ) -> io::Result<Self> {
        let offset = *pos;
        let (base, last, count, width, end) = match frame {
            TailFrame::Packed { bytes, prev, last } => {
                // The same codec proves ordering, validity of every offset,
                // and agreement with both fences as for the dense sink.
                let (base, width, body) =
                    block_codec::tail_words(bytes, prev, last, &mut |_, _| Ok(()))?;
                let end = offset + body.len();
                if end > data.len() - PAD {
                    return Err(invalid("packed tail exceeds fence bound"));
                }
                data[offset..end].copy_from_slice(body);
                (base, last[2].0, BLOCK_ROWS as u16, width, end)
            }
            TailFrame::Gaps(gaps) => {
                // A retained sparse posting still needs a FOR stream.
                // Expand one checked frame only for the repacking sink.
                let mut ids = [0u64; BLOCK_ROWS as usize];
                let mut n = 0;
                gaps.words(&mut |word, mut mask| {
                    while mask != 0 {
                        ids[n] = (word << 6) | u64::from(mask.trailing_zeros());
                        n += 1;
                        mask &= mask - 1;
                    }
                    Ok(())
                })?;
                Self::repack(data, offset, n, |i| ids[i])?
            }
            TailFrame::Column(ids) => Self::repack(data, offset, ids.len(), |i| ids[i].0)?,
            TailFrame::Consecutive(first) => {
                Self::repack(data, offset, BLOCK_ROWS as usize, |i| first.0 + i as u64)?
            }
            TailFrame::Rows(rows) => Self::repack(data, offset, rows.len(), |i| rows[i][2].0)?,
        };
        let relative = |id: u64| {
            id.checked_sub(origin)
                .and_then(|x| u32::try_from(x).ok())
                .ok_or_else(|| invalid("relative tail ID out of range"))
        };
        *pos = end;
        Ok(Self {
            base: relative(base)?,
            last: relative(last)?,
            offset: offset as u32,
            count,
            width,
        })
    }

    fn len(&self) -> usize {
        self.count as usize
    }
    fn precedes(&self, x: u32) -> bool {
        self.last < x
    }

    #[inline]
    fn get(&self, data: &[u8], row: usize) -> u32 {
        let bit = row * self.width as usize;
        let mask = (1u64 << self.width) - 1;
        let delta = (load(data, self.offset as usize + bit / 8) >> (bit % 8)) & mask;
        self.base + delta as u32
    }

    /// The caller has already ruled out targets beyond the last ID.
    fn lower_bound(&self, data: &[u8], row: &mut usize, x: u32) -> u32 {
        let mut lo = *row;
        let mut hi = self.len();
        for _ in 0..4 {
            let y = self.get(data, lo);
            if y >= x {
                *row = lo;
                return y;
            }
            lo += 1;
        }
        while lo < hi {
            let mid = (lo + hi) / 2;
            if self.get(data, mid) < x {
                lo = mid + 1
            } else {
                hi = mid
            }
        }
        *row = lo;
        self.get(data, lo)
    }
}

pub(super) struct Runs {
    origin: u64,
    lanes: Vec<Lane>,
    data: Vec<u8>,
    count: u64,
}

impl Runs {
    pub(super) fn len(&self) -> u64 {
        self.count
    }

    // Retain the lower-bound position only for the monotone leapfrog.
    // Unordered external probes start at the first lane every time.
    fn advance(&self, (block, row): &mut (usize, usize), x: TermId) -> Option<TermId> {
        let target = u32::try_from(x.0.saturating_sub(self.origin)).ok()?;
        if self.lanes.get(*block)?.precedes(target) {
            *block += 1;
            if self.lanes.get(*block)?.precedes(target) {
                *block += self.lanes[*block..].partition_point(|b| b.precedes(target));
            }
            *row = 0;
        }
        let y = self.lanes.get(*block)?.lower_bound(&self.data, row, target);
        Some(TermId(self.origin + u64::from(y)))
    }

    /// Seek a monotone stream of candidates without restarting the
    /// binary search at the first FOR lane for each live bit.
    pub(super) fn monotone(&self) -> impl FnMut(TermId) -> Option<TermId> + '_ {
        let mut at = (0, 0);
        move |x| self.advance(&mut at, x)
    }

    pub(super) fn seek(&self, t: TermId) -> Option<TermId> {
        self.advance(&mut (0, 0), t)
    }

    pub(super) fn visit(&self, emit: &mut dyn FnMut(TermId)) {
        for lane in &self.lanes {
            for i in 0..lane.len() {
                emit(TermId(self.origin + u64::from(lane.get(&self.data, i))))
            }
        }
    }

    pub(super) fn common(
        runs: &mut [&Self],
        masks: &[&Words],
        check: &dyn Fn(),
        mut emit: Option<&mut dyn FnMut(TermId)>,
    ) -> u64 {
        runs.sort_unstable_by_key(|r| r.count);
        let mut positions = [(0, 0); LISTS];
        let (mut n, mut steps) = (0, 0usize);
        let mut x = TermId(0);
        'next: loop {
            if steps.is_multiple_of(512) {
                check()
            }
            steps += 1;
            for (j, run) in runs.iter().enumerate() {
                let Some(y) = run.advance(&mut positions[j], x) else {
                    break 'next;
                };
                if y > x {
                    x = y;
                    if j != 0 {
                        continue 'next;
                    }
                }
            }
            if masks.iter().all(|m| m.contains(x)) {
                n += 1;
                if let Some(f) = &mut emit {
                    f(x)
                }
            }
            let Some(next) = x.0.checked_add(1) else {
                break;
            };
            x = TermId(next);
        }
        n
    }
}
