//! Turn a checked, strictly ascending V6 gap stream into aligned ID
//! masks. A table maps a packed group of positive gaps directly to the
//! bits at their cumulative offsets. Only groups touching an absolute
//! restart or a boundary need scalar transitions.
use super::{adaptive::GAP, header_len, invalid, take};
use crate::model::TermId;
use std::io;

const ANCHOR: usize = 9;

/// Bit k stands for a value k positions after the incoming ID. A zero
/// output certifies that the input contained a forbidden zero gap.
const fn table<const N: usize>(width: usize, count: usize) -> [u32; N] {
    assert!(N == 1 << (width * count));
    assert!(count * ((1 << width) - 1) < 32);
    let mut result = [0; N];
    let mut code = 0;
    while code < N {
        let mut bits = code;
        let mut delta = 0;
        let mut i = 0;
        while i < count {
            let gap = bits & ((1 << width) - 1);
            if gap == 0 {
                result[code] = 0;
                break;
            }
            bits >>= width;
            delta += gap;
            result[code] |= 1 << delta;
            i += 1;
        }
        code += 1;
    }
    result
}

static ONE: [u32; 256] = table(1, 8);
static TWO: [u32; 256] = table(2, 4);
static THREE: [u32; 4096] = table(3, 4);
static FOUR: [u32; 256] = table(4, 2);

pub(crate) struct GapMask<'a> {
    base: u64,
    fence: u64,
    rows: usize,
    width: usize,
    anchors: &'a [[u8; ANCHOR]],
    payload: &'a [u8],
}

impl<'a> GapMask<'a> {
    pub(crate) fn accepts(data: &[u8]) -> bool {
        data.get(24..27)
            .is_some_and(|flags| flags[..2] == [0, 0] && (GAP + 1..=GAP + 4).contains(&flags[2]))
    }

    /// The caller has already established V6 and checked the frame CRC.
    /// No output is final before words() succeeds and checks the end fence.
    pub(crate) fn open(
        data: &'a [u8],
        rows: usize,
        key: [TermId; 2],
        previous: Option<[TermId; 3]>,
        last: [TermId; 3],
    ) -> io::Result<Self> {
        if !Self::accepts(data) || !(1..=256).contains(&rows) {
            return Err(invalid("invalid gap frame shape"));
        }
        let [x, y, base] =
            std::array::from_fn(|i| u64::from_le_bytes(data[8 * i..8 * i + 8].try_into().unwrap()));
        if x == 0
            || y == 0
            || base == 0
            || key != [TermId(x), TermId(y)]
            || last[..2] != key
            || previous.is_some_and(|prev| prev >= [key[0], key[1], TermId(base)])
        {
            return Err(invalid("invalid gap frame prefix or lower fence"));
        }
        let width = usize::from(data[26] - GAP);
        let mut body = &data[header_len(3)..];
        let count = usize::from(take(&mut body, 1)?[0]);
        let anchors = take(&mut body, count * ANCHOR)?.as_chunks::<ANCHOR>().0;
        let used = rows * width;
        if body.len() != used.div_ceil(8)
            || body[0] & ((1 << width) - 1) != 0
            || (!used.is_multiple_of(8) && body[used / 8] >> (used % 8) != 0)
        {
            return Err(invalid("invalid gap payload"));
        }
        let mut prev = 0;
        for entry in anchors {
            let row = usize::from(entry[0]);
            if row <= prev || row >= rows {
                return Err(invalid("invalid gap anchor position"));
            }
            prev = row;
        }
        Ok(Self {
            base,
            fence: last[2].0,
            rows,
            width,
            anchors,
            payload: body,
        })
    }

    pub(crate) fn profile(&self) -> (usize, usize) {
        (self.width, self.anchors.len())
    }

    pub(crate) fn words(&self, add: &mut impl FnMut(u64, u64) -> io::Result<()>) -> io::Result<()> {
        match self.width {
            1 if self.anchors.is_empty() => self.run(add),
            1 => self.transduce::<1, 8>(&ONE, add),
            2 => self.transduce::<2, 4>(&TWO, add),
            3 => self.transduce::<3, 4>(&THREE, add),
            4 => self.transduce::<4, 2>(&FOUR, add),
            _ => Err(invalid("unsupported gap mask width")),
        }
    }

