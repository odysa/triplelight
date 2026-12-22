//! Hold an interval only after a complete checked scan. Matching is by immutable owner and rank.
use super::{
    DiskIndex, TermId, block_codec,
    io_path::{Meter, Mode},
};
use sha2::{Digest, Sha256};
use std::{io, ops::Range};

fn invalid() -> io::Error {
    io::ErrorKind::InvalidInput.into()
}

pub(super) struct Lease<'a> {
    index: &'a DiskIndex,
    cap: usize,
    frames: Range<usize>,
    data: Vec<u8>,
}

#[derive(Default)]
pub(super) struct ResultRow {
    pub meter: Meter,
    pub words: usize,
    pub plain: usize,
    pub rows: usize,
    pub matched: usize,
    pub slot: usize,
    pub reused: usize,
    pub scratch: usize,
    hash: Sha256,
}

impl ResultRow {
    pub(super) fn digest(&self) -> String {
        let bytes: [u8; 32] = self.hash.clone().finalize().into();
        super::hex(&bytes)
    }

    fn id(&mut self, x: u64) {
        self.hash.update(x.to_le_bytes());
        self.rows += 1;
    }

    fn verify(&mut self, index: &DiskIndex, i: usize, bytes: &[u8]) -> io::Result<()> {
        let n = (index.rows - 256 * i as u64).min(256) as usize;
        let last = index.last_keys[i];
        if n == 256 && block_codec::plain_tail(bytes, last[2]) {
            index.verify_bytes(i, bytes)?;
            let prior = i.checked_sub(1).map(|j| index.last_keys[j]);
            block_codec::tail_words(bytes, prior, last, &mut |word, mut bits| {
                self.matched += (bits & 31).count_ones() as usize;
                while bits != 0 {
                    self.id(word << 6 | u64::from(bits.trailing_zeros()));
                    bits &= bits - 1;
                }
                Ok(())
            })?;
            self.words += 1;
        } else {
            let mut rows = Vec::new();
            index.decode_checked(i, n, bytes, &mut rows)?;
            for [_, _, TermId(id)] in rows {
                self.matched += usize::from(id & 63 < 5);
                self.id(id);
            }
            self.plain += 1;
        }
        Ok(())
    }
}

fn width(index: &DiskIndex, frames: Range<usize>) -> usize {
    if frames.is_empty() {
        return 0;
    }
    let last = index.blocks[frames.end - 1];
    (last.offset - index.blocks[frames.start].offset) as usize + last.length as usize
}

fn part(index: &DiskIndex, anchor: usize, span: Range<usize>) -> Range<usize> {
    if span.is_empty() {
        return 0..0;
    }
    let first = (index.blocks[span.start].offset - index.blocks[anchor].offset) as usize;
    first..first + width(index, span)
}

fn common(a: &Range<usize>, b: &Range<usize>) -> Range<usize> {
    a.start.max(b.start)..a.end.min(b.end)
}

struct Batch<'a> {
    index: &'a DiskIndex,
    bytes: Vec<u8>,
    result: ResultRow,
}

impl Batch<'_> {
    fn read(
        &mut self,
        frames: Range<usize>,
        mut fill: Option<(&mut Lease<'_>, Mode)>,
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<()> {
        let mut first = frames.start;
        while first < frames.end {
            let mut end = first + 1;
            while end < frames.end && width(self.index, first..end + 1) <= self.bytes.len() {
                end += 1;
            }
            let length = width(self.index, first..end);
            let offset = self.index.blocks[first].offset;
            let (keep, dest, mode) = match &mut fill {
                Some((slot, mode)) => {
                    let intersection = common(&(first..end), &slot.frames);
                    let target = part(self.index, slot.frames.start, intersection.clone());
                    (
                        part(self.index, first, intersection),
                        &mut slot.data[target],
                        *mode,
                    )
                }
                None => (0..0, &mut [][..], Mode::Copy),
            };
            let tmp = self.bytes.get_mut(..length).ok_or_else(invalid)?;
            self.result.meter.group(
                &mut &self.index.file,
                offset,
                mode,
                tmp,
                keep.clone(),
                dest,
                check,
            )?;
            for i in first..end {
                check()?;
                let block = part(self.index, first, i..i + 1);
                let bytes = if block.start >= keep.start && block.end <= keep.end {
                    &dest[block.start - keep.start..block.end - keep.start]
                } else {
                    &tmp[block]
                };
                self.result.verify(self.index, i, bytes)?;
            }
            first = end;
        }
        Ok(())
    }
}

impl<'a> Lease<'a> {
    fn batch(&self, frames: Range<usize>) -> io::Result<Batch<'a>> {
        if frames.is_empty() || frames.end > self.index.blocks.len() {
            return Err(invalid());
        }
        let scratch = self.cap.min(width(self.index, frames));
        let result = ResultRow {
            slot: self.data.len(),
            scratch,
            ..ResultRow::default()
        };
        Ok(Batch {
            index: self.index,
            bytes: vec![0; scratch],
            result,
        })
    }

    pub(super) fn acquire(
        index: &'a DiskIndex,
        cap: usize,
        demand: Range<usize>,
        keep: Option<Range<usize>>,
        mode: Mode,
        mut check: impl FnMut() -> io::Result<()>,
    ) -> io::Result<(Self, ResultRow)> {
        if !(6171..=262144).contains(&cap)
            || !index.supports_lanes()
            || index.projected
            || demand.end > index.blocks.len()
            || demand.is_empty()
            || keep
                .as_ref()
                .is_some_and(|k| k.is_empty() || common(k, &demand) != *k)
            || index
                .blocks
                .windows(2)
                .any(|b| b[0].offset.checked_add(u64::from(b[0].length)) != Some(b[1].offset))
        {
            return Err(invalid());
        }
        let frames = keep.unwrap_or(0..0);
        let size = width(index, frames.clone());
        if size > 131072 - 176 {
            return Err(invalid());
        }
        let mut slot = Self {
            index,
            cap,
            frames,
            data: vec![0; size],
        };
        let mut scan = slot.batch(demand.clone())?;
        scan.read(demand, Some((&mut slot, mode)), &mut check)?;
        check()?;
        Ok((slot, scan.result))
    }

    pub(super) fn replay(
        &self,
        demand: Range<usize>,
        mut check: impl FnMut() -> io::Result<()>,
    ) -> io::Result<ResultRow> {
        let mut scan = self.batch(demand.clone())?;
        let hit = common(&demand, &self.frames);
        if hit.is_empty() {
            scan.read(demand, None, &mut check)?;
        } else {
            scan.read(demand.start..hit.start, None, &mut check)?;
            for i in hit.clone() {
                check()?;
                let block = part(self.index, self.frames.start, i..i + 1);
                scan.result.reused += block.len();
                scan.result.verify(self.index, i, &self.data[block])?;
            }
            scan.read(hit.end..demand.end, None, &mut check)?;
        }
        check()?;
        Ok(scan.result)
    }

    #[cfg(test)]
    pub(super) fn corrupt(&mut self) {
        self.data[0] ^= 1
    }
}
