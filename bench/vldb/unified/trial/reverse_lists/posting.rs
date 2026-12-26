//! Monotone subject blocks. Two fences determine both the residual
//! width and whether the whole block is the interval [first, last].
use super::{invalid, Meter};
use crate::contract::Work;
use std::io;

pub(super) const BLOCK: usize = 256;
pub(super) const ENTRY: usize = 40; // two IDs, degree, sample cost, payload length
const HEADER: usize = 24; // lower and upper fence, byte offset

#[derive(Debug, Clone, Copy)]
struct Fence {
    first: u64,
    last: u64,
    offset: usize,
}

impl Fence {
    fn width<const PACK: bool>(&self, n: usize) -> Option<usize> {
        let slack = self
            .last
            .checked_sub(self.first)?
            .checked_sub(n as u64 - 1)?;
        if n == 1 && slack != 0 {
            return None;
        }
        Some(if PACK {
            match slack {
                0 => 0,
                1..=255 => 1,
                256..=65535 => 2,
                65536..=4294967295 => 4,
                _ => 8,
            }
        } else {
            8
        })
    }

    fn bytes<const PACK: bool>(&self, len: usize) -> Option<usize> {
        Some(len.saturating_sub(2) * self.width::<PACK>(len)?)
    }
}

/// The price pass uses only the two endpoints of each consecutive block.
/// Reuse the exact wire-width function for both passes.
#[derive(Default)]
pub(super) struct Price {
    current: usize,
    first: u64,
    last: u64,
    full: usize,
}

impl Price {
    pub(super) fn append<const PACK: bool>(&mut self, subject: u64) {
        if self.current == 0 {
            self.first = subject;
        }
        self.last = subject;
        self.current += 1;
        if self.current == BLOCK {
            self.full += self.tail::<PACK>();
            self.current = 0;
        }
    }

    fn tail<const PACK: bool>(&self) -> usize {
        if self.current == 0 {
            return 0;
        }
        let f = Fence {
            first: self.first,
            last: self.last,
            offset: 0,
        };
        HEADER
            + f.bytes::<PACK>(self.current)
                .expect("distinct ascending subjects")
    }

    pub(super) fn bytes<const PACK: bool>(&self) -> usize {
        ENTRY + self.full + self.tail::<PACK>()
    }
}

pub(super) struct Posting<const PACK: bool> {
    key: [u64; 2],
    rows: usize,
    sample: u64,
    blocks: Vec<Fence>,
    residuals: Vec<u8>,
}

impl<const PACK: bool> Posting<PACK> {
    pub(super) fn new(key: [u64; 2], rows: usize, sample: u64, bytes: usize) -> Self {
        let count = rows.div_ceil(BLOCK);
        Self {
            key,
            rows: 0,
            sample,
            blocks: Vec::with_capacity(count),
            residuals: Vec::with_capacity(bytes - ENTRY - HEADER * count),
        }
    }

    pub(super) fn push_block(&mut self, ids: &[u64]) {
        assert!(!ids.is_empty() && ids.len() <= BLOCK && self.rows.is_multiple_of(BLOCK));
        let f = Fence {
            first: ids[0],
            last: ids[ids.len() - 1],
            offset: self.residuals.len(),
        };
        let width = f.width::<PACK>(ids.len()).expect("sorted subject block");
        if width != 0 {
            for (i, &id) in ids.iter().enumerate().take(ids.len() - 1).skip(1) {
                let slack = id - f.first - i as u64;
                self.residuals
                    .extend_from_slice(&slack.to_le_bytes()[..width]);
            }
        }
        self.blocks.push(f);
        self.rows += ids.len();
    }

    pub(super) fn bytes(&self) -> usize {
        ENTRY + HEADER * self.blocks.len() + self.residuals.len()
    }

    pub(super) fn key(&self) -> [u64; 2] {
        self.key
    }

    pub(super) fn rows(&self) -> usize {
        self.rows
    }

    pub(super) fn sample_cost(&self) -> u64 {
        self.sample
    }