    /// A positive one-bit gap must be one. Check the entire bit stream,
    /// including the initial zero and final padding, before emitting a run.
    fn run(&self, add: &mut impl FnMut(u64, u64) -> io::Result<()>) -> io::Result<()> {
        let rows = self.rows;
        let penultimate = self.payload.len() - 1;
        let tail = u8::MAX >> ((8 - rows % 8) % 8);
        if self.base.checked_add(rows as u64 - 1) != Some(self.fence)
            || self.payload[0] != if penultimate == 0 { tail & !1 } else { 0xfe }
            || (penultimate > 0
                && (self.payload[penultimate] != tail
                    || self.payload[1..penultimate].iter().any(|&b| b != 0xff)))
        {
            return Err(invalid("invalid dense gap frame"));
        }
        let lo = self.base >> 6;
        let hi = self.fence >> 6;
        let mut mask = u64::MAX << (self.base & 63);
        for word in lo..hi {
            add(word, mask)?;
            mask = u64::MAX;
        }
        add(hi, mask & (u64::MAX >> (63 - (self.fence & 63))))
    }

    #[inline]
    fn bits(&self, start: usize, len: usize) -> usize {
        // Full groups use 8 bits at a byte boundary or 12 at a nibble
        // boundary. A single gap needs at most four bits.
        let byte = start / 8;
        let shift = start % 8;
        let mut value = usize::from(self.payload[byte]);
        if shift + len > 8 {
            value |= usize::from(self.payload[byte + 1]) << 8;
        }
        (value >> shift) & ((1 << len) - 1)
    }

    fn transduce<const W: usize, const GROUP: usize>(
        &self,
        lookup: &[u32],
        add: &mut impl FnMut(u64, u64) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut cursor = Window {
            id: self.base,
            mask: 1 << (self.base & 63),
        };
        let mut row = 1;
        // Anchor rows contain an absolute ID in the restart directory
        // and a required zero code in the packed bit stream.
        for anchor in self.anchors.iter().map(Some).chain([None]) {
            let end = anchor.map_or(self.rows, |a| usize::from(a[0]));
            while row < end {
                let bits = if row.is_multiple_of(GROUP) && end - row >= GROUP {
                    let code = self.bits(row * W, GROUP * W);
                    row += GROUP;
                    lookup[code]
                } else {
                    let gap = self.bits(row * W, W);
                    row += 1;
                    (1u32 << gap) & !1
                };
                cursor.advance(bits, add)?;
            }
            if let Some(anchor) = anchor {
                let id = u64::from_le_bytes(anchor[1..].try_into().unwrap());
                if id <= cursor.id || self.bits(row * W, W) != 0 {
                    return Err(invalid("invalid ordered gap anchor"));
                }
                if id >> 6 != cursor.id >> 6 {
                    add(cursor.id >> 6, cursor.mask)?;
                    cursor.mask = 0;
                }
                cursor.id = id;
                cursor.mask |= 1 << (id & 63);
                row += 1;
            }
        }
        if cursor.id != self.fence {
            return Err(invalid("invalid gap upper fence"));
        }
        add(cursor.id >> 6, cursor.mask)
    }
}

struct Window {
    id: u64,
    mask: u64,
}

impl Window {
    #[inline]
    fn advance(
        &mut self,
        fragment: u32,
        add: &mut impl FnMut(u64, u64) -> io::Result<()>,
    ) -> io::Result<()> {
        if fragment == 0 {
            return Err(invalid("nonpositive ordered gap"));
        }
        let old = self.id;
        // The high set bit is the sum of this group's positive gaps.
        self.id = old
            .checked_add(u64::from(fragment.ilog2()))
            .ok_or_else(|| invalid("ordered gap overflow"))?;
        let shift = old & 63;
        self.mask |= u64::from(fragment) << shift;
        if old >> 6 != self.id >> 6 {
            add(old >> 6, self.mask)?;
            self.mask = u64::from(fragment) >> (64 - shift);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
