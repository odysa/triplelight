//! Monotone subject blocks. Endpoints and, for the stride arm, a single
//! in-band byte determine a random-access formula for every interior ID.
mod meet;

use super::{invalid, Meter, NIBBLE, STRIDE, WIDE};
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

// Factor out a common low-bit grid. If all normalized gaps are at least
// the floor of the mean gap, the remaining endpoint slack is < n-1.
// Both tests need only two running words. The step is never stored.
const FIT: u8 = 64;

#[derive(Default)]
struct Gaps {
    bits: u64,
    least: u64,
}

impl Gaps {
    fn add(&mut self, gap: u64) {
        if self.bits == 0 || gap < self.least {
            self.least = gap;
        }
        self.bits |= gap;
    }

    fn tag(&self, span: u64, edges: u64) -> u8 {
        let shift = self.bits.trailing_zeros() as u8;
        let mean = (span >> shift) / edges;
        if mean > 1 && mean == self.least >> shift {
            shift | FIT
        } else {
            shift
        }
    }
}

struct Encoding {
    tag: Option<u8>,
    shift: u8,
    step: u64,
    slack: u64,
    width: usize,
    half: bool,
}

impl Fence {
    fn encoding<const MODE: u8>(
        self,
        n: usize,
        tag: impl FnOnce(u64, u64) -> Option<u8>,
    ) -> Option<Encoding> {
        let span = self.last.checked_sub(self.first)?;
        let edges = n as u64 - 1;
        if span < edges || (edges == 0 && span != 0) {
            return None;
        }
        // No tag for singletons, pairs or dense intervals. Controls keep
        // precisely the original widths, offsets and bytes.
        let tag = if MODE == STRIDE && n > 2 && span > edges {
            Some(tag(span, edges)?)
        } else {
            None
        };
        let code = tag.unwrap_or(0);
        let shift = code & (FIT - 1);
        let units = span >> shift;
        if code >= 2 * FIT || units << shift != span || units < edges {
            return None;
        }
        let step = if code & FIT != 0 {
            let fitted = units / edges;
            if fitted < 2 {
                return None;
            }
            fitted
        } else {
            1
        };
        let slack = units - step * edges;
        // A half-byte grid lets a random residual start at bit 0 or
        // bit 4 without ever crossing an extra byte beyond ceil(bits/8).
        let bits = (64 - slack.leading_zeros()) as usize;
        let width = if MODE == NIBBLE {
            bits.div_ceil(8)
        } else if MODE == WIDE {
            8
        } else {
            match slack {
                0 => 0,
                1..=255 => 1,
                256..=65535 => 2,
                65536..=4294967295 => 4,
                _ => 8,
            }
        };
        Some(Encoding {
            tag,
            shift,
            step,
            slack,
            width,
            half: MODE == NIBBLE && matches!(bits % 8, 1..=4),
        })
    }
}

impl Encoding {
    fn bytes(&self, len: usize) -> usize {
        usize::from(self.tag.is_some()) + len.saturating_sub(2) * self.width - self.overlap(len)
    }

    // Every pair of half-aligned cells reads its common byte twice
    // during point decoding, even though the image stores it only once.
    fn overlap(&self, len: usize) -> usize {
        if self.half {
            len.saturating_sub(2) / 2
        } else {
            0
        }
    }

    fn append(&self, payload: &mut Vec<u8>, index: usize, value: u64) {
        if self.half && index.is_multiple_of(2) {
            *payload.last_mut().expect("first half already emitted") |= (value as u8) << 4;
            payload.extend_from_slice(&(value >> 4).to_le_bytes()[..self.width - 1]);
        } else {
            payload.extend_from_slice(&value.to_le_bytes()[..self.width]);
        }
    }

    #[inline]
    fn residual(&self, payload: &[u8], index: usize) -> u64 {
        let mut pos = usize::from(self.tag.is_some()) + (index - 1) * self.width;
        if self.half {
            pos -= index / 2;
        }
        // In particular 12 and 16 bits both need a single unaligned
        // two-byte read. Never fetch a trailing byte from the next block.
        let word = match self.width {
            0 => return 0,
            1 => u64::from(payload[pos]),
            2 => u64::from(u16::from_le_bytes(
                payload[pos..pos + 2].try_into().unwrap(),
            )),
            3 => u64::from(u32::from_le_bytes([
                payload[pos],
                payload[pos + 1],
                payload[pos + 2],
                0,
            ])),
            4 => u64::from(u32::from_le_bytes(
                payload[pos..pos + 4].try_into().unwrap(),
            )),
            _ => {
                let mut bytes = [0; 8];
                bytes[..self.width].copy_from_slice(&payload[pos..pos + self.width]);
                u64::from_le_bytes(bytes)
            }
        };
        if self.half {
            (word >> (4 * (1 - index % 2))) & (u64::MAX >> (68 - self.width * 8))
        } else {
            word
        }
    }