    pub(super) fn write(&self, mut out: impl io::Write) -> io::Result<()> {
        let [p, o] = self.key;
        for v in [
            p,
            o,
            self.rows as u64,
            self.sample,
            self.residuals.len() as u64,
        ] {
            out.write_all(&v.to_le_bytes())?;
        }
        for block in &self.blocks {
            for v in [block.first, block.last, block.offset as u64] {
                out.write_all(&v.to_le_bytes())?;
            }
        }
        out.write_all(&self.residuals)
    }

    pub(super) fn read(input: &mut &[u8]) -> io::Result<Self> {
        fn word(data: &mut &[u8]) -> io::Result<u64> {
            let (bytes, rest) = data.split_first_chunk::<8>().ok_or_else(invalid)?;
            *data = rest;
            Ok(u64::from_le_bytes(*bytes))
        }
        fn number(data: &mut &[u8]) -> io::Result<usize> {
            usize::try_from(word(data)?).map_err(|_| invalid())
        }
        let key = [word(input)?, word(input)?];
        let rows = number(input)?;
        let sample = word(input)?;
        let payload = number(input)?;
        let count = rows.div_ceil(BLOCK);
        if rows == 0 || count > input.len().saturating_sub(payload) / HEADER {
            return Err(invalid());
        }
        let mut blocks = Vec::with_capacity(count);
        let mut offset = 0usize;
        let mut previous = None;
        for i in 0..count {
            let f = Fence {
                first: word(input)?,
                last: word(input)?,
                offset: number(input)?,
            };
            if f.offset != offset || previous.is_some_and(|last| last >= f.first) {
                return Err(invalid());
            }
            previous = Some(f.last);
            let len = (rows - i * BLOCK).min(BLOCK);
            offset = offset
                .checked_add(f.bytes::<PACK>(len).ok_or_else(invalid)?)
                .ok_or_else(invalid)?;
            blocks.push(f);
        }
        if offset != payload {
            return Err(invalid());
        }
        let residuals = input.split_off(..payload).ok_or_else(invalid)?.to_vec();
        Ok(Self {
            key,
            rows,
            sample,
            blocks,
            residuals,
        })
    }

    pub(super) fn visit(
        &self,
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        meter: &mut Meter,
        emit: &mut dyn FnMut([u64; 3]) -> bool,
    ) {
        if hi.is_some_and(|end| lo >= end) {
            return;
        }
        w.read_bytes += 8; // count
        let first = if lo == 0 {
            0
        } else {
            self.blocks.partition_point(|f| {
                meter.fence_probes += 1;
                w.read_bytes += 8;
                f.last < lo
            })
        };
        let [p, o] = self.key;
        for (b, &f) in self.blocks.iter().enumerate().skip(first) {
            w.read_bytes += HEADER as u64;
            meter.block_headers += 1;
            if hi.is_some_and(|end| f.first >= end) {
                break;
            }
            let n = (self.rows - b * BLOCK).min(BLOCK);
            let width = f.width::<PACK>(n).expect("validated header");
            let at = |i: usize, w: &mut Work| {
                if i == 0 {
                    return f.first;
                }
                if i + 1 == n {
                    return f.last;
                }
                let pos = f.offset + (i - 1) * width;
                let mut bytes = [0; 8];
                bytes[..width].copy_from_slice(&self.residuals[pos..pos + width]);
                w.read_bytes += width as u64;
                f.first + i as u64 + u64::from_le_bytes(bytes)
            };
            let mut start = 0;
            if lo > f.first {
                let mut end = n;
                while start < end {
                    let mid = (start + end) / 2;
                    if at(mid, w) < lo {
                        start = mid + 1;
                    } else {
                        end = mid;
                    }
                }
            }
            meter.opened_blocks += 1;
            for i in start..n {
                let s = at(i, w);
                if hi.is_some_and(|end| s >= end) {
                    return;
                }
                w.decoded += 1;
                if !emit([s, p, o]) {
                    return;
                }
            }
        }
    }
}