    // Nondecreasing residuals bounded by the upper fence imply strictly
    // increasing IDs and rule out overflow in the seek/visit decoder.
    // Recompute the tag as well: a smaller shift can describe the same
    // sequence at a noncanonical price.
    fn valid(&self, payload: &[u8], n: usize) -> bool {
        if self.half && n > 2 && n % 2 == 1 && payload.last().is_some_and(|b| b & 0xf0 != 0) {
            return false;
        }
        if self.width == 0 {
            // Equal gaps: all factors of two must be in the shift.
            return self.step & 1 != 0;
        }
        let mut gaps = Gaps::default();
        let mut previous = 0;
        for i in 1..n {
            let delta = if i + 1 == n {
                self.slack
            } else {
                self.residual(payload, i)
            };
            if delta < previous || delta > self.slack {
                return false;
            }
            if self.tag.is_some() {
                gaps.add((self.step + (delta - previous)) << self.shift);
            }
            previous = delta;
        }
        let edges = n as u64 - 1;
        let span = (self.step * edges + self.slack) << self.shift;
        self.tag.is_none_or(|tag| gaps.tag(span, edges) == tag)
    }
}

/// Price and emit with the same fence formula, without retaining IDs in the price pass.
#[derive(Default)]
pub(super) struct Price {
    current: usize,
    first: u64,
    last: u64,
    full: usize,
    repeated: usize,
    gaps: Gaps,
}

impl Price {
    pub(super) fn append<const MODE: u8>(&mut self, subject: u64) {
        if self.current == 0 {
            self.first = subject;
            if MODE == STRIDE {
                self.gaps = Gaps::default();
            }
        } else if MODE == STRIDE {
            self.gaps.add(subject - self.last);
        }
        self.last = subject;
        self.current += 1;
        if self.current == BLOCK {
            let (bytes, repeated) = self.tail::<MODE>();
            self.full += bytes;
            self.repeated += repeated;
            self.current = 0;
        }
    }

    fn tail<const MODE: u8>(&self) -> (usize, usize) {
        if self.current == 0 {
            return (0, 0);
        }
        let f = Fence {
            first: self.first,
            last: self.last,
            offset: 0,
        };
        let e = f
            .encoding::<MODE>(self.current, |span, edges| Some(self.gaps.tag(span, edges)))
            .expect("distinct ascending subjects");
        (HEADER + e.bytes(self.current), e.overlap(self.current))
    }

    pub(super) fn bytes<const MODE: u8>(&self) -> usize {
        ENTRY + self.full + self.tail::<MODE>().0
    }

    pub(super) fn repeated<const MODE: u8>(&self) -> usize {
        self.repeated + self.tail::<MODE>().1
    }
}

pub(super) struct Posting<const MODE: u8> {
    key: [u64; 2],
    rows: usize,
    sample: u64,
    blocks: Vec<Fence>,
    residuals: Vec<u8>,
}

impl<const MODE: u8> Posting<MODE> {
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
        let encoding = f
            .encoding::<MODE>(ids.len(), |span, edges| {
                let mut gaps = Gaps::default();
                for pair in ids.windows(2) {
                    gaps.add(pair[1] - pair[0]);
                }
                Some(gaps.tag(span, edges))
            })
            .expect("sorted subject block");
        if let Some(tag) = encoding.tag {
            self.residuals.push(tag);
        }
        if encoding.width != 0 {
            for (i, &id) in ids.iter().enumerate().take(ids.len() - 1).skip(1) {
                let slack = ((id - f.first) >> encoding.shift) - i as u64 * encoding.step;
                encoding.append(&mut self.residuals, i, slack);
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
        let mut table = input.split_off(..count * HEADER).ok_or_else(invalid)?;
        let data = input.split_off(..payload).ok_or_else(invalid)?;
        let mut blocks = Vec::with_capacity(count);
        let mut offset = 0usize;
        let mut previous = None;
        for i in 0..count {
            let f = Fence {
                first: word(&mut table)?,
                last: word(&mut table)?,
                offset: number(&mut table)?,
            };
            if f.offset != offset || previous.is_some_and(|last| last >= f.first) {
                return Err(invalid());
            }
            previous = Some(f.last);
            let len = (rows - i * BLOCK).min(BLOCK);
            let encoding = f
                .encoding::<MODE>(len, |_, _| data.get(f.offset).copied())
                .ok_or_else(invalid)?;
            offset = offset
                .checked_add(encoding.bytes(len))
                .ok_or_else(invalid)?;
            if offset > payload || !encoding.valid(&data[f.offset..offset], len) {
                return Err(invalid());
            }
            blocks.push(f);
        }
        if offset != payload {
            return Err(invalid());
        }
        Ok(Self {
            key,
            rows,
            sample,
            blocks,
            residuals: data.to_vec(),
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
            let data = &self.residuals[f.offset..];
            let encoding = f
                .encoding::<MODE>(n, |_, _| data.first().copied())
                .expect("validated header");
            w.read_bytes += u64::from(encoding.tag.is_some());
            let mut at = |i: usize, w: &mut Work| {
                if i == 0 {
                    return f.first;
                }
                if i + 1 == n {
                    return f.last;
                }
                meter.residual_probes += u64::from(encoding.width != 0);
                w.read_bytes += encoding.width as u64;
                let units = i as u64 * encoding.step + encoding.residual(data, i);
                f.first + (units << encoding.shift)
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
